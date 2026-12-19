import hashlib
import importlib
import subprocess
import tomllib
from pathlib import Path

import pytest
from test_core_isolation import BLOCKED, probe, run

REPO = Path(__file__).resolve().parent.parent
LOCK = b"locked-requirements\x00\x01 bytes"
DIGEST = hashlib.sha256(LOCK).hexdigest()
CREATE_NEW_CONSOLE = 0x10


def boot():
    return importlib.import_module("core.bootstrap")


def strs(argv):
    return [str(a) for a in argv]


def win(app_dir, *parts):
    return str(Path(app_dir, *parts))


def put_files(app_dir, *, lock=True, pythonw=True, marker=None, marker_dir=False):
    if lock:
        (app_dir / "uv.lock").write_bytes(LOCK)
    if pythonw:
        exe = app_dir / ".venv" / "Scripts" / "pythonw.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"")
    path = app_dir / ".venv" / "tabletale-lock.sha256"
    if marker_dir:
        path.mkdir(parents=True)
    elif marker is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(marker)


def marker_path(app_dir):
    return app_dir / ".venv" / "tabletale-lock.sha256"


def make_ready(app_dir):
    put_files(app_dir, marker=DIGEST)


class Runner:
    """Stands in for subprocess.run during setup; `on_call(index)` runs before the call is judged."""

    def __init__(self, app_dir, fail_at=None, error=False, make_venv=True, on_call=None):
        self.app_dir = app_dir
        self.fail_at = fail_at
        self.error = error
        self.make_venv = make_venv
        self.on_call = on_call
        self.calls = []

    def __call__(self, argv, cwd, env):
        index = len(self.calls)
        self.calls.append((strs(argv), str(cwd), dict(env)))
        if self.on_call:
            self.on_call(index)
        if index == self.fail_at:
            if self.error:
                raise OSError("could not start")
            return 1
        if index == 0 and self.make_venv:
            put_files(self.app_dir, lock=False)
        return 0


UNSET = object()


class Spy:
    """Stands in for the launcher's start and run_child seams."""

    def __init__(self, returncode=0, error=None, effect=None):
        self.returncode = returncode
        self.error = error
        self.effect = effect
        self.calls = []

    def __call__(self, argv, cwd, creationflags=UNSET):
        call = (strs(argv), str(cwd))
        self.calls.append(call if creationflags is UNSET else (*call, creationflags))
        if self.error:
            raise self.error
        if self.effect:
            self.effect()
        return self.returncode


class ShowSetup:
    """Stands in for the launcher's setup-window seam: records (layout, mode) and returns an exit code."""

    def __init__(self, returncode=0, error=None, effect=None):
        self.returncode = returncode
        self.error = error
        self.effect = effect
        self.calls = []

    def __call__(self, lay, mode):
        self.calls.append((lay, mode))
        if self.error:
            raise self.error
        if self.effect:
            self.effect()
        return self.returncode


class Counter:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1


def run_setup(tmp_path, runner, environ=None):
    bs = boot()
    outs, waits = [], Counter()
    environ = {"PATH": "p"} if environ is None else environ
    code = bs.run_setup(bs.layout(tmp_path), runner, outs.append, waits, environ=environ)
    return code, outs, waits


CASES = [
    pytest.param(dict(lock=False, pythonw=False), False, id="a_empty_folder"),
    pytest.param(dict(), False, id="b_no_marker"),
    pytest.param(dict(marker=hashlib.sha256(b"other bytes").hexdigest()), False,
                 id="c_marker_of_other_bytes"),
    pytest.param(dict(marker=DIGEST), True, id="d_marker_matches"),
    pytest.param(dict(marker=DIGEST + "\n"), True, id="e_marker_with_newline"),
    pytest.param(dict(marker=DIGEST, pythonw=False), False, id="f_no_venv_pythonw"),
    pytest.param(dict(marker=DIGEST, lock=False), False, id="g_no_lock"),
    pytest.param(dict(marker_dir=True), False, id="h_marker_is_a_directory"),
]


@pytest.mark.parametrize("files, expected", CASES)
def test_is_ready_only_when_pythonw_exists_and_marker_matches_the_lock_digest(
        tmp_path, files, expected):
    bs = boot()
    put_files(tmp_path, **files)

    assert bs.is_ready(bs.layout(tmp_path)) is expected


def test_setup_runs_venv_then_pip_uv_then_locked_sync_with_uv_pin_from_pyproject(tmp_path):
    from core.install import INSTALL_ARGS
    put_files(tmp_path, pythonw=False)
    runner = Runner(tmp_path)
    environ = {"PATH": "p", "KEEP": "me"}
    snapshot = dict(environ)

    code, _, _ = run_setup(tmp_path, runner, environ)

    uv = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8")
                       )["tool"]["uv"]["required-version"].removeprefix(">=")
    venv_python = win(tmp_path, ".venv", "Scripts", "python.exe")
    assert code == 0
    assert [argv for argv, _, _ in runner.calls] == [
        [win(tmp_path, "python", "python.exe"), "-m", "venv", win(tmp_path, ".venv")],
        [venv_python, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
         "uv==" + uv],
        [venv_python, "-m", "uv", *INSTALL_ARGS],
    ]
    expected_env = {**snapshot, "UV_PROJECT_ENVIRONMENT": win(tmp_path, ".venv"),
                    "UV_CACHE_DIR": win(tmp_path, ".uv-cache")}
    assert [(cwd, env) for _, cwd, env in runner.calls] == [(str(tmp_path), expected_env)] * 3
    assert environ == snapshot


def expected_steps(tmp_path, environ):
    from core.install import INSTALL_ARGS
    uv = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8")
                       )["tool"]["uv"]["required-version"].removeprefix(">=")
    venv_python = win(tmp_path, ".venv", "Scripts", "python.exe")
    env = {**environ, "UV_PROJECT_ENVIRONMENT": win(tmp_path, ".venv"),
           "UV_CACHE_DIR": win(tmp_path, ".uv-cache")}
    argvs = [
        [win(tmp_path, "python", "python.exe"), "-m", "venv", win(tmp_path, ".venv")],
        [venv_python, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
         "uv==" + uv],
        [venv_python, "-m", "uv", *INSTALL_ARGS],
    ]
    return [(argv, str(tmp_path), env) for argv in argvs]


def test_setup_steps_are_the_three_keyed_commands_and_run_setup_runs_exactly_them(tmp_path):
    bs = boot()
    put_files(tmp_path, pythonw=False)
    environ = {"PATH": "p", "KEEP": "me"}
    snapshot = dict(environ)

    steps = bs.setup_steps(bs.layout(tmp_path), environ)

    assert [s.key for s in steps] == ["prepare", "tool", "packages"]
    assert [(strs(s.argv), str(s.cwd), s.env) for s in steps] == expected_steps(tmp_path, snapshot)
    assert environ == snapshot
    runner = Runner(tmp_path)
    run_setup(tmp_path, runner, environ)
    assert runner.calls == [(strs(s.argv), str(s.cwd), dict(s.env)) for s in steps]


@pytest.mark.parametrize("files, marker, mode", [
    pytest.param(dict(pythonw=False), None, "first", id="no_venv_pythonw"),
    pytest.param(dict(pythonw=True), "stale", "refresh", id="venv_pythonw_with_a_stale_marker"),
    pytest.param(dict(pythonw=True), None, "refresh", id="venv_pythonw_with_no_marker_after_an_interrupted_install"),
])
def test_setup_mode_is_refresh_only_when_the_venv_already_has_pythonw(tmp_path, files, marker, mode):
    bs = boot()
    put_files(tmp_path, marker=marker, **files)

    assert bs.setup_mode(bs.layout(tmp_path)) == mode


def test_setup_writes_the_lock_digest_marker_only_after_the_sync_and_never_waits_for_enter(
        tmp_path):
    bs = boot()
    put_files(tmp_path, pythonw=False)
    seen = []
    runner = Runner(tmp_path, on_call=lambda i: seen.append(marker_path(tmp_path).exists()))

    code, outs, waits = run_setup(tmp_path, runner)

    assert code == 0
    assert seen == [False, False, False]
    assert marker_path(tmp_path).read_text() == DIGEST
    assert bs.is_ready(bs.layout(tmp_path)) is True
    assert outs[0] == bs.INTRO and outs[-1] == bs.DONE
    assert waits.n == 0


@pytest.mark.parametrize("fail_at, error", [
    pytest.param(0, False, id="step1_exit"), pytest.param(1, False, id="step2_exit"),
    pytest.param(2, False, id="step3_exit"), pytest.param(0, True, id="step1_oserror"),
    pytest.param(1, True, id="step2_oserror"), pytest.param(2, True, id="step3_oserror"),
    pytest.param(None, False, id="marker_write_oserror"),
])
def test_a_failed_step_or_marker_write_stops_cleanly_shows_failed_and_waits_for_enter(
        tmp_path, fail_at, error):
    bs = boot()
    put_files(tmp_path, pythonw=False)
    runner = Runner(tmp_path, fail_at=fail_at, error=error, make_venv=fail_at is not None)

    code, outs, waits = run_setup(tmp_path, runner)

    assert len(runner.calls) == (3 if fail_at is None else fail_at + 1)
    assert not marker_path(tmp_path).exists()
    assert outs[-1] == bs.FAILED
    assert waits.n == 1
    assert code == 1


def app_start(tmp_path):
    return ([win(tmp_path, ".venv", "Scripts", "pythonw.exe"), "-m", "app"], str(tmp_path))


@pytest.mark.parametrize("start_error, expected_code", [
    pytest.param(None, 0, id="starts"),
    pytest.param(OSError("cannot start"), 1, id="spawn_error_does_not_escape"),
])
def test_a_ready_install_starts_the_app_with_pythonw_in_the_app_folder_and_shows_no_setup(
        tmp_path, start_error, expected_code):
    bs = boot()
    make_ready(tmp_path)
    start, run_child, show_setup = Spy(error=start_error), Spy(), ShowSetup()

    code = bs.run_launcher(bs.layout(tmp_path), start, run_child, show_setup)

    assert start.calls == [app_start(tmp_path)]
    assert run_child.calls == []
    assert show_setup.calls == []
    assert code == expected_code


def becomes_ready(tmp_path):
    return lambda: put_files(tmp_path, lock=False, marker=DIGEST)


@pytest.mark.parametrize("child, starts_app, venv_pythonw, mode", [
    pytest.param(dict(effect="ready"), True, False, "first", id="a_setup_makes_it_ready"),
    pytest.param(dict(returncode=1), False, False, "first", id="b_setup_exits_nonzero"),
    pytest.param(dict(returncode=0), False, False, "first", id="c_setup_exits_zero_but_still_not_ready"),
    pytest.param(dict(error=OSError("no window")), False, False, "first", id="d_setup_raises_oserror"),
    pytest.param(dict(returncode=1), False, True, "refresh", id="e_venv_pythonw_present_means_refresh"),
])
def test_launch_shows_the_setup_window_and_starts_the_app_only_if_it_exits_zero_and_is_then_ready(
        tmp_path, child, starts_app, venv_pythonw, mode):
    bs = boot()
    put_files(tmp_path, pythonw=venv_pythonw, marker="stale" if venv_pythonw else None)
    if child.get("effect") == "ready":
        child = dict(effect=becomes_ready(tmp_path))
    start, run_child, show_setup = Spy(), Spy(), ShowSetup(**child)
    lay = bs.layout(tmp_path)

    code = bs.run_launcher(lay, start, run_child, show_setup)

    assert show_setup.calls == [(lay, mode)]
    assert run_child.calls == []
    assert start.calls == ([app_start(tmp_path)] if starts_app else [])
    assert code == (0 if starts_app else 1)


@pytest.mark.parametrize("child, starts_app", [
    pytest.param(dict(effect="ready"), True, id="a_setup_makes_it_ready"),
    pytest.param(dict(returncode=1), False, id="b_setup_exits_nonzero"),
    pytest.param(dict(returncode=0), False, id="c_setup_exits_zero_but_still_not_ready"),
    pytest.param(dict(error=OSError("no console")), False, id="d_setup_cannot_be_spawned"),
])
def test_when_the_window_is_unavailable_setup_falls_back_to_a_new_console_with_the_same_outcomes(
        tmp_path, child, starts_app):
    bs = boot()
    put_files(tmp_path, pythonw=False)
    if child.get("effect") == "ready":
        child = dict(effect=becomes_ready(tmp_path))
    start, run_child = Spy(), Spy(**child)
    show_setup = ShowSetup(error=bs.SetupWindowUnavailable("no display"))

    code = bs.run_launcher(bs.layout(tmp_path), start, run_child, show_setup)

    assert len(show_setup.calls) == 1
    assert run_child.calls == [([win(tmp_path, "python", "python.exe"), "-m", "core.bootstrap",
                                 "--setup"], str(tmp_path), CREATE_NEW_CONSOLE)]
    assert start.calls == ([app_start(tmp_path)] if starts_app else [])
    assert code == (0 if starts_app else 1)


@pytest.mark.parametrize("argv", [["--bogus"], ["--setup", "x"]])
def test_unknown_arguments_return_two_and_spawn_nothing(monkeypatch, argv):
    bs = boot()
    spawned = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: spawned.append("run"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: spawned.append("Popen"))

    assert bs.main(argv) == 2
    assert spawned == []


def test_bootstrap_imports_without_numpy_the_app_package_or_the_audio_and_ml_stack():
    result = run(probe("core", ["bootstrap"], [*BLOCKED, "app", "numpy"]))

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"


def test_importing_bootstrap_never_loads_tkinter_or_the_setup_window():
    code = ("import sys\n"
            "sys.modules['tkinter'] = None\n"
            "import core.bootstrap\n"
            "from core.bootstrap import SetupWindowUnavailable\n"
            "print('core.setup_window' in sys.modules)\n")

    result = run(code)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_console_messages_are_plain_ascii_neutral_and_carry_their_next_step():
    bs = boot()

    for text in (bs.INTRO, bs.DONE, bs.FAILED):
        assert text.isascii()
        for banned in ("claude", "d&d", "dnd", "dungeons"):
            assert banned not in text.lower()
    for needle in ("internet", "disk space", "Start menu"):
        assert needle in bs.FAILED
    assert "Keep this window open" in bs.INTRO
