"""The local engine runner's real parts: health probes, the stderr tail, the spawn call, the job guard and a fake server."""
import contextlib
import io
import json
import socket
import subprocess
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
KEY = "k3y-0123456789abcdefghijklmnopqrstuvwxyz-ABCDEF"
WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="job objects exist only on Windows")


@pytest.fixture
def ar():
    from core import ai_runner
    return ai_runner


class Local:
    """A loopback HTTP server answering every request with one scripted reply and recording what it was sent."""

    def __init__(self, status=200, body=b"", headers=()):
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                outer.requests.append(SimpleNamespace(command=self.command, path=self.path,
                                                      headers={k.lower(): v for k, v in self.headers.items()}))
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


def closed_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextlib.contextmanager
def silent_listener():
    """A socket that completes connections in the OS backlog and never answers, like a hung server."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    try:
        yield sock
    finally:
        sock.close()


@pytest.mark.parametrize("scenario, expected", [
    pytest.param("ok", True, id="status-ok"),
    pytest.param("503", False, id="loading-503"),
    pytest.param("not-json", False, id="not-json"),
    pytest.param("loading", False, id="status-loading"),
    pytest.param("json-list", False, id="json-not-an-object"),
    pytest.param("closed", False, id="closed-port"),
    pytest.param("hang", False, id="never-answers"),
    pytest.param("redirect", False, id="redirect-not-followed"),
])
def test_ready_is_true_only_for_a_200_with_status_ok_and_never_raises_or_follows_a_redirect(
        ar, monkeypatch, scenario, expected):
    plain = {"ok": (200, json.dumps({"status": "ok"}).encode()), "503": (503, b'{"error": "loading"}'),
             "not-json": (200, b"not json"), "loading": (200, json.dumps({"status": "loading"}).encode()),
             "json-list": (200, json.dumps([{"status": "ok"}]).encode())}
    with contextlib.ExitStack() as stack:
        other = None
        if scenario in plain:
            server = stack.enter_context(Local(*plain[scenario]))
            port = server.port
        elif scenario == "redirect":
            other = stack.enter_context(Local(200, json.dumps({"status": "ok"}).encode()))
            server = stack.enter_context(Local(302, b"", [("Location", f"http://127.0.0.1:{other.port}/health")]))
            port = server.port
        elif scenario == "hang":
            monkeypatch.setattr(ar, "HEALTH_TIMEOUT_S", 0.3)
            port = stack.enter_context(silent_listener()).getsockname()[1]
        else:
            port = closed_port()
        started = time.monotonic()
        result = ar.HealthClient().ready(port)
        assert time.monotonic() - started < 3
    assert result is expected
    if scenario == "ok":
        assert [(r.command, r.path) for r in server.requests] == [("GET", "/health")]
    if other is not None:
        assert other.requests == []


@pytest.mark.parametrize("status", [401, 200, "closed"])
def test_unkeyed_status_posts_without_a_key_and_reports_the_status_or_none(ar, status):
    if status == "closed":
        assert ar.HealthClient().unkeyed_status(closed_port()) is None
        return
    with Local(status, b"{}") as server:
        assert ar.HealthClient().unkeyed_status(server.port) == status
    (request,) = server.requests
    assert (request.command, request.path) == ("POST", "/v1/chat/completions")
    assert "authorization" not in request.headers


def test_health_probes_ignore_the_proxy_environment(ar, monkeypatch):
    with silent_listener() as dead:
        dead.settimeout(0.5)
        for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{dead.getsockname()[1]}")
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)
        with Local(200, json.dumps({"status": "ok"}).encode()) as server:
            assert ar.HealthClient().ready(server.port) is True
        with pytest.raises(TimeoutError):
            dead.accept()


class GatedBytes(io.BytesIO):
    """A stream that blocks every read until released, so the reader thread can be inspected while alive."""

    def __init__(self, data):
        super().__init__(data)
        self.gate = threading.Event()

    def _wait(self):
        assert self.gate.wait(10)

    def read(self, *args):
        self._wait()
        return super().read(*args)

    def read1(self, *args):
        self._wait()
        return super().read1(*args)

    def readline(self, *args):
        self._wait()
        return super().readline(*args)

    def readinto(self, buffer):
        self._wait()
        return super().readinto(buffer)

    def __iter__(self):
        return self

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line


@pytest.mark.parametrize("data, secret, check", [
    pytest.param("\n".join(f"line {n}" for n in range(1, 1001)).encode() + b"\n", "SECRET",
                 lambda text, ar: text == "\n".join(f"line {n}" for n in range(1001 - ar.TAIL_LINES, 1001)),
                 id="keeps-only-the-last-lines"),
    pytest.param(b"a" * 1_000_000 + b"\nlast\n", "SECRET",
                 lambda text, ar: text.split("\n")[-1] == "last"
                 and all(len(line) <= ar.TAIL_LINE_CHARS for line in text.split("\n"))
                 and len(text.split("\n")) == ar.TAIL_LINES,
                 id="a-huge-line-is-bounded-and-the-reader-finishes"),
    pytest.param(b"ok \xff\xfe bad\n", "SECRET", lambda text, ar: text == "ok \ufffd\ufffd bad",
                 id="invalid-utf8-is-replaced"),
    pytest.param(b"a SECRET b SECRET c\n", "SECRET", lambda text, ar: text == "a *** b *** c",
                 id="the-secret-is-masked"),
    pytest.param(b"x" * 290 + KEY.encode() + b"y" * 50 + b"\n", KEY,
                 lambda text, ar: text == "x" * 290 + "***" + "y" * 7 and KEY[:6] not in text,
                 id="a-secret-straddling-the-length-cut-is-masked-before-the-cut"),
])
def test_tail_reader_keeps_a_bounded_redacted_tail_on_a_daemon_thread(ar, data, secret, check):
    stream = GatedBytes(data)
    before = set(threading.enumerate())
    reader = ar.TailReader(stream, secret)
    started = set(threading.enumerate()) - before
    stream.gate.set()
    reader.join(5)
    assert started and all(thread.daemon for thread in started)
    assert check(reader.text(), ar)


def test_pick_port_gives_a_port_that_can_be_bound_straight_away(ar):
    port = ar.pick_port()
    assert isinstance(port, int) and 1 <= port <= 65535
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))


@pytest.mark.parametrize("platform, flags", [("win32", 0x08000000), ("linux", 0)])
def test_popen_spawn_pipes_stderr_only_and_hides_the_window_on_windows(ar, monkeypatch, platform, flags):
    calls = []
    launched = object()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: calls.append((a, kw)) or launched)
    monkeypatch.setattr(sys, "platform", platform)
    env = {"LLAMA_API_KEY": KEY}
    assert ar.popen_spawn(("llama-server", "--port", "1"), env) is launched
    (args, kwargs), = calls
    assert args[0] == ["llama-server", "--port", "1"] and isinstance(args[0], list)
    assert kwargs["creationflags"] == flags
    assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.PIPE
    assert kwargs["env"] == env
    assert not kwargs.get("shell")


def test_default_guard_off_windows_touches_nothing(ar, monkeypatch):
    from unittest.mock import MagicMock
    monkeypatch.setattr(sys, "platform", "linux")
    proc = MagicMock()
    guard = ar.default_guard(proc)
    guard.close()
    assert proc.mock_calls == []


@WINDOWS_ONLY
def test_default_guard_on_windows_ends_the_child_when_it_closes(ar):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        guard = ar.default_guard(child)
        assert child.poll() is None
        guard.close()
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


FAKE_SERVER = textwrap.dedent('''
    import json, os, sys, threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1])
    key = os.environ["LLAMA_API_KEY"]
    noise = ("x" * 1023 + "\\n") * 256
    sys.stderr.write(noise)
    sys.stderr.flush()
    health_calls = [0]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            health_calls[0] += 1
            ok = health_calls[0] > 2
            body = json.dumps({"status": "ok"} if ok else {"error": "loading"}).encode()
            self.send_response(200 if ok else 503)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("Authorization") != "Bearer " + key:
                self.send_response(401)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            sys.stderr.write(noise)
            sys.stderr.flush()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            delta = {"choices": [{"delta": {"content": "{}"}, "finish_reason": None}]}
            for line in ("data: " + json.dumps(delta), "", "data: [DONE]", ""):
                self.wfile.write((line + "\\n").encode())
                self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.serve_forever()
''')

OPTION_ARGS = ("small_cpu", "small", "cpu", "ai_opt_small_cpu", {})


@pytest.fixture
def fake_server(tmp_path):
    script = tmp_path / "fake_server.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    binary, model = tmp_path / "llama-server.exe", tmp_path / "model.gguf"
    binary.touch()
    model.touch()
    return script, binary, model


def test_a_full_run_against_a_server_that_floods_stderr_serves_one_completion_then_stops_it(ar, fake_server):
    from core.ai_engine import LocalEngine
    from core.hardware import AiOption
    script, binary, model = fake_server
    launched = []

    def spawn(argv, env):
        launched.append(ar.popen_spawn([sys.executable, str(script), *argv[1:]], env))
        return launched[-1]

    with ar.run_engine(binary, model, AiOption(*OPTION_ARGS), spawn=spawn, ready_timeout_s=20) as handle:
        completion = LocalEngine(handle.port, handle.key, stall_s=5).complete("s", "u", {})
    assert completion.text == "{}"
    assert launched[0].poll() is not None


def test_a_server_that_exits_at_once_is_reported_with_its_code_and_last_stderr_line(ar, fake_server, tmp_path):
    from core.hardware import AiOption
    _, binary, model = fake_server
    boom = tmp_path / "boom.py"
    boom.write_text("import sys\nsys.stderr.write('error: boom\\n')\nsys.exit(3)\n", encoding="utf-8")

    def spawn(argv, env):
        return ar.popen_spawn([sys.executable, str(boom)], env)

    with pytest.raises(ar.RunnerError) as caught:
        with ar.run_engine(binary, model, AiOption(*OPTION_ARGS), spawn=spawn, ready_timeout_s=20):
            pytest.fail("the body must not run")
    assert caught.value.kind == "exited" and caught.value.returncode == 3
    assert caught.value.detail.endswith("error: boom")


GRANDCHILD_HOLDER = textwrap.dedent('''
    import subprocess, sys, time
    grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    open(sys.argv[1], "w").write(str(grandchild.pid))
    time.sleep(120)
''')


def test_stop_returns_in_bounded_time_when_a_grandchild_still_holds_the_stderr_pipe(ar, fake_server, tmp_path,
                                                                                    monkeypatch):
    from core.hardware import AiOption
    _, binary, model = fake_server
    holder, pidfile = tmp_path / "holder.py", tmp_path / "grandchild.pid"
    holder.write_text(GRANDCHILD_HOLDER, encoding="utf-8")
    monkeypatch.setattr(ar, "DRAIN_JOIN_S", 0.2)
    monkeypatch.setattr(ar, "KILL_WAIT_S", 0.5)
    launched, outcome = [], {}

    def spawn(argv, env):
        launched.append(ar.popen_spawn([sys.executable, str(holder), str(pidfile)], env))
        return launched[-1]

    health = SimpleNamespace(ready=lambda port: pidfile.exists() and pidfile.read_text().isdigit(),
                             unkeyed_status=lambda port: 401)

    def unguarded(proc):
        return SimpleNamespace(close=lambda: None)

    def worker():
        try:
            with ar.run_engine(binary, model, AiOption(*OPTION_ARGS), spawn=spawn, health=health,
                               guard=unguarded, ready_timeout_s=30, grace_s=0.5):
                outcome["started"] = time.monotonic()
        except BaseException as exc:
            outcome["error"] = exc
        outcome["ended"] = time.monotonic()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        thread.join(10)
        assert "ended" in outcome, "stop hung on the stderr pipe the grandchild still holds"
        assert "error" not in outcome, outcome.get("error")
        assert outcome["ended"] - outcome["started"] < 4
    finally:
        if pidfile.exists() and pidfile.read_text().isdigit():
            subprocess.run(["taskkill", "/F", "/PID", pidfile.read_text()], capture_output=True) \
                if sys.platform == "win32" else subprocess.run(["kill", "-9", pidfile.read_text()],
                                                               capture_output=True)
        for child in launched:
            if child.poll() is None:
                child.kill()
            child.wait()
        thread.join(10)


PARENT = textwrap.dedent('''
    import sys, time
    from pathlib import Path
    from core.ai_runner import popen_spawn, run_engine
    from core.hardware import AiOption

    script, binary, model = sys.argv[1:4]
    launched = []

    def spawn(argv, env):
        launched.append(popen_spawn([sys.executable, script, *argv[1:]], env))
        return launched[-1]

    option = AiOption("small_cpu", "small", "cpu", "ai_opt_small_cpu", {})
    with run_engine(Path(binary), Path(model), option, spawn=spawn, ready_timeout_s=30):
        print(launched[0].pid, flush=True)
        time.sleep(120)
''')


@WINDOWS_ONLY
def test_killing_the_app_hard_takes_the_server_down_with_it(fake_server, tmp_path):
    import ctypes
    script, binary, model = fake_server
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    synchronize, terminate, wait_timeout = 0x00100000, 0x0001, 0x102
    parent = subprocess.Popen([sys.executable, "-c", PARENT, str(script), str(binary), str(model)],
                              cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    handle = None
    pid = None
    try:
        got = []
        reader = threading.Thread(target=lambda: got.append(parent.stdout.readline()), daemon=True)
        reader.start()
        reader.join(40)
        assert got and got[0].strip().isdigit(), "the parent never reported the server pid"
        pid = int(got[0])
        handle = kernel.OpenProcess(synchronize | terminate, False, pid)
        assert handle
        assert kernel.WaitForSingleObject(handle, 0) == wait_timeout
        parent.kill()
        parent.wait(timeout=10)
        assert kernel.WaitForSingleObject(handle, 5000) == 0
    finally:
        if parent.poll() is None:
            parent.kill()
        if handle:
            if kernel.WaitForSingleObject(handle, 0) == wait_timeout:
                kernel.TerminateProcess(ctypes.c_void_p(handle), 1)
            kernel.CloseHandle(ctypes.c_void_p(handle))
