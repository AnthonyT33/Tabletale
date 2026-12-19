"""Which short clips of a voice the speaker stage saves, and what the files are called."""
CLIPS_PER_VOICE = 4
CLIP_SECONDS = 6.0
MIN_CLIP_SECONDS = 2.0


def clip_name(label, k):
    """File name of a voice's k-th clip; the first keeps the name it had when a voice had one clip."""
    return f"{label}.flac" if k == 1 else f"{label}.{k}.flac"


def _longest(turns):
    return max(turns, key=lambda t: t[1] - t[0])


def pick_clips(turns, label):
    """Up to CLIPS_PER_VOICE `(start, end)` windows for `label`, in start order and spread over its turns."""
    mine = sorted((t for t in turns if t[2] == label), key=lambda t: t[0])
    usable = [t for t in mine if t[1] - t[0] >= MIN_CLIP_SECONDS]
    if not usable:
        mine = [t for t in mine if t[1] > t[0]]
        chosen = [_longest(mine)] if mine else []
    elif len(usable) <= CLIPS_PER_VOICE:
        chosen = usable
    else:
        m = len(usable)
        chosen = [_longest(usable[g * m // CLIPS_PER_VOICE:(g + 1) * m // CLIPS_PER_VOICE])
                  for g in range(CLIPS_PER_VOICE)]
    return [(s, min(e, s + CLIP_SECONDS)) for s, e, _ in chosen]


def remove_clips(folder, label, keep):
    """Delete the clips of `label` numbered above `keep`; no other file is touched."""
    for k in range(keep + 1, CLIPS_PER_VOICE + 1):
        (folder / clip_name(label, k)).unlink(missing_ok=True)
