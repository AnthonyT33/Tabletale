"""Splitting a transcript into parts for the local AI pass, and writing its numbered lines."""
import math
from dataclasses import dataclass

from core.handoff import fmt_ts

CHUNK_SECONDS = 600
OVERLAP_SECONDS = 60
WINDOW_SECONDS = 60


@dataclass(frozen=True)
class Chunk:
    """One part: its own lines are `first_line..last_line`, the context lines `context_first..first_line-1` (1-based)."""
    index: int
    first_line: int
    last_line: int
    context_first: int


def _real(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_rows(rows):
    """Raise ValueError unless `rows` has the shape `core/processing.py` writes to transcript.json."""
    if not isinstance(rows, list):
        raise ValueError("transcript rows must be a list")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("a transcript row must be an object")
        if not (_real(row.get("start")) and _real(row.get("end"))):
            raise ValueError("a transcript row needs a start and an end time")
        if not (isinstance(row.get("speaker"), str) and isinstance(row.get("text"), str)):
            raise ValueError("a transcript row needs a speaker and a text")


def _check_settings(chunk_seconds, overlap_seconds, window_seconds):
    if not all(_real(v) for v in (chunk_seconds, overlap_seconds, window_seconds)):
        raise ValueError("chunk settings must be numbers")
    if not (chunk_seconds > 0 and overlap_seconds >= 0 and 0 <= window_seconds < chunk_seconds):
        raise ValueError("chunk settings are out of range")


def _cut(rows, s, nominal, window):
    """The 0-based row a core starting at row `s` ends on, when the rest is longer than one more chunk."""
    last = len(rows) - 1
    candidates = [i for i in range(s, last) if nominal - window <= rows[i]["end"] <= nominal + window]
    if candidates:
        return min(candidates, key=lambda i: (-(rows[i + 1]["start"] - rows[i]["end"]),
                                              abs(rows[i]["end"] - nominal), i))
    return next((i for i in range(s, last + 1) if rows[i]["end"] >= nominal - window), last - 1)


def plan_chunks(rows, *, chunk_seconds=CHUNK_SECONDS, overlap_seconds=OVERLAP_SECONDS,
                window_seconds=WINDOW_SECONDS):
    """Parts of about `chunk_seconds`, each cut at the longest pause near its nominal end, with earlier lines as context."""
    check_rows(rows)
    _check_settings(chunk_seconds, overlap_seconds, window_seconds)
    count = len(rows)
    chunks, s = [], 0
    while count:
        t0 = rows[s]["start"]
        if s == count - 1 or rows[-1]["end"] - t0 <= chunk_seconds + window_seconds:
            end = count - 1
        else:
            end = _cut(rows, s, t0 + chunk_seconds, window_seconds)
        context = s
        floor = t0 - overlap_seconds
        while context > 0 and rows[context - 1]["end"] >= floor:
            context -= 1
        chunks.append(Chunk(len(chunks) + 1, s + 1, end + 1, context + 1))
        if end == count - 1:
            break
        s = end + 1
    return tuple(chunks)


def _fold(text):
    return " ".join(text.split())


def render_lines(rows, first_line, last_line):
    """One `L<n> [time] speaker: text` line per row from `first_line` to `last_line`, each on a single line."""
    out = []
    for number in range(first_line, last_line + 1):
        row = rows[number - 1]
        who = _fold(row["speaker"]) if "crosstalk" in row else _fold(row["speaker"]) + ":"
        out.append(f"L{number} [{fmt_ts(row['start'])}] {who} {_fold(row['text'])}")
    return "\n".join(out)
