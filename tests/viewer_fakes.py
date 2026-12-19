"""The transcript-viewer fixture: one processed session with 60 s chunks, plus the view-model's three seams."""
import json
from pathlib import Path

import numpy as np

KEY = "2026-12-01_1900"
STARTS = [0, 3660, 3720]
VALUES = {"mic": [0.125, 0.0625, 0.25], "table": [0.25, 0.0625, 0.5]}
CHUNK_SAMPLES = 960000
MERGED_SAMPLES = 14400 * 16000
ROWS = [
    {"start": 0.0, "end": 2.0, "speaker": "Quinn", "text": "Welcome back, everyone."},
    {"start": 3725.9, "end": 3728.0, "speaker": "Zed", "text": "I open the DOOR.", "x": 1},
    {"start": 3730.0, "end": 3732.0, "speaker": "Speaker 3", "text": "Zoë hides behind the door."},
    {"start": 3775.0, "end": 3777.0, "speaker": "Ann", "text": "We reach the Straße gate."},
    {"start": 4000.0, "end": 4002.0, "speaker": "Quinn", "text": "Another door, Zed?"},
]
CLIP_1 = "line_003724900_20000.wav"
CLIP_1_PART = "line_003724900_20000.part.wav"


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def tf_manifest():
    chunks = {t: [{"index": i, "file": f"{t}/chunk_{i:05d}.flac", "start": s, "duration": 60}
                  for i, s in enumerate(STARTS)] for t in ("mic", "table")}
    return {"session_start_epoch": 1000, "ended": True, "chunks": chunks}


class ViewerRig:
    def __init__(self, root, *, rows=None, manifest=True):
        self.root = Path(root)
        self.session = self.root / "Camp" / "sessions" / KEY
        self.session.mkdir(parents=True)
        self.clips = self.session / "clips"
        self.transcript_path = self.session / "transcript.json"
        self.manifest_path = self.session / "manifest.json"
        self.write_transcript(ROWS if rows is None else rows)
        if manifest:
            self.write_manifest(tf_manifest())
        self.reads = []
        self.ranges = []
        self.writes = []
        self.played = []
        self.read_fail = set()
        self.write_error = None
        self.play_result = True
        self.play_error = None

    def write_transcript(self, rows):
        self.transcript_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    def write_manifest(self, data):
        self.manifest_path.write_text(json.dumps(data), encoding="utf-8")

    def read_range(self, path, first, count):
        path = Path(path)
        self.reads.append(path)
        self.ranges.append((path, first, count))
        rel = path.relative_to(self.session).as_posix()
        if rel in self.read_fail:
            raise OSError(f"cannot decode {rel}")
        track = rel.split("/")[0].split(".")[0]
        is_chunk = path.stem.startswith("chunk_")
        index = int(path.stem[-5:]) if is_chunk else 0
        length = CHUNK_SAMPLES if is_chunk else MERGED_SAMPLES
        return np.full(max(0, min(count, length - first)), VALUES[track][index], np.float32)

    def write_clip(self, path, samples):
        path = Path(path)
        self.writes.append((path, np.array(samples, copy=True)))
        path.write_bytes(b"RIFF-fake-clip")
        if self.write_error is not None:
            raise self.write_error

    def play(self, path):
        self.played.append(Path(path))
        if self.play_error is not None:
            raise self.play_error
        return self.play_result

    def vm(self):
        from app.viewer_vm import TranscriptViewModel
        return TranscriptViewModel(self.session, play_clip=self.play, read_range=self.read_range,
                                   write_clip=self.write_clip)

    def untouched(self):
        return not (self.reads or self.writes or self.played)
