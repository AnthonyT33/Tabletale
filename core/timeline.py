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
