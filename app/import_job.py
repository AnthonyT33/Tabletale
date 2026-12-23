"""The import child: python -m app.import_job <campaign folder> <session name> <start epoch> <file>...

It speaks one JSON object per line on `stdout` (see `main`); a `cancel` line or the end of `stdin` stops it.
"""
import errno
import json
import math
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

from app.child_log import failure_lines, failure_trace
from app.child_stdin import watch_stdin
from core.importer import AvDecoder, ImportCancelled, ImportFailed, import_recording
from core.recorder import FlacEncoder


class _Failed(Exception):
    """A run that stops before the import does; `kind` goes on the pipe."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def _parse_argv(argv):
    if len(argv) < 4:
        raise _Failed("failed")
    campaign = Path(argv[0])
    try:
        epoch = float(argv[2])
    except ValueError as e:
        raise _Failed("failed") from e
    if not math.isfinite(epoch) or not campaign.is_dir():
        raise _Failed("failed")
    return campaign, argv[1], epoch, argv[3:]


def _run(argv, deps, emit):
    campaign, name, epoch, files = _parse_argv(argv)
    try:
        decoder, encoder = deps.make_decoder(), deps.make_encoder()
    except (ImportError, OSError) as e:
        raise _Failed("decoder_missing") from e
    cancel = threading.Event()
    watch_stdin(deps.stdin, cancel.set)
    try:
        return import_recording(
            campaign, files, name=name, start_epoch=epoch, decoder=decoder, encoder=encoder,
            cancelled=cancel.is_set, on_progress=lambda done, total: emit(
                {"type": "progress", "done": done, "total": total}))
    except OSError as e:
        raise _Failed("disk_full" if e.errno == errno.ENOSPC else "disk") from e


def main(argv, deps):
    """Run one import and return the exit code: 0 after a `done` line, else 1.

    Lines: progress (done, total seconds; total 0 when unknown), then exactly one last line:
    done (folder), cancelled, or error (kind, file: the 0-based file index or null, trace). No message text is
    sent; engine output goes to stderr.
    """
    def emit(event):
        deps.stdout.write(json.dumps(event) + "\n")
        deps.stdout.flush()

    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        try:
            terminal = {"type": "done", "folder": _run(argv, deps, emit).name}
        except ImportCancelled:
            terminal = {"type": "cancelled"}
        except ImportFailed as e:
            terminal = {"type": "error", "kind": e.kind, "file": e.file, "trace": failure_trace(e)}
        except _Failed as e:
            terminal = {"type": "error", "kind": e.kind, "file": None, "trace": failure_trace(e)}
        except Exception as e:
            print("\n".join(failure_lines(e)), file=sys.stderr)
            terminal = {"type": "error", "kind": "failed", "file": None, "trace": failure_trace(e)}
        emit(terminal)
    finally:
        sys.stdout = real_stdout
    return 0 if terminal["type"] == "done" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], SimpleNamespace(
        stdin=sys.stdin, stdout=sys.stdout, make_decoder=AvDecoder, make_encoder=FlacEncoder)))
