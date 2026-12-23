"""A small local-AI catalogue with real zips, a ranged-download client, write interception and a view-model rig."""
import builtins
import hashlib
import io
import os
import random
import zipfile
from pathlib import Path

from import_start_fakes import ManualSubmit

CHUNK = 1024
MB = 1024 * 1024
GB = 1024 * MB
BUILD = "b7"
ENGINE, CUDART, CPU_ENGINE = "engine-cuda.zip", "cudart.zip", "engine-cpu.zip"
MODEL = "Qwen3-4B-Q4_K_M.gguf"
LARGE = "Qwen3-8B-Q4_K_M.gguf"
MARKER = "tabletale-files.sha256"
SERVER = "llama-server.exe"
UNPACKED = {"cuda": 5 * MB, "cpu": 2 * MB}
SPARE = MB
GPU_NAME = "NVIDIA GeForce GTX 1060 6GB"
LOTS = 10**12
KINDS = {"large_gpu": ("large", "cuda"), "small_gpu": ("small", "cuda"), "small_cpu": ("small", "cpu")}


def option(kind):
    from core.hardware import AiOption
    model_class, device = KINDS[kind]
    return AiOption(kind, model_class, device, f"ai_opt_{kind}", {})


def value_or_raise(value):
    if isinstance(value, Exception):
        raise value
    return value


def blob(seed, size):
    return random.Random(seed).randbytes(size)


def zip_bytes(*members):
    """A stored zip of (name, data); names are kept exactly, so a test can plant an unsafe one."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members:
            info = zipfile.ZipInfo("placeholder")
            info.filename = name  # the constructor would turn a backslash into "/" on Windows
            archive.writestr(info, data)
    return buffer.getvalue()


MEMBERS = {
    ENGINE: ((SERVER, blob(1, 3000)), ("ggml-cuda.dll", blob(2, 2000))),
    CUDART: (("cudart64_12.dll", blob(3, 3000)),),
    CPU_ENGINE: ((SERVER, blob(4, 1500)), ("ggml-cpu.dll", blob(5, 500))),
}


class Files:
    """The bytes behind each download and the catalogue that pins them."""

    def __init__(self, *, engine=None, cudart=None, model=None):
        self.data = {ENGINE: engine or zip_bytes(*MEMBERS[ENGINE]),
                     CUDART: cudart or zip_bytes(*MEMBERS[CUDART]),
                     CPU_ENGINE: zip_bytes(*MEMBERS[CPU_ENGINE]),
                     MODEL: model or blob(6, 40 * 1024 + 100),
                     LARGE: blob(10, 70 * 1024 + 300)}

    def url(self, name):
        return f"https://example.invalid/{BUILD}/{name}"

    def sha(self, name):
        return hashlib.sha256(self.data[name]).hexdigest()

    def size(self, *names):
        return sum(len(self.data[name]) for name in names)

    @property
    def catalogue(self):
        from core.ai_files import Catalogue, Download

        def item(name):
            return Download(name, self.url(name), len(self.data[name]), self.sha(name))

        return Catalogue(build=BUILD, engines={"cuda": (item(ENGINE), item(CUDART)), "cpu": (item(CPU_ENGINE),)},
                         models={"large": item(LARGE), "small": item(MODEL)}, unpacked_bytes=dict(UNPACKED),
                         spare_bytes=SPARE)


class RangeClient:
    """`stream_from(url, start)` over `Files`; `requests` logs (file name, start), `handed` counts bytes yielded.

    `cut[name]` ends that stream after its first chunk, raising the value when it is an exception and
    simply ending when it is None. `error` is raised by every request. `restart` ignores the start.
    """

    def __init__(self, files, *, restart=False):
        self.names = {files.url(name): name for name in files.data}
        self.bodies = dict(files.data)
        self.restart = restart
        self.requests = []
        self.handed = 0
        self.cut = {}
        self.error = None
        self.after_chunk = None

    def stream_from(self, url, start):
        name = self.names[url]
        self.requests.append((name, start))
        if self.error is not None:
            raise self.error
        used = 0 if self.restart else start
        return self._chunks(name, self.bodies[name][used:]), used

    def _chunks(self, name, body):
        for offset in range(0, len(body), CHUNK):
            piece = body[offset:offset + CHUNK]
            self.handed += len(piece)
            yield piece
            if self.after_chunk is not None:
                self.after_chunk(name)
            if name in self.cut:
                if self.cut[name] is not None:
                    raise self.cut[name]
                return


def engine_dir(root, device):
    return Path(root) / "engine" / f"{BUILD}-{device}"


def model_path(root, name=MODEL):
    return Path(root) / "models" / name


def part_path(root, files, name):
    return Path(root) / "download" / f"{name}.{files.sha(name)[:12]}.part"


def write_part(root, files, name, data):
    path = part_path(root, files, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def fetch(root, kind, files, client=None, *, progress=None, cancelled=lambda: False, free_bytes=lambda root: LOTS):
    from core.ai_download import fetch_local_ai
    return fetch_local_ai(root, option(kind), client if client is not None else RangeClient(files),
                          progress or (lambda stage, received, total: None), cancelled, free_bytes,
                          catalogue=files.catalogue)


def on_write(monkeypatch, prefix, action):
    """Run `action()` whenever a file whose name starts with `prefix` is opened for writing."""
    real = io.open

    def opening(file, mode="r", *args, **kwargs):
        if (set(mode) & set("wxa") and isinstance(file, (str, os.PathLike))
                and os.path.basename(os.fspath(file)).startswith(prefix)):
            action()
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opening)
    monkeypatch.setattr(io, "open", opening)


class LocalAiRig:
    """A LocalAiViewModel over a tmp root; the hardware, free space and platform are plain attributes."""

    def __init__(self, tmp_path, *, gpu="6gb", cores=8, ram=16301, free=3 * GB, platform="win32"):
        from app.local_ai_vm import LocalAiViewModel
        from core.hardware import GpuInfo
        self.root = Path(tmp_path) / "ai"
        self.files = Files()
        self.client = RangeClient(self.files)
        self.submit = ManualSubmit()
        self.errors = []
        self.traces = []
        cards = {"6gb": GpuInfo(GPU_NAME, (6, 1), 6144), "8gb": GpuInfo(GPU_NAME, (8, 6), 8188)}
        self.gpu = cards.get(gpu, gpu) if isinstance(gpu, str) else gpu
        self.cores, self.ram, self.free = cores, ram, free
        self.vm = LocalAiViewModel(
            self.root, client=self.client, submit=self.submit, probe_gpu=lambda: value_or_raise(self.gpu),
            cpu_count=lambda: value_or_raise(self.cores), probe_ram_mb=lambda: value_or_raise(self.ram),
            free_bytes=lambda root: value_or_raise(self.free), platform=platform, on_error=self._on_error,
            catalogue=self.files.catalogue)

    def _on_error(self, area, kind, exit_code=None, trace=()):
        self.errors.append((area, kind))
        self.traces.append(list(trace))

    def run(self, index=-1):
        """Finish one submitted job, then read the state as the UI would."""
        self.submit.complete(index)
        return self.vm.state()

    def opened(self):
        assert self.vm.open(True) is True
        return self.run()
