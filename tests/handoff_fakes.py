"""The hand-off fixture: an app folder, a campaign with one processed session, and the view-model's seams."""
import json
from datetime import datetime
from pathlib import Path

KEY = "2026-12-01_1900"
GUIDES = (("a", "Alpha", "GA"), ("b", "Beta", "GB"))
NOW = datetime(2026, 12, 2, 10, 30, 5)
STAMP = "2026-12-02_103005"
OLD_NOTES = b"OLD NOTES\r\n"
TRANSCRIPT = "# T\n[00:00:01] **Ann:** hi\n"
PARTY = {"Ann": "Zoë the Bard"}
BEGIN = "BEGIN CAMPAIGN MEMORY 1"
END = "END CAMPAIGN MEMORY"
MEMORY_OBJ = {
    "session": "1999-01-01_0000",
    "session_summary": "Arrived.",
    "entities": [{"name": "Lord Vael", "kind": "person", "role": "npc"},
                 {"name": "Zoë the Bard", "kind": "person", "role": "npc"}],
    "facts": [{"about": "Lord Vael", "text": "He hides SECRETWORD."}],
}


def fenced(obj):
    return "```\n" + BEGIN + "\n" + json.dumps(obj) + "\n" + END + "\n```\n"


BLOCK = fenced(MEMORY_OBJ)


def reply(notes, block=BLOCK):
    return notes + "\n\n" + block


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


class HandoffRig:
    def __init__(self, root, *, guides=GUIDES, key=KEY):
        self.root = Path(root)
        self.app = self.root / "app"
        self.settings_dir = self.root / "settings"
        self.campaign = self.root / "data" / "Camp"
        self.session = self.campaign / "sessions" / key
        self.session.mkdir(parents=True)
        self.app.mkdir()
        (self.app / "summary_prompt.md").write_bytes(b"DEFAULT\n")
        (self.app / "config.toml").write_text(
            '[session]\nmy_name = "Quinn"\n\n[party]\n"Quinn" = "DM"\n', encoding="utf-8")
        (self.campaign / "campaign.toml").write_text('[party]\n"Ann" = "Zoë the Bard"\n',
                                                     encoding="utf-8")
        self.campaign_notes.write_bytes(OLD_NOTES)
        (self.session / "manifest.json").write_text(
            json.dumps({"session_start_epoch": 1000, "ended": True,
                        "chunks": {"mic": [], "table": []}}), encoding="utf-8")
        (self.session / "transcript.md").write_text(TRANSCRIPT, encoding="utf-8")
        (self.session / "for_ai.md").write_bytes(b"STALE")
        self.notes_file.write_bytes("Straße\n".encode("utf-8"))
        self.guides = guides
        self.copied = []
        self.copy_ok = True
        self.saved = []

    @property
    def campaign_notes(self):
        return self.campaign / "campaign_notes.md"

    @property
    def campaign_prompt(self):
        return self.campaign / "summary_prompt.md"

    @property
    def app_prompt(self):
        return self.app / "summary_prompt.md"

    @property
    def notes_file(self):
        return self.session / "session_notes.md"

    @property
    def for_ai(self):
        return self.session / "for_ai.md"

    @property
    def backups(self):
        return self.campaign / "notes_backups"

    def backup(self, stamp=STAMP):
        return self.backups / f"campaign_notes_{stamp}.md"

    def copy_text(self, text):
        self.copied.append(text)
        return self.copy_ok

    def seams(self):
        return {"app_dir": self.app, "settings_dir": self.settings_dir, "guides": self.guides,
                "copy_text": self.copy_text, "now": lambda: NOW}

    def vm(self, session=None, **seams):
        from app.handoff_vm import HandoffViewModel
        return HandoffViewModel(self.session if session is None else session, self.campaign,
                                on_notes_saved=self.saved.append, **self.seams(), **seams)

    def expected_text(self):
        from core.handoff_files import handoff_text
        return handoff_text(self.session, self.campaign, self.app, PARTY)
