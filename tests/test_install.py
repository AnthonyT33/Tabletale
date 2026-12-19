import importlib
import logging
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from wizard_fakes import FakeInstaller

REPO_ROOT = Path(__file__).resolve().parent.parent
SENTINEL = r"C:\Users\SENTINEL"


@pytest.mark.parametrize("outcome, kind", [
    pytest.param((0, "Installed 3 packages"), "install_done", id="done"),
    pytest.param((2, "failed to write (os error 112)"), "install_disk", id="windows-disk-full"),
    pytest.param((2, "No space left on device (os error 28)"), "install_disk", id="linux-disk-full"),
    pytest.param((2, "error sending request for url (https://x) dns error: No such host is known. "
                     "(os error 11001)"), "install_offline", id="dns-failure"),
    pytest.param((2, "TCP CONNECT ERROR"), "install_offline", id="markers-match-case-insensitively"),
    pytest.param((2, "error sending request ... (os error 112)"), "install_disk",
                 id="disk-wins-over-offline"),
    pytest.param((1, "WARNING: Retrying (Retry(total=4, connect=None, read=None, redirect=None, "
                     "status=None)) after connection broken by 'NewConnectionError(<pip._vendor."
                     "urllib3.connection.HTTPSConnection object at 0x000001>: Failed to establish "
                     "a new connection: [Errno 11001] getaddrinfo failed)': /simple/uv/"),
                 "install_offline", id="pip-retry-warning-offline"),
    pytest.param((1, "getaddrinfo failed"), "install_offline", id="getaddrinfo-alone-is-offline"),
    pytest.param((1, "ERROR: No matching distribution found for uv==0.11.32"), "install_failed",
                 id="no-matching-distribution-is-not-offline"),
    pytest.param((1, "No module named uv"), "install_failed", id="unknown-failure"),
    pytest.param((2, ""), "install_failed", id="nonzero-code-with-no-output"),
    pytest.param(OSError("cannot start"), "install_failed", id="installer-raises"),
])
def test_run_install_classifies_the_outcome_refreshes_import_caches_only_on_success_and_stays_silent(
        outcome, kind, monkeypatch, caplog, capsys):
    from core.install import run_install
    refreshed = []
    monkeypatch.setattr(importlib, "invalidate_caches", lambda: refreshed.append(1))
    if isinstance(outcome, tuple):
        outcome = (outcome[0], f"{SENTINEL}\\x {outcome[1]}")
    installer = FakeInstaller([outcome])
    caplog.set_level(logging.DEBUG)

    assert run_install(installer) == kind

    assert len(installer.calls) == 1
    assert len(refreshed) == (1 if kind == "install_done" else 0)
    captured = capsys.readouterr()
    assert "SENTINEL" not in caplog.text + captured.out + captured.err


@pytest.mark.parametrize("platform, flags", [("win32", 0x08000000), ("linux", 0)])
def test_uv_installer_runs_the_locked_sync_in_the_project_folder_against_the_running_environment(
        platform, flags, monkeypatch, tmp_path):
    from core.install import INSTALL_ARGS, UvInstaller, project_root
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SENTINEL_ENV_ITEM", "kept")
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    monkeypatch.setattr(sys, "prefix", "/fake/venv")
    monkeypatch.setattr(sys, "base_prefix", "/fake/base")
    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=7, stdout="uv said this")

    monkeypatch.setattr(subprocess, "run", fake_run)
    before = dict(os.environ)
    with monkeypatch.context() as patched:
        patched.setattr(sys, "platform", platform)
        result = UvInstaller().run()

    assert result == (7, "uv said this")
    (args, kwargs), = calls
    argv = args[0] if args else kwargs["args"]
    assert list(argv) == [sys.executable, "-m", "uv", *INSTALL_ARGS]
    assert Path(kwargs["cwd"]) == project_root()
    env = kwargs["env"]
    assert env["UV_PROJECT_ENVIRONMENT"] == "/fake/venv"
    assert all(env[key] == value for key, value in before.items())
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["stdout"] == subprocess.PIPE
    assert kwargs["stderr"] == subprocess.STDOUT
    assert kwargs["text"] is True
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["errors"] == "replace"
    assert "timeout" not in kwargs
    assert kwargs["creationflags"] == flags
    assert dict(os.environ) == before


def test_uv_installer_refuses_to_touch_a_system_python_and_the_install_then_reports_failure(
        monkeypatch):
    from core.install import UvInstaller, run_install
    monkeypatch.setattr(sys, "prefix", "/usr")
    monkeypatch.setattr(sys, "base_prefix", "/usr")
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append((a, k)))

    with pytest.raises(RuntimeError):
        UvInstaller().run()
    assert run_install(UvInstaller()) == "install_failed"
    assert calls == []


def test_the_install_command_is_the_one_setup_bat_runs_and_the_project_root_holds_the_lock():
    from core.install import INSTALL_ARGS, project_root
    lines = (REPO_ROOT / "setup.bat").read_text(encoding="utf-8").splitlines()
    sync_lines = [line.strip() for line in lines if line.strip().startswith("uv sync")]
    assert len(sync_lines) == 1
    command = sync_lines[0].split("||")[0].split()
    assert command[0] == "uv"
    assert tuple(command[1:]) == tuple(INSTALL_ARGS)

    root = Path(project_root())
    assert root.resolve() == REPO_ROOT
    assert (root / "pyproject.toml").is_file()
    assert (root / "uv.lock").is_file()
