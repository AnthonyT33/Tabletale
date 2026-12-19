import json

import numpy as np
import pytest
from viewer_fakes import ViewerRig, message, tf_manifest

SR = 16000


def merged_manifest():
    return {"session_start_epoch": 1000, "ended": True, "raw_audio": "merged",
            "chunks": {t: [{"index": 0, "file": f"{t}.flac", "start": 0.0, "duration": 14400.0}]
                       for t in ("mic", "table")}}


def test_a_merged_session_is_read_only_from_its_two_track_files_and_only_the_clips_frames(tmp_path):
    from app.viewer_vm import CLIP_SECONDS
    rig = ViewerRig(tmp_path)
    rig.write_manifest(merged_manifest())

    rig.vm().play(1)

    assert sorted(p.name for p, _, _ in rig.ranges) == ["mic.flac", "table.flac"]
    assert {p.parent for p, _, _ in rig.ranges} == {rig.session}
    assert all(count <= CLIP_SECONDS * SR for _, _, count in rig.ranges)
    assert all(first == 59598400 for _, first, _ in rig.ranges)
    assert [len(s) for _, s in rig.writes] == [320000]
    assert np.array_equal(rig.writes[0][1], np.full(320000, 0.375, np.float32))


@pytest.mark.parametrize("keep_chunks", [
    pytest.param(False, id="the-chunk-lists-were-emptied"),
    pytest.param(True, id="chunks-are-still-listed-after-a-partial-delete"),
])
def test_playing_a_line_of_a_session_whose_recording_was_deleted_says_so_and_reads_nothing(tmp_path, keep_chunks):
    rig = ViewerRig(tmp_path)
    manifest = {**tf_manifest(), "raw_audio": "deleted"}
    if not keep_chunks:
        manifest["chunks"] = {"mic": [], "table": []}
    rig.write_manifest(manifest)
    vm = rig.vm()

    vm.play(1)

    assert vm.state().notice == message("viewer_audio_deleted")
    assert rig.reads == [] and rig.writes == [] and rig.played == []
    assert not rig.clips.exists() or list(rig.clips.iterdir()) == []


@pytest.mark.parametrize("raw_audio, intro_key", [
    pytest.param(None, "viewer_intro", id="absent"),
    pytest.param("chunks", "viewer_intro", id="chunks"),
    pytest.param("merged", "viewer_intro", id="merged"),
    pytest.param("deleted", "viewer_intro_deleted", id="deleted"),
])
def test_the_intro_says_the_recording_is_gone_only_for_a_session_whose_recording_was_deleted(
        tmp_path, raw_audio, intro_key):
    rig = ViewerRig(tmp_path)
    if raw_audio is not None:
        rig.write_manifest({**tf_manifest(), "raw_audio": raw_audio})

    assert rig.vm().state().intro == message(intro_key)


def test_a_clip_has_the_same_samples_before_and_after_the_session_is_merged(tmp_path):
    sf = pytest.importorskip("soundfile")
    import shutil

    from app.viewer_vm import TranscriptViewModel
    from core.engines import Engines
    from core.session_storage import reclaim_raw_audio
    from storage_fakes import build_session, flac_writer, read_manifest, samples_for
    spec = {"mic": [(0, 0.0, samples_for(1, 15 * SR)), (1, 15.0, samples_for(2, 15 * SR)),
                    (4, 40.0, samples_for(3, 20 * SR))],
            "table": [(0, 0.5, samples_for(4, 15 * SR)), (4, 40.0, samples_for(5, 20 * SR))]}
    session = build_session(tmp_path / "Camp", spec, writer=flac_writer).session
    rows = [{"start": 12.0, "end": 14.0, "speaker": "Ann", "text": "across the chunk edge"},
            {"start": 38.5, "end": 40.5, "speaker": "Bo", "text": "out of the resume gap"}]
    (session / "transcript.json").write_text(json.dumps(rows), encoding="utf-8")
    engines = Engines()

    def clips():
        vm = TranscriptViewModel(session, play_clip=lambda path: True, read_range=engines.read_audio_range,
                                 write_clip=engines.write_clip)
        out = []
        for line in (0, 1):
            vm.play(line)
            (written,) = sorted((session / "clips").glob("line_*.wav"))
            out.append(sf.read(written, dtype="float32")[0])
            shutil.rmtree(session / "clips")
        return out

    before = clips()
    assert all(np.any(samples != 0) for samples in before)
    reclaim_raw_audio(session, "merge")
    assert read_manifest(session)["raw_audio"] == "merged"

    after = clips()

    for line in (0, 1):
        assert np.array_equal(after[line], before[line])
