import contextlib
import importlib
import logging
import warnings

import numpy as np

from core.safe_globals import load_with_allowlist

DIAR_MODEL = "pyannote/speaker-diarization-3.1"
SR = 16000


def load_whisper(model_name, device, compute_type):
    # On Windows, importing torch first puts its CUDA/cuDNN DLLs on the search path,
    # which faster-whisper (CTranslate2) needs to find cublas64_12.dll / cudnn64_9.dll.
    try:
        import torch  # noqa: F401
    except ImportError:
        pass
    from faster_whisper import WhisperModel
    return WhisperModel(model_name, device=device, compute_type=compute_type)


def load_pipeline(token):
    """Load pyannote with PyTorch's safe-loading check on, allow-listing only torch/pyannote helper types."""
    import torch
    from pyannote.audio import Pipeline
    from pyannote.audio.core.task import Problem, Resolution, Specifications
    from torch.torch_version import TorchVersion

    def allow(module, name):
        torch.serialization.add_safe_globals([getattr(importlib.import_module(module), name)])

    torch.serialization.add_safe_globals([TorchVersion, Specifications, Problem, Resolution])
    return load_with_allowlist(lambda: Pipeline.from_pretrained(DIAR_MODEL, use_auth_token=token), allow)


@contextlib.contextmanager
def capture_engine_notes():
    """Collects the messages of Python warnings and pyannote WARNING log records raised inside the block."""
    class Collect(logging.Handler):
        def __init__(self):
            super().__init__(logging.WARNING)
            self.messages = []

        def emit(self, record):
            self.messages.append(record.getMessage())

    notes, records, logger = [], Collect(), logging.getLogger("pyannote")
    logger.addHandler(records)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            yield notes
    finally:
        logger.removeHandler(records)
        notes.extend(str(w.message) for w in caught)
        notes.extend(records.messages)


def _count(value):
    return None if value is None else int(value)


def _step_id(name, completed):
    """The core speaker-step id for a pyannote hook step name, or None for a name core has no word for."""
    if name == "embeddings":
        return "speakers_embeddings" if completed is not None else "speakers_grouping"
    return {"segmentation": "speakers_segmentation", "speaker_counting": "speakers_counting",
            "discrete_diarization": "speakers_combining"}.get(name)


def _reporting_hook(progress_hook, on_progress):
    """A pyannote hook that feeds `progress_hook` unchanged, then reports `(step id, done, total)` as plain ints."""
    def hook(step_name, step_artifact, file=None, total=None, completed=None):
        progress_hook(step_name, step_artifact, file=file, total=total, completed=completed)
        counted = completed is not None
        on_progress(_step_id(step_name, completed), _count(completed), _count(total) if counted else None)
    return hook


class Engines:
    def load_whisper(self, model, device, compute_type):
        return load_whisper(model, device, compute_type)

    def _pipeline(self, token, device):
        from core.processing import ProcessingError
        pipe = load_pipeline(token)
        if pipe is None:
            raise ProcessingError(
                "diarization_model_unavailable",
                f"Couldn't download {DIAR_MODEL}. Check the token and that you accepted the model terms (README, step 4).")
        if device == "cuda":
            import torch
            if torch.cuda.is_available():
                pipe.to(torch.device("cuda"))
        return pipe

    def voice_embedding(self, audio, *, token, device):
        """One float32 vector of `audio` from the pipeline's own speaker-embedding model, or None when none results."""
        pipe = self._pipeline(token, device)
        import torch
        on_gpu = device == "cuda" and torch.cuda.is_available()
        waveform = torch.from_numpy(np.ascontiguousarray(audio, dtype=np.float32))[None, None]
        if on_gpu:
            waveform = waveform.to(torch.device("cuda"))
        with torch.inference_mode():
            vector = np.asarray(pipe._embedding(waveform), dtype=np.float32).reshape(-1)
        return vector if vector.size and np.all(np.isfinite(vector)) else None

    def diarize(self, audio, *, token, device, min_speakers, max_speakers, on_progress=None):
        import torch
        from pyannote.audio.pipelines.utils.hook import ProgressHook

        pipe = self._pipeline(token, device)
        kwargs = {}
        if max_speakers > 0:
            kwargs["min_speakers"], kwargs["max_speakers"] = min_speakers, max_speakers
        with ProgressHook() as progress_hook, capture_engine_notes() as notes:
            hook = progress_hook if on_progress is None else _reporting_hook(progress_hook, on_progress)
            diar, centroids = pipe({"waveform": torch.from_numpy(audio)[None], "sample_rate": SR},
                                   hook=hook, return_embeddings=True, **kwargs)
        turns = [[round(seg.start, 3), round(seg.end, 3), label]
                 for seg, _, label in diar.itertracks(yield_label=True)]
        labels = list(diar.labels())
        if centroids is None:
            centroids = np.zeros((len(labels), 1), np.float32)
        return turns, labels, np.asarray(centroids, dtype=np.float32), notes

    def read_audio(self, path):
        import soundfile as sf
        return sf.read(path, dtype="float32")[0]

    def read_audio_range(self, path, first, count):
        """Float32 samples for frames [first, first + count); shorter or empty when the file ends sooner."""
        import soundfile as sf
        with sf.SoundFile(path) as f:
            if first >= f.frames:
                return np.zeros(0, np.float32)
            f.seek(first)
            return f.read(count, dtype="float32")

    def write_clip(self, path, samples):
        import soundfile as sf
        sf.write(path, samples, SR, subtype="PCM_16")

    def release_memory(self):
        import gc
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
