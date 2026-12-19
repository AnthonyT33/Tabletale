"""First-run setup and launch for the installed app, using only the standard library and the bundled Python."""
import hashlib
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from core.fileio import atomic_write_text
from core.install import INSTALL_ARGS, project_root

UV_VERSION = "0.11.32"
MARKER_NAME = "tabletale-lock.sha256"
SETUP_FLAG = "--setup"
CREATE_NEW_CONSOLE = 0x00000010

INTRO = ("Setting up Tabletale. The first start downloads the speech software (up to about 3 GB), "
         "so it needs an internet connection and can take a while. Keep this window open: "
         "Tabletale opens by itself when setup is done.")
DONE = "Setup is done. Opening Tabletale..."
FAILED = ("Setup could not finish. Check that this PC is connected to the internet and has about "
          "8 GB of free disk space, then open Tabletale again from the Start menu. "
          "Press Enter to close this window.")


@dataclass(frozen=True)
class Layout:
    base_python: Path
    base_pythonw: Path
    app_dir: Path
    venv: Path
    venv_python: Path
    venv_pythonw: Path
    marker: Path
    lock: Path
    uv_cache: Path
    setup_log: Path
    icon: Path


@dataclass(frozen=True)
class SetupStep:
    key: str
    argv: list
    cwd: str
    env: dict


class SetupWindowUnavailable(Exception):
    """The setup window cannot be shown (no Tk or no display); the console setup takes over."""


def layout(app_dir=None):
    """The installed app's fixed folder layout; always the Windows names."""
    app_dir = Path(app_dir) if app_dir is not None else project_root()
    venv = app_dir / ".venv"
    return Layout(
        base_python=app_dir / "python" / "python.exe",
        base_pythonw=app_dir / "python" / "pythonw.exe",
        app_dir=app_dir,
        venv=venv,
        venv_python=venv / "Scripts" / "python.exe",
        venv_pythonw=venv / "Scripts" / "pythonw.exe",
        marker=venv / MARKER_NAME,
        lock=app_dir / "uv.lock",
        uv_cache=app_dir / ".uv-cache",
        setup_log=app_dir / "setup-log.txt",
        icon=app_dir / "app" / "assets" / "icon" / "tabletale.ico",
    )


def _lock_digest(lay):
    return hashlib.sha256(lay.lock.read_bytes()).hexdigest()


def is_ready(lay):
    """True when the virtual environment was installed from the lock that ships with this app."""
    try:
        if not lay.venv_pythonw.is_file():
            return False
        written = lay.marker.read_text(encoding="utf-8", errors="replace").strip()
        return written == _lock_digest(lay)
    except OSError:
        return False


def setup_steps(lay, environ=os.environ):
    """The three setup commands in order: create the venv, install uv, install the locked packages."""
    env = dict(environ, UV_PROJECT_ENVIRONMENT=str(lay.venv), UV_CACHE_DIR=str(lay.uv_cache))
    venv_python = str(lay.venv_python)
    cwd = str(lay.app_dir)
    return (
        SetupStep("prepare", [str(lay.base_python), "-m", "venv", str(lay.venv)], cwd, env),
        SetupStep("tool", [venv_python, "-m", "pip", "install", "--disable-pip-version-check",
                           "--no-cache-dir", "uv==" + UV_VERSION], cwd, env),
        SetupStep("packages", [venv_python, "-m", "uv", *INSTALL_ARGS], cwd, env),
    )


def setup_mode(lay):
    """Which wording the setup window uses: refresh when a virtual environment already exists, else first."""
    return "refresh" if lay.venv_pythonw.is_file() else "first"


def finish_setup(lay):
    """Record that the environment matches the lock that ships with this app."""
    atomic_write_text(lay.marker, _lock_digest(lay))


def run_setup(lay, run, out, wait_for_enter, environ=os.environ):
    """Create the virtual environment, install uv and the locked packages, then write the readiness marker."""
    out(INTRO)
    try:
        for step in setup_steps(lay, environ):
            if run(step.argv, step.cwd, step.env) != 0:
                return _setup_failed(out, wait_for_enter)
        finish_setup(lay)
    except OSError:
        return _setup_failed(out, wait_for_enter)
    out(DONE)
    return 0


def _setup_failed(out, wait_for_enter):
    out(FAILED)
    wait_for_enter()
    return 1


def run_launcher(lay, start, run_child, show_setup):
    """Start the app, first running setup in a window (or a console if no window is possible) when not ready."""
    app_argv = [str(lay.venv_pythonw), "-m", "app"]
    try:
        if not is_ready(lay):
            try:
                code = show_setup(lay, setup_mode(lay))
            except SetupWindowUnavailable:
                code = run_child([str(lay.base_python), "-m", "core.bootstrap", SETUP_FLAG],
                                 str(lay.app_dir), CREATE_NEW_CONSOLE)
            if code != 0 or not is_ready(lay):
                return 1
        start(app_argv, str(lay.app_dir))
    except OSError:
        return 1
    return 0


def _start(argv, cwd):
    subprocess.Popen(argv, cwd=cwd)


def _show_setup(lay, mode):
    from core.setup_window import open_setup_window
    return open_setup_window(lay, mode)


def _run_child(argv, cwd, creationflags):
    return subprocess.run(argv, cwd=cwd, creationflags=creationflags).returncode


def _run(argv, cwd, env):
    return subprocess.run(argv, cwd=cwd, env=env).returncode


def _wait_for_enter():
    try:
        input()
    except EOFError:
        pass


def main(argv):
    if argv == []:
        return run_launcher(layout(), _start, _run_child, _show_setup)
    if argv == [SETUP_FLAG]:
        return run_setup(layout(), _run, print, _wait_for_enter)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
