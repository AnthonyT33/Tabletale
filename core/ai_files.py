"""Where the local AI files live, the pinned downloads, what counts as ready and what is left to fetch."""
import shutil
from dataclasses import dataclass
from pathlib import Path

SERVER_NAME = "llama-server.exe"
MARKER_NAME = "tabletale-files.sha256"
MIB = 1024 * 1024
_BUILD = "b13467"
_ENGINE_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{_BUILD}/"


@dataclass(frozen=True)
class Download:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Catalogue:
    """`engines` maps a device to its zips; `models` maps an option's model class to its file."""
    build: str
    engines: dict
    models: dict
    unpacked_bytes: dict
    spare_bytes: int


def _zip(name, size, sha256):
    return Download(name, _ENGINE_URL + name, size, sha256)


def _model(repo, revision, name, size, sha256):
    return Download(name, f"https://huggingface.co/{repo}/resolve/{revision}/{name}", size, sha256)


PINNED = Catalogue(
    build=_BUILD,
    engines={
        "cuda": (
            _zip(f"llama-{_BUILD}-bin-win-cuda-12.4-x64.zip", 395365346,
                 "996db811458fdbe3b271a92ea04f496b959b655b8b4fac8f9f30b990d9e3b417"),
            _zip("cudart-llama-bin-win-cuda-12.4-x64.zip", 391443627,
                 "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"),
        ),
        "cpu": (
            _zip(f"llama-{_BUILD}-bin-win-cpu-x64.zip", 27690272,
                 "abb2671a6475529131c87182872e660f61e8fa35ca5e2a70eeac3eeb9fe30523"),
        ),
    },
    models={
        "large": _model("Qwen/Qwen3-8B-GGUF", "7c41481f57cb95916b40956ab2f0b139b296d974", "Qwen3-8B-Q4_K_M.gguf",
                        5027783488, "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"),
        "small": _model("Qwen/Qwen3-4B-GGUF", "bc640142c66e1fdd12af0bd68f40445458f3869b", "Qwen3-4B-Q4_K_M.gguf",
                        2497280256, "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"),
    },
    unpacked_bytes={"cuda": 1536 * MIB, "cpu": 256 * MIB},
    spare_bytes=512 * MIB,
)


def local_ai_dir(env, home):
    """The folder for the local AI: under LOCALAPPDATA, which neither roams nor syncs; creates nothing."""
    base = env.get("LOCALAPPDATA")
    base = Path(base) if base and Path(base).is_absolute() else Path(home) / "AppData" / "Local"
    return base / "Tabletale" / "local-ai"


def free_space(folder):
    """Bytes free on the disk that holds `folder`, which need not exist yet."""
    folder = Path(folder)
    existing = next((path for path in (folder, *folder.parents) if path.exists()), folder)
    return shutil.disk_usage(existing).free


def engine_folder(root, device, catalogue=PINNED):
    return Path(root) / "engine" / f"{catalogue.build}-{device}"


def model_file(root, item):
    return Path(root) / "models" / item.name


def part_file(root, item):
    """The partial download of `item`; the hash in the name stops a later pin resuming old bytes."""
    return Path(root) / "download" / f"{item.name}.{item.sha256[:12]}.part"


def _size(path):
    try:
        return path.stat().st_size
    except OSError:
        return None


def held_bytes(root, item):
    """How much of `item` a partial download already has; an over-long one counts as nothing."""
    size = _size(part_file(root, item))
    return size if size is not None and size <= item.size else 0


def engine_ready(root, device, catalogue=PINNED):
    """True once every zip of this device was unpacked: the marker is written last."""
    folder = engine_folder(root, device, catalogue)
    try:
        listed = (folder / MARKER_NAME).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    return listed == [item.sha256 for item in catalogue.engines[device]] and (folder / SERVER_NAME).is_file()


def model_ready(root, item):
    return _size(model_file(root, item)) == item.size


def ready_paths(root, option, catalogue=PINNED):
    """(llama-server, model file) for a local AI option, or None unless both are verified and in place."""
    root = Path(root).absolute()
    item = catalogue.models[option.model_class]
    if not (engine_ready(root, option.device, catalogue) and model_ready(root, item)):
        return None
    return engine_folder(root, option.device, catalogue) / SERVER_NAME, model_file(root, item)


def pending_downloads(root, option, catalogue=PINNED):
    """The files still needed for `option`, engine zips first."""
    zips = () if engine_ready(root, option.device, catalogue) else catalogue.engines[option.device]
    item = catalogue.models[option.model_class]
    return (*zips, *(() if model_ready(root, item) else (item,)))


def download_counts(root, option, catalogue=PINNED):
    """(bytes already on disk, total bytes) over the files still needed."""
    items = pending_downloads(root, option, catalogue)
    return sum(held_bytes(root, item) for item in items), sum(item.size for item in items)


def download_left(root, option, catalogue=PINNED):
    held, total = download_counts(root, option, catalogue)
    return total - held


def space_needed(root, option, catalogue=PINNED):
    """Free bytes a download of `option` needs, including unpacking; 0 when everything is ready."""
    if not pending_downloads(root, option, catalogue):
        return 0
    unpacked = 0 if engine_ready(root, option.device, catalogue) else catalogue.unpacked_bytes[option.device]
    return download_left(root, option, catalogue) + unpacked + catalogue.spare_bytes
