"""Shared fixtures for the speaker-count range, engine notes and Re-split tests."""
import json
from pathlib import Path

import numpy as np
from processing_fakes import DIARIZATION, MANIFEST, Rig, dump, make_cfg, speaker_row

CLUSTERS_NOTE = "Found only 2 clusters. The speaker count may be wrong."
NOISE_NOTE = "std(): degrees of freedom is <= 0"
VOICEPRINT = {"Bryn": {"embedding": [3, 4, 0], "count": 1}}
THREE = ([[0.0, 10.0, "SPEAKER_00"], [20.0, 24.0, "SPEAKER_01"], [24.0, 30.0, "SPEAKER_02"]],
         ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02"],
         np.array([[0, 0, 1], [3, 4, 0], [-3, 4, 0]], np.float32))


def processed_rig(tmp_path, *, count=3, source=None, diarization=DIARIZATION, **engine_kwargs):
    """A session as an earlier run left it: caches, named voices, old clips, stale outputs, one voiceprint."""
    rig = Rig(tmp_path, cfg=make_cfg(num_table_speakers=count), **engine_kwargs)
    if source:
        dump(rig.session_dir / "manifest.json", {**MANIFEST, "source": source})
    rig.seed(diarization=diarization)
    clips = rig.session_dir / "speakers"
    clips.mkdir()
    rows = {}
    for label, name in zip(diarization[1], ("Zed", "Ann", "Cy"), strict=False):
        (clips / f"{label}.flac").write_bytes(b"old")
        rows[label] = speaker_row(name, label)
    dump(rig.session_dir / "speakers.json", rows)
    (rig.session_dir / "transcript.md").write_text("STALE transcript", encoding="utf-8")
    (rig.session_dir / "for_ai.md").write_text("STALE hand-off", encoding="utf-8")
    dump(rig.voiceprints, VOICEPRINT)
    return rig


def prepare_resplit(rig, diarization=THREE):
    """Gives the engines their next answer and clears what the first run logged."""
    rig.engines.diarization = diarization
    rig.engines.diarize_calls.clear()
    rig.log.clear()
    return rig.processor()


def write_run(work, labels, *, requested=None, notes=None):
    data = {"turns": [], "labels": list(labels)}
    if requested is not None:
        data["requested"] = requested
    if notes is not None:
        data["engine_notes"] = notes
    dump(Path(work) / "diarization.json", data)


def make_resplit_session(root, *, labels=("SPEAKER_00", "SPEAKER_01"), requested=None, notes=None,
                         source=None, manifest="ok", diarization="ok"):
    session = Path(root) / "Camp" / "sessions" / "2026-12-17_1900"
    (session / "work").mkdir(parents=True)
    if manifest == "ok":
        data = {"session_start_epoch": 1000, "ended": True, "chunks": MANIFEST["chunks"]}
        if source:
            data["source"] = source
        dump(session / "manifest.json", data)
    elif manifest == "bad":
        (session / "manifest.json").write_text("{not json", encoding="utf-8")
    if diarization == "ok":
        write_run(session / "work", labels, requested=requested, notes=notes)
    elif diarization == "bad":
        (session / "work" / "diarization.json").write_text("{not json", encoding="utf-8")
    return session


def raw_diarization(root, text):
    session = Path(root) / "session"
    (session / "work").mkdir(parents=True)
    if text is not None:
        (session / "work" / "diarization.json").write_text(
            text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
    return session
