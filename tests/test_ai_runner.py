"""The local engine runner's command, key and start/stop lifecycle, against a fake process and fake health probes."""
import io
import re
import subprocess
import threading
import time

import pytest

KEY = "k3y-0123456789abcdefghijklmnopqrstuvwxyz-ABCDEF"
PORT = 50123
LAYERS = {"large_gpu": "999", "small_gpu": "999", "small_cpu": "0"}


class Sentinel(BaseException):
    pass


class LateBytes(io.BytesIO):
    """Stderr whose first read takes a moment, so a tail read that skips the drain wait sees nothing."""

    def __init__(self, data, delay):
        super().__init__(data)
        self._delay = delay

    def _late(self):
        delay, self._delay = self._delay, 0
        time.sleep(delay)

    def read(self, *args):
        self._late()
        return super().read(*args)

    def read1(self, *args):
        self._late()
        return super().read1(*args)

    def readline(self, *args):
        self._late()
        return super().readline(*args)

    def readinto(self, buffer):
        self._late()
        return super().readinto(buffer)

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line


class StuckStderr(io.BytesIO):
    """A stderr some other process still holds open: reads block, and close() waits behind a blocked read."""

    def __init__(self, log):
        super().__init__(b"")
        self.log = log
        self.release = threading.Event()
        self.reading = 0

    def _block(self):
        self.reading += 1
        try:
            self.release.wait(10)
        finally:
            self.reading -= 1
        return b""

    def read(self, *args):
        return self._block()

    def read1(self, *args):
        return self._block()

    def readline(self, *args):
        return self._block()

    def readinto(self, buffer):
        self._block()
        return 0

    def __next__(self):
        self._block()
        raise StopIteration

    def close(self):
        self.log.append(("stderr_close", self.reading))
        if self.reading:
            self.release.wait(4)
        super().close()


class FakeProc:
    def __init__(self, log, polls=(None,), stderr=b"", terminate_exc=None, waits=(), stderr_delay=0):
        self.log = log
        self.stderr = LateBytes(stderr, stderr_delay) if stderr_delay else io.BytesIO(stderr)
        self.pid = 4242
        self._polls = list(polls)
        self._terminate_exc = terminate_exc
        self._waits = list(waits)

    def poll(self):
        return self._polls.pop(0) if len(self._polls) > 1 else self._polls[0]

    def terminate(self):
        self.log.append(("terminate",))
        if self._terminate_exc:
            raise self._terminate_exc

    def kill(self):
        self.log.append(("kill",))

    def wait(self, timeout=None):
        self.log.append(("wait", timeout))
        exc = self._waits.pop(0) if self._waits else None
        if exc:
            raise exc
        return 0


class FakeGuard:
    def __init__(self, log):
        self.log = log

    def close(self):
        self.log.append(("guard_close",))


class Rig:
    """Every seam of run_engine, writing to one ordered event log; the fake clock moves only through sleep."""

    def __init__(self, ready=(True,), unkeyed=401, cancel=None, spawn_exc=None, guard_exc=None,
                 sleep_exc=None, **proc):
        self.log = []
        self.proc = FakeProc(self.log, **proc)
        self.ready_results = list(ready)
        self.unkeyed = unkeyed
        self.cancel_results = list(cancel) if cancel is not None else None
        self.spawn_exc, self.guard_exc, self.sleep_exc = spawn_exc, guard_exc, sleep_exc
        self.now = 0.0
        self.argv = self.env = None
        self.probes = 0
        self.ports_seen = []

    def spawn(self, argv, env):
        self.log.append(("spawn",))
        if self.spawn_exc:
            raise self.spawn_exc
        self.argv, self.env = argv, env
        return self.proc

    def guard(self, proc):
        self.log.append(("guard",))
        if self.guard_exc:
            raise self.guard_exc
        return FakeGuard(self.log)

    def pick_port(self):
        self.log.append(("pick_port",))
        return PORT

    def make_key(self):
        self.log.append(("make_key",))
        return KEY

    def should_cancel(self):
        if self.cancel_results is None:
            return False
        return self.cancel_results.pop(0) if self.cancel_results else True

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.log.append(("sleep", seconds))
        if self.sleep_exc:
            raise self.sleep_exc
        self.now += seconds

    def ready(self, port):
        self.log.append(("ready", port))
        self.ports_seen.append(port)
        self.probes += 1
        if self.probes > 50:
            raise Sentinel("the loop never ended")
        return self.ready_results[min(self.probes - 1, len(self.ready_results) - 1)]

    def unkeyed_status(self, port):
        self.log.append(("unkeyed", port))
        self.ports_seen.append(port)
        return self.unkeyed

    def names(self):
        return [event[0] for event in self.log]

    def seams(self):
        health = type("Health", (), {"ready": staticmethod(self.ready),
                                     "unkeyed_status": staticmethod(self.unkeyed_status)})()
        return dict(should_cancel=self.should_cancel, spawn=self.spawn, guard=self.guard, pick_port=self.pick_port,
                    health=health, make_key=self.make_key, base_env={"PATH": "p"}, clock=self.clock,
                    sleep=self.sleep)


@pytest.fixture
def ar():
    from core import ai_runner
    return ai_runner


@pytest.fixture
def files(tmp_path):
    binary, model = tmp_path / "bin" / "llama-server.exe", tmp_path / "m" / "model.gguf"
    for path in (binary, model):
        path.parent.mkdir()
        path.touch()
    return binary, model


def option(kind):
    from core.hardware import AI_LARGE_GPU_MIN_VRAM_MB, AiOption, GpuInfo, HardwareFacts, local_ai_plan
    if kind == "rocm":
        return AiOption("small_gpu", "small", "rocm", "ai_opt_small_gpu", {})
    if kind == "medium":
        return AiOption("small_gpu", "medium", "cuda", "ai_opt_small_gpu", {})
    facts = {"large_gpu": HardwareFacts(GpuInfo("RTX 3060", (8, 6), 12288), 8, 16384),
             "small_gpu": HardwareFacts(GpuInfo("X", (7, 5), AI_LARGE_GPU_MIN_VRAM_MB - 1), 8, 16384),
             "small_cpu": HardwareFacts(None, 8, 16384),
             "handoff": HardwareFacts(None, 2, 4096)}[kind]
    return next(o for o in local_ai_plan(facts).options if o.kind == kind)


def run(ar, rig, files, opt="small_gpu", **over):
    return ar.run_engine(files[0], files[1], option(opt), **{**rig.seams(), **over})


def failing(ar, rig, files, opt="small_gpu", **over):
    with pytest.raises(ar.RunnerError) as caught:
        with run(ar, rig, files, opt, **over):
            pytest.fail("the body must not run")
    return caught.value


def stop_events(rig):
    return rig.names()[rig.names().index("terminate"):] if "terminate" in rig.names() else []


@pytest.mark.parametrize("kind", ["large_gpu", "small_gpu", "small_cpu"])
def test_command_is_the_exact_loopback_argv_with_all_layers_on_the_gpu_or_none(ar, files, kind):
    binary, model = files
    argv = list(ar.server_command(binary, model, PORT, option(kind)))
    cache = argv.index("--cache-ram")
    assert argv[cache + 1] == "0"
    del argv[cache:cache + 2]
    assert argv == [
        str(binary), "--model", str(model), "--host", "127.0.0.1", "--port", "50123", "--ctx-size", "12288",
        "--n-gpu-layers", LAYERS[kind], "--parallel", "1", "--jinja", "--no-webui"]


@pytest.mark.parametrize("over", [
    pytest.param(dict(opt="handoff"), id="handoff-option"),
    pytest.param(dict(opt="rocm"), id="unknown-device"),
    pytest.param(dict(opt="medium"), id="unknown-model-class"),
    pytest.param(dict(binary="rel"), id="relative-binary"),
    pytest.param(dict(model="rel"), id="relative-model"),
    pytest.param(dict(port=True), id="bool-port"),
    pytest.param(dict(port=0), id="port-zero"),
    pytest.param(dict(port=65536), id="port-too-high"),
    pytest.param(dict(port="8080"), id="string-port"),
])
def test_command_refuses_options_paths_and_ports_it_cannot_run(ar, files, over):
    from pathlib import Path
    args = dict(opt="small_gpu", binary=files[0], model=files[1], port=PORT)
    args.update(over)
    binary = Path("llama-server.exe") if args["binary"] == "rel" else args["binary"]
    model = Path("m/model.gguf") if args["model"] == "rel" else args["model"]
    with pytest.raises(ValueError):
        ar.server_command(binary, model, args["port"], option(args["opt"]))


def test_server_env_drops_every_llama_name_in_any_case_adds_the_key_and_leaves_the_input_alone(ar):
    base = {"PATH": "p", "GGML_X": "1", "LLAMA_ARG_HOST": "0.0.0.0", "llama_arg_port": "1", "LLAMA_API_KEY": "old"}
    before = dict(base)
    assert ar.server_env(base, KEY) == {"PATH": "p", "GGML_X": "1", "LLAMA_API_KEY": KEY}
    assert base == before


def test_the_key_never_reaches_argv_and_one_port_and_one_key_are_used_everywhere(ar, files, monkeypatch):
    monkeypatch.setenv("LLAMA_ARG_HOST", "0.0.0.0")
    rig = Rig(ready=(False, True))
    seams = rig.seams()
    del seams["base_env"]
    with ar.run_engine(files[0], files[1], option("small_gpu"), **seams) as handle:
        pass
    argv = list(rig.argv)
    assert not any(handle.key in part for part in argv)
    assert "--api-key" not in argv and "--api-key-file" not in argv
    assert rig.env["LLAMA_API_KEY"] == handle.key == KEY
    assert [name for name in rig.env if name.upper().startswith("LLAMA_") and name != "LLAMA_API_KEY"] == []
    assert argv[argv.index("--host") + 1] == "127.0.0.1"
    assert {argv[argv.index("--port") + 1]} == {str(handle.port)} == {str(PORT)}
    assert handle.port == PORT
    assert set(rig.ports_seen) == {PORT} and len(rig.ports_seen) == 3


def test_the_real_key_is_long_random_header_safe_and_hidden_from_repr_and_str(ar, files):
    from core.ai_engine import LocalEngine
    seen = []
    for _ in range(2):
        rig = Rig()
        with run(ar, rig, files, make_key=ar.new_key) as handle:
            seen.append(handle.key)
            assert re.fullmatch(r"[A-Za-z0-9_-]{16,128}", handle.key) and len(handle.key) >= 43
            assert handle.key not in repr(handle) and handle.key not in str(handle)
            LocalEngine(handle.port, handle.key)
    assert seen[0] != seen[1]


def test_a_start_probes_after_spawn_and_guard_waits_with_the_poll_interval_and_stops_once_after_the_body(ar, files):
    rig = Rig(ready=(False, False, True))
    with run(ar, rig, files, grace_s=7) as handle:
        assert (handle.port, handle.key) == (PORT, KEY)
        assert rig.names().index("spawn") < rig.names().index("guard") < rig.names().index("ready")
        assert "terminate" not in rig.names() and "kill" not in rig.names()
    assert [e for e in rig.log if e[0] == "sleep"] == [("sleep", ar.POLL_S)] * 2
    assert rig.names().count("terminate") == 1
    assert stop_events(rig) == ["terminate", "wait", "guard_close"]
    assert ("wait", 7) in rig.log and "kill" not in rig.names()


@pytest.mark.parametrize("have_binary, have_model, kind", [
    pytest.param(False, True, "binary_missing", id="binary-absent"),
    pytest.param(True, False, "model_missing", id="model-absent"),
    pytest.param(False, False, "binary_missing", id="both-absent-reports-the-binary"),
    pytest.param("dir", True, "binary_missing", id="binary-is-a-directory"),
])
def test_missing_files_fail_before_a_key_a_port_or_a_process_exists(ar, tmp_path, have_binary, have_model, kind):
    binary, model = tmp_path / "bin" / "llama-server.exe", tmp_path / "m" / "model.gguf"
    if have_binary == "dir":
        binary.mkdir(parents=True)
    elif have_binary:
        binary.parent.mkdir()
        binary.touch()
    if have_model:
        model.parent.mkdir()
        model.touch()
    rig = Rig()
    error = failing(ar, rig, (binary, model))
    assert error.kind == kind and error.detail == "" and error.returncode is None
    assert rig.log == []


def test_an_option_without_a_local_engine_is_a_value_error_even_when_the_files_are_absent(ar, tmp_path):
    rig = Rig()
    with pytest.raises(ValueError) as caught:
        with run(ar, rig, (tmp_path / "no-binary", tmp_path / "no-model"), "handoff"):
            pass
    assert not isinstance(caught.value, ar.RunnerError)
    assert "spawn" not in rig.names()


@pytest.mark.parametrize("exc", [FileNotFoundError("gone"), PermissionError("denied")])
def test_a_spawn_that_fails_is_start_failed_with_nothing_to_stop(ar, files, exc):
    rig = Rig(spawn_exc=exc)
    assert failing(ar, rig, files).kind == "start_failed"
    assert not {"guard", "ready", "unkeyed", "terminate", "wait", "kill"} & set(rig.names())


def test_a_guard_that_cannot_be_set_up_stops_the_server_and_never_probes_it(ar, files):
    rig = Rig(guard_exc=OSError("no job"))
    assert failing(ar, rig, files).kind == "start_failed"
    assert "terminate" in rig.names() and "wait" in rig.names()
    assert "ready" not in rig.names()


def test_an_early_exit_reports_the_code_and_a_redacted_bounded_tail_but_keeps_both_out_of_the_message(ar, files):
    lines = [f"line {n}" for n in range(1, 29)] + [f"line 29 token={KEY}", "error: failed to load model"]
    rig = Rig(ready=(False,), polls=(None, 3), stderr=("\n".join(lines) + "\n").encode(), stderr_delay=0.3)
    error = failing(ar, rig, files, ready_timeout_s=10)
    assert error.kind == "exited" and error.returncode == 3
    assert len(error.detail.splitlines()) <= ar.TAIL_LINES
    assert error.detail.endswith("error: failed to load model")
    assert "***" in error.detail and KEY not in error.detail
    for text in (str(error), repr(error)):
        assert KEY not in text and "failed to load model" not in text
    assert "guard_close" in rig.names()


@pytest.mark.parametrize("always_false", [True, False], ids=["never-ready", "ready-after-the-deadline"])
def test_the_ready_deadline_is_strict_and_a_ready_probe_always_wins(ar, files, always_false):
    rig = Rig(ready=(False,) if always_false else (False,) * 5 + (True,))
    if always_false:
        error = failing(ar, rig, files, ready_timeout_s=2)
        assert error.kind == "not_ready"
        assert rig.probes == 6 and rig.names().count("sleep") == 5
        assert "terminate" in rig.names() and "guard_close" in rig.names()
    else:
        with run(ar, rig, files, ready_timeout_s=2) as handle:
            assert handle.port == PORT
        assert rig.probes == 6 and rig.now == 2.5


def test_a_cancel_before_anything_starts_creates_no_key_port_or_process(ar, files):
    rig = Rig(cancel=[True])
    assert failing(ar, rig, files).kind == "cancelled"
    assert rig.log == []


def test_a_cancel_during_readiness_probes_once_then_stops_the_server(ar, files):
    rig = Rig(ready=(False,), cancel=[False, False, True])
    assert failing(ar, rig, files).kind == "cancelled"
    assert rig.probes == 1
    assert "terminate" in rig.names() and "guard_close" in rig.names()


@pytest.mark.parametrize("status", [200, 400, None])
def test_a_server_that_does_not_answer_the_unkeyed_probe_with_401_is_refused_and_stopped(ar, files, status):
    rig = Rig(unkeyed=status)
    assert failing(ar, rig, files).kind == "key_not_enforced"
    assert "terminate" in rig.names() and "guard_close" in rig.names()


def test_a_server_that_answers_the_unkeyed_probe_with_401_is_yielded(ar, files):
    rig = Rig(unkeyed=401)
    with run(ar, rig, files) as handle:
        assert handle.port == PORT
    assert "terminate" in rig.names()


def test_an_exception_in_the_body_propagates_unchanged_after_exactly_one_stop(ar, files):
    from core.ai_engine import EngineError
    rig, original = Rig(), EngineError("server")
    with pytest.raises(EngineError) as caught:
        with run(ar, rig, files):
            raise original
    assert caught.value is original
    assert stop_events(rig) == ["terminate", "wait", "guard_close"]


def test_an_interrupt_during_readiness_propagates_and_the_server_is_stopped(ar, files):
    rig = Rig(ready=(False,), sleep_exc=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        with run(ar, rig, files):
            pass
    assert "terminate" in rig.names() and "guard_close" in rig.names()


def test_a_server_that_ignores_terminate_is_killed_then_waited_on_before_the_guard_closes(ar, files):
    rig = Rig(waits=[subprocess.TimeoutExpired("llama-server", 5)])
    with run(ar, rig, files):
        pass
    assert stop_events(rig) == ["terminate", "wait", "kill", "wait", "guard_close"]
    assert rig.log[rig.names().index("kill") + 1] == ("wait", ar.KILL_WAIT_S)


@pytest.mark.parametrize("proc", [
    pytest.param(dict(terminate_exc=ProcessLookupError("gone")), id="terminate-raises"),
    pytest.param(dict(waits=[subprocess.TimeoutExpired("x", 5), subprocess.TimeoutExpired("x", 5)]),
                 id="both-waits-time-out"),
])
def test_a_stop_that_hits_an_os_error_or_a_timeout_never_masks_the_run_and_still_closes_the_guard(ar, files, proc):
    rig = Rig(**proc)
    with run(ar, rig, files) as handle:
        assert handle.port == PORT
    assert "guard_close" in rig.names()


@pytest.mark.parametrize("polls, early_exit", [
    pytest.param((None,), False, id="after-the-body"),
    pytest.param((None, 3), True, id="after-an-early-exit"),
])
def test_stop_is_bounded_and_leaves_the_stderr_stream_open_while_its_reader_is_still_blocked(
        ar, files, monkeypatch, polls, early_exit):
    monkeypatch.setattr(ar, "DRAIN_JOIN_S", 0.1)
    monkeypatch.setattr(ar, "KILL_WAIT_S", 0.1)
    rig = Rig(ready=(False, True), polls=polls)
    stderr = rig.proc.stderr = StuckStderr(rig.log)
    probe = rig.ready

    def ready_once_the_reader_is_blocked(port):
        deadline = time.monotonic() + 5
        while not stderr.reading and time.monotonic() < deadline:
            time.sleep(0.01)
        return probe(port)

    rig.ready = ready_once_the_reader_is_blocked
    started = time.monotonic()
    try:
        if early_exit:
            assert failing(ar, rig, files, grace_s=0.1).kind == "exited"
        else:
            with run(ar, rig, files, grace_s=0.1):
                pass
        elapsed = time.monotonic() - started
    finally:
        stderr.release.set()
    assert elapsed < 2
    assert all(event[1] == 0 for event in rig.log if event[0] == "stderr_close")


FRAGMENT = 8
LAST_LINE = "error: failed to load model"


def key_fragments(text):
    return [KEY[i:i + FRAGMENT] for i in range(len(KEY) - FRAGMENT + 1) if KEY[i:i + FRAGMENT] in text]


def tail_after_an_early_exit(ar, files, long_line):
    rig = Rig(ready=(False,), polls=(None, 3), stderr=f"{long_line}\n{LAST_LINE}\n".encode())
    return failing(ar, rig, files, ready_timeout_s=10).detail.splitlines()


@pytest.mark.parametrize("offset", [4096 - 60, 4096 - 20, 4096 + 10], ids=["before", "across", "after"])
def test_a_key_anywhere_near_the_read_boundary_of_an_over_long_line_never_shows_and_the_next_line_stays_whole(
        ar, files, offset):
    lines = tail_after_an_early_exit(ar, files, "x" * offset + KEY + "y" * 600)

    assert key_fragments("\n".join(lines)) == []
    assert len(lines) == 2 and lines[0].startswith("x" * 100)
    assert lines[1] == LAST_LINE


# After masking, 4096 characters of repeated keys are shorter than the line cut, so a partial key left at the
# end of the kept piece survives it; these two prefixes leave more than `FRAGMENT` characters of one there.
@pytest.mark.parametrize("prefix", [10, 20])
def test_a_line_of_repeated_keys_that_masking_shrinks_below_the_line_cut_leaves_no_partial_key(ar, files, prefix):
    lines = tail_after_an_early_exit(ar, files, "x" * prefix + KEY * 200)

    assert key_fragments("\n".join(lines)) == []
    assert len(lines) == 2 and lines[0].startswith("x" * prefix + "***")
    assert lines[1] == LAST_LINE
