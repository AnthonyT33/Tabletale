import os

import numpy as np
import pytest
from processing_fakes import dump
from resplit_fakes import prepare_resplit, processed_rig


def one_voice(label):
    return ([[0.0, 10.0, label], [20.0, 24.0, label]], [label], np.array([[3, 4, 0]], np.float32))


def rig_whose_last_run_found(tmp_path, old_labels, new_label):
    rig = processed_rig(tmp_path)
    dump(rig.work / "diarization.json", {"turns": [], "labels": old_labels})
    (rig.session_dir / "speakers" / "A.flac").write_bytes(b"old A")
    return rig, prepare_resplit(rig, one_voice(new_label))


@pytest.mark.parametrize("hostile, planted", [
    pytest.param("../outside", ["outside.flac", "outside.2.flac"], id="a-a-label-that-climbs-out-of-the-clips-folder"),
    pytest.param("D:x", ["speakers/D:x.flac", "speakers/D:x.2.flac"], id="b-a-label-with-a-drive-letter",
                 marks=pytest.mark.skipif(os.name == "nt", reason="the OS cannot hold that file name")),
])
def test_a_resplit_deletes_only_clips_named_by_plain_old_labels_and_skips_hostile_or_non_text_ones(
        tmp_path, hostile, planted):
    rig, proc = rig_whose_last_run_found(tmp_path, [hostile, 5, "A"], "B")
    victims = [rig.session_dir / name for name in planted]
    for victim in victims:
        victim.write_bytes(b"not a speaker clip")
    (rig.session_dir / "speakers" / "A.2.flac").write_bytes(b"old A2")

    result = proc.run(resplit=2)

    assert result is not None
    assert not (rig.session_dir / "speakers" / "A.flac").exists()
    assert not (rig.session_dir / "speakers" / "A.2.flac").exists()
    for victim in victims:
        assert victim.read_bytes() == b"not a speaker clip"
    assert (rig.session_dir / "speakers" / "B.flac").exists()


@pytest.mark.parametrize("stored", ["AB", {"A": 1}, 7, None],
                         ids=["a-a-string", "b-an-object", "c-a-number", "d-null"])
def test_a_resplit_whose_old_labels_are_not_a_list_deletes_no_clip_and_still_finishes(tmp_path, stored):
    rig, proc = rig_whose_last_run_found(tmp_path, stored, "C")

    result = proc.run(resplit=2)

    assert result is not None
    assert (rig.session_dir / "speakers" / "A.flac").exists()
    assert (rig.session_dir / "speakers" / "A.flac").read_bytes() == b"old A"
    assert rig.read_json("work/diarization.json")["labels"] == ["C"]


def test_a_resplit_whose_first_clip_cannot_be_written_leaves_neither_the_new_run_nor_the_old_names(tmp_path):
    rig = processed_rig(tmp_path)
    assert (rig.session_dir / "speakers.json").exists()
    proc = prepare_resplit(rig)
    rig.engines.clip_error = OSError("disk full")

    with pytest.raises(OSError):
        proc.run(resplit=4)

    assert not (rig.work / "diarization.json").exists()
    assert not (rig.session_dir / "speakers.json").exists()


def test_a_resplit_has_already_removed_the_old_diarization_and_the_old_names_when_each_new_clip_is_written(
        tmp_path):
    rig = processed_rig(tmp_path)
    proc = prepare_resplit(rig)
    seen = []
    real = rig.engines.write_clip

    def spy(path, samples):
        seen.append(((rig.work / "diarization.json").exists(), (rig.session_dir / "speakers.json").exists()))
        return real(path, samples)

    rig.engines.write_clip = spy

    proc.run(resplit=4)

    assert seen
    assert set(seen) == {(False, False)}
