"""Installing the app's locked Python packages with uv, and sorting a failed install into a plain cause."""
import importlib
import os
import subprocess
import sys
from pathlib import Path

INSTALL_ARGS = ("sync", "--locked", "--inexact", "--no-dev", "--no-python-downloads")
DISK_MARKERS = ("os error 112", "os error 28", "no space left on device",
                "not enough space on the disk")
OFFLINE_MARKERS = ("error sending request", "dns error", "failed to lookup address",
                   "tcp connect error", "connection refused", "network is unreachable",
                   "getaddrinfo failed", "failed to establish a new connection")
CREATE_NO_WINDOW = 0x08000000


def project_root():
    """The folder that holds pyproject.toml and uv.lock."""
    return Path(__file__).resolve().parent.parent


def failure_kind(output):
    """The message key for a failed install, judged from uv's output (which is never shown)."""
    text = output.lower()
    if any(marker in text for marker in DISK_MARKERS):
        return "install_disk"
    if any(marker in text for marker in OFFLINE_MARKERS):
        return "install_offline"
    return "install_failed"


def ignore_failure(exc, exit_code=None):
    """The `on_failure` of a caller that does not want the cause."""


def run_install(installer, on_failure=ignore_failure):
    """Run the installer once; returns "install_done" or the message key for why it failed."""
    try:
        returncode, output = installer.run()
    except Exception as exc:
        on_failure(exc)
        return "install_failed"
    if returncode == 0:
        importlib.invalidate_caches()
        return "install_done"
    on_failure(None, exit_code=returncode)
    return failure_kind(output)


class UvInstaller:
    """Runs the same locked `uv sync` as setup.bat against the running virtual environment."""

    def run(self):
        if sys.prefix == sys.base_prefix:
            raise RuntimeError("not running inside a virtual environment")
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=sys.prefix)
        result = subprocess.run(
            [sys.executable, "-m", "uv", *INSTALL_ARGS], cwd=project_root(), env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        return result.returncode, result.stdout
