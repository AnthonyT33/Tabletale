"""The Process tab's saved switches and the rules for a session handed over when recording stops; no Qt."""
import json
from pathlib import Path

from app.messages import MESSAGES
from core.session import MANIFEST, TRACKS, list_sessions
from core.settings import load_settings, update_settings

DONE_CHIME = "done_chime"
AUTO_PROCESS = "auto_process"
NOT_SAVED = {DONE_CHIME: "process_chime_not_saved", AUTO_PROCESS: "auto_process_not_saved"}
FINISHED = ("new", "partial", "done")


def is_not_saved_notice(text):
    return text in [MESSAGES[key] for key in NOT_SAVED.values()]


class SavedSwitches:
    """The on/off settings shown as check boxes; `on` maps each setting name to its value in use."""

    def __init__(self, settings_dir):
        saved = load_settings(settings_dir)
        self.on = {key: saved[key] is True for key in NOT_SAVED}
        self._settings_dir = settings_dir
        self._before_unsaved = None

    def save(self, key, on, outcome, running):
        """Save one switch, keeping the old value if the file can't be written; returns the status message to keep."""
        notice = MESSAGES[NOT_SAVED[key]]
        try:
            update_settings(self._settings_dir, **{key: bool(on)})
        except OSError:
            if running:
                return outcome
            # one switch's notice must never become the message the other switch brings back
            if not is_not_saved_notice(outcome):
                self._before_unsaved = outcome
            return notice
        self.on[key] = bool(on)
        return self._before_unsaved if outcome == notice else outcome


def _nothing_recorded(session):
    try:
        chunks = json.loads((session / MANIFEST).read_text(encoding="utf-8"))["chunks"]
        return all(chunks[track] == [] for track in TRACKS)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def handed_over(campaign_dir, folder, failed):
    """(listed folder, message key for why not to process it, or None) for a finished session of this campaign.

    None for any other folder. `failed` means a track stopped recording during it.
    """
    if campaign_dir is None:
        return None
    wanted = Path(folder).resolve()
    for session, status in list_sessions(campaign_dir):
        if status in FINISHED and session.resolve() == wanted:
            if failed:
                return session, "auto_process_problem"
            return session, "auto_process_empty" if _nothing_recorded(session) else None
    return None
