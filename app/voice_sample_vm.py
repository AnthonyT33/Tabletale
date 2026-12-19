"""All behaviour of the DM's voice sample dialog, with no Qt: the view calls these methods and renders `state`."""
from dataclasses import dataclass, field
from pathlib import Path

from app.import_vm import IMPORT_EXTENSIONS
from app.messages import MESSAGES
from app.naming_files import party_names
from app.naming_names import fold_name, use_name
from core.voice_sample import MIN_SECONDS, UNREADABLE, VoiceSampleError, sample_status, save_voice_sample

ERROR_KEYS = {"unreadable": "voice_sample_decode_failed", "no_audio": "voice_sample_no_audio",
              "too_short": "voice_sample_too_short", "save_failed": "voice_sample_save_failed",
              "bad_person": "voice_sample_no_person"}


@dataclass(frozen=True)
class VoiceSampleState:
    title: str
    people: list = field(default_factory=list)
    person: str = ""
    file_name: str = ""
    help: str = ""
    status: str = ""
    notice: str = ""
    finished: bool = False


def status_text(campaign_dir):
    """The one-line status of the campaign's saved sample, also shown beside the Re-split button."""
    saved = sample_status(campaign_dir)
    if saved is None:
        return MESSAGES["voice_sample_none"]
    if saved == UNREADABLE:
        return MESSAGES["voice_sample_unreadable"]
    return MESSAGES["voice_sample_saved"].format(person=saved)


class VoiceSampleViewModel:
    """`decoder` and `encoder` are the import's audio seams; saving decodes at most the first minute."""

    def __init__(self, campaign_dir, *, decoder, encoder):
        self._campaign = Path(campaign_dir)
        self._decoder, self._encoder = decoder, encoder
        self._people = party_names(self._campaign)
        saved = sample_status(self._campaign)
        if saved not in (None, UNREADABLE):
            self._person = use_name(self._people, saved)
        else:
            self._person = self._people[0] if self._people else ""
        self._path = None
        self._notice = ""
        self._finished = False

    def state(self):
        return VoiceSampleState(
            title=MESSAGES["voice_sample_title"], people=list(self._people), person=self._person,
            file_name="" if self._path is None else self._path.name,
            help=MESSAGES["voice_sample_help"].format(seconds=MIN_SECONDS), status=status_text(self._campaign),
            notice=self._notice, finished=self._finished)

    def set_person(self, text):
        if not isinstance(text, str):
            raise ValueError(f"person must be text, not {type(text).__name__}")
        self._person = text

    def choose_file(self, path):
        """Pick the recording to keep; a file of another type leaves the earlier choice and shows a notice."""
        if not isinstance(path, str):
            raise ValueError(f"file must be a path as text, not {type(path).__name__}")
        if Path(path).suffix.lower() not in IMPORT_EXTENSIONS:
            self._notice = MESSAGES["voice_sample_wrong_type"]
            return
        self._path, self._notice = Path(path), ""

    def save(self):
        if self._finished:
            return
        person = fold_name(self._person)
        if self._path is None:
            self._notice = MESSAGES["voice_sample_no_file"]
        elif person in ("", "-"):
            self._notice = MESSAGES["voice_sample_no_person"]
        else:
            self._store(use_name(list(self._people), person))

    def _store(self, person):
        try:
            save_voice_sample(self._campaign, self._path, person, decoder=self._decoder, encoder=self._encoder)
        except VoiceSampleError as e:
            self._notice = MESSAGES[ERROR_KEYS[e.kind]].format(seconds=MIN_SECONDS)
            return
        self._notice, self._finished = "", True
