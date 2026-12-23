"""The size-capped log of a child's stderr, and the pure helpers around it; no Qt."""
import os
import re
import time
import traceback
from collections import deque

LOG_NAME = "processing-log.txt"
IMPORT_LOG_NAME = "import-log.txt"
LOG_MAX_BYTES = 1_048_576
HEAD_BYTES = 65_536
LINE_MAX_CHARS = 4096
REWRITE_S = 1.0
MARKER_RESERVE = 64
CUT_MARK = " [cut]"
TRACE_EXCEPTIONS = 4
TRACE_FRAMES = 8
TRACE_LINES = 36
TRACE_LINE_CHARS = 200

_TOKEN = re.compile(r"hf_[A-Za-z0-9]{20,}")
_TOKEN_START = re.compile(r"hf_[A-Za-z0-9]*$")
_NAME = r"(?:\w+|<\w+>)"
_TRACE_LINE = re.compile(rf"{_NAME}(?:\.{_NAME})*(?: \((?:winerror|errno) -?\d+\))?"
                         rf"|  [\w.]+:\d+ in {_NAME}", re.ASCII)


def processing_log_path(session_dir):
    return session_dir / "work" / LOG_NAME


def import_log_path(campaign_dir):
    return campaign_dir / IMPORT_LOG_NAME


def mask_secrets(text, cut=False):
    """`text` with each Hugging Face token hidden; with `cut`, a token start at the very end is hidden too."""
    text = _TOKEN.sub("hf_***", text)
    return _TOKEN_START.sub("hf_***", text) if cut else text


def stderr_lines(stream):
    """The cleaned lines of a text stream, never holding more than about LINE_MAX_CHARS of one line."""
    try:
        while True:
            piece = stream.readline(LINE_MAX_CHARS + 1)
            if not piece:
                return
            if piece.endswith("\n"):
                yield mask_secrets(piece[:-1])
            elif len(piece) <= LINE_MAX_CHARS:
                yield mask_secrets(piece)
            else:
                yield mask_secrets(piece[:LINE_MAX_CHARS], cut=True) + CUT_MARK
                while piece and not piece.endswith("\n"):
                    piece = stream.readline(LINE_MAX_CHARS + 1)
    except (OSError, ValueError):
        return


def _size(text):
    return len(text.encode("utf-8", "replace")) + 1


class CappedLog:
    """The head, then (past the cap) a count of what was left out, then the latest lines; every write is safe."""

    def __init__(self, file, header, clock):
        self._file = file
        self._clock = clock
        self._head = [header]
        self._head_bytes = _size(header)
        self._head_open = True
        self._tail = deque()
        self._tail_bytes = 0
        self._left_out = 0
        self._rewritten_at = None
        self._dead = False

    def write_line(self, text):
        if self._dead:
            return
        size = _size(text)
        if self._head_open and self._head_bytes + size <= HEAD_BYTES:
            self._head.append(text)
            self._head_bytes += size
            self._append(text)
            return
        self._head_open = False
        first_overflow = self._left_out == 0
        self._tail.append((text, size))
        self._tail_bytes += size
        budget = LOG_MAX_BYTES - self._head_bytes - MARKER_RESERVE
        while self._tail_bytes > budget:
            self._tail_bytes -= self._tail.popleft()[1]
            self._left_out += 1
        if self._left_out == 0:
            self._append(text)
        elif first_overflow or self._clock() - self._rewritten_at >= REWRITE_S:
            self._rewrite()

    def close(self):
        if self._left_out and not self._dead:
            self._rewrite()
        try:
            self._file.close()
        except (OSError, ValueError):
            pass
        self._dead = True

    def _append(self, text):
        self._put(lambda: self._file.write(text + "\n"))

    def _rewrite(self):
        lines = [*self._head, f"== {self._left_out} lines left out ==", *(line for line, _ in self._tail)]
        data = "\n".join(lines) + "\n"
        self._rewritten_at = self._clock()

        def replace():
            self._file.seek(0)
            self._file.truncate()
            self._file.write(data)
        self._put(replace)

    def _put(self, action):
        try:
            action()
            self._file.flush()
        except (OSError, ValueError):
            self._dead = True


def open_log(path, header, *, clock=time.monotonic, opener=open):
    """A fresh CappedLog at `path` holding `header`, or None when `path` is not a plain file or cannot be opened."""
    try:
        if os.path.lexists(path) and (os.path.islink(path) or not os.path.isfile(path)):
            return None
        file = opener(path, "w", encoding="utf-8", errors="replace", newline="\n")
    except OSError:
        return None
    try:
        file.write(header + "\n")
        file.flush()
    except (OSError, ValueError):
        try:
            file.close()
        except (OSError, ValueError):
            pass
        return None
    return CappedLog(file, header, clock)


def exit_code_text(code):
    """The exit code as shown to the user: decimal, plus hex for codes above 255 (Windows status codes)."""
    if code is None:
        return None
    return f"{code} (0x{code:08X})" if code > 255 else str(code)


def _chain(exc):
    """`exc` and the exceptions that led to it, each once."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def failure_lines(exc):
    """Type names and frames of `exc` and its chain, never an exception message."""
    lines = []
    for error in _chain(exc):
        lines.append(("Failure: " if not lines else "Caused by: ") + type(error).__qualname__)
        for frame, number in traceback.walk_tb(error.__traceback__):
            code = frame.f_code
            lines.append(f'  File "{code.co_filename}", line {number}, in {code.co_name}')
    return lines


def _type_line(error):
    kind = type(error)
    name = kind.__qualname__ if kind.__module__ == "builtins" else f"{kind.__module__}.{kind.__qualname__}"
    for attribute in ("winerror", "errno"):
        number = getattr(error, attribute, None)
        if isinstance(number, int):
            return f"{name} ({attribute} {number})"
    return name


def failure_trace(exc):
    """What may be kept of a failure: type names, system error numbers, and module, line and function of frames.

    Never a message or a file path.
    """
    lines = []
    for error in list(_chain(exc))[:TRACE_EXCEPTIONS]:
        lines.append(_type_line(error))
        frames = list(traceback.walk_tb(error.__traceback__))[-TRACE_FRAMES:]
        lines += [f"  {frame.f_globals.get('__name__')}:{number} in {frame.f_code.co_name}"
                  for frame, number in frames]
    return lines


def clean_trace(value):
    """The lines of `value` that have the shape `failure_trace` writes, so no free text or path gets through."""
    if not isinstance(value, list):
        return []
    lines = [line for line in value
             if isinstance(line, str) and len(line) <= TRACE_LINE_CHARS and _TRACE_LINE.fullmatch(line)]
    return lines[:TRACE_LINES]


def ignore_error(area, kind, exit_code=None, trace=()):
    """The `on_error` of a view-model nobody is listening to."""
