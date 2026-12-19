"""Where the app keeps its data and settings, and the campaign folders inside the data folder."""
import os
from pathlib import Path

from core.legacy_name import LEGACY_NAME, is_legacy_default, move_legacy_folder
from core.settings import load_settings

APP_NAME = "Tabletale"
MAX_NAME_LENGTH = 60
FORBIDDEN_CHARS = set('<>:"/\\|?*')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{n}" for n in range(1, 10)} | {
    f"LPT{n}" for n in range(1, 10)}


class CampaignNameError(ValueError):
    """The campaign name can't be used; the message is a MESSAGES key."""


def project_root():
    """The folder holding `app/`, `core/` and the shipped config and prompt files."""
    return Path(__file__).resolve().parent.parent


def _paths_named(name, env, home):
    appdata = env.get("APPDATA")
    settings = Path(appdata) / name if appdata else home / "AppData" / "Roaming" / name
    return home / "Documents" / name, settings


def app_paths(env, home):
    """(data folder, settings folder); nothing is created."""
    return _paths_named(APP_NAME, env, home)


def legacy_app_paths(env, home):
    """(data folder, settings folder) an install made before the rename used; nothing is created."""
    return _paths_named(LEGACY_NAME, env, home)


def startup_paths(env, home, rename=os.rename):
    """(default data folder, settings folder) to use, moving an old install's folders to the new names.

    The data folder is moved only when the saved data root is unset or the old default; a root the
    user chose elsewhere is honoured and the old default folder is left alone.
    """
    default_root, settings_dir = app_paths(env, home)
    legacy_root, legacy_settings = legacy_app_paths(env, home)
    settings_dir = move_legacy_folder(legacy_settings, settings_dir, rename)
    saved = load_settings(settings_dir)["data_root"]
    if not saved or is_legacy_default(saved, default_root):
        default_root = move_legacy_folder(legacy_root, default_root, rename)
    return default_root, settings_dir


def list_campaigns(data_root):
    """Visible campaign folder names, sorted ignoring case; an unreadable root has none."""
    try:
        names = [p.name for p in Path(data_root).iterdir() if p.is_dir() and not p.name.startswith(".")]
    except OSError:
        return []
    return sorted(names, key=str.casefold)


def check_campaign_name(name):
    """The trimmed campaign name, or a CampaignNameError saying why it can't be used."""
    name = name.strip()
    if not name:
        raise CampaignNameError("campaign_empty")
    if len(name) > MAX_NAME_LENGTH:
        raise CampaignNameError("campaign_long")
    if (any(c in FORBIDDEN_CHARS or ord(c) < 32 for c in name)
            or name.startswith(".") or name.endswith(".")
            or name.split(".", 1)[0].upper() in RESERVED_NAMES):
        raise CampaignNameError("campaign_invalid")
    return name


def create_campaign(data_root, name):
    """The campaign folder for `name`, created if new; an existing one matching in any case is reused."""
    name = check_campaign_name(name)
    for existing in list_campaigns(data_root):
        if existing.casefold() == name.casefold():
            return Path(data_root) / existing
    folder = Path(data_root) / name
    folder.mkdir(parents=True)
    return folder


def pick_campaign(names, selected, created, same_root):
    """The campaign to select after a setup run: the one it saved, the kept one, the only one, or none."""
    if created in names:
        return created
    if same_root and selected in names:
        return selected
    return names[0] if len(names) == 1 else None
