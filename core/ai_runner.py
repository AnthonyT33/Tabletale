"""Starts a local llama-server for one run on loopback with a one-time key, and always stops it."""
import contextlib
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from core.ai_engine import LOOPBACK, _NoRedirect

# Provisional values, tuned on a real desktop run.
CTX_TOKENS = 12288
GPU_LAYERS_ALL = 999
READY_TIMEOUT_S = 300
POLL_S = 0.5
HEALTH_TIMEOUT_S = 2
GRACE_S = 5
KILL_WAIT_S = 5
DRAIN_JOIN_S = 2
TAIL_LINES = 20
TAIL_LINE_CHARS = 300
KEY_ENV = "LLAMA_API_KEY"
KEY_BYTES = 32
CREATE_NO_WINDOW = 0x08000000

_READ_CHUNK = 4096
_HEALTH_BODY_BYTES = 4096
_DEVICES = ("cuda", "cpu")
_MODEL_CLASSES = ("small", "large")
_MESSAGES = {
    "binary_missing": "The local AI program is missing. Reinstall it from the setup screen, then retry.",
    "model_missing": "The local AI model file is missing. Download it again from the setup screen, then retry.",
    "start_failed": "The local AI could not be started. Close other heavy programs and retry.",
    "exited": "The local AI stopped right after starting. Try again, or pick a smaller model.",
    "not_ready": "The local AI took too long to get ready. Try again, or pick a smaller model.",
    "key_not_enforced": "The local AI did not accept its safety key, so it was not used. Update it and retry.",
    "cancelled": "Stopped at your request.",
}


class RunnerError(Exception):
    """The server could not be started; `kind` names why, `str(e)` is a fixed sentence and `detail` the redacted stderr tail."""

    def __init__(self, kind, detail="", returncode=None):
        super().__init__(_MESSAGES[kind])
        self.kind = kind
        self.detail = detail
        self.returncode = returncode


@dataclass(frozen=True)
class EngineHandle:
    port: int
    key: str = field(repr=False)


def server_command(binary, model, port, option):
    """The exact llama-server command line; it never holds the key."""
    if not Path(binary).is_absolute() or not Path(model).is_absolute():
        raise ValueError("the server and model paths must be absolute")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError("the port must be a whole number from 1 to 65535")
    if option.device not in _DEVICES or option.model_class not in _MODEL_CLASSES:
        raise ValueError("this option has no local engine")
    layers = GPU_LAYERS_ALL if option.device == "cuda" else 0
    return (str(binary), "--model", str(model), "--host", LOOPBACK, "--port", str(port),
            "--ctx-size", str(CTX_TOKENS), "--n-gpu-layers", str(layers), "--parallel", "1", "--jinja", "--no-webui",
            # The server's prompt cache otherwise holds up to 8 GiB of system RAM.
            "--cache-ram", "0")


def server_env(base, key):
    """A copy of `base` with every LLAMA_* name removed and the key added."""
    env = {name: value for name, value in base.items() if not name.upper().startswith("LLAMA_")}
    env[KEY_ENV] = key
    return env


def new_key():
    return secrets.token_urlsafe(KEY_BYTES)


def pick_port():
    with socket.socket(socket.AF_INET) as probe:
        probe.bind((LOOPBACK, 0))
        return probe.getsockname()[1]


def popen_spawn(argv, env):
    return subprocess.Popen(list(argv), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, close_fds=True,
                            creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)


class HealthClient:
    """Probes the server on loopback with no proxy and no redirects."""

    def __init__(self):
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

    def ready(self, port):
        """True only for a 200 reply whose JSON object says status ok; never raises."""
        try:
            with self._opener.open(f"http://{LOOPBACK}:{port}/health", timeout=HEALTH_TIMEOUT_S) as response:
                if response.status != 200:
                    return False
                body = json.loads(response.read(_HEALTH_BODY_BYTES))
        except (OSError, http.client.HTTPException, ValueError):
            return False
        return isinstance(body, dict) and body.get("status") == "ok"

    def unkeyed_status(self, port):
        """The HTTP status of a request sent without a key, or None when the server cannot be reached."""
        request = urllib.request.Request(f"http://{LOOPBACK}:{port}/v1/chat/completions", data=b"{}",
                                         headers={"Content-Type": "application/json"}, method="POST")
        try:
            with self._opener.open(request, timeout=HEALTH_TIMEOUT_S) as response:
                return response.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code
        except (OSError, http.client.HTTPException, ValueError):
            return None


class TailReader:
    """Drains a child's stderr on a daemon thread, keeping the last few lines with the secret masked."""

    def __init__(self, stream, secret):
        self._stream = stream
        self._secret = secret
        self._lines = deque(maxlen=TAIL_LINES)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        skipping = False
        try:
            while True:
                raw = self._stream.readline(_READ_CHUNK)
                if not raw:
                    return
                whole = raw.endswith(b"\n")
                if not skipping:
                    self._lines.append(self._masked(raw.decode("utf-8", errors="replace"), whole))
                skipping = not whole
        except (OSError, ValueError):
            return

    def _masked(self, text, whole):
        if self._secret:
            text = text.replace(self._secret, "***")
            # A line cut at the read limit can end partway through the secret.
            if not whole:
                for size in range(len(self._secret) - 1, 0, -1):
                    if text.endswith(self._secret[:size]):
                        text = text[:-size] + "***"
                        break
        return text.rstrip()[:TAIL_LINE_CHARS]

    def join(self, timeout):
        self._thread.join(timeout)

    def is_alive(self):
        return self._thread.is_alive()

    def text(self):
        return "\n".join(self._lines)


class JobGuard:
    """A Windows job object that ends the server when this process closes the job, even if it is killed."""

    def __init__(self, proc):
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BasicLimits), ("IoInfo", IoCounters),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel = kernel
        self._job = kernel.CreateJobObjectW(None, None)
        if not self._job:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            limits = ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel.SetInformationJobObject(self._job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            process = kernel.OpenProcess(0x0100 | 0x0001, False, proc.pid)  # SET_QUOTA | TERMINATE
            if not process:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                if not kernel.AssignProcessToJobObject(self._job, process):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                kernel.CloseHandle(process)
        except OSError:
            self.close()
            raise

    def close(self):
        job, self._job = self._job, None
        if job:
            self._kernel.CloseHandle(job)


class _NoGuard:
    def close(self):
        pass


def default_guard(proc):
    return JobGuard(proc) if sys.platform == "win32" else _NoGuard()


def _stop(proc, guard_handle, tail, grace_s):
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(grace_s)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(KILL_WAIT_S)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if guard_handle is not None:
        with contextlib.suppress(OSError):
            guard_handle.close()
    if tail is not None:
        tail.join(DRAIN_JOIN_S)
    if tail is None or not tail.is_alive():
        # close() blocks behind a blocked read, so a reader still holding the pipe is left to its daemon thread
        with contextlib.suppress(OSError, ValueError):
            proc.stderr.close()


@contextlib.contextmanager
def run_engine(binary, model, option, *, should_cancel=lambda: False, spawn=popen_spawn, guard=default_guard,
               pick_port=pick_port, health=None, make_key=new_key, base_env=None, clock=time.monotonic,
               sleep=time.sleep, ready_timeout_s=READY_TIMEOUT_S, grace_s=GRACE_S):
    """Yield an `EngineHandle` for a running, keyed server and stop it on every exit.

    The caller frees the speech models first and runs one engine at a time.
    """
    server_command(binary, model, 1, option)
    if not Path(binary).is_file():
        raise RunnerError("binary_missing")
    if not Path(model).is_file():
        raise RunnerError("model_missing")
    if should_cancel():
        raise RunnerError("cancelled")
    key = make_key()
    if health is None:
        health = HealthClient()
    try:
        port = pick_port()
    except OSError as e:
        raise RunnerError("start_failed") from e
    argv = server_command(binary, model, port, option)
    env = server_env(os.environ if base_env is None else base_env, key)
    try:
        proc = spawn(argv, env)
    except OSError as e:
        raise RunnerError("start_failed") from e
    tail = None
    guard_handle = None
    try:
        tail = TailReader(proc.stderr, key)
        start = clock()
        try:
            guard_handle = guard(proc)
        except OSError as e:
            raise RunnerError("start_failed", tail.text()) from e
        while True:
            if should_cancel():
                raise RunnerError("cancelled", tail.text())
            code = proc.poll()
            if code is not None:
                tail.join(DRAIN_JOIN_S)
                raise RunnerError("exited", tail.text(), code)
            if health.ready(port):
                break
            if clock() - start > ready_timeout_s:
                raise RunnerError("not_ready", tail.text())
            sleep(POLL_S)
        if health.unkeyed_status(port) != 401:
            raise RunnerError("key_not_enforced", tail.text())
        yield EngineHandle(port, key)
    finally:
        _stop(proc, guard_handle, tail, grace_s)
