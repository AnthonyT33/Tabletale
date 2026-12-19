"""Shared helpers: config and crash-safe file writes."""
import os
from pathlib import Path

from core.config import config_path as _config_path, read_config
from core.engines import load_whisper  # noqa: F401  (re-exported for live.py)
from core.fileio import atomic_write_json, atomic_write_text  # noqa: F401  (re-exported)
from core.handoff import fmt_ts  # noqa: F401  (re-exported for live.py)
from core.session import MANIFEST, TARGET_SR  # noqa: F401  (re-exported)

ROOT = Path(__file__).resolve().parent
# Windows can't use Hugging Face's symlinked cache; it falls back to copies, which is fine.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def config_path():
    return _config_path(ROOT)


def load_config():
    cfg = read_config(ROOT)
    token = cfg.get("final", {}).get("hf_token")
    if token:
        os.environ.setdefault("HF_TOKEN", token)  # all Hugging Face downloads use it
    return cfg


def append_lines(path, lines):
    """Append lines and force them to disk before returning."""
    if not lines:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())
