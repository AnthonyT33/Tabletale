"""An old (pre-rename) install laid out under tmp_path, and the rename seam spy used to run it.

Old and new folder names are spelled out here, not read from the code under test, so a wrong
`legacy_app_paths` or `app_paths` cannot hide behind a fixture that borrows its answer.
"""
import json
import os
from pathlib import Path

OLD = "DnD Transcriber"
NEW = "Tabletale"
SESSION_AUDIO = b"\x00\x01FLAC-bytes\xff" * 7


class RenameSpy:
    """Records every rename call; a source listed in `fail` raises `error` instead of moving."""

    def __init__(self, fail=(), error=PermissionError("in use")):
        self.fail = {Path(p) for p in fail}
        self.error = error
        self.calls = []

    def __call__(self, old, new):
        self.calls.append((Path(old), Path(new)))
        if Path(old) in self.fail:
            raise self.error
        os.rename(old, new)


class Install:
    """Paths for one fake machine: `env` and `home` to inject, old and new folders as literals."""

    def __init__(self, tmp_path, appdata="set"):
        self.tmp = Path(tmp_path)
        self.home = self.tmp / "home"
        roaming = self.tmp / "Roaming"
        if appdata == "set":
            self.env = {"APPDATA": str(roaming)}
        elif appdata == "empty":
            self.env = {"APPDATA": ""}
            roaming = self.home / "AppData" / "Roaming"
        else:
            self.env = {}
            roaming = self.home / "AppData" / "Roaming"
        self.old_data = self.home / "Documents" / OLD
        self.new_data = self.home / "Documents" / NEW
        self.old_settings = roaming / OLD
        self.new_settings = roaming / NEW

    def write_settings(self, folder, data_root=None, wizard_done=None, extra=None):
        from core.wizard import STEPS
        folder.mkdir(parents=True, exist_ok=True)
        content = {"wizard_done": list(STEPS if wizard_done is None else wizard_done),
                   "data_root": data_root, "mic_device": "Headset Mic", **(extra or {})}
        (folder / "settings.json").write_text(json.dumps(content, indent=2), encoding="utf-8")
        return (folder / "settings.json").read_bytes()

    def write_campaign(self, root, name="Strahd"):
        session = root / name / "sessions" / "2026-01-02_1900"
        session.mkdir(parents=True)
        (session / "mic_000.flac").write_bytes(SESSION_AUDIO)
        (session / "transcript.md").write_text("# Transcript\nZoë says hi\n", encoding="utf-8")
        (root / name / "campaign.toml").write_text('[party]\n"Quinn" = "Dungeon Master"\n',
                                                   encoding="utf-8")
        return root / name


def tree_bytes(root):
    """Every file and folder under `root` as {relative path: bytes, or None for a folder}."""
    root = Path(root)
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(root.rglob("*"))}
