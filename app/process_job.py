"""The processing child: python -m app.process_job <session folder> <settings folder> [--relabel | --resplit N].

It speaks one JSON object per line on `stdout` (see `main`); a `cancel` line or the end of `stdin` stops it.
"""
import contextlib
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from app.child_log import failure_lines, failure_trace
from app.child_stdin import watch_stdin
from app.wizard_jobs import facts
from core.campaign import CampaignFileError, overlay_campaign
from core.config import read_config
from core.handoff_files import CAMPAIGN_NOTES_FILE, prompt_path
from core.hardware import assess, effective_tiers, model_for
from core.hf_token import TokenStoreError, read_token
from core.memory_paste import MEMORY_INSTRUCTIONS
from core.processing import ProcessingCancelled, ProcessingError, Processor
from core.run_history import HISTORY_FILE, device_key, expected_seconds, load_history, record_run
from core.session import MANIFEST, SESSIONS_DIR
from core.settings import load_settings
from core.speaker_count import parse_voice_count


class _Failed(Exception):
    """A run that stops before the processor does; `kind` goes on the pipe."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def _check_session(argv):
    """(session folder, settings folder, relabel, resplit count or None); anything else is a failed start."""
    tail = argv[2:]
    resplit = None
    if len(tail) == 2 and tail[0] == "--resplit":
        resplit = parse_voice_count(tail[1])
    if len(argv) < 2 or (tail not in ([], ["--relabel"]) and resplit is None):
        raise _Failed("failed")
    session_dir = Path(argv[0]).resolve()
    if session_dir.parent.name != SESSIONS_DIR or not (session_dir / MANIFEST).is_file():
        raise _Failed("failed")
    return session_dir, Path(argv[1]), tail == ["--relabel"], resplit


def _overlay_cfg(deps, session_dir):
    try:
        return overlay_campaign(read_config(deps.app_dir), session_dir.parent.parent)
    except CampaignFileError as e:
        raise _Failed(e.kind) from e
    except Exception as e:
        raise _Failed("failed") from e


def _build_cfg(deps, session_dir, settings_dir, resplit):
    """The run's config and its history key."""
    cfg = _overlay_cfg(deps, session_dir)
    hw, _ = facts(deps, tolerate_gpu_failure=True)
    assessment = assess(hw)
    final = cfg["final"]
    final["model"] = model_for("final", effective_tiers(load_settings(settings_dir), assessment)[1])
    final["device"], final["compute_type"] = assessment.device, assessment.compute_type
    try:
        token = read_token(deps.store)
    except TokenStoreError:
        token = None
    if token:
        final["hf_token"] = token
    if (not (final.get("hf_token") or deps.environ.get("HF_TOKEN"))
            and (resplit is not None or not (session_dir / "work" / "diarization.json").exists())):
        raise _Failed("no_token")
    return cfg, device_key(hw, assessment, final["model"])


def _estimate(history_path, session_dir, key):
    try:
        manifest = json.loads((session_dir / MANIFEST).read_text(encoding="utf-8"))
        return expected_seconds(load_history(history_path), key, manifest)
    except Exception:
        return {}


def _record(history_path, session_dir, key, durations):
    with contextlib.suppress(Exception):
        manifest = json.loads((session_dir / MANIFEST).read_text(encoding="utf-8"))
        record_run(history_path, key, manifest, durations)


def _process(argv, deps, emit):
    session_dir, settings_dir, relabel, resplit = _check_session(argv)
    cfg, key = ((_overlay_cfg(deps, session_dir), None) if relabel
                else _build_cfg(deps, session_dir, settings_dir, resplit))
    campaign_dir = session_dir.parent.parent
    history_path = campaign_dir.parent / HISTORY_FILE
    if not relabel:
        emit({"type": "estimate", "stages": _estimate(history_path, session_dir, key)})
    started, durations = {}, {}

    def on_stage(stage, status):
        now = deps.clock()
        if status == "started":
            started[stage] = now
        elif status == "done" and stage in started:
            durations[stage] = now - started[stage]
        emit({"type": "stage", "stage": stage, "status": status})

    def on_progress(stage, done, total):
        emit({"type": "progress", "stage": stage, "done": done, "total": total})

    def on_notice(kind, detail):
        if kind == "chunk_skipped":
            emit({"type": "skipped", "file": detail[0]})
        elif kind == "voices":
            emit({"type": "voices", "found": detail["found"], "min": detail["min"], "max": detail["max"],
                  "notes": len(detail["notes"]), "players": detail["players"]})

    def on_step(step):
        emit({"type": "step", "step": step})

    def on_step_progress(done, total):
        emit({"type": "step_progress", "done": done, "total": total})

    processor = Processor(
        session_dir, cfg, engines=None if relabel else deps.make_engines(), voiceprints_path=campaign_dir / "voiceprints.json",
        prompt_path=prompt_path(campaign_dir, deps.app_dir), notes_path=campaign_dir / CAMPAIGN_NOTES_FILE,
        environ=deps.environ, on_stage=on_stage, on_progress=on_progress, on_notice=on_notice, on_step=on_step,
        on_step_progress=on_step_progress,
        memory_text=MEMORY_INSTRUCTIONS, campaign_dir=campaign_dir, with_memory=True)
    watch_stdin(deps.stdin, processor.cancel)
    processor.run(relabel=relabel, resplit=resplit)
    if not relabel:
        _record(history_path, session_dir, key, durations)


def main(argv, deps):
    """Run one session and return the exit code: 0 after a `done` line, else 1.

    Lines: estimate (stages: expected seconds per stage), stage (stage, status), progress (stage, done, total),
    step (step id), step_progress (done, total of the speaker step running), skipped (file), voices (found, min,
    max, notes: how many notes were saved, players), then exactly one last line: done, cancelled or error (kind, trace).
    No message text is sent; engine output goes to stderr.
    """
    def emit(event):
        deps.stdout.write(json.dumps(event) + "\n")
        deps.stdout.flush()

    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        try:
            _process(argv, deps, emit)
            terminal = {"type": "done"}
        except ProcessingCancelled:
            terminal = {"type": "cancelled"}
        except (ProcessingError, _Failed) as e:
            terminal = {"type": "error", "kind": e.kind, "trace": failure_trace(e)}
        except Exception as e:
            print("\n".join(failure_lines(e)), file=sys.stderr)
            terminal = {"type": "error", "kind": "failed", "trace": failure_trace(e)}
        emit(terminal)
    finally:
        sys.stdout = real_stdout
    return 0 if terminal["type"] == "done" else 1


if __name__ == "__main__":
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    from app.paths import project_root
    from core.hardware import probe_gpu
    from core.hf_token import KeyringStore

    def make_engines():
        from core.engines import Engines
        return Engines()
    sys.exit(main(sys.argv[1:], SimpleNamespace(
        stdin=sys.stdin, stdout=sys.stdout, app_dir=project_root(), store=KeyringStore(),
        probe_gpu=probe_gpu, cpu_count=os.cpu_count, probe_ram_mb=lambda: None,
        make_engines=make_engines, environ=os.environ, clock=time.monotonic)))
