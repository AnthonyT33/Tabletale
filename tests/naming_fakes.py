"""The naming-screen fixture: a campaign with a processed session and the view-model's two seams."""
import json
from pathlib import Path

import numpy as np
from processing_fakes import MANIFEST, MIC_JSON, TURNS, WORDS_JSON, dump

KEY = "2026-12-01_1900"
LABELS = ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02", "SPEAKER_03"]
NAMES = ["Quinn", "Zed", "Dave", "Ann"]
PARTY = '[party]\n"Quinn" = "DM"\n"Zed" = "Z"\n"Dave" = "D"\n'
EVIL = "../../evil.bat"


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def same_as(title):
    return message("naming_same_as", title=title)


def row(name, placeholder, talk, matched, clip, **extra):
    return {"name": name, "placeholder": placeholder, "talk_minutes": talk, "sample_clip": clip,
            "matched_voiceprint": matched, "saved_voiceprint": False, **extra}


def default_speakers():
    return {
        "SPEAKER_01": row("Dave", "Speaker 1", 12.5, 0.812, "speakers/SPEAKER_01.flac", note="keep"),
        "SPEAKER_00": row("", "Speaker 2", 3.0, None, "speakers/SPEAKER_00.flac"),
        "SPEAKER_02": row("-", "Speaker 3", 0.4, 0.7, "speakers/SPEAKER_02.flac"),
        "SPEAKER_03": row("", "Speaker 4", 1.0, None, EVIL),
    }


class FakePlayer:
    """The player protocol: play(path) -> bool, stop(), playing() -> bool, close(). `finish()` ends a clip."""

    def __init__(self):
        self.played = []
        self.stops = 0
        self.closes = 0
        self.play_result = True
        self.play_error = None
        self._playing = False

    def play(self, path):
        self.played.append(Path(path))
        self._playing = False
        if self.play_error is not None:
            raise self.play_error
        self._playing = bool(self.play_result)
        return self.play_result

    def stop(self):
        self.stops += 1
        self._playing = False

    def playing(self):
        return self._playing

    def close(self):
        self.closes += 1
        self._playing = False

    def finish(self):
        self._playing = False


class NamingRig:
    def __init__(self, root, *, dave_sources=None, speakers=None):
        self.root = Path(root)
        self.campaign = self.root / "Camp"
        self.session = self.campaign / "sessions" / KEY
        self.work = self.session / "work"
        self.work.mkdir(parents=True)
        (self.session / "speakers").mkdir()
        (self.campaign / "campaign.toml").write_text(PARTY, encoding="utf-8")
        dave = {"embedding": [0, 1, 0, 0], "count": 2}
        if dave_sources is not None:
            dave["sources"] = dave_sources
        self.voiceprints = self.campaign / "voiceprints.json"
        dump(self.voiceprints, {"Dave": dave, "Ann": {"embedding": [0, 0, 0, 1], "count": 1}})
        dump(self.session / "manifest.json",
             {"session_start_epoch": 1000, "ended": True, "chunks": MANIFEST["chunks"]})
        (self.session / "for_ai.md").write_text("x", encoding="utf-8")
        dump(self.work / "diarization.json", {"turns": TURNS, "labels": LABELS})
        np.save(self.work / "embeddings.npy", np.eye(4, dtype=np.float32))
        dump(self.work / "mic_segments.json", MIC_JSON)
        dump(self.work / "table_words.json", WORDS_JSON)
        for label in ("SPEAKER_01", "SPEAKER_00"):
            (self.session / "speakers" / f"{label}.flac").write_bytes(b"clip")
        self.speakers_path = self.session / "speakers.json"
        dump(self.speakers_path, default_speakers() if speakers is None else speakers)
        self.saved = []
        self.player = FakePlayer()

    def vm(self, on_split=None):
        from app.naming_vm import NamingViewModel
        extra = {} if on_split is None else {"on_split": on_split}
        return NamingViewModel(self.session, self.campaign, on_saved=self.saved.append,
                               player=self.player, **extra)

    def speakers(self):
        return json.loads(self.speakers_path.read_text(encoding="utf-8"))

    def bytes(self):
        return self.speakers_path.read_bytes()


def card_options(vm, i):
    return vm.state().cards[i].options


def option(vm, i, text):
    return card_options(vm, i).index(text)


def pick(vm, i, text):
    vm.choose(i, option(vm, i, text))


def selected_text(vm, i):
    card = vm.state().cards[i]
    return card.options[card.selected]
