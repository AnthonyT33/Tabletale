import numpy as np
import pytest
from processing_fakes import Rig, dump
from resplit_fakes import prepare_resplit, processed_rig

OLD = b"old"
NEW = b"clip"
CENTROIDS_AC = np.array([[0, 0, 1], [3, 4, 0]], np.float32)
TURNS_AC = [[0.0, 10.0, "A"], [20.0, 24.0, "A"],
            [30.0, 40.0, "C"], [50.0, 53.0, "C"], [60.0, 70.0, "C"]]


def speakers_folder(rig):
    return rig.session_dir / "speakers"


def listing(folder):
    return sorted(p.name for p in folder.iterdir())


def replant(folder, names):
    for stale in folder.iterdir():
        stale.unlink()
    for name in names:
        (folder / name).write_bytes(OLD)


def test_a_resplit_leaves_exactly_the_new_runs_clips_and_removes_every_clip_of_voices_that_are_gone(tmp_path):
    rig = processed_rig(tmp_path)
    folder = speakers_folder(rig)
    replant(folder, ["A.flac", "A.2.flac", "A.3.flac", "A.4.flac", "B.flac", "B.2.flac",
                     "SPEAKER_99.2.flac", "notes.txt"])
    dump(rig.work / "diarization.json", {"turns": [], "labels": ["A", "B"]})
    proc = prepare_resplit(rig, (TURNS_AC, ["A", "C"], CENTROIDS_AC))

    result = proc.run(resplit=2)

    assert result is not None
    assert listing(folder) == ["A.2.flac", "A.flac", "C.2.flac", "C.3.flac", "C.flac",
                               "SPEAKER_99.2.flac", "notes.txt"]
    for name in ("A.flac", "A.2.flac", "C.flac", "C.2.flac", "C.3.flac"):
        assert (folder / name).read_bytes() == NEW, name
    assert (folder / "SPEAKER_99.2.flac").read_bytes() == OLD
    assert (folder / "notes.txt").read_bytes() == OLD


@pytest.mark.parametrize("turns, labels, stale, remaining", [
    pytest.param([[0.0, 10.0, "SPEAKER_00"]], ["SPEAKER_00"],
                 ["SPEAKER_00.2.flac", "SPEAKER_00.3.flac", "SPEAKER_00.4.flac"], ["SPEAKER_00.flac"],
                 id="a-a-new-voice-with-one-usable-turn-loses-its-stale-later-clips"),
    pytest.param([[0.0, 10.0, "A"]], ["A", "B"], ["B.flac", "B.2.flac"], ["A.flac"],
                 id="b-a-new-voice-with-no-turns-loses-all-its-stale-clips"),
])
def test_a_plain_run_deletes_stale_clips_of_the_new_labels_that_this_run_did_not_write(
        tmp_path, turns, labels, stale, remaining):
    centroids = np.array([[1, 0], [0, 1]], np.float32)[:len(labels)]
    rig = Rig(tmp_path, diarization=(turns, labels, centroids))
    rig.seed(diar=False)
    folder = speakers_folder(rig)
    folder.mkdir()
    replant(folder, stale)

    rig.run()

    assert listing(folder) == remaining
