"""The unsaved, save, retry and status rules for session notes, shared by both editors, with no Qt."""
from pathlib import Path

from app.messages import MESSAGES
from core.session import read_notes

NOTES_DEBOUNCE = 2.0  # seconds after the last edit or failed save before the notes are saved


class NotesDraft:
    """One session's notes as an editor holds them; `unsaved` is text another editor hands over."""

    def __init__(self, folder, saved, unsaved=None, now=0.0):
        self.folder = Path(folder)
        self.text = saved if unsaved is None else unsaved
        # None matches no text: handed-over text stays unsaved even if it is typed back to the file's old text.
        self._saved = saved if unsaved is None else None
        self._changed = now
        self._saved_at = None
        self.failed = False

    @property
    def unsaved(self):
        return self.text != self._saved

    def edit(self, text, now):
        if text == self.text:
            return
        self.text, self._changed = text, now
        if not self.unsaved:
            self.failed = False

    def due(self, now):
        return self.unsaved and now - self._changed >= NOTES_DEBOUNCE

    def save(self, write, clock, now=None):
        """Write unsaved text with `write(folder, text)`: True when written, False when that failed, None when
        there was nothing to write. A failure at `now` puts the next attempt a debounce later."""
        if not self.unsaved:
            return None
        try:
            write(self.folder, self.text)
        except (OSError, ValueError):
            self.failed = True
            if now is not None:
                self._changed = now
            return False
        self._saved, self._saved_at, self.failed = self.text, clock(), False
        return True

    def status(self):
        if self.unsaved:
            return MESSAGES["notes_not_saved" if self.failed else "notes_saving"]
        if self._saved_at is not None:
            return MESSAGES["notes_saved_at"].format(time=self._saved_at.strftime("%H:%M"))
        return MESSAGES["notes_saved"] if self._saved.strip() else ""


class CardNotes:
    """The Record card's drafts: the one on screen, and those held because their session's save failed."""

    def __init__(self, write, clock):
        self._write, self._clock = write, clock
        self._held = {}
        self.bound = None
        self.epoch = 0

    def leave(self):
        """Take the notes off the screen, holding on to text that is not saved."""
        if self.bound is not None and self.bound.unsaved:
            self._held[self.bound.folder.resolve()] = self.bound
        self.bound = None
        self.epoch += 1

    def open(self, folder, text=None):
        """Show `folder`'s notes: its held text if there is any, else `text`, else the file's.

        Raises OSError or ValueError, with nothing shown, when the file is needed and can't be read."""
        self.leave()
        draft = self._held.pop(folder.resolve(), None)
        self.bound = draft or NotesDraft(folder, read_notes(folder) if text is None else text)

    def shows(self, folder):
        return self.bound is not None and self.bound.folder.resolve() == Path(folder).resolve()

    def unsaved_text(self, folder):
        draft = self.bound if self.shows(folder) else self._held.get(Path(folder).resolve())
        return draft.text if draft is not None and draft.unsaved else None

    def forget(self, folder):
        """Drop any unsaved text for `folder`; returns the folder if it was the one on screen, else None."""
        self._held.pop(Path(folder).resolve(), None)
        if not self.shows(folder):
            return None
        session, self.bound = self.bound.folder, None
        return session

    def save(self, now=None):
        if self.bound is not None:
            self.bound.save(self._write, self._clock, now)

    def tick(self, now):
        for draft in self._drafts():
            if draft.due(now):
                draft.save(self._write, self._clock, now)
        self._drop_saved_held()

    def save_all(self, now):
        """Try every unsaved draft at once; returns the names of the sessions still unsaved."""
        for draft in self._drafts():
            draft.save(self._write, self._clock, now)
        self._drop_saved_held()
        return [draft.folder.name for draft in self._drafts() if draft.unsaved]

    def banners(self):
        """One message for each session whose last save failed."""
        return [MESSAGES["notes_failed"].format(session=draft.folder.name)
                for draft in self._drafts() if draft.failed]

    def view(self):
        """The notes fields of the window's state."""
        draft = self.bound
        return {"notes_enabled": draft is not None,
                "notes_title": MESSAGES["notes_for"].format(session=draft.folder.name) if draft else "",
                "notes": draft.text if draft else "",
                "notes_epoch": self.epoch,
                "notes_status": draft.status() if draft else ""}

    def _drafts(self):
        return [*self._held.values(), *([self.bound] if self.bound is not None else [])]

    def _drop_saved_held(self):
        self._held = {key: draft for key, draft in self._held.items() if draft.unsaved}
