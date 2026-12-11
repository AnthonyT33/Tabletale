"""Shared helpers: config, crash-safe file writes, model loading."""
import json
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Windows can't use Hugging Face's symlinked cache; it falls back to copies, which is fine.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

TARGET_SR = 16000  # Whisper and pyannote both work at 16 kHz mono
MANIFEST = "manifest.json"


def config_path():
    """Your own settings go in config.local.toml (git-ignored); config.toml is the shipped default."""
    local = ROOT / "config.local.toml"
    return local if local.exists() else ROOT / "config.toml"


def load_config():
    with open(config_path(), "rb") as f:
        cfg = tomllib.load(f)
    token = cfg.get("final", {}).get("hf_token")
    if token:
        os.environ.setdefault("HF_TOKEN", token)  # all Hugging Face downloads use it
    return cfg


def atomic_write_json(path, data):
    """Write JSON so the file is either the old version or the new one, never half-written."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_text(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def append_lines(path, lines):
    """Append lines and force them to disk before returning."""
    if not lines:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())


def fmt_ts(seconds):
    s = int(max(0, seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def load_whisper(model_name, device, compute_type):
    # On Windows, importing torch first puts its CUDA/cuDNN DLLs on the search path,
    # which faster-whisper (CTranslate2) needs to find cublas64_12.dll / cudnn64_9.dll.
    try:
        import torch  # noqa: F401
    except ImportError:
        pass
    from faster_whisper import WhisperModel
    return WhisperModel(model_name, device=device, compute_type=compute_type)
