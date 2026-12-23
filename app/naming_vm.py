"""All behaviour of the naming screen, with no Qt: the view calls these methods and renders `state`."""
from dataclasses import dataclass, field

from app.messages import MESSAGES
from app.naming_characters import (MUSIC, NAME, OWN, SAME, UNNAMED, card_pairs, character_box, confirm_text,
                                   hint_texts, loaded_character, read_typed, reset_character, unplayed_character)
from app.naming_files import (NamingUnavailable, clip_available, clip_paths,  # noqa: F401  (re-exported)
                              load_session, load_voiceprints, party_names, people_or_notice)
from app.naming_mic import ClipNotCut, NoMic
from app.naming_names import fold_name, typed_entry, use_name
from app.naming_playback import CardClips
from app.resplit_vm import ResplitViewModel
from app.voice_count import match_text, naming_offer, notes_text, sample_text, split_text, voices_text
from core.fileio import atomic_write_json
from core.naming import planned_voices
from core.speaker_count import read_speaker_run
from core.voice_sample import read_sample_result
from core.voices import voice_identity


@dataclass(frozen=True)
class CardState:
    title: str
    talk: str
    match: str
    clip_available: bool
    options: list = field(default_factory=list)
    selected: int = 0
    character_options: list = field(default_factory=list)
    character_selected: int = -1
    character_enabled: bool = False
    character_names: list = field(default_factory=list)
    playing: bool = False
    play_text: str = ""
    hint: str = ""
    clip_text: str = ""


@dataclass(frozen=True)
class NamingState:
    title: str = ""
    intro: str = ""
    cards: list = field(default_factory=list)
    mic: CardState = None
    names: list = field(default_factory=list)
    notice: str = ""
    modal: str = None
    modal_text: str = ""
    finished: bool = False
    voices: str = ""
    voices_alert: bool = False
    engine_notes: str = ""
    sample: str = ""
    sample_alert: bool = False
    split: str = ""
    split_offered: bool = False


class NamingViewModel:
    """`on_saved(session_dir)` is called once after the names are written; `player` has `play(path)` returning
    success, `stop()`, `playing()` and `close()`. `on_split(session_dir, count)` is called once when a Split further
    is confirmed; without it nothing is offered. `mic` is the microphone's `MicTrack`, or None for no card."""

    def __init__(self, session_dir, campaign_dir, *, on_saved, player, same_player=(), on_split=None,
                 mic=None):
        self._session = session_dir
        self._on_saved = on_saved
        self._on_split = on_split
        self._speakers, self._labels, self._centroids = load_session(session_dir)
        self._voiceprints = load_voiceprints(campaign_dir / "voiceprints.json")
        self._people, self._notice = people_or_notice(campaign_dir)
        self._keys = list(self._speakers)
        self._loaded = [self._speakers[k]["name"].strip() for k in self._keys]
        loaded_names = [n for n in self._loaded if n not in ("", "-")]
        players = [k for k, v in self._voiceprints.items() if voice_identity(v) is None]
        merged = [*party_names(campaign_dir), *sorted(players, key=str.casefold), *loaded_names]
        self._names = list(dict.fromkeys(merged))
        self._mic = mic or NoMic()
        self._mic.join(self._names)
        self._characters = [loaded_character(self._people, self._speakers[k]) for k in self._keys]
        self._character = list(self._characters)
        self._choices = [self._initial_choice(name) for name in self._loaded]
        self._clips = CardClips(player, [*(clip_paths(session_dir, k) for k in self._keys), self._mic.clips])
        self._hints = hint_texts(self._speakers, same_player)
        run = read_speaker_run(session_dir)
        self._offer = naming_offer(run, self._speakers, on_split is not None)
        self._voices, self._voices_alert = voices_text(run, naming=self._offer is None)
        self._engine_notes = notes_text(run)
        self._sample_result = read_sample_result(session_dir)
        self._sample, self._sample_alert = sample_text(self._sample_result, self._speakers,
                                                       offered=self._offer is not None)
        self._split = split_text(self._offer, self._speakers)
        self._modal = None
        self._modal_card = None
        self._modal_text = ""
        self._finished = False

    @staticmethod
    def _initial_choice(name):
        if name == "":
            return (UNNAMED,)
        return (MUSIC,) if name == "-" else (NAME, name)

    def _targets(self, i):
        return [j for j in range(len(self._keys)) if j != i and self._choices[j][0] != SAME]

    def _title(self, i):
        return self._speakers[self._keys[i]]["placeholder"]

    def _options(self, i):
        fixed = [MESSAGES["naming_unnamed"], *self._names, MESSAGES["naming_new"], MESSAGES["naming_music"]]
        return fixed + [MESSAGES["naming_same_as"].format(title=self._title(j)) for j in self._targets(i)]

    def _selected(self, i):
        kind = self._choices[i][0]
        if kind == UNNAMED:
            return 0
        if kind == NAME:
            return 1 + self._names.index(self._choices[i][1])
        if kind == MUSIC:
            return len(self._names) + 2
        return len(self._names) + 3 + self._targets(i).index(self._choices[i][1])

    def _resolved(self, i):
        choice = self._choices[i]
        if choice[0] == SAME:
            return self._resolved(choice[1])
        if choice[0] == NAME:
            return choice[1]
        return "" if choice[0] == UNNAMED else "-"

    def _resolved_character(self, i):
        choice = self._choices[i]
        if choice[0] == SAME:
            return self._resolved_character(choice[1])
        return self._character[i] if choice[0] in (NAME, UNNAMED) else OWN

    def _match(self, i):
        return match_text(self._speakers[self._keys[i]], self._loaded[i], self._characters[i][0], self._keys[i],
                          self._sample_result)

    def _character_pairs(self, i):
        return card_pairs(self._people, self._choices[i], self._character[i])

    def _card(self, i):
        row = self._speakers[self._keys[i]]
        pairs = self._character_pairs(i)
        options, selected = character_box(pairs, self._character[i])
        return CardState(
            title=self._title(i), talk=MESSAGES["naming_talk"].format(minutes=f"{row['talk_minutes']:.1f}"),
            match=self._match(i), options=self._options(i),
            selected=self._selected(i), character_options=options, character_selected=selected,
            character_enabled=bool(pairs), character_names=options[1:], hint=self._hints[i],
            **self._play_fields(i))

    def _play_fields(self, i):
        playing = self._clips.playing(i)
        return {"clip_available": self._clips.available(i), "playing": playing,
                "play_text": MESSAGES["naming_stop" if playing else "naming_play"],
                "clip_text": self._clips.clip_text(i)}

    def state(self):
        return NamingState(
            title=MESSAGES["naming_title"].format(session=self._session.name),
            intro=MESSAGES["naming_intro"], cards=[self._card(i) for i in range(len(self._keys))],
            mic=self._mic.card(CardState, self._names, self._play_fields(len(self._keys))),
            names=list(self._names), notice=self._notice, modal=self._modal, modal_text=self._modal_text,
            finished=self._finished, voices=self._voices, voices_alert=self._voices_alert,
            engine_notes=self._engine_notes, sample=self._sample, sample_alert=self._sample_alert,
            split=self._split, split_offered=self._offer is not None)

    def _check_card(self, i):
        if not isinstance(i, int) or not 0 <= i < len(self._keys):
            raise ValueError(f"no card {i!r}")

    def _begin(self):
        """False when the action must be ignored: the screen is finished or a modal has to be answered first."""
        if self._finished:
            return False
        self._notice = ""
        return self._modal is None

    def _open_modal(self, modal, text="", card=None):
        self._modal, self._modal_text, self._modal_card = modal, text, card

    def _set_choice(self, i, choice):
        self._character[i] = reset_character(self._choices[i], choice, self._loaded[i], self._characters[i],
                                             self._character[i], self._people, self._voiceprints)
        self._choices[i] = choice

    @staticmethod
    def _check_name_text(text):
        if not isinstance(text, str):
            raise ValueError(f"name must be text, not {type(text).__name__}")

    @staticmethod
    def _check_option(k, count, i):
        if not isinstance(k, int) or not 0 <= k < count:
            raise ValueError(f"no option {k!r} on card {i}")

    def choose(self, i, k):
        self._check_card(i)
        options = self._options(i)
        self._check_option(k, len(options), i)
        if not self._begin():
            return
        names = len(self._names)
        if k == names + 1:
            self._open_modal("new_name", MESSAGES["naming_new_prompt"], i)
        elif k == 0:
            self._set_choice(i, (UNNAMED,))
        elif k <= names:
            self._set_choice(i, (NAME, self._names[k - 1]))
        elif k == names + 2:
            self._set_choice(i, (MUSIC,))
        else:
            target = self._targets(i)[k - names - 3]
            self._choices = [(SAME, target) if self._choices[c] == (SAME, i) else self._choices[c]
                             for c in range(len(self._keys))]
            self._set_choice(i, (SAME, target))

    def choose_character(self, i, k):
        self._check_card(i)
        pairs = self._character_pairs(i)
        self._check_option(k, len(pairs), i)
        if self._begin():
            self._character[i] = pairs[k]

    def type_character(self, i, text):
        """Accept a character typed into card `i`: an offered character, own voice, or a new name with no id."""
        self._check_card(i)
        if not isinstance(text, str):
            raise ValueError(f"character must be text, not {type(text).__name__}")
        if not self._begin():
            return
        pair = read_typed(text, self._choices[i], self._character_pairs(i), self._character[i], self._voiceprints)
        if pair is not None:
            self._character[i] = pair

    def answer_new_name(self, text):
        if self._finished or self._modal != "new_name":
            return
        self._notice = ""
        card = self._modal_card
        self._open_modal(None)
        if text is None:
            return
        name = fold_name(text)
        if name in ("", "-"):
            self._notice = MESSAGES["naming_bad_name"]
            return
        self._set_choice(card, (NAME, use_name(self._names, name)))

    def type_name(self, i, text):
        """Accept a name typed into card `i`: a listed option or name is picked, anything else is a new player."""
        self._check_card(i)
        self._check_name_text(text)
        if not self._begin():
            return
        action, value = typed_entry(text, self._options(i), len(self._names) + 1)
        if action == "bad":
            self._notice = MESSAGES["naming_bad_name"]
        elif action == "pick":
            self.choose(i, value)
        elif action == "name":
            self._set_choice(i, (NAME, use_name(self._names, value)))

    def choose_mic(self, k):
        self._mic.check()
        self._check_option(k, len(self._names), "mic")
        if self._begin():
            self._mic.name = self._names[k]

    def type_mic(self, text):
        self._mic.check()
        self._check_name_text(text)
        if self._begin():
            self._notice = self._mic.type_name(self._names, text)

    def play_mic(self):
        self._mic.check()
        self._play_slot(len(self._keys), self._mic.clip_file)

    def _rows_to_write(self):
        rows = {}
        for i, key in enumerate(self._keys):
            row = dict(self._speakers[key])
            row["name"] = self._resolved(i)
            character, character_id = self._resolved_character(i)
            if character:
                row["character"], row["character_id"] = character, character_id
            else:
                for field_name in ("character", "character_id"):
                    if field_name in row:
                        row[field_name] = ""
            if (row["name"], character) != (self._loaded[i], self._characters[i][0]):
                row["matched_voiceprint"] = None
            rows[key] = row
        return rows

    def request_save(self):
        if not self._begin():
            return
        for i, choice in enumerate(self._choices):
            if choice[0] == SAME and self._resolved(i) == "":
                self._notice = MESSAGES["naming_same_as_unnamed"].format(
                    title=self._title(i), target=self._title(choice[1]))
                return
        lone = unplayed_character(self._choices, self._character)
        if lone is not None:
            self._notice = MESSAGES["naming_character_without_player"].format(
                title=self._title(lone), character=self._character[lone][0])
            return
        players, characters = planned_voices(self._voiceprints, self._rows_to_write(), self._labels,
                                             self._centroids, session=self._session.name)
        self._open_modal("save_confirm", confirm_text(players, characters))

    def answer_save(self, yes):
        if self._finished or self._modal != "save_confirm":
            return
        self._notice = ""
        self._open_modal(None)
        if not yes:
            return
        try:
            self._mic.save()
            atomic_write_json(self._session / "speakers.json", self._rows_to_write())
        except OSError:
            self._notice = MESSAGES["naming_save_write_failed"].format(folder=self._session)
            return
        self._on_saved(self._session)
        self._finished = True

    def _changed(self):
        return self._mic.unsaved() or any(
            (self._resolved(i), *self._resolved_character(i)) != (self._loaded[i], *self._characters[i])
            for i in range(len(self._keys)))

    def request_close(self):
        """True when the dialog can close now; otherwise a discard confirmation is asked first."""
        if self._finished:
            return True
        if not self._begin():
            return False
        if not self._changed():
            return True
        self._open_modal("discard_confirm", MESSAGES["naming_discard_confirm"])
        return False

    def answer_discard(self, yes):
        if self._finished or self._modal != "discard_confirm":
            return False
        self._notice = ""
        self._open_modal(None)
        return bool(yes)

    def open_split(self):
        """The Re-split view-model prefilled for Split further, or None when nothing is offered or a question is open."""
        if self._offer is None or self._finished or self._modal is not None:
            return None
        return ResplitViewModel(self._session, self._split_confirmed, count=self._offer.count)

    def _split_confirmed(self, session_dir, count):
        self._on_split(session_dir, count)
        self._finished = True

    def play(self, i):
        """Play card `i`'s next clip, or stop it when it is the one playing; one clip plays at a time."""
        self._check_card(i)
        self._play_slot(i)

    def _play_slot(self, i, fetch=None):
        try:
            if self._begin() and not self._clips.toggle(i, fetch):
                self._notice = MESSAGES["naming_clip_failed"]
        except ClipNotCut:
            self._notice = MESSAGES["naming_mic_clip_failed"]

    def tick(self):
        """Poll the player; True when a finished clip changed what the cards show."""
        return self._clips.tick()

    def close(self):
        """Stop any clip and release the player; safe to call again and after the screen finished."""
        self._clips.close()
