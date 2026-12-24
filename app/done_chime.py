"""When the done chime plays and how it is released, with no Qt and no audio library of its own."""
from pathlib import Path

CHIME_PATH = Path(__file__).resolve().parent / "assets" / "sounds" / "done-chime.wav"
CHIME_MODES = ("process", "resplit", "notes")


def chime_due(run):
    """True when a finished run ended on its own (done, error or no final line) and the user did not stop it."""
    ended_itself = run.terminal is None or run.terminal["type"] in ("done", "error")
    return run.mode in CHIME_MODES and ended_itself and run.cancel_at is None and not run.stopped


class DoneChime:
    """`player` has the ClipPlayer shape (`play`, `playing`, `close`) or is None."""

    def __init__(self, player):
        self._player = player
        self._playing = False

    def run_ended(self, run, on):
        """Play the chime once if `on` and `run` ended without the user stopping it."""
        if self._player is None or not on or not chime_due(run):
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
