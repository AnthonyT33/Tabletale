"""All behaviour of the Build notes dialog, with no Qt: the view calls these methods and renders `state`."""
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from core.ai_files import PINNED, engine_ready, model_ready
from core.campaign import overlay_campaign
from core.config import read_config
from core.game_master import save_choice, saved_choice, suggest
from core.memory_paths import MEMORY_FOLDER
from core.voice_sample import UNREADABLE, sample_status

# The large model is only ever run on the graphics card; the small one also on the processor.
ENGINES_FOR = {"large": ("cuda",), "small": ("cuda", "cpu")}


class NotesUnavailable(Exception):
    """The dialog can't open; `kind` is a MESSAGES key."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True)
class NotesState:
    """`face` is start, no_model or already_saved; `selected` indexes `choices`, -1 for none."""
    title: str
    face: str
    message: str = ""
    choices: tuple = ()
    selected: int = -1
    models: tuple = ()
    model: str = None
    no_players: bool = False
    notice: str = ""
    finished: bool = False


def _downloaded(root, catalogue):
    """The model classes on disk with an engine that can run them, the large one first."""
    return tuple(model for model, devices in ENGINES_FOR.items()
                 if model_ready(root, catalogue.models[model])
                 and any(engine_ready(root, device, catalogue) for device in devices))


class NotesViewModel:
    """`on_start(session_dir, model_class)` returns False when the run could not begin because something else is going."""

    def __init__(self, session_dir, on_start, *, app_dir, ai_root, catalogue=PINNED):
        self._session = Path(session_dir)
        self._campaign = self._session.parent.parent
        self._on_start = on_start
        self._title = MESSAGES["build_notes_title"].format(session=self._session.name)
        try:
            party = overlay_campaign(read_config(app_dir), self._campaign).get("party", {})
        except (OSError, ValueError) as e:
            raise NotesUnavailable("build_notes_campaign_file_unusable") from e
        sample = sample_status(self._campaign)
        names = list(party)
        if sample not in (None, UNREADABLE, *names):
            names.append(sample)
        self._names = (*names, None)
        found, name = suggest(party, sample, saved_choice(self._campaign))
        self._selected = self._names.index(name) if found else -1
        self._no_players = not party
        self._models = _downloaded(ai_root, catalogue)
        self._model = self._models[0] if self._models else None
        self._face = self._opening_face()
        self._notice = ""
        self._finished = False

    def _opening_face(self):
        if (self._campaign / MEMORY_FOLDER / "log" / f"{self._session.name}.toml").is_file():
            return "already_saved"
        return "start" if self._models else "no_model"

    def state(self):
        if self._face != "start":
            return NotesState(self._title, self._face, MESSAGES[f"build_notes_{self._face}"])
        choices = tuple(MESSAGES["build_notes_gm_other"] if name is None else name for name in self._names)
        return NotesState(self._title, "start", choices=choices, selected=self._selected, models=self._models,
                          model=self._model, no_players=self._no_players, notice=self._notice,
                          finished=self._finished)

    def choose(self, index):
        if 0 <= index < len(self._names):
            self._selected = index
            self._notice = ""

    def choose_model(self, model_class):
        if model_class in self._models:
            self._model = model_class
            self._notice = ""

    def start(self):
        """Save who the game master is, then start the run; a notice says why when either can't happen."""
        if self._finished or self._selected < 0 or self._face != "start":
            return
        self._notice = ""
        try:
            save_choice(self._campaign, self._names[self._selected])
        except OSError:
            self._notice = MESSAGES["build_notes_choice_not_saved"]
            return
        if self._on_start(self._session, self._model):
            self._finished = True
        else:
            self._notice = MESSAGES["build_notes_not_started"]
