"""Turns a stream of audio blocks into crash-safe 16 kHz FLAC chunks."""
import os
import queue
import threading
import time
from math import gcd

import numpy as np

from core.levels import block_level, pcm_to_mono
from core.session import TARGET_SR


class FlacEncoder:
    """Resamples to 16 kHz and writes FLAC. soundfile and scipy load when this is built."""

    def __init__(self):
        import soundfile
        from scipy.signal import resample_poly
        self._sf = soundfile
        self._resample_poly = resample_poly

    def resample(self, samples, rate):
        g = gcd(rate, TARGET_SR)
        return self._resample_poly(samples, TARGET_SR // g, rate // g).astype(np.float32)

    def write(self, f, audio16k):
        self._sf.write(f, audio16k, TARGET_SR, format="FLAC", subtype="PCM_16")


class TrackWriter:
    """Turns a stream of audio blocks into fixed-length 16 kHz FLAC chunks on disk.

    WASAPI loopback delivers nothing while the computer is silent, so gaps are filled with
    silence based on the wall clock. That keeps both tracks lined up with each other.
    The times passed to push/feed/tick/start/begin and `clock` must share one monotonic clock.
    """

    GAP_TOLERANCE = 0.25  # seconds of clock slack before padding with silence

    def __init__(self, name, rate, channels, session_dir, chunk_seconds, first_index, run_offset,
                 on_chunk, *, encoder, clock=time.monotonic, on_level=None):
        self.name = name
        self.on_level = on_level
        self.rate = rate
        self.channels = channels
        self.dir = session_dir / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.chunk_samples = int(chunk_seconds * rate)
        self.chunk_seconds = chunk_seconds
        self.index = first_index
        self._run_first = first_index
        self.run_offset = run_offset
        self.on_chunk = on_chunk
        self.encoder = encoder
        self.clock = clock
        self.run_start = None  # monotonic time when recording began
        self.total = 0  # samples placed on the timeline this run
        self.buf = []
        self.buf_len = 0
        self.error = None  # why the writer thread died, if it did
        self.q = queue.Queue()
        self.thread = threading.Thread(target=self._loop, name=f"writer-{name}", daemon=True)

    # called from the audio callback thread: keep it tiny
    def push(self, t, data):
        self.q.put((t, data))

    def begin(self, run_start):
        self.run_start = run_start

    def start(self, run_start):
        self.begin(run_start)
        self.thread.start()

    def stop(self):
        self.q.put(None)
        self.thread.join()

    def close(self):
        self._flush(final=True)

    def _loop(self):
        try:
            self._run()
        except Exception as exc:
            self.error = exc

    def _run(self):
        while True:
            try:
                item = self.q.get(timeout=0.2)
            except queue.Empty:
                self.tick(self.clock())
                continue
            if item is None:
                self.close()
                return
            t, data = item
            self.feed(t, data)

    def feed(self, t, data):
        block = pcm_to_mono(data, self.channels)
        block_start = t - len(block) / self.rate
        self._pad_to(block_start)
        self._append(block)
        if self.on_level is not None:
            try:
                peak, rms = block_level(block)
                self.on_level(self.name, t, peak, rms)
            except Exception:
                pass  # a meter bug must never cost audio

    def tick(self, now):
        self._pad_to(now - self.GAP_TOLERANCE)

    def _pad_to(self, t):
        if self.run_start is None:
            return
        expected = int((t - self.run_start) * self.rate)
        missing = expected - self.total
        if missing > self.GAP_TOLERANCE * self.rate:
            self._append(np.zeros(missing, dtype=np.float32))

    def _append(self, samples):
        self.buf.append(samples)
        self.buf_len += len(samples)
        self.total += len(samples)
        while self.buf_len >= self.chunk_samples:
            self._flush()

    def _flush(self, final=False):
        if self.buf_len == 0:
            return
        allaudio = np.concatenate(self.buf)
        take = allaudio if final else allaudio[: self.chunk_samples]
        rest = allaudio[len(take):]
        self.buf = [rest] if len(rest) else []
        self.buf_len = len(rest)
        if final and len(take) < self.rate * 0.5:
            return  # don't bother saving a sliver
        self._write_chunk(take)

    def _write_chunk(self, samples):
        audio16k = self.encoder.resample(samples, self.rate)
        np.clip(audio16k, -1.0, 1.0, out=audio16k)
        name = f"chunk_{self.index:05d}.flac"
        final_path = self.dir / name
        tmp_path = self.dir / (name + ".part")
        with open(tmp_path, "wb") as f:
            self.encoder.write(f, audio16k)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, final_path)
        start = self.run_offset + (self.index - self._run_first) * self.chunk_seconds
        entry = {
            "index": self.index,
            "file": f"{self.name}/{name}",
            "start": round(start, 3),
            "duration": round(len(audio16k) / TARGET_SR, 3),
        }
        self.on_chunk(self.name, entry, final_path)
        self.index += 1
