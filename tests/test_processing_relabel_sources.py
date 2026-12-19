import json
import shutil
from pathlib import Path

import pytest
from processing_fakes import SESSION_NAME, Rig, speaker_row


def write_speakers(session_dir, rows):
    (session_dir / "speakers.json").write_text(json.dumps(rows), encoding="utf-8")


def notices(rig):
    return [e for e in rig.log if e[0] == "notice"]


def test_a_crash_between_the_voiceprint_write_and_the_speakers_write_is_repaired_not_counted_twice(
        tmp_path, monkeypatch):
    import core.processing as processing
    rig = Rig(tmp_path)
    rig.seed()
    rig.voiceprints.unlink()
    write_speakers(rig.session_dir, {"SPEAKER_00": speaker_row("", "Speaker 1"),
                                     "SPEAKER_01": speaker_row("Dave", "Speaker 2")})
    speakers_path = rig.session_dir / "speakers.json"
    speakers_before = speakers_path.read_bytes()
    real_write = processing.atomic_write_json

    def crash_on_speakers(path, data):
        if Path(path) == speakers_path:
            raise OSError("power cut")
        return real_write(path, data)

    with monkeypatch.context() as patched:
        patched.setattr(processing, "atomic_write_json", crash_on_speakers)
        with pytest.raises(OSError):
            rig.run(relabel=True)

    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Dave"]["count"] == 1
    assert prints["Dave"]["sources"] == [f"{SESSION_NAME}/SPEAKER_01"]
    assert speakers_path.read_bytes() == speakers_before

    rig.log.clear()
    settled = rig.voiceprints.read_bytes()
    rig.run(relabel=True)

    assert rig.voiceprints.read_bytes() == settled
    assert notices(rig) == []
    assert rig.read_json("speakers.json")["SPEAKER_01"]["saved_voiceprint"] == "Dave"


def test_two_sessions_naming_the_same_label_both_count_toward_one_voiceprint_with_both_sources(tmp_path):
    rig = Rig(tmp_path)
    rig.seed()
    template = rig.session_dir
    for name in ("A", "B"):
        shutil.copytree(template, template.parent / name)
    shutil.rmtree(template)
    for name in ("A", "B"):
        rig.session_dir = template.parent / name
        write_speakers(rig.session_dir, {"SPEAKER_00": speaker_row("Dave", "Speaker 1"),
                                         "SPEAKER_01": speaker_row("", "Speaker 2")})
        rig.run(relabel=True)

    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Dave"]["count"] == 2
    assert prints["Dave"]["sources"] == ["A/SPEAKER_00", "B/SPEAKER_00"]
    assert prints["Dave"]["embedding"] == pytest.approx([0.6, 0.8, 0.0])
