"""Which clip each naming card plays next, and which one is playing: no Qt, no screen state."""
from app.messages import MESSAGES


class CardClips:
    """`clips` is one list of clip paths per card; each Play press plays that card's next clip and wraps."""

    def __init__(self, player, clips):
        self._player = player
        self._clips = clips
        self._next = [0] * len(clips)
        self._playing = None

    def toggle(self, i, fetch=None):
        """Stop card `i` if it is playing, else play its next clip. False when that clip could not be played.

        `fetch(clip)` gives the clip's file; what it raises passes through and the card still moves on."""
        clips = self._clips[i]
        if not clips:
            return True
        if self._playing is not None and self._playing[0] == i and self._player.playing():
            self._player.stop()
            self._playing = None
            return True
        k = self._next[i]
        self._next[i] = (k + 1) % len(clips)
        path = clips[k] if fetch is None else fetch(clips[k])
        self._playing = None
        try:
            played = self._player.play(path)
        except OSError:
            played = False
        if played:
            self._playing = (i, k)
        return bool(played)

    def available(self, i):
        return bool(self._clips[i])

    def playing(self, i):
        return self._playing is not None and self._playing[0] == i

    def tick(self):
        """Poll the player; True when a finished clip changed what the cards show."""
        if self._playing is None or self._player.playing():
            return False
        self._playing = None
        return True

    def close(self):
        """Stop any clip and release the player; safe to call again."""
        self._player.stop()
        self._player.close()
        self._playing = None

    def clip_text(self, i):
        """"Clip n of m" for a card with 2 or more clips: the clip playing, else the one the next press plays."""
        count = len(self._clips[i])
        if count < 2:
            return ""
        number = self._playing[1] if self.playing(i) else self._next[i]
        return MESSAGES["naming_clip_position"].format(number=number + 1, count=count)
