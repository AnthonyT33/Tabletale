"""All behaviour of the Re-split speakers dialog, with no Qt: the view calls these methods and renders `state`."""
import json
from dataclasses import dataclass

from app.messages import MESSAGES
from app.voice_count import notes_text, voices_text
from app.voice_sample_vm import VoiceSampleViewModel, status_text
from core.session import MANIFEST
from core.session_players import unused_headcount
from core.speaker_count import parse_voice_count, read_speaker_run

CONFIRM = "resplit_confirm"


@dataclass(frozen=True)
class ResplitState:
    title: str
    voices: str
    alert: bool
    notes: str
    count: str
    help: str
    notice: str = ""
    modal: str = None
    modal_text: str = ""
    finished: bool = False
    sample_shown: bool = False
    sample_status: str = ""


_UNREADABLE = object()


def _source(session_dir):
    """The manifest's `source` ("import" for an imported recording), or _UNREADABLE."""
    try:
        return json.loads((session_dir / MANIFEST).read_text(encoding="utf-8")).get("source")
    except (OSError, ValueError, AttributeError):
        return _UNREADABLE


def _help_key(source):
    if source is _UNREADABLE:
        return "resplit_help_unknown"
    return "resplit_help_import" if source == "import" else "resplit_help_live"


def _default_sample(campaign_dir):
    from core.importer import AvDecoder
    from core.recorder import FlacEncoder
    return VoiceSampleViewModel(campaign_dir, decoder=AvDecoder(), encoder=FlacEncoder())


def _prefill(session_dir, run):
    pending = unused_headcount(session_dir)
    if pending is not None:
        return str(pending)
    if run.requested is not None and run.requested.low >= 1:
        return str(run.requested.low)
    return "" if not run.found else str(run.found)


class ResplitViewModel:
    """`on_start(session_dir, count)` is called once, after the user confirms a count.

    `make_sample(campaign_dir)` builds the sample dialog's view-model; it is a seam for tests.
    A given `count` fills the box in place of the run's count and swaps in the Split further help."""

    def __init__(self, session_dir, on_start, make_sample=_default_sample, *, count=None):
        if count is not None and (not isinstance(count, int) or isinstance(count, bool)):
            raise ValueError(f"count must be a whole number, not {type(count).__name__}")
        self._session = session_dir
        self._on_start = on_start
        self._make_sample = make_sample
        source = _source(session_dir)
        self._import = source == "import"
        self._sample_status = status_text(self._campaign()) if self._import else ""
        run = read_speaker_run(session_dir)
        self._voices, self._alert = voices_text(run)
        self._notes = notes_text(run)
        self._help = MESSAGES[_help_key(source) if count is None else "resplit_help_split"]
        self._text = _prefill(session_dir, run) if count is None else str(count)
        self._count = None
        self._notice = ""
        self._modal = None
        self._finished = False

    def state(self):
        return ResplitState(
            title=MESSAGES["resplit_title"].format(session=self._session.name), voices=self._voices,
            alert=self._alert, notes=self._notes, count=self._text, help=self._help, notice=self._notice,
            modal=self._modal, modal_text=self._modal_text(), finished=self._finished,
            sample_shown=self._import, sample_status=self._sample_status)

    def _campaign(self):
        return self._session.parent.parent

    def open_sample(self):
        """A view-model for the DM's voice sample dialog, or None when this session is not an import."""
        return self._make_sample(self._campaign()) if self._import else None

    def refresh_sample(self):
        """Read the campaign's sample status again, after the sample dialog closed."""
        if self._import:
            self._sample_status = status_text(self._campaign())

    def _modal_text(self):
        if self._modal is None:
            return ""
        return MESSAGES[CONFIRM].format(low=self._count, high=self._count + 1)

    def set_count(self, text):
        if not isinstance(text, str):
            raise ValueError(f"count must be text, not {type(text).__name__}")
        self._text = text

    def request_start(self):
        """Ask for confirmation of the typed count, or show the notice when it is not a count."""
        if self._finished:
            return
        self._notice = ""
        self._count = parse_voice_count(self._text)
        if self._count is None:
            self._notice = MESSAGES["resplit_bad_count"]
            self._modal = None
        else:
            self._modal = CONFIRM

    def answer_start(self, yes):
        if self._finished or self._modal is None:
            return
        self._modal = None
        if yes:
            self._finished = True
            self._on_start(self._session, self._count)
