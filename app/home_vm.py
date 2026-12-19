"""What the Home part shows and the top-bar record button does, with no Qt: the party, then the story so far."""
from dataclasses import dataclass

from app.encyclopedia_pages import Line, briefing_lines
from app.messages import MESSAGES
from core.campaign import CampaignFileError, overlay_campaign
from core.memory_store import CampaignMemoryError, load_log, load_store

_NEVER = object()


@dataclass(frozen=True)
class HomeState:
    message: str = ""
    title: str = ""
    lines: tuple = ()
    line_alignments: tuple = ()
    line_kinds: tuple = ()


@dataclass(frozen=True)
class RecordButton:
    label: str
    enabled: bool
    starts: bool


def record_button(state):
    """The top-bar button for a recording view state: it starts (or resumes) a recording unless one is running."""
    if state.mode == "recording":
        return RecordButton(MESSAGES["shell_record_paused" if state.paused else "shell_record_show"], True, False)
    key = "shell_record_resume" if state.resume_pending else "shell_record_new"
    return RecordButton(MESSAGES[key], state.start_enabled, True)


def _fold(value):
    return " ".join(value.split())


def _party_lines(campaign_dir):
    try:
        party = overlay_campaign({}, campaign_dir).get("party", {})
    except CampaignFileError:
        return [Line(MESSAGES["home_party_unreadable"], kind="note")]
    if not party:
        return []
    lines = [Line(MESSAGES["home_party"], kind="heading")]
    for i, (player, character) in enumerate(party.items()):
        player, character = _fold(player), _fold(character)
        if i == 0:
            text = MESSAGES["home_dm"].format(player=player)
        elif character:
            text = MESSAGES["home_plays"].format(player=player, character=character)
        else:
            text = player
        lines.append(Line(text))
    return lines


def _story_lines(campaign_dir):
    try:
        store, log = load_store(campaign_dir), load_log(campaign_dir)
    except CampaignMemoryError as e:
        return [Line(MESSAGES["home_memory_unreadable"].format(path=e.path), kind="note")]
    if not log:
        return [Line(MESSAGES["home_story_empty"], kind="note")]
    return list(briefing_lines(store, log, triggers=False))


class HomeViewModel:
    """Read-only view of one campaign's party and story, re-read on `load`."""

    def __init__(self):
        self._loaded = _NEVER
        self._state = HomeState(message=MESSAGES["home_no_campaign"])

    def state(self):
        return self._state

    def load(self, campaign_dir):
        """Read the campaign's party file and memory again."""
        self._loaded = campaign_dir
        if campaign_dir is None:
            self._state = HomeState(message=MESSAGES["home_no_campaign"])
            return
        lines = _party_lines(campaign_dir) + _story_lines(campaign_dir)
        self._state = HomeState(
            title=campaign_dir.name, lines=tuple(line.text for line in lines),
            line_alignments=tuple(line.alignment for line in lines),
            line_kinds=tuple(line.kind for line in lines))

    def sync(self, campaign_dir):
        """Load `campaign_dir` unless it is already the one loaded; True when it loaded."""
        if campaign_dir == self._loaded:
            return False
        self.load(campaign_dir)
        return True
