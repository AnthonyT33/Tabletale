"""The kept last error, the report text, the facts behind it and the copy view-model."""
import importlib.metadata
import json
import os
import platform
import string
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from diagnostics_fakes import PLAYER, SECRET, TOKEN, assert_clean, facts
from process_vm_fakes import FakeRunner
from session_tree import add_session
from wizard_fakes import Held

from core.hardware import GpuInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
NTSTATUS = 3221225477
AT = datetime(2026, 12, 22, 21, 14, 3)
STORED = {"at": "2026-12-22 21:14:03", "version": "0.1.1", "area": "process", "kind": "stopped",
          "exit_code": NTSTATUS, "trace": []}
EXAMPLE = [
    "Tabletale diagnostics",
    "App: 0.1.1 (installed)",
    "System: Windows-10-10.0.19045-SP0",
    "Python: 3.11.9",
    "GPU: NVIDIA GeForce GTX 1070, compute 6.1, 8192 MB (usable)",
    "torch: 2.7.1+cu126",
    "faster-whisper: 1.1.0",
    "ctranslate2: 4.5.0",
    "pyannote.audio: 3.3.2",
    "huggingface_hub: 0.36.0",
    "numpy: 1.26.4",
    "PySide6-Essentials: 6.12.1",
    "PyAudioWPatch: 0.2.12.7",
    "",
    "Last error: process, stopped",
    "When: 2026-12-22 21:14:03",
    "App version then: 0.1.1",
    "Exit code: 3221225477 (0xC0000005)",
    "Trace: none",
]


def store_at(folder):
    from app.diagnostics import LastErrorStore
    return LastErrorStore(folder, version="0.1.1", clock=lambda: AT)


def saved(folder):
    return json.loads((folder / "last-error.json").read_text(encoding="utf-8"))


def report(store):
    from app.diagnostics import report_text
    return report_text(facts(), store.last()).splitlines()


def test_the_last_error_survives_a_restart_and_a_later_one_replaces_it_with_only_safe_values(tmp_path):
    settings = tmp_path / "missing" / "settings"

    store_at(settings).record("process", "stopped", exit_code=NTSTATUS)

    assert saved(settings) == STORED
    assert store_at(settings).last() == STORED

    store_at(settings).record("app", SECRET, trace=["ValueError", SECRET])

    second = {**STORED, "area": "app", "kind": "unknown", "exit_code": None, "trace": ["ValueError"]}
    assert saved(settings) == second
    assert store_at(settings).last() == second


def test_an_error_that_cannot_be_written_raises_nothing_and_is_still_reported(tmp_path, monkeypatch):
    store = store_at(tmp_path)
    store.record("process", "stopped")

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(os, "replace", full)

    store.record("recording", "disk_full_mic")

    assert "Last error: recording, disk_full_mic" in report(store)


def test_a_local_ai_error_is_still_there_after_a_restart(tmp_path):
    store_at(tmp_path).record("local_ai", "local_ai_offline")

    kept = store_at(tmp_path).last()

    assert (kept["area"], kept["kind"]) == ("local_ai", "local_ai_offline")


def without(key):
    return json.dumps({k: v for k, v in STORED.items() if k != key})


@pytest.mark.parametrize("content", [
    pytest.param("{not json", id="not-json"),
    pytest.param(json.dumps([STORED]), id="a-list"),
    pytest.param(without("exit_code"), id="a-missing-field"),
    pytest.param(json.dumps({**STORED, "kind": "Then the lich whispered"}), id="a-sentence-as-kind"),
    pytest.param(json.dumps({**STORED, "area": "elsewhere"}), id="an-unknown-area"),
    pytest.param(json.dumps({**STORED, "at": "yesterday"}), id="a-time-that-is-not-a-date"),
])
def test_an_unusable_last_error_file_reads_as_no_error(tmp_path, content):
    (tmp_path / "last-error.json").write_text(content, encoding="utf-8")

    store = store_at(tmp_path)

    assert store.last() is None
    assert report(store)[-1] == "Last error: none recorded"


def test_the_report_is_the_fixed_text_and_lists_the_trace_lines_under_trace():
    from app.diagnostics import report_text
    trace = ["RuntimeError", "  app.process_job:44 in _process"]

    assert report_text(facts(), STORED).splitlines() == EXAMPLE
    assert report_text(facts(), {**STORED, "exit_code": None, "trace": trace}).splitlines() == [
        *EXAMPLE[:-2], "Trace:", *trace]


def test_the_report_words_what_is_missing_and_masks_a_token_that_reached_it():
    from app.diagnostics import report_text
    packages = {**facts().packages, "torch": None}

    lines = report_text(facts(app_version=None, installed=False, gpu=None, packages=packages,
                              system=f"Windows-10 {TOKEN}"), None).splitlines()

    assert lines == ["Tabletale diagnostics", "App: unknown (source)", "System: Windows-10 hf_***",
                     EXAMPLE[3], "GPU: no NVIDIA GPU found", "torch: not installed", *EXAMPLE[6:14],
                     "Last error: none recorded"]


def test_a_failed_run_on_sentinel_names_leaves_no_sentinel_in_the_kept_error_or_the_report(tmp_path):
    from app.diagnostics import report_text
    from app.process_runner import parse_event
    from app.process_vm import ProcessViewModel
    from process_job_fakes import GTX1060, Job

    job = Job(tmp_path, token=TOKEN, gpu=GTX1060,
              campaign_file=f'[party]\n"{PLAYER}" = "Elf"\n[final]\nnum_table_speakers = 4\n')
    campaign = job.campaign.rename(job.campaign.parent / PLAYER)
    recorded = campaign / "sessions" / job.session_dir.name / "manifest.json"
    job.session_dir = add_session(campaign, "Anna night", 500, ended=True)
    listed = job.session_dir / "manifest.json"
    chunks = json.loads(recorded.read_text(encoding="utf-8"))["chunks"]
    listed.write_text(json.dumps({**json.loads(listed.read_text(encoding="utf-8")), "chunks": chunks}),
                      encoding="utf-8")
    job.rig.engines.diarize_error = RuntimeError(SECRET)
    try:
        assert job.run() == 1
    finally:
        job.close()
    events = [event for event in map(parse_event, job.out.getvalue().splitlines()) if event]
    runner = FakeRunner()
    vm = ProcessViewModel(job.settings_dir, lambda: runner, lambda: campaign, lambda: False,
                          on_error=store_at(job.settings_dir).record)
    vm.tick(1.0)
    vm.select_session(0)
    vm.start()
    vm.tick(2.0)
    assert runner.starts

    runner.feed(*events, finished=True)
    vm.tick(3.0)

    text = report_text(facts(), store_at(job.settings_dir).last())
    assert "Last error: process, failed" in text.splitlines()
    assert "RuntimeError" in text.splitlines()
    assert_clean(text)
    assert_clean((job.settings_dir / "last-error.json").read_text(encoding="utf-8"))


def test_collecting_the_facts_reads_package_versions_without_importing_the_model_packages():
    code = ("import json, sys\n"
            "from app.diagnostics import collect_facts\n"
            "found = collect_facts()\n"
            "heavy = [m for m in ('torch', 'faster_whisper', 'pyannote.audio') if m in sys.modules]\n"
            "print(json.dumps({'heavy': heavy, 'packages': found.packages, 'system': found.system}))\n")

    done = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, timeout=60)

    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.splitlines()[-1])
    assert result["heavy"] == []
    assert set(result["packages"]) == set(facts().packages)
    assert result["packages"]["numpy"] == importlib.metadata.version("numpy")
    assert platform.system() in result["system"]
    assert platform.node()
    assert platform.node().casefold() not in result["system"].casefold()


@pytest.mark.parametrize("platform_name, flags", [
    pytest.param("win32", 0x08000000, id="windows-opens-no-console"),
    pytest.param("linux", 0, id="linux-passes-no-flags"),
])
def test_the_gpu_probe_asks_for_no_console_window_only_on_windows(monkeypatch, platform_name, flags):
    from app.diagnostics import collect_facts
    platform.platform()  # cached now, so the patched sys.platform below cannot send it down another OS's path
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="NVIDIA GeForce GTX 1070, 6.1, 8192\n")
    monkeypatch.setattr(sys, "platform", platform_name)

    found = collect_facts(run=run)

    assert found.gpu == GpuInfo("NVIDIA GeForce GTX 1070", (6, 1), 8192)
    ((args, kwargs),) = calls
    assert args[0][0] == "nvidia-smi"
    assert kwargs.get("creationflags", 0) == flags


class Clipboard:
    def __init__(self, takes=True):
        self.takes = takes
        self.texts = []

    def __call__(self, text):
        self.texts.append(text)
        return self.takes


def messaged(key):
    from app.messages import MESSAGES
    return MESSAGES[key]


def test_copy_collects_on_a_worker_then_copies_the_report_exactly_once(tmp_path):
    from app.diagnostics_vm import DiagnosticsViewModel
    store = store_at(tmp_path)
    store.record("recording", "folder_failed")
    clipboard, worker, collected = Clipboard(), Held(), []

    def collect():
        collected.append(True)
        return facts()
    vm = DiagnosticsViewModel(store, clipboard, collect=collect, submit=worker.submit)
    assert (vm.tick().enabled, vm.tick().status) == (True, "")

    vm.copy()
    waiting = vm.tick()
    vm.copy()

    assert (waiting.enabled, waiting.status) == (False, messaged("diagnostics_working"))
    assert (clipboard.texts, collected, len(worker.queue)) == ([], [], 1)

    worker.run()
    state = vm.tick()
    vm.tick()

    assert (state.enabled, state.status) == (True, messaged("diagnostics_copied"))
    (text,) = clipboard.texts
    assert text.splitlines()[0] == "Tabletale diagnostics"
    assert "Last error: recording, folder_failed" in text.splitlines()


@pytest.mark.parametrize("broken", ["clipboard", "collecting"])
def test_a_copy_that_fails_says_so_raises_nothing_and_the_next_press_can_succeed(tmp_path, broken):
    from app.diagnostics_vm import DiagnosticsViewModel
    clipboard, worker = Clipboard(takes=broken != "clipboard"), Held()
    fail = [broken == "collecting"]

    def collect():
        if fail[0]:
            raise RuntimeError(SECRET)
        return facts()
    vm = DiagnosticsViewModel(store_at(tmp_path), clipboard, collect=collect, submit=worker.submit)

    vm.copy()
    worker.run()
    state = vm.tick()

    assert (state.enabled, state.status) == (True, messaged("diagnostics_failed"))

    clipboard.takes, fail[0] = True, False
    vm.copy()
    worker.run()
    state = vm.tick()

    assert (state.enabled, state.status) == (True, messaged("diagnostics_copied"))


def test_the_five_diagnostics_messages_exist_without_placeholders_or_assistant_names_and_the_tip_has_two_lines():
    from app.messages import MESSAGES
    keys = [f"diagnostics_{name}" for name in ("button", "tip", "working", "copied", "failed")]

    for key in keys:
        assert MESSAGES[key].strip()
        assert [n for _, n, _, _ in string.Formatter().parse(MESSAGES[key]) if n is not None] == []
        assert not [a for a in ("claude", "chatgpt", "gemini", "copilot") if a in MESSAGES[key].casefold()]
    assert "\n" in MESSAGES["diagnostics_tip"]
