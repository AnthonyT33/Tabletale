import json
import time
from pathlib import Path

import numpy as np
import pytest

PAYLOAD = b"fake-flac-payload"
DEVICES = {"mic": ("Headset Mic", 16000, 1), "table": ("Speakers [Loopback]", 16000, 2)}


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


class FakeEncoder:
    """Records what each track's writer hands it; `fail` maps a track name to an exception to raise."""

    def __init__(self, fail=None):
        self.fail = dict(fail or {})
        self.written = []

    def resample(self, samples, rate):
        return np.array(samples, dtype=np.float32)

    def write(self, f, audio16k):
        track = Path(f.name).parent.name
        if track in self.fail:
            raise self.fail[track]
        f.write(PAYLOAD)
        self.written.append((track, np.array(audio16k)))

    def timeline(self, track):
        parts = [audio for name, audio in self.written if name == track]
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)


class FakeSource:
    """The device-source protocol: open(push) -> devices, start(), close()."""

    def __init__(self):
        self.log = []
        self.push = None
        self.open_error = None
        self.start_error = None
        self.on_start = None

    def open(self, push):
        self.log.append("open")
        if self.open_error is not None:
            raise self.open_error
        self.push = push
        return dict(DEVICES)

    def start(self):
        self.log.append("start")
        if self.on_start is not None:
            self.on_start()
        if self.start_error is not None:
            raise self.start_error

    def close(self):
        self.log.append("close")


def wait_for(cond, timeout=2.0):
    deadline = time.perf_counter() + timeout
    while True:
        value = cond()
        if value:
            return value
        if time.perf_counter() >= deadline:
            pytest.fail("condition not met within the timeout")
        time.sleep(0.01)


SEEDED_NAME = "2026-12-08_1900"


def seeded_entry(track, index, start, duration):
    return {"index": index, "file": f"{track}/chunk_{index:05d}.flac", "start": start,
            "duration": duration}


SEEDED_MIC = [seeded_entry("mic", 0, 0.0, 1.0), seeded_entry("mic", 1, 1.0, 1.0)]
SEEDED_TABLE = [seeded_entry("table", 0, 1.0, 1.5)]


@pytest.fixture
def seeded_session():
    """Builds a crashed, unended session folder: the last chunk on either track ends at 2.5 s on the table."""

    def build(campaign_dir, name=SEEDED_NAME, with_chunks=True):
        folder = campaign_dir / "sessions" / name
        (folder / "mic").mkdir(parents=True)
        (folder / "table").mkdir()
        data = {"session_start_epoch": 1000.0, "chunk_seconds": 1.0, "sample_rate": 16000,
                "runs": [{"start_offset": 0.0, "started": "2026-12-08T19:00:00"}],
                "chunks": {"mic": list(SEEDED_MIC) if with_chunks else [],
                           "table": list(SEEDED_TABLE) if with_chunks else []},
                "ended": False, "future_key": 7}
        (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        if with_chunks:
            (folder / "mic" / "chunk_00000.flac").write_bytes(b"old")
            (folder / "mic" / "chunk_00001.flac").write_bytes(b"old-1")
            (folder / "table" / "chunk_00000.flac").write_bytes(b"old-table")
        return folder

    return build


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def encoder():
    return FakeEncoder()


@pytest.fixture
def source():
    return FakeSource()


@pytest.fixture(name="wait_for")
def wait_for_fixture():
    return wait_for
