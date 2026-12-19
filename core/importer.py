"""Turns audio files from another device into one finished, unprocessed session on the table track."""
import math
import os
import shutil

import numpy as np

from core.fileio import atomic_write_json
from core.recording import CHUNK_SECONDS
from core.session import MANIFEST, TARGET_SR, new_session_folder

TABLE = "table"


class DecodeError(Exception):
    """A file could not be opened or decoded as audio."""


class ImportFailed(Exception):
    """`kind` is "unreadable" or "no_audio"; `file` is the 0-based index of the file in the import."""

    def __init__(self, kind, file):
        super().__init__(f"{kind} (file {file})")
        self.kind = kind
        self.file = file


class ImportCancelled(Exception):
    pass


class AvDecoder:
    """Reads any audio file PyAV (FFmpeg) can open. `av` loads when this is built."""

    def __init__(self):
        import av
        self._av = av

    def duration(self, path):
        """Length in seconds, or None when the file does not say (or cannot be opened)."""
        try:
            with self._av.open(str(path)) as container:
                if container.duration is None:
                    return None
                return container.duration / self._av.time_base
        except (self._av.error.FFmpegError, OSError, ValueError):
            return None

    def blocks(self, path):
        """Yield 1-D float32 arrays of 16 kHz mono audio, every audio stream of the file mixed into one.

        A file with no audio stream yields nothing. Every open or decode failure surfaces as DecodeError,
        at the call or during iteration.
        """
        try:
            with self._av.open(str(path)) as container:
                count = len(container.streams.audio)
        except (self._av.error.FFmpegError, OSError, ValueError) as e:
            raise DecodeError(str(e)) from e
        readers = [self._stream_blocks(path, index) for index in range(count)]
        try:
            yield from mix_streams(readers)
        finally:
            for reader in readers:
                reader.close()

    def _stream_blocks(self, path, index):
        try:
            with self._av.open(str(path)) as container:
                resampler = self._av.AudioResampler(format="flt", layout="mono", rate=TARGET_SR)
                for frame in container.decode(container.streams.audio[index]):
                    yield from self._arrays(resampler.resample(frame))
                yield from self._arrays(resampler.resample(None))
        except (self._av.error.FFmpegError, OSError, ValueError) as e:
            raise DecodeError(str(e)) from e

    @staticmethod
    def _arrays(frames):
        for frame in frames:
            samples = frame.to_ndarray().reshape(-1).astype(np.float32)
            if len(samples):
                yield samples


def mix_streams(streams):
    """Average 1-D float32 streams into one, as long as the longest; an ended stream counts as silence.

    A stream is advanced only once every sample already pulled from it has been yielded, so at most one
    block per stream is held.
    """
    streams = list(streams)
    held = [None] * len(streams)
    ended = [False] * len(streams)
    while True:
        for i, stream in enumerate(streams):
            while not ended[i] and held[i] is None:
                block = next(stream, None)
                if block is None:
                    ended[i] = True
                elif len(block):
                    held[i] = block
        live = [block for block in held if block is not None]
        if not live:
            return
        size = min(len(block) for block in live)
        total = np.zeros(size, np.float32)
        for i, block in enumerate(held):
            if block is not None:
                total += block[:size]
                held[i] = block[size:] if len(block) > size else None
        yield total / np.float32(len(streams))


def _check_epoch(start_epoch):
    if (isinstance(start_epoch, bool) or not isinstance(start_epoch, (int, float))
            or not math.isfinite(start_epoch)):
        raise ValueError(f"{start_epoch!r} is not a usable start time")


def _write_chunk(table_dir, index, samples, encoder):
    """Write one chunk the way the recorder does (.part, fsync, replace); returns its manifest entry."""
    name = f"chunk_{index:05d}.flac"
    tmp_path = table_dir / (name + ".part")
    with open(tmp_path, "wb") as f:
        encoder.write(f, np.clip(samples, -1.0, 1.0))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, table_dir / name)
    return name


def _total_seconds(decoder, files):
    durations = [decoder.duration(path) for path in files]
    return 0 if any(d is None for d in durations) else sum(durations)


def _write_table(folder, files, decoder, encoder, cancelled, on_progress, chunk_seconds):
    table_dir = folder / TABLE
    table_dir.mkdir()
    total = _total_seconds(decoder, files)
    chunk_samples = int(round(chunk_seconds * TARGET_SR))
    entries, pending, pending_len, written = [], [], 0, 0

    def flush(samples):
        nonlocal written
        index = len(entries)
        name = _write_chunk(table_dir, index, samples, encoder)
        entries.append({"index": index, "file": f"{TABLE}/{name}", "start": round(index * chunk_seconds, 3),
                        "duration": round(len(samples) / TARGET_SR, 3)})
        written += len(samples)
        if on_progress is not None:
            on_progress(written / TARGET_SR, total)

    for number, path in enumerate(files):
        heard = 0
        try:
            for block in decoder.blocks(path):
                heard += len(block)
                pending.append(block)
                pending_len += len(block)
                if pending_len >= chunk_samples:
                    audio = np.concatenate(pending)
                    while len(audio) >= chunk_samples:
                        flush(audio[:chunk_samples])
                        audio = audio[chunk_samples:]
                    pending, pending_len = ([audio], len(audio)) if len(audio) else ([], 0)
                if cancelled():
                    raise ImportCancelled()
        except DecodeError as e:
            raise ImportFailed("unreadable", number) from e
        if heard == 0:
            raise ImportFailed("no_audio", number)
    if pending_len:
        flush(np.concatenate(pending))
    return entries


def import_recording(campaign_dir, files, *, name, start_epoch, decoder, encoder, cancelled=lambda: False,
                     on_progress=None, chunk_seconds=CHUNK_SECONDS):
    """Join `files` back to back into one new session of the campaign and return its folder.

    The session has table chunks only and a manifest with `ended` and `source: "import"`, written last, so
    nothing shows up unless it is complete. On any failure or cancel the folder is removed again.
    `on_progress(done_seconds, total_seconds)` follows each chunk (total is 0 when a length is unknown).
    Raises ImportFailed, ImportCancelled, ValueError (a bad name, start time or no files) or the OSError
    from writing.
    """
    _check_epoch(start_epoch)
    files = list(files)
    if not files:
        raise ValueError("there are no files to import")
    folder = new_session_folder(campaign_dir, name)
    try:
        entries = _write_table(folder, files, decoder, encoder, cancelled, on_progress, chunk_seconds)
        atomic_write_json(folder / MANIFEST, {
            "session_start_epoch": start_epoch, "chunk_seconds": chunk_seconds, "sample_rate": TARGET_SR,
            "runs": [], "chunks": {"mic": [], TABLE: entries}, "ended": True, "source": "import"})
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder
