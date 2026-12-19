"""Naming-screen fixtures for the Split further offer: a processed session with a chosen talk split."""
import json

import numpy as np
from naming_fakes import NamingRig, row
from resplit_fakes import write_run

C1_TALK = (75.5, 10.5, 3.4, 2.4)
C7_TALK = (86.0, 5.7)
EVEN_LOW_TALK = (5.0, 5.0)
JORDAN = "Jordan"


def requested(low, high, source="campaign"):
    return {"min": low, "max": high, "source": source}


def sample_record(outcome):
    matched = outcome == "matched"
    return {"person": JORDAN, "outcome": outcome, "label": "SPEAKER_00" if matched else None,
            "similarity": 0.9 if matched else None}


class Splits:
    """The `on_split(session_dir, count)` seam: records each confirmed split."""

    def __init__(self):
        self.calls = []

    def __call__(self, session_dir, count):
        self.calls.append((session_dir, count))


def split_rig(root, talk, *, found_range=(4, 5), placeholders=None, sample=None, notes=None):
    labels = [f"SPEAKER_{i:02d}" for i in range(len(talk))]
    names = placeholders or [f"Speaker {i + 1}" for i in range(len(talk))]
    rows = {label: row("", names[i], minutes, None, f"speakers/{label}.flac")
            for i, (label, minutes) in enumerate(zip(labels, talk, strict=True))}
    rig = NamingRig(root, speakers=rows)
    np.save(rig.work / "embeddings.npy", np.eye(len(talk), dtype=np.float32))
    write_run(rig.work, labels, requested=None if found_range is None else requested(*found_range), notes=notes)
    if sample is not None:
        path = rig.work / "diarization.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["voice_sample"] = sample_record(sample)
        path.write_text(json.dumps(data), encoding="utf-8")
    (rig.campaign / "campaign.toml").write_text(
        '[party]\n"Quinn" = "DM"\n"Zed" = "Z"\n"Dave" = "D"\n"Jordan" = "J"\n', encoding="utf-8")
    return rig
