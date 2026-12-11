"""Config file lookup."""
import tomllib
from pathlib import Path


def config_path(app_dir):
    """Your own settings go in config.local.toml (git-ignored); config.toml is the shipped default."""
    app_dir = Path(app_dir)
    local = app_dir / "config.local.toml"
    return local if local.exists() else app_dir / "config.toml"


def read_config(app_dir):
    """The one config file that applies. The local file replaces the default; they are not merged."""
    with open(config_path(app_dir), "rb") as f:
        return tomllib.load(f)
