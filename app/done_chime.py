"""When the done chime plays and how it is released, with no Qt and no audio library of its own."""
from pathlib import Path

from app.messages import MESSAGES
from core.settings import load_settings, update_settings

CHIME_PATH = Path(__file__).resolve().parent / "assets" / "sounds" / "done-chime.wav"
CHIME_MODES = ("process", "resplit")


def chime_due(run):
    """True when a finished run ended on its own (done, error or no final line) and the user did not stop it."""
    ended_itself = run.terminal is None or run.terminal["type"] in ("done", "error")
    return run.mode in CHIME_MODES and ended_itself and run.cancel_at is None and not run.stopped


class DoneChime:
    """The saved switch plus the player; `player` has the ClipPlayer shape (`play`, `playing`, `close`) or is None."""

    def __init__(self, player, settings_dir):
        self.on = load_settings(settings_dir)["done_chime"] is True
        self._player = player
        self._settings_dir = settings_dir
        self._playing = False
        self._before_unsaved = None

    def save(self, on):
        """Save the switch and use it from now on; False, with the old value kept, when the file cannot be written."""
        try:
            update_settings(self._settings_dir, done_chime=bool(on))
        except OSError:
            return False
        self.on = bool(on)
        return True

    def outcome_after_save(self, saved, outcome, running):
        """The status message to show once a save has been tried: the failure notice, or the earlier message back."""
        notice = MESSAGES["process_chime_not_saved"]
        if saved:
            return self._before_unsaved if outcome == notice else outcome
        if running:
            return outcome
        if outcome != notice:
            self._before_unsaved = outcome
        return notice

    def run_ended(self, run):
        """Play the chime once if the switch is on and `run` ended without the user stopping it."""
        if self._player is None or not self.on or not chime_due(run):
            return
        try:
            self._playing = bool(self._player.play(CHIME_PATH))
        except Exception:
            self._playing = False
        if not self._playing:
            self._player.close()

    def release(self):
        """Close the player once, on the first call after the sound has stopped."""
        if self._playing and not self._player.playing():
            self._playing = False
            self._player.close()
