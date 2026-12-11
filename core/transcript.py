"""Word-to-speaker assignment and word grouping."""
import numpy as np


def assign_words(words, turns, frame=0.05):
    """Give each word the speaker who was talking during it (shorter turns win where they overlap)."""
    if not turns:
        return [None] * len(words)
    labels = sorted({t[2] for t in turns})
    idx = {label: i for i, label in enumerate(labels)}
    grid = np.full(int(max(t[1] for t in turns) / frame) + 2, -1, np.int32)
    for s, e, label in sorted(turns, key=lambda t: t[1] - t[0], reverse=True):
        grid[int(s / frame):int(e / frame) + 1] = idx[label]
    labelled = np.flatnonzero(grid >= 0)
    out = []
    for w in words:
        a = int(w["start"] / frame)
        b = max(a + 1, int(w["end"] / frame) + 1)
        hit = grid[a:b]
        hit = hit[hit >= 0]
        if len(hit):
            out.append(labels[np.bincount(hit).argmax()])
            continue
        mid = (a + b) // 2
        j = np.searchsorted(labelled, mid)
        near = [labelled[k] for k in (j - 1, j) if 0 <= k < len(labelled)]
        best = min(near, key=lambda f: abs(f - mid)) if near else None
        out.append(labels[grid[best]] if best is not None and abs(best - mid) * frame <= 1.0 else None)
    prev = None
    for i, label in enumerate(out):  # words in a gap inherit the previous speaker
        if label is None:
            out[i] = prev
        else:
            prev = label
    return out


def group_words(words, speakers, gap=2.0):
    utts = []
    for w, s in zip(words, speakers):
        s = s or "UNKNOWN"
        if utts and utts[-1]["speaker"] == s and w["start"] - utts[-1]["end"] <= gap:
            utts[-1]["text"] += w["word"]
            utts[-1]["end"] = w["end"]
        else:
            utts.append({"start": w["start"], "end": w["end"], "speaker": s, "text": w["word"]})
    for u in utts:
        u["text"] = u["text"].strip()
    return [u for u in utts if u["text"]]
