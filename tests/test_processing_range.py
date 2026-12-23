import pytest
from processing_fakes import LABELS, TURNS, Rig, make_cfg
from resplit_fakes import CLUSTERS_NOTE, NOISE_NOTE


def fresh_rig(tmp_path, **engine_kwargs):
    rig = Rig(tmp_path, cfg=make_cfg(num_table_speakers=3), **engine_kwargs)
    rig.seed(diar=False)
    return rig


def test_a_fresh_speaker_stage_records_the_range_it_used_and_only_the_notes_about_speakers_or_clusters(tmp_path):
    rig = fresh_rig(tmp_path, notes=[CLUSTERS_NOTE, NOISE_NOTE])

    rig.run()

    data = rig.read_json("work/diarization.json")
    assert data["turns"] == TURNS
    assert data["labels"] == LABELS
    assert data["requested"] == {"min": 3, "max": 4, "source": "campaign", "players": 3}
    assert data["engine_notes"] == [CLUSTERS_NOTE]


def test_a_fresh_speaker_stage_whose_engine_gave_no_notes_records_an_empty_list(tmp_path):
    rig = fresh_rig(tmp_path)

    rig.run()

    data = rig.read_json("work/diarization.json")
    assert data["engine_notes"] == []
    assert data["requested"] == {"min": 3, "max": 4, "source": "campaign", "players": 3}


def test_a_fresh_speaker_stage_announces_the_voices_once_after_its_done_stage(tmp_path):
    rig = fresh_rig(tmp_path, notes=[CLUSTERS_NOTE, NOISE_NOTE])

    rig.run()

    voices = [e for e in rig.log if e[:2] == ("notice", "voices")]
    assert voices == [("notice", "voices", {"found": 2, "min": 3, "max": 4, "notes": [CLUSTERS_NOTE],
                                           "players": 3, "source": "campaign"})]
    assert rig.log.index(voices[0]) > rig.log.index(("stage", "speakers", "done"))


def test_a_cached_speaker_stage_announces_no_voices(tmp_path):
    rig = Rig(tmp_path, cfg=make_cfg(num_table_speakers=3), notes=[CLUSTERS_NOTE])
    rig.seed()

    rig.run()

    assert ("stage", "speakers", "cached") in rig.log
    assert [e for e in rig.log if e[:2] == ("notice", "voices")] == []


def test_a_plain_speaker_stage_whose_diarization_fails_leaves_no_diarization_file_and_no_embeddings(tmp_path):
    rig = fresh_rig(tmp_path, diarize_error=OSError("gpu fell off"))

    with pytest.raises(OSError) as caught:
        rig.run()

    assert caught.value is rig.engines.diarize_error
    assert not (rig.work / "diarization.json").exists()
    assert not (rig.work / "embeddings.npy").exists()


def test_a_plain_speaker_stage_that_fails_while_writing_clips_leaves_no_diarization_file_so_the_next_run_redoes_it(
        tmp_path):
    rig = fresh_rig(tmp_path, clip_error=OSError("disk full"))

    with pytest.raises(OSError):
        rig.run()

    assert not (rig.work / "diarization.json").exists()
