"""Lay recorded chunks out on one timeline."""
import numpy as np

from core.session import TARGET_SR, TRACKS


def assemble_track(manifest, track, read_chunk, on_unreadable=None):
    """Lay the chunk files out on one timeline; gaps (e.g. after a power cut) become silence.

    read_chunk(entry) returns a chunk's samples; one that raises is skipped (after on_unreadable).
    """
    every = [c for t in TRACKS for c in manifest["chunks"][t]]
    if not every:
        return np.zeros(0, np.float32)
    end = max(c["start"] + c["duration"] for c in every)
    audio = np.zeros(int(end * TARGET_SR) + 1, np.float32)
    for c in manifest["chunks"][track]:
        try:
            data = read_chunk(c)
        except Exception as e:
            if on_unreadable is not None:
                on_unreadable(c, e)
            continue
        if data.ndim > 1:
            data = data.mean(axis=1)
        i = int(round(c["start"] * TARGET_SR))
        n = min(len(data), len(audio) - i)
        if n > 0:
            audio[i:i + n] = data[:n]
    return audio


def window_track(manifest, track, start, seconds, read_chunk, on_unreadable=None):
    """The same samples as `assemble_track(...)[i0:i0 + n]`, reading only the frames of each chunk the window covers.

    read_chunk(entry, first, count) returns that many samples of a chunk, starting `first` frames into it.
    """
    every = [c for t in TRACKS for c in manifest["chunks"][t]]
    if not every:
        return np.zeros(0, np.float32)
    total = int(max(c["start"] + c["duration"] for c in every) * TARGET_SR) + 1
    lo = int(round(start * TARGET_SR))
    hi = min(lo + int(round(seconds * TARGET_SR)), total)
    out = np.zeros(max(hi - lo, 0), np.float32)
    for c in manifest["chunks"][track]:
        i = int(round(c["start"] * TARGET_SR))
        if i >= hi or i + int(round(c["duration"] * TARGET_SR)) <= lo:
            continue
        try:
            data = read_chunk(c, max(i, lo) - i, hi - max(i, lo))
        except Exception as e:
            if on_unreadable is not None:
                on_unreadable(c, e)
            continue
        if data.ndim > 1:
            data = data.mean(axis=1)
        a = max(i, lo)
        b = min(a + len(data), hi)
        if b > a:
            out[a - lo:b - lo] = data[:b - a]
    return out


def clip_at(manifest, start, seconds, read_chunk, tracks=TRACKS):
    """The `tracks` of a window summed and clipped to [-1, 1]; None when no chunk in it could be read."""
    readable = []

    def counted(entry, first, count):
        data = read_chunk(entry, first, count)
        readable.append(entry)
        return data

    mixed = sum(window_track(manifest, t, start, seconds, counted) for t in tracks)
    if not readable:
        return None
    return np.clip(mixed, -1.0, 1.0).astype(np.float32)
