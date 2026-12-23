"""All behaviour of the AI hand-off dialog, with no Qt: the view calls these methods and renders `state`."""
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from app.notes_draft import NotesDraft
from core.campaign import CampaignFileError
from core.fileio import atomic_write_text
from core.handoff_files import (CAMPAIGN_NOTES_FILE, HANDOFF_FILE, PROMPT_FILE, campaign_party, handoff_text,
                                prompt_path, reset_prompt, save_campaign_notes, save_prompt, unix_newlines)
from core.memory_ingest import ingest_paste
from core.memory_paste import notes_part, split_paste
from core.memory_store import CampaignMemoryError, MEMORY_DIR
from core.session import read_notes, save_notes
from core.settings import load_settings, update_settings

OTHER = ("other", MESSAGES["handoff_other_name"], MESSAGES["handoff_other_guide"])
RESET_MODAL = "handoff_reset_confirm"
DISCARD_MODAL = "handoff_discard_confirm"


def _guide_entries(data):
    seen = set()
    for item in data["assistant"]:
        parts = tuple(item.get(key) for key in ("id", "name", "guide"))
        if not all(isinstance(part, str) and part for part in parts):
            raise ValueError("id, name and guide must be non-empty text")
        if parts[0] == OTHER[0] or parts[0] in seen:
            raise ValueError(f"id {parts[0]!r} is reserved or repeated")
        seen.add(parts[0])
        yield parts


def load_guides(path):
    """The (id, name, guide) entries of a paste-guides file; any problem refuses the whole file."""
    try:
        with open(path, "rb") as f:
            return tuple(_guide_entries(tomllib.load(f)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ()


def make_handoff_vm(recorder, session_dir, campaign_dir, **seams):
    """The dialog's view-model, wired so only one of it and the Record card holds this session's unsaved notes."""
    recorder.sync_notes(session_dir)
    return HandoffViewModel(session_dir, campaign_dir, unsaved_notes=recorder.unsaved_notes(session_dir),
                            on_notes_saved=recorder.notes_saved, **seams)


@dataclass(frozen=True)
class HandoffState:
    title: str = ""
    notes: str = ""
    notes_enabled: bool = False
    notes_status: str = ""
    assistants: tuple = ()
    assistant: int = 0
    guide: str = ""
    prompt: str = ""
    prompt_enabled: bool = False
    prompt_custom: bool = False
    reset_enabled: bool = False
    paste: str = ""
    notice: str = ""
    modal: str = None
    modal_text: str = ""


class HandoffViewModel:
    """`copy_text(text)` puts text on the clipboard and says whether it worked; `now()` is the wall clock and
    `monotonic()` times the autosave; `on_notes_saved(session_dir)` is told after the session notes file changes;
    `unsaved_notes` is text for this session that another editor could not save."""

    def __init__(self, session_dir, campaign_dir, *, app_dir, settings_dir, guides, copy_text, now,
                 on_notes_saved, unsaved_notes=None, monotonic=time.monotonic):
        session_dir, campaign_dir = Path(session_dir), Path(campaign_dir)
        if session_dir.resolve().parent != campaign_dir.resolve() / "sessions":
            raise ValueError(f"{session_dir} is not a session of {campaign_dir}")
        self.session_dir, self.campaign_dir = session_dir, campaign_dir
        self.app_dir, self.settings_dir = Path(app_dir), Path(settings_dir)
        self._options = tuple(guides) + (OTHER,)
        self._copy_text, self._now, self._on_notes_saved = copy_text, now, on_notes_saved
        self._monotonic = monotonic
        self._modal = None
        self._paste = ""
        notices = []
        self._draft = None  # stays None, and the box off, when the notes file can't be read
        try:
            self._draft = NotesDraft(session_dir, read_notes(session_dir), unsaved_notes, monotonic())
        except (OSError, ValueError):
            notices.append(MESSAGES["handoff_notes_unreadable"].format(session=session_dir.name))
        failure = self._load_prompt()
        if failure:
            notices.append(failure)
        saved = load_settings(self.settings_dir)["assistant"]
        self._assistant = next((i for i, option in enumerate(self._options) if option[0] == saved), 0)
        self._notice = " ".join(notices)

    def _prompt_file(self):
        return prompt_path(self.campaign_dir, self.app_dir)

    def _load_prompt(self):
        """Read the prompt in force; returns a notice when it can't be read."""
        path = self._prompt_file()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            self._prompt = self._prompt_saved = ""
            self._prompt_enabled = False
            return MESSAGES["handoff_prompt_unreadable"].format(path=path)
        self._prompt = self._prompt_saved = text
        self._prompt_enabled = True
        return None

    def _is_custom(self):
        return self._prompt_file() != self.app_dir / PROMPT_FILE

    def state(self):
        custom = self._is_custom()
        draft = self._draft
        return HandoffState(
            title=MESSAGES["handoff_title"].format(session=self.session_dir.name),
            notes=draft.text if draft else "", notes_enabled=draft is not None,
            notes_status=draft.status() if draft else "",
            assistants=tuple(option[1] for option in self._options), assistant=self._assistant,
            guide=self._options[self._assistant][2],
            prompt=self._prompt, prompt_enabled=self._prompt_enabled, prompt_custom=custom,
            reset_enabled=custom, paste=self._paste, notice=self._notice, modal=self._modal,
            modal_text=MESSAGES[self._modal] if self._modal else "")

    def edit_notes(self, text):
        if self._draft is not None:
            self._draft.edit(text, self._monotonic())
        self._notice = self._notice_after_typing()

    def edit_prompt(self, text):
        self._notice = self._notice_after_typing()
        if self._prompt_enabled:
            self._prompt = text

    def edit_paste(self, text):
        self._notice = self._notice_after_typing()
        self._paste = text

    def _notice_after_typing(self):
        """Typing clears the notice, except the one saying the notes are still not saved."""
        return self._notes_failure() if self._draft is not None and self._draft.failed else ""

    def save_notes(self):
        """Save changed notes; False only when the save failed."""
        self._notice = ""
        if self._write_notes() is False:
            self._notice = self._notes_failure()
            return False
        return True

    def flush_notes(self):
        """Save without a press; the notice changes only when saving starts or stops failing."""
        was_failing = self._draft is not None and self._draft.failed
        written = self._write_notes()
        if written is False and not was_failing:
            self._notice = self._notes_failure()
        elif written and self._notice == self._notes_failure():
            self._notice = ""

    def tick(self):
        """Autosave the notes when due."""
        if self._draft is not None and self._draft.due(self._monotonic()):
            self.flush_notes()

    def _write_notes(self):
        """Write unsaved notes and report a write; returns as `NotesDraft.save` does."""
        if self._draft is None:
            return None
        written = self._draft.save(save_notes, self._now, self._monotonic())
        if written:
            self._on_notes_saved(self.session_dir)
        return written

    def _notes_failure(self):
        return MESSAGES["handoff_notes_failed"].format(folder=self.session_dir)

    def choose_assistant(self, index):
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(self._options):
            raise ValueError(f"no assistant {index!r} in the list")
        self._notice = ""
        self._assistant = index
        try:
            update_settings(self.settings_dir, assistant=self._options[index][0])
        except OSError:
            self._notice = MESSAGES["handoff_setting_failed"]

    def copy(self):
        """Rebuild for_ai.md from the files as they are now and put the same text on the clipboard."""
        if not self.save_notes():
            return
        try:
            text = handoff_text(self.session_dir, self.campaign_dir, self.app_dir,
                                campaign_party(self.app_dir, self.campaign_dir))
        except CampaignFileError:
            self._notice = MESSAGES["process_campaign_file"]
            return
        except (OSError, ValueError):
            self._notice = MESSAGES["handoff_copy_failed"].format(folder=self.session_dir)
            return
        target = self.session_dir / HANDOFF_FILE
        try:
            atomic_write_text(target, text)
            file_failed = False
        except OSError:
            file_failed = True
        if not self._copy_text(text):
            self._notice = MESSAGES["handoff_clipboard_failed"].format(path=target)
        elif file_failed:
            self._notice = MESSAGES["handoff_copied_file_failed"].format(path=target)
        else:
            self._notice = MESSAGES["handoff_copied"]

    def save_prompt(self):
        self._notice = ""
        if not self._prompt_enabled:
            return
        if not self._prompt.strip():
            self._notice = MESSAGES["handoff_prompt_empty"]
            return
        try:
            save_prompt(self.campaign_dir, self._prompt)
            text = self._prompt_file().read_text(encoding="utf-8")
        except (OSError, ValueError):
            self._notice = MESSAGES["handoff_prompt_failed"].format(folder=self.campaign_dir)
            return
        self._prompt = self._prompt_saved = text
        self._notice = MESSAGES["handoff_prompt_saved"]

    def request_reset(self):
        self._notice = ""
        if self._is_custom():
            self._modal = RESET_MODAL

    def answer_reset(self, yes):
        if self._modal != RESET_MODAL:
            return
        self._modal = None
        self._notice = ""
        if not yes:
            return
        try:
            reset_prompt(self.campaign_dir)
        except OSError:
            self._notice = MESSAGES["handoff_prompt_failed"].format(folder=self.campaign_dir)
            return
        self._notice = self._load_prompt() or MESSAGES["handoff_reset_done"]

    def _campaign_notes_text(self):
        try:
            return (self.campaign_dir / CAMPAIGN_NOTES_FILE).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return None

    def _save_notes_part(self, notes, now):
        """Save the notes part of a paste; returns (sentence, stored). `stored` is False when the save failed."""
        if not notes:
            return MESSAGES["handoff_paste_notes_none"], True
        current = self._campaign_notes_text()
        if current is not None and current.strip() == notes:
            return MESSAGES["handoff_paste_unchanged"], True
        try:
            backup = save_campaign_notes(self.campaign_dir, notes + "\n", now)
        except (OSError, ValueError):
            return MESSAGES["handoff_paste_failed"].format(folder=self.campaign_dir), False
        if backup is None:
            return MESSAGES["handoff_paste_saved_first"], True
        return MESSAGES["handoff_paste_saved"].format(backup=backup), True

    def _save_memory_part(self, text, now):
        """Ingest the memory block of a paste; returns (sentence, stored). `stored` is False when the paste must be kept."""
        session = self.session_dir.name
        try:
            if split_paste(text)[1] is None:
                return MESSAGES["handoff_memory_none"], True
        except CampaignMemoryError:
            return MESSAGES["handoff_memory_unreadable"], False
        try:
            party = campaign_party(self.app_dir, self.campaign_dir)
        except (CampaignFileError, OSError, ValueError):
            return MESSAGES["handoff_memory_party_failed"], False
        try:
            result = ingest_paste(self.campaign_dir, self.session_dir, text, party, now)
        except CampaignMemoryError as e:
            if e.kind == "memory_block_unreadable":
                return MESSAGES["handoff_memory_unreadable"], False
            if e.kind == "memory_file_unusable":
                return MESSAGES["handoff_memory_file_unusable"].format(path=e.path), False
            if e.kind == "memory_session_saved":
                return MESSAGES["handoff_memory_session_saved"].format(session=session), False
            if e.kind == "memory_block_missing":
                return MESSAGES["handoff_memory_none"], True
            return MESSAGES["handoff_memory_failed"].format(folder=self.campaign_dir / MEMORY_DIR), False
        except (OSError, ValueError):
            return MESSAGES["handoff_memory_failed"].format(folder=self.campaign_dir / MEMORY_DIR), False
        if result.unchanged:
            return MESSAGES["handoff_memory_unchanged"].format(session=session), True
        sentence = MESSAGES["handoff_memory_saved"].format(
            session=session, created=len(result.created), updated=len(result.updated),
            facts=len(result.facts), hooks=len(result.hooks))
        if result.rejected:
            log = self.campaign_dir / MEMORY_DIR / "log" / f"{session}.toml"
            sentence += " " + MESSAGES["handoff_memory_skipped"].format(count=len(result.rejected), path=log)
        return sentence, True

    def save_paste(self):
        """Save the notes part of the paste as the campaign notes and its memory block into the campaign memory."""
        self._notice = ""
        if not self._paste.strip():
            self._notice = MESSAGES["handoff_paste_empty"]
            return
        text = unix_newlines(self._paste)
        now = self._now()
        sentence, stored = self._save_notes_part(notes_part(text), now)
        if not stored:
            self._notice = sentence
            return
        memory_sentence, memory_stored = self._save_memory_part(text, now)
        self._notice = sentence + " " + memory_sentence
        if memory_stored:
            self._paste = ""

    def request_close(self):
        """True when the dialog can close now; otherwise it is asking about unsaved text first."""
        if not self.save_notes():
            return False
        self._notice = ""
        prompt_unsaved = self._prompt_enabled and self._prompt != self._prompt_saved
        if prompt_unsaved or self._paste.strip():
            self._modal = DISCARD_MODAL
            return False
        return True

    def answer_discard(self, yes):
        if self._modal != DISCARD_MODAL:
            return False
        self._modal = None
        return bool(yes)
