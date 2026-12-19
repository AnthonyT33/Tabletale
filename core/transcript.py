"""Word-to-speaker assignment and word grouping."""
from bisect import bisect_left, bisect_right

import numpy as np

from core.voices import speaker_display

CROSSTALK_MIN_SECONDS = 1.0
CROSSTALK_JOIN_SECONDS = 2.0
FLICKER_MAX_WORDS = 3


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


def _visible_turns(turns, speakers):
    """(start, end, shown name) for each turn that has length and is not a music or noise voice."""
    out = []
    for start, end, label in turns:
        row = speakers.get(label)
        name = speaker_display(row) if row else "Unknown"
        if end > start and name != "-":
            out.append((start, end, name))
    return out


def _overlap_stretches(visible):
    """Maximal intervals in which turns of two or more different names are active (touching is not overlap)."""
    events = sorted([(s, 1, n) for s, _, n in visible] + [(e, 0, n) for _, e, n in visible])
    live, stretches, opened, i = {}, [], None, 0
    while i < len(events):
        t = events[i][0]
        while i < len(events) and events[i][0] == t:
            _, starts, name = events[i]
            live[name] = live.get(name, 0) + (1 if starts else -1)
            if not live[name]:
                del live[name]
            i += 1
        if len(live) >= 2 and opened is None:
            opened = t
        elif len(live) < 2 and opened is not None:
            stretches.append((opened, t))
            opened = None
    return stretches


def _crosstalk_regions(stretches):
    regions = []
    for start, end in stretches:
        if end - start < CROSSTALK_MIN_SECONDS:
            continue
        if regions and start - regions[-1][1] <= CROSSTALK_JOIN_SECONDS:
            regions[-1][1] = end
        else:
            regions.append([start, end])
    return regions


def _participants(regions, visible):
    """Per region, the names with a turn in it, in the order they started talking."""
    starts, ends = [r[0] for r in regions], [r[1] for r in regions]
    first = [{} for _ in regions]
    for start, end, name in visible:
        for k in range(bisect_right(ends, start), bisect_left(starts, end)):
            first[k][name] = min(first[k].get(name, start), start)
    return [sorted(f, key=lambda n: (f[n], n)) for f in first]


def table_utterances(words, turns, speakers, gap=2.0):
    """Table-track utterances: crosstalk regions become one utterance naming who spoke, the rest go by `assign_words`.

    A single-voice utterance with a word inside any overlap is marked `overlap`.
    """
    labels = assign_words(words, turns)
    visible = _visible_turns(turns, speakers)
    stretches = _overlap_stretches(visible)
    regions = _crosstalk_regions(stretches)
    names = _participants(regions, visible)
    stretch_starts, region_starts = [s[0] for s in stretches], [r[0] for r in regions]
    utts, in_region = [], None
    for w, label in zip(words, labels):
        mid = (w["start"] + w["end"]) / 2
        k = bisect_right(region_starts, mid) - 1
        if k >= 0 and mid <= regions[k][1]:
            if in_region == k:
                utts[-1]["text"] += w["word"]
                utts[-1]["end"] = w["end"]
            else:
                utts.append({"start": w["start"], "end": w["end"], "speaker": "[crosstalk: " + ", ".join(names[k]) + "]",
                             "text": w["word"], "crosstalk": names[k]})
                in_region = k
            continue
        in_region = None
        label = label or "UNKNOWN"
        j = bisect_right(stretch_starts, mid) - 1
        overlapped = j >= 0 and mid <= stretches[j][1]
        if utts and "crosstalk" not in utts[-1] and utts[-1]["speaker"] == label and w["start"] - utts[-1]["end"] <= gap:
            utts[-1]["text"] += w["word"]
            utts[-1]["end"] = w["end"]
        else:
            utts.append({"start": w["start"], "end": w["end"], "speaker": label, "text": w["word"]})
        if overlapped:
            utts[-1]["overlap"] = True
    for u in utts:
        u["text"] = u["text"].strip()
    return [u for u in utts if u["text"]]
