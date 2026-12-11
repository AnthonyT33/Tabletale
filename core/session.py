"""Session manifest: which chunk files exist and where they sit on the session timeline."""
import datetime
import json
import threading
import time

from core.fileio import atomic_write_json

TARGET_SR = 16000  # Whisper and pyannote both work at 16 kHz mono
MANIFEST = "manifest.json"
TRACKS = ("mic", "table")


class Manifest:
    """Session index: which chunk files exist and where they sit on the session timeline."""

    def __init__(self, session_dir, chunk_seconds):
        self.path = session_dir / MANIFEST
        self.lock = threading.Lock()
        if self.path.exists():
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        else:
            self.data = {
                "session_start_epoch": time.time(),
                "chunk_seconds": chunk_seconds,
                "sample_rate": TARGET_SR,
                "runs": [],
                "chunks": {t: [] for t in TRACKS},
            }
            self.save()

    def next_index(self):
        return max((c["index"] for t in TRACKS for c in self.data["chunks"][t]), default=-1) + 1

    def start_run(self, offset):
        with self.lock:
            self.data["runs"].append({"start_offset": round(offset, 3), "started": datetime.datetime.now().isoformat(timespec="seconds")})
            self.save()

    def add_chunk(self, track, entry):
        with self.lock:
            self.data["chunks"][track].append(entry)
            self.save()

    def save(self):
        atomic_write_json(self.path, self.data)
