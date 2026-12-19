"""The campaign files behind the AI hand-off: the prompt override, campaign notes with backups, and the hand-off text."""
import os
from pathlib import Path

from core.campaign import overlay_campaign
from core.config import read_config
from core.fileio import atomic_write_text
from core.handoff import build_handoff
from core.memory_paste import MEMORY_INSTRUCTIONS
from core.memory_select import memory_for_handoff
from core.session import read_notes

PROMPT_FILE = "summary_prompt.md"
CAMPAIGN_NOTES_FILE = "campaign_notes.md"
HANDOFF_FILE = "for_ai.md"
BACKUP_DIR = "notes_backups"


def unix_newlines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def prompt_path(campaign_dir, app_dir):
    """The campaign's own summary prompt when it has one, else the app's."""
    own = Path(campaign_dir) / PROMPT_FILE
    return own if own.is_file() else Path(app_dir) / PROMPT_FILE


def save_prompt(campaign_dir, text):
    atomic_write_text(Path(campaign_dir) / PROMPT_FILE, unix_newlines(text))


def reset_prompt(campaign_dir):
    (Path(campaign_dir) / PROMPT_FILE).unlink(missing_ok=True)


def _write_backup(folder, stem, previous):
    """Write `previous` to a new file in `folder`, never replacing an existing backup."""
    suffix = 1
    while True:
        name = f"{stem}.md" if suffix == 1 else f"{stem}_{suffix}.md"
        try:
            with open(folder / name, "xb") as f:
                f.write(previous)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            suffix += 1
        else:
            return folder / name


def save_campaign_notes(campaign_dir, text, now):
    """Replace campaign_notes.md; returns the backup of the old file, or None when there was none.

    The backup is complete before the notes are replaced, so a failure leaves the old text in one of them.
    """
    campaign_dir = Path(campaign_dir)
    target = campaign_dir / CAMPAIGN_NOTES_FILE
    backup = None
    if target.exists():
        previous = target.read_bytes()
        folder = campaign_dir / BACKUP_DIR
        folder.mkdir(exist_ok=True)
        backup = _write_backup(folder, f"campaign_notes_{now:%Y-%m-%d_%H%M%S}", previous)
    atomic_write_text(target, unix_newlines(text))
    return backup


def campaign_party(app_dir, campaign_dir):
    """The party the processing child uses: the campaign's `[party]` over the app's."""
    return overlay_campaign(read_config(app_dir), campaign_dir).get("party", {})


def handoff_text(session_dir, campaign_dir, app_dir, party):
    """The hand-off built from the files as they are now; writes nothing."""
    session_dir, campaign_dir = Path(session_dir), Path(campaign_dir)
    prompt = prompt_path(campaign_dir, app_dir).read_text(encoding="utf-8")
    notes_file = campaign_dir / CAMPAIGN_NOTES_FILE
    campaign_notes = notes_file.read_text(encoding="utf-8") if notes_file.exists() else None
    transcript = (session_dir / "transcript.md").read_text(encoding="utf-8")
    session_notes = read_notes(session_dir)
    return build_handoff(prompt, party, campaign_notes, session_notes, transcript,
                         memory_text=MEMORY_INSTRUCTIONS,
                         memory_so_far=memory_for_handoff(campaign_dir, transcript, session_notes))
