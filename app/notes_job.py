"""The notes child: python -m app.notes_job <session folder> <settings folder> --model large|small.

It speaks one JSON object per line on `stdout` (see `main`); a `cancel` line or the end of `stdin` stops it.
"""
import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from app.child_log import failure_lines, failure_trace
from app.child_stdin import watch_stdin
from app.wizard_jobs import facts
from core.ai_engine import STALL_S, LocalEngine
from core.ai_files import ready_paths
from core.ai_pass import PassError, run_chunk_pass
from core.ai_runner import RunnerError
from core.campaign import CampaignFileError, overlay_campaign
from core.config import read_config
from core.game_master import party_for_ai, saved_choice
from core.hardware import local_ai_plan
from core.memory_backup import back_up_memory
from core.memory_store import CampaignMemoryError
from core.session import SESSIONS_DIR

# On the processor the first word of a full prompt can take longer than the graphics card's limit allows.
CPU_STALL_S = 1800
MODEL_CLASSES = ("large", "small")


class _Failed(Exception):
    """A run that can't go on; `kind` goes on the pipe."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def _check_args(argv):
    """(session folder, model class); the session must be in a campaign's sessions folder."""
    if len(argv) != 4 or argv[2] != "--model" or argv[3] not in MODEL_CLASSES:
        raise _Failed("failed")
    session_dir = Path(argv[0]).resolve()
    if session_dir.parent.name != SESSIONS_DIR or not session_dir.is_dir():
        raise _Failed("failed")
    return session_dir, argv[3]


def _party(deps, campaign_dir):
    try:
        return overlay_campaign(read_config(deps.app_dir), campaign_dir).get("party", {})
    except CampaignFileError as e:
        raise _Failed(e.kind) from e


def _engine_choice(deps, model_class):
    """(option, server, model file) for the asked model on what this PC has."""
    hardware, _ = facts(deps, tolerate_gpu_failure=True)
    for option in local_ai_plan(hardware).options:
        if option.model_class == model_class:
            paths = ready_paths(deps.ai_root, option, deps.catalogue)
            if paths is not None:
                return (option, *paths)
    raise _Failed("no_usable_model")


def _done(result):
    ingest = result.ingest
    return {"type": "done", "created": len(ingest.created), "updated": len(ingest.updated),
            "facts": len(ingest.facts), "hooks": len(ingest.hooks), "skipped": len(ingest.rejected),
            "unusable": result.rejected}


def _closing_event(result):
    """The last line for a finished pass, or the failure its outcome stands for."""
    if result.outcome == "cancelled":
        return {"type": "cancelled"}
    if result.outcome == "empty":
        raise _Failed("no_speech")
    if result.outcome == "engine_failed":
        raise _Failed(result.engine_error)
    if result.outcome == "nothing_usable":
        raise _Failed("nothing_usable")
    if result.ingest.unchanged:
        raise _Failed("memory_session_saved")
    return _done(result)


def _build(argv, deps, emit):
    session_dir, model_class = _check_args(argv)
    campaign_dir = session_dir.parent.parent
    party = _party(deps, campaign_dir)
    found, game_master = saved_choice(campaign_dir)
    if not found:
        raise _Failed("game_master_unknown")
    option, server, model = _engine_choice(deps, model_class)
    cancelled = threading.Event()
    watch_stdin(deps.stdin, cancelled.set)

    def on_step(step):
        emit({"type": "step", "step": step})

    def save_copy():
        on_step("save_notes")
        try:
            back_up_memory(campaign_dir, session_dir.name, datetime.now())
        except OSError as e:
            raise _Failed("backup_failed") from e

    on_step("start_ai")
    with deps.run_engine(server, model, option, should_cancel=cancelled.is_set) as handle:
        engine = LocalEngine(handle.port, handle.key, transport=deps.transport,
                             stall_s=CPU_STALL_S if option.device == "cpu" else STALL_S)
        on_step("write_notes")
        result = run_chunk_pass(
            campaign_dir, session_dir, party=party_for_ai(party, game_master), game_master=game_master,
            complete=engine.complete, now=datetime.now(), should_cancel=cancelled.is_set,
            on_progress=lambda done, total, _status: emit({"type": "step_progress", "done": done, "total": total}),
            before_recap=lambda: on_step("write_recap"), before_ingest=save_copy)
    return _closing_event(result)


def _error(kind, exc):
    return {"type": "error", "kind": kind, "trace": failure_trace(exc)}


def main(argv, deps):
    """Build one session's notes and return the exit code: 0 after a `done` line, else 1.

    Lines: step (start_ai, write_notes, write_recap, save_notes), step_progress (parts done, parts), then exactly one last
    line: done (created, updated, facts, hooks, skipped, unusable: counts), cancelled or error (kind, trace).
    No message text is sent; the AI server's output goes to stderr.
    """
    def emit(event):
        deps.stdout.write(json.dumps(event) + "\n")
        deps.stdout.flush()

    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        try:
            terminal = _build(argv, deps, emit)
        except RunnerError as e:
            if e.detail:
                print(e.detail, file=sys.stderr)
            terminal = {"type": "cancelled"} if e.kind == "cancelled" else _error(e.kind, e)
        except (_Failed, PassError, CampaignMemoryError) as e:
            terminal = _error(e.kind, e)
        except Exception as e:
            print("\n".join(failure_lines(e)), file=sys.stderr)
            terminal = _error("disk_failed" if isinstance(e, OSError) else "failed", e)
        emit(terminal)
    finally:
        sys.stdout = real_stdout
    return 0 if terminal["type"] == "done" else 1


if __name__ == "__main__":
    from app.paths import project_root
    from core.ai_files import PINNED, local_ai_dir
    from core.ai_runner import run_engine
    from core.hardware import probe_gpu, probe_ram_mb

    sys.exit(main(sys.argv[1:], SimpleNamespace(
        stdin=sys.stdin, stdout=sys.stdout, app_dir=project_root(), ai_root=local_ai_dir(os.environ, Path.home()),
        catalogue=PINNED, probe_gpu=probe_gpu, cpu_count=os.cpu_count, probe_ram_mb=probe_ram_mb,
        run_engine=run_engine, transport=None)))
