"""Fake engines, callbacks and session fixtures shared by the processing-core tests."""
import copy
import gc
import json
import threading
import time
import weakref
from pathlib import Path
from types import SimpleNamespace

import numpy as np

SR = 16000
SESSION_NAME = "2026-10-16_1900"
MIC = "__mic__"
BAD_FILE = "table/chunk_00001.flac"
BAD_ERROR = "bad header"
PROMPT = "Summarise the session.\n\nBe brief.\n\n"
NOTES = "  The party reached Zoë's bridge.\n"
SN = "  Spell it Zoë.\n"
INTRO = ("Typed during this session, for example copied from the game's text chat. Where these notes "
         "spell a name, place or item differently from the transcript, use the spelling here.")
MSG_NOTES = ("Couldn't read this session's notes (session_notes.md in the session folder). "
             "Fix or delete that file, then process the session again.")


def msg_campaign(path):
    return (f"Couldn't use the campaign settings in {path}. Fix the file, or redo the campaign step "
            "from the app's Setup menu.")
ENGINE_CALLS = {"load_whisper", "read", "transcribe", "diarize", "write_clip", "release_memory", "voice_embedding"}


def entry(track, index, start, duration):
    return {"index": index, "file": f"{track}/chunk_{index:05d}.flac", "start": start,
            "duration": duration}


MANIFEST = {"chunks": {
    "mic": [entry("mic", 0, 0.0, 10.0), entry("mic", 1, 10.0, 10.0)],
    "table": [entry("table", 0, 0.0, 20.0), entry("table", 1, 20.0, 10.0),
              entry("table", 2, 30.0, 20.0)]}}
TRACK_LENGTH = 50 * SR + 1


def chunk_samples(track, e):
    n = int(round(e["duration"] * SR))
    offset = e["index"] + (10 if track == "table" else 0)
    return (np.arange(n) % 997).astype(np.float32) / 1000 + np.float32(offset)


def expected_track(track):
    out = np.zeros(TRACK_LENGTH, np.float32)
    for e in MANIFEST["chunks"][track]:
        if e["file"] == BAD_FILE:
            continue
        i = int(round(e["start"] * SR))
        data = chunk_samples(track, e)
        out[i:i + len(data)] = data
    return out


def word(start, end, text):
    return SimpleNamespace(start=start, end=end, word=text)


def seg(start, end, text, words=None):
    return SimpleNamespace(start=start, end=end, text=text, words=words)


MIC_SEGMENTS = [seg(0.5, 2.0, "  Welcome to Zoë's bridge  "), seg(5.0, 8.0, " Roll for initiative. ")]
GAME_SEGMENTS = [
    seg(1.0, 2.0, " Hey you", [word(1.0, 1.4, " Hey"), word(1.5, 2.0, " you")]),
    seg(21.0, 22.0, " Fine thanks", [word(21.0, 21.5, " Fine"), word(21.6, 22.0, " thanks")]),
    seg(29.0, 30.0, " ...", None),
]
MIC_JSON = [{"start": 0.5, "end": 2.0, "speaker": MIC, "text": "Welcome to Zoë's bridge"},
            {"start": 5.0, "end": 8.0, "speaker": MIC, "text": "Roll for initiative."}]
WORDS_JSON = [{"start": 1.0, "end": 1.4, "word": " Hey"}, {"start": 1.5, "end": 2.0, "word": " you"},
              {"start": 21.0, "end": 21.5, "word": " Fine"}, {"start": 21.6, "end": 22.0, "word": " thanks"}]
LABELS = ["SPEAKER_00", "SPEAKER_01"]
TURNS = [[0.0, 10.0, "SPEAKER_00"], [20.0, 24.0, "SPEAKER_01"]]
CENTROIDS = np.array([[3, 4, 0], [0, 0, 1]], np.float32)
DIARIZATION = (TURNS, LABELS, CENTROIDS)


def make_cfg(drop=(), **final):
    f = {"model": "m-test", "device": "cpu", "compute_type": "int8", "language": "en",
         "beam_size": 5, "initial_prompt": "Names: Zoë", "num_table_speakers": 3,
         "hf_token": "cfg-tok", "match_threshold": 0.55}
    f.update(final)
    for key in drop:
        f.pop(key)
    return {"session": {"my_name": "Quinn"}, "final": f,
            "party": {"Quinn": "Dungeon Master", "Dave": "Thorin Ironfoot"}}


def speaker_row(name, placeholder, saved=False):
    return {"name": name, "placeholder": placeholder, "talk_minutes": 0.1,
            "sample_clip": "speakers/x.flac", "matched_voiceprint": None, "saved_voiceprint": saved}


class FakeModel:
    def __init__(self, engines):
        self.engines = engines

    def transcribe(self, audio, **kw):
        e = self.engines
        track = "game" if kw["word_timestamps"] else "mic"
        e.transcribe_kwargs[track] = kw
        e.log.append(("transcribe", track))
        e.audio_refs[track] = weakref.ref(audio)
        e.audio_ok[track] = bool(np.array_equal(audio, expected_track("mic" if track == "mic" else "table")))
        if track == "game":
            gc.collect()
            mic_ref = e.audio_refs.get("mic")
            e.mic_dead_at_game = None if mic_ref is None else mic_ref() is None
        segments, duration = (e.mic_segments, e.mic_duration) if track == "mic" else (e.game_segments, e.game_duration)

        def pull():
            for s in segments:
                e.pulled[track] += 1
                yield s
        return pull(), SimpleNamespace(duration=duration)


class FakeEngines:
    def __init__(self, log, *, mic_segments=None, game_segments=None, mic_duration=10.0,
                 game_duration=50.0, diarization=DIARIZATION, diarize_error=None, notes=(), clip_error=None,
                 voice_vector=None, voice_error=None):
        self.log = log
        self.mic_segments = MIC_SEGMENTS if mic_segments is None else mic_segments
        self.game_segments = GAME_SEGMENTS if game_segments is None else game_segments
        self.mic_duration, self.game_duration = mic_duration, game_duration
        self.diarization = diarization
        self.diarize_error = diarize_error
        self.notes = list(notes)
        self.clip_error = clip_error
        self.diarize_hook = None
        self.diarize_progress = []
        self.diarize_progress_hook = None
        self.diarize_progress_delay = 0.0
        self.diarize_entered = threading.Event()
        self.diarize_release = None
        self.diarize_calls = []
        self.diarize_got_game_array = None
        self.diarize_audio_ok = None
        self.transcribe_kwargs = {}
        self.audio_refs = {}
        self.audio_ok = {}
        self.model_refs = []
        self.pulled = {"mic": 0, "game": 0}
        self.mic_dead_at_game = None
        self.model_dead_at_release = None
        self.clips = {}
        self.voice_vector = voice_vector
        self.voice_error = voice_error
        self.voice_hook = None
        self.voice_calls = []

    def load_whisper(self, model, device, compute_type):
        self.log.append(("load_whisper", model, device, compute_type))
        m = FakeModel(self)
        self.model_refs.append(weakref.ref(m))
        return m

    def read_audio(self, path):
        path = Path(path)
        self.log.append(("read", path))
        if path.name == "voice_sample.flac":
            import soundfile
            return soundfile.read(str(path), dtype="float32")[0]
        rel = f"{path.parent.name}/{path.name}"
        if rel == BAD_FILE:
            raise OSError(BAD_ERROR)
        track = path.parent.name
        e = next(c for c in MANIFEST["chunks"][track] if c["file"] == rel)
        return chunk_samples(track, e)

    def diarize(self, audio, *, token, device, min_speakers, max_speakers, on_progress=None):
        self.log.append(("diarize",))
        self.diarize_calls.append({"token": token, "device": device, "min_speakers": min_speakers,
                                   "max_speakers": max_speakers})
        ref = self.audio_refs.get("game")
        self.diarize_got_game_array = ref is not None and ref() is audio
        self.diarize_audio_ok = bool(np.array_equal(audio, expected_track("table")))
        self.diarize_entered.set()
        if self.diarize_hook is not None:
            self.diarize_hook()
        if on_progress is not None:
            for k, (step_id, done, total) in enumerate(self.diarize_progress, start=1):
                if self.diarize_progress_hook is not None:
                    self.diarize_progress_hook(k)
                on_progress(step_id, done, total)
                if self.diarize_progress_delay:
                    time.sleep(self.diarize_progress_delay)
        if self.diarize_release is not None:
            assert self.diarize_release.wait(5), "diarize was never released"
        if self.diarize_error is not None:
            raise self.diarize_error
        turns, labels, centroids = self.diarization
        return copy.deepcopy(turns), list(labels), np.array(centroids, np.float32), list(self.notes)

    def voice_embedding(self, audio, *, token, device):
        self.log.append(("voice_embedding",))
        self.voice_calls.append({"audio": np.array(audio), "token": token, "device": device})
        if self.voice_hook is not None:
            self.voice_hook()
        if self.voice_error is not None:
            raise self.voice_error
        return None if self.voice_vector is None else np.array(self.voice_vector, np.float32)

    def write_clip(self, path, samples):
        self.log.append(("write_clip", Path(path)))
        if self.clip_error is not None:
            raise self.clip_error
        self.clips[Path(path)] = np.array(samples)
        Path(path).write_bytes(b"clip")

    def release_memory(self):
        self.log.append(("release_memory",))
        gc.collect()
        self.model_dead_at_release = all(r() is None for r in self.model_refs)


class Events:
    """Logs every callback into the engines' log; a test can hang a hook on each kind."""

    def __init__(self, log):
        self.log = log
        self.stage_hook = self.progress_hook = self.notice_hook = None

    def on_stage(self, stage, status):
        self.log.append(("stage", stage, status))
        if self.stage_hook:
            self.stage_hook(stage, status)

    def on_progress(self, stage, done, total):
        self.log.append(("progress", stage, done, total))
        if self.progress_hook:
            self.progress_hook(stage, done, total)

    def on_notice(self, kind, detail):
        self.log.append(("notice", kind, detail))
        if self.notice_hook:
            self.notice_hook(kind, detail)

    def on_step(self, step):
        self.log.append(("step", step))

    def on_step_progress(self, done, total):
        self.log.append(("step_progress", done, total))


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def snapshot(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def engine_calls(log):
    return [e for e in log if e[0] in ENGINE_CALLS]


def stages(log):
    return [e for e in log if e[0] == "stage"]


class Rig:
    def __init__(self, root, *, cfg=None, environ=None, **engine_kwargs):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.log = []
        self.session_dir = self.root / "sessions" / SESSION_NAME
        (self.session_dir / "work").mkdir(parents=True)
        dump(self.session_dir / "manifest.json", MANIFEST)
        self.work = self.session_dir / "work"
        self.voiceprints = self.root / "voiceprints.json"
        self.voiceprints.write_text("{}", encoding="utf-8")
        self.prompt = self.root / "summary_prompt.md"
        self.prompt.write_text(PROMPT, encoding="utf-8")
        self.notes = self.root / "campaign_notes.md"
        self.notes.write_text(NOTES, encoding="utf-8")
        self.cfg = cfg or make_cfg()
        self.environ = {} if environ is None else environ
        self.engines = FakeEngines(self.log, **engine_kwargs)
        self.events = Events(self.log)

    def seed(self, mic=True, words=True, diar=True, diarization=DIARIZATION, mic_json=MIC_JSON):
        """Writes cached work files in a compact layout the controller itself never produces."""
        if mic:
            dump(self.work / "mic_segments.json", mic_json)
        if words:
            dump(self.work / "table_words.json", WORDS_JSON)
        if diar:
            turns, labels, centroids = diarization
            dump(self.work / "diarization.json", {"turns": turns, "labels": labels})
            np.save(self.work / "embeddings.npy", np.array(centroids, np.float32))
        return snapshot(self.work)

    def processor(self, *, engines=None, cfg=None, **callbacks):
        from core.processing import Processor
        kw = {"on_stage": self.events.on_stage, "on_progress": self.events.on_progress,
              "on_notice": self.events.on_notice}
        kw.update(callbacks)
        return Processor(self.session_dir, cfg or self.cfg, engines=engines or self.engines,
                         voiceprints_path=self.voiceprints, prompt_path=self.prompt,
                         notes_path=self.notes, environ=self.environ, **kw)

    def run(self, **run_kwargs):
        return self.processor().run(**run_kwargs)

    def read_json(self, relative):
        return json.loads((self.session_dir / relative).read_text(encoding="utf-8"))

    def text(self, relative):
        return (self.session_dir / relative).read_text(encoding="utf-8")
