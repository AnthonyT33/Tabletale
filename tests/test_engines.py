import logging
import sys
import types
import warnings
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

CLUSTERING_LOGGER = "pyannote.audio.pipelines.clustering"
UNAVAILABLE = ("Couldn't download pyannote/speaker-diarization-3.1. Check the token and that you "
               "accepted the model terms (README, step 4).")


def install(monkeypatch, name, **attrs):
    mod = types.ModuleType(name)
    vars(mod).update(attrs)
    monkeypatch.setitem(sys.modules, name, mod)
    return mod


class FakeTensor:
    def __init__(self, source, indexed=False, key="unset"):
        self.source, self.indexed, self.key = source, indexed, key

    def __getitem__(self, key):
        return FakeTensor(self.source, indexed=True, key=key)


class FakeProgressHook:
    """Records its calls with pyannote's own hook signature, and whether its `with` block was left."""

    instances = []

    def __init__(self):
        self.calls = []
        self.exited = False
        FakeProgressHook.instances.append(self)

    def __call__(self, step_name, step_artifact, file=None, total=None, completed=None):
        self.calls.append((step_name, step_artifact, file, total, completed))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.exited = True
        return False


class FakeDiarization:
    def itertracks(self, yield_label=False):
        assert yield_label is True
        yield SimpleNamespace(start=0.12345, end=1.98765), "t0", "SPEAKER_01"
        yield SimpleNamespace(start=3.0, end=4.0004), "t1", "SPEAKER_00"
        yield SimpleNamespace(start=5.5, end=6.0), "t2", "SPEAKER_01"

    def labels(self):
        return ["SPEAKER_01", "SPEAKER_00"]


class FakePipe:
    def __init__(self, centroids):
        self.centroids = centroids
        self.to_calls = []
        self.calls = []
        self.during_call = None
        self.hook_script = []

    def to(self, device):
        self.to_calls.append(device)

    def __call__(self, inputs, **kwargs):
        self.calls.append((inputs, kwargs))
        for args, hook_kwargs in self.hook_script:
            kwargs["hook"](*args, **hook_kwargs)
        if self.during_call is not None:
            self.during_call()
        return FakeDiarization(), self.centroids


@pytest.fixture
def stack(monkeypatch):
    """Fake torch/pyannote modules plus a fake pipeline returned by core.engines.load_pipeline."""
    def build(cuda_available=False, centroids=None):
        from core import engines
        pipe = FakePipe(centroids)
        tokens = []
        FakeProgressHook.instances = []
        install(monkeypatch, "torch", device=lambda name: ("device", name),
                from_numpy=FakeTensor, cuda=SimpleNamespace(is_available=lambda: cuda_available))
        for name in ("pyannote", "pyannote.audio", "pyannote.audio.pipelines", "pyannote.audio.pipelines.utils"):
            install(monkeypatch, name)
        install(monkeypatch, "pyannote.audio.pipelines.utils.hook", ProgressHook=FakeProgressHook)
        monkeypatch.setattr(engines, "load_pipeline", lambda token: tokens.append(token) or pipe)
        return pipe, tokens

    return build


def run_diarize(audio, token="tok", device="cpu", min_speakers=0, max_speakers=0, **extra):
    from core.engines import Engines
    return Engines().diarize(audio, token=token, device=device, min_speakers=min_speakers,
                             max_speakers=max_speakers, **extra)


def test_load_whisper_builds_a_whisper_model_and_tolerates_torch_being_unimportable(monkeypatch):
    seen = []

    class WhisperModel:
        def __init__(self, name, device, compute_type):
            seen.append((name, device, compute_type))

    install(monkeypatch, "faster_whisper", WhisperModel=WhisperModel)
    monkeypatch.setitem(sys.modules, "torch", None)
    from core.engines import load_whisper
    model = load_whisper("large-v3-turbo", "cuda", "int8")
    assert isinstance(model, WhisperModel)
    assert seen == [("large-v3-turbo", "cuda", "int8")]


@pytest.mark.parametrize("device, cuda_available, moved", [("cuda", True, True), ("cuda", False, False),
                                                           ("cpu", True, False)])
def test_diarize_moves_the_pipeline_to_the_gpu_only_for_cuda_with_a_cuda_device_present(
        stack, device, cuda_available, moved):
    pipe, tokens = stack(cuda_available=cuda_available)
    run_diarize(np.zeros(8, np.float32), token="the-token", device=device)
    assert tokens == ["the-token"]
    assert pipe.to_calls == ([("device", "cuda")] if moved else [])


@pytest.mark.parametrize("bounds, extra", [((0, 0), {}),
                                           ((4, 5), {"min_speakers": 4, "max_speakers": 5})])
def test_diarize_feeds_the_audio_as_a_batched_waveform_and_passes_the_range_only_when_the_maximum_is_positive(
        stack, bounds, extra):
    pipe, _ = stack()
    audio = np.arange(8, dtype=np.float32)
    run_diarize(audio, min_speakers=bounds[0], max_speakers=bounds[1])
    (inputs, kwargs), = pipe.calls
    assert set(inputs) == {"waveform", "sample_rate"}
    assert inputs["sample_rate"] == 16000
    assert inputs["waveform"].source is audio and inputs["waveform"].indexed and inputs["waveform"].key is None
    hook = kwargs.pop("hook")
    assert isinstance(hook, FakeProgressHook)
    assert kwargs == {"return_embeddings": True, **extra}


def test_diarize_returns_rounded_turns_in_track_order_labels_and_float32_centroids(stack):
    stack(centroids=np.array([[1.0, 2.0], [3.0, 4.0]], np.float64))
    turns, labels, centroids, notes = run_diarize(np.zeros(8, np.float32))
    assert list(notes) == []
    assert turns == [[0.123, 1.988, "SPEAKER_01"], [3.0, 4.0, "SPEAKER_00"], [5.5, 6.0, "SPEAKER_01"]]
    assert labels == ["SPEAKER_01", "SPEAKER_00"]
    assert centroids.dtype == np.float32
    assert np.array_equal(centroids, np.array([[1, 2], [3, 4]], np.float32))


def test_diarize_without_centroids_gives_one_zero_column_per_label(stack):
    stack(centroids=None)
    _, labels, centroids, _ = run_diarize(np.zeros(8, np.float32))
    assert centroids.dtype == np.float32
    assert centroids.shape == (2, 1) and not centroids.any()
    assert len(labels) == 2


def test_a_model_that_cannot_be_downloaded_raises_a_plain_error_before_any_audio_is_processed(stack, monkeypatch):
    from core import engines
    from core.processing import ProcessingError
    pipe, _ = stack()
    monkeypatch.setattr(engines, "load_pipeline", lambda token: None)
    with pytest.raises(ProcessingError) as caught:
        run_diarize(np.zeros(8, np.float32))
    assert caught.value.kind == "diarization_model_unavailable"
    assert str(caught.value) == UNAVAILABLE
    assert pipe.calls == []


def test_read_audio_returns_the_first_item_of_a_float32_soundfile_read(monkeypatch):
    samples = np.arange(4, dtype=np.float32)
    calls = []

    def read(file, **kwargs):
        calls.append((file, kwargs))
        return samples, 16000

    install(monkeypatch, "soundfile", read=read)
    from core.engines import Engines
    path = Path("/session/mic/chunk_00000.flac")
    assert Engines().read_audio(path) is samples
    assert calls == [(path, {"dtype": "float32"})]


def test_write_clip_saves_sixteen_bit_pcm_at_sixteen_khz(monkeypatch):
    calls = []

    def write(file, data, samplerate, **kwargs):
        calls.append((file, data, samplerate, kwargs))

    install(monkeypatch, "soundfile", write=write)
    from core.engines import Engines
    clip = np.arange(4, dtype=np.float32)
    Engines().write_clip(Path("/session/speakers/SPEAKER_00.flac"), clip)
    (file, data, rate, kwargs), = calls
    assert file == Path("/session/speakers/SPEAKER_00.flac")
    assert np.array_equal(data, clip)
    assert rate == 16000
    assert kwargs == {"subtype": "PCM_16"}


@pytest.mark.parametrize("mode, attempts", [("works", 1), ("blocked", 0), ("empty-cache-raises", 1)])
def test_release_memory_clears_the_gpu_cache_when_it_can_and_never_raises(monkeypatch, mode, attempts):
    emptied = []

    def empty_cache():
        emptied.append(1)
        if mode == "empty-cache-raises":
            raise RuntimeError("cuda gone")

    torch_module = None if mode == "blocked" else SimpleNamespace(cuda=SimpleNamespace(empty_cache=empty_cache))
    monkeypatch.setitem(sys.modules, "torch", torch_module)
    from core.engines import Engines
    Engines().release_memory()
    assert len(emptied) == attempts


@pytest.fixture
def chatty_pyannote_logger():
    logger = logging.getLogger("pyannote")
    level = logger.level
    logger.setLevel(logging.DEBUG)
    yield
    logger.setLevel(level)


def test_notes_are_the_pipeline_warnings_then_its_pyannote_warning_records_each_in_arrival_order_and_nothing_else(
        stack, chatty_pyannote_logger):
    pipe, _ = stack()
    clustering = logging.getLogger(CLUSTERING_LOGGER)

    def noisy():
        clustering.warning("Found only 2 clusters. first record")
        warnings.warn("The detected number of speakers (2) is outside. first warning", UserWarning)
        clustering.info("progress chatter at info level")
        logging.getLogger("elsewhere.library").warning("not from pyannote")
        clustering.warning("second record")
        warnings.warn("second warning", UserWarning)

    pipe.during_call = noisy

    *_, notes = run_diarize(np.zeros(8, np.float32))

    assert list(notes) == ["The detected number of speakers (2) is outside. first warning", "second warning",
                           "Found only 2 clusters. first record", "second record"]


@pytest.mark.filterwarnings("ignore:noise while loading:UserWarning")
def test_a_warning_raised_while_the_pipeline_loads_is_not_a_note(stack, monkeypatch):
    from core import engines
    pipe, _ = stack()

    def loading(token):
        warnings.warn("noise while loading the speaker model", UserWarning)
        return pipe

    monkeypatch.setattr(engines, "load_pipeline", loading)
    pipe.during_call = lambda: warnings.warn("raised during the call", UserWarning)

    *_, notes = run_diarize(np.zeros(8, np.float32))

    assert list(notes) == ["raised during the call"]


def test_a_pipeline_that_raises_after_logging_propagates_and_leaves_the_pyannote_logger_handlers_as_they_were(
        stack, chatty_pyannote_logger):
    pipe, _ = stack()
    handlers_before = list(logging.getLogger("pyannote").handlers)
    boom = RuntimeError("cuda out of memory")

    def failing():
        logging.getLogger(CLUSTERING_LOGGER).warning("Found only 1 clusters")
        raise boom

    pipe.during_call = failing

    with pytest.raises(RuntimeError) as caught:
        run_diarize(np.zeros(8, np.float32))

    assert caught.value is boom
    assert logging.getLogger("pyannote").handlers == handlers_before


PIPELINE_FILE = {"audio": "game-track"}
ARTIFACT = object()


def pyannote_hook_calls():
    """The seven calls pyannote 3.3.2 makes through its hook, as the adapter's callers see them."""
    return [
        (("segmentation", None), {"file": PIPELINE_FILE, "completed": 0, "total": 4}),
        (("segmentation", ARTIFACT), {"file": PIPELINE_FILE}),
        (("speaker_counting", ARTIFACT), {"file": PIPELINE_FILE}),
        (("embeddings", None), {"file": PIPELINE_FILE, "total": np.int64(3), "completed": np.int64(1)}),
        (("embeddings", ARTIFACT), {"file": PIPELINE_FILE}),
        (("discrete_diarization", ARTIFACT), {"file": PIPELINE_FILE}),
        (("brand_new_step", None), {"file": PIPELINE_FILE, "completed": 1, "total": 2}),
    ]


def test_diarize_reports_each_pyannote_step_as_a_core_step_id_with_plain_int_counts_and_still_feeds_the_progress_hook(
        stack):
    pipe, _ = stack()
    pipe.hook_script = pyannote_hook_calls()
    seen = []

    run_diarize(np.zeros(8, np.float32), on_progress=lambda *report: seen.append(report))

    assert seen == [("speakers_segmentation", 0, 4), ("speakers_segmentation", None, None),
                    ("speakers_counting", None, None), ("speakers_embeddings", 1, 3),
                    ("speakers_grouping", None, None), ("speakers_combining", None, None), (None, 1, 2)]
    assert all(type(x) is int for report in seen for x in report[1:] if x is not None)
    hook, = FakeProgressHook.instances
    assert len(hook.calls) == 7
    for got, (args, kwargs) in zip(hook.calls, pipe.hook_script, strict=True):
        name, artifact, file, total, completed = got
        assert name == args[0]
        assert artifact is args[1]
        assert file is kwargs["file"]
        assert total is kwargs.get("total")
        assert completed is kwargs.get("completed")


def test_a_progress_callback_that_raises_propagates_unchanged_and_the_hook_and_logger_are_cleaned_up(
        stack, chatty_pyannote_logger):
    pipe, _ = stack()
    pipe.hook_script = pyannote_hook_calls()
    handlers_before = list(logging.getLogger("pyannote").handlers)
    sentinel = RuntimeError("cancel from the callback")
    reports = []

    def raising(*report):
        reports.append(report)
        raise sentinel

    with pytest.raises(RuntimeError) as caught:
        run_diarize(np.zeros(8, np.float32), on_progress=raising)

    assert caught.value is sentinel
    assert len(reports) == 1
    hook, = FakeProgressHook.instances
    assert hook.exited is True
    assert logging.getLogger("pyannote").handlers == handlers_before
