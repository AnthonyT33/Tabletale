"""The naming-screen fixture plus the microphone track: an app folder and fake audio seams."""
import json
from pathlib import Path

import numpy as np
from naming_fakes import NamingRig, message
from processing_fakes import MANIFEST, SR, dump

MIC_VALUE, TABLE_VALUE = 0.125, 0.25
TWO_CLIPS = [(5.0, 8.0), (12.0, 30.0)]
CLIP_1, CLIP_2 = "mic_000005000_3000.wav", "mic_000012000_6000.wav"
NO_PARTY = ""
FINAL = ('[final]\nmodel = "m-test"\ndevice = "cpu"\ncompute_type = "int8"\nlanguage = "en"\n'
         'beam_size = 5\ninitial_prompt = ""\nnum_table_speakers = 3\nhf_token = "cfg-tok"\n'
         'match_threshold = 0.55\n')


def pos(number, count):
    return message("naming_clip_position", number=number, count=count)


def mic_name(vm):
    card = vm.state().mic
    return card.options[card.selected] if card.selected >= 0 else ""


def mic_pick(vm, name):
    vm.choose_mic(vm.state().mic.options.index(name))


def samples_in(path):
    return np.frombuffer(Path(path).read_bytes(), np.float32)


class MicRig(NamingRig):
    """`my_name` is a TOML literal, or None to leave the key out."""

    def __init__(self, root, *, party=None, my_name='"Rowan"', spans=None, stored=None):
        super().__init__(root)
        self.app_dir = self.root / "app"
        self.app_dir.mkdir()
        line = "" if my_name is None else f"my_name = {my_name}\n"
        (self.app_dir / "config.toml").write_text(f"[session]\n{line}\n{FINAL}", encoding="utf-8")
        if party is not None:
            (self.campaign / "campaign.toml").write_text(party, encoding="utf-8")
        if spans is not None:
            dump(self.work / "mic_segments.json",
                 [{"start": a, "end": b, "speaker": "__mic__", "text": "Line"} for a, b in spans])
        self.person_path = self.session / "mic_person.json"
        self.clips = self.session / "clips"
        if stored is not None:
            self.store(stored)
        self.reads = []
        self.writes = []
        self.read_error = None
        self.write_error = None

    def store(self, person):
        self.person_path.write_bytes(json.dumps({"person": person}, separators=(",", ":")).encode("utf-8"))

    def stored(self):
        return json.loads(self.person_path.read_text(encoding="utf-8"))

    def manifest(self, **extra):
        dump(self.session / "manifest.json",
             {"session_start_epoch": 1000, "ended": True, "chunks": MANIFEST["chunks"], **extra})

    def read_range(self, path, first, count):
        path = Path(path)
        self.reads.append(path)
        if self.read_error is not None:
            raise self.read_error
        rel = path.relative_to(self.session).as_posix()
        track = rel.split("/")[0]
        entry = next(c for c in MANIFEST["chunks"][track] if c["file"] == rel)
        length = int(round(entry["duration"] * SR))
        value = MIC_VALUE if track == "mic" else TABLE_VALUE
        return np.full(max(0, min(count, length - first)), value, np.float32)

    def write_clip(self, path, samples):
        path = Path(path)
        self.writes.append(path)
        path.write_bytes(np.asarray(samples, np.float32).tobytes())
        if self.write_error is not None:
            raise self.write_error

    def open_mic(self):
        from app.naming_mic import open_mic_track
        return open_mic_track(self.session, self.campaign, self.app_dir,
                              read_range=self.read_range, write_clip=self.write_clip)

    def vm(self):
        from app.naming_vm import NamingViewModel
        return NamingViewModel(self.session, self.campaign, on_saved=self.saved.append,
                               player=self.player, mic=self.open_mic())
