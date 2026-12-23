import json

import numpy as np
import pytest
from processing_fakes import DIARIZATION, LABELS, engine_calls, snapshot
from resplit_fakes import CLUSTERS_NOTE, NOISE_NOTE, THREE, prepare_resplit, processed_rig

DELETED = {"chunks": {"mic": [], "table": []}, "raw_audio": "deleted"}


def resplit_all_voices(tmp_path, source=None, **engine_kwargs):
    rig = processed_rig(tmp_path, source=source, **engine_kwargs)
    proc = prepare_resplit(rig)
    return rig, proc


@pytest.mark.parametrize("source", [None, "import"], ids=["live", "import"])
def test_a_resplit_reuses_both_transcriptions_and_looks_for_the_typed_count_to_one_more(tmp_path, source):
    rig, proc = resplit_all_voices(tmp_path, source=source)

    proc.run(resplit=4)

    assert ("stage", "mic", "cached") in rig.log and ("stage", "game", "cached") in rig.log
    assert [e for e in rig.log if e[0] in ("load_whisper", "transcribe")] == []
    assert [(c["min_speakers"], c["max_speakers"]) for c in rig.engines.diarize_calls] == [(4, 5)]


def test_a_resplit_leaves_labels_centroids_and_names_from_the_same_run_and_never_touches_voiceprints(tmp_path):
    rig, proc = resplit_all_voices(tmp_path)
    voiceprints_before = rig.voiceprints.read_bytes()

    proc.run(resplit=4)

    rows = rig.read_json("speakers.json")
    assert sorted(rows) == THREE[1]
    assert np.load(rig.work / "embeddings.npy").shape[0] == len(THREE[1])
    assert rig.read_json("work/diarization.json")["labels"] == THREE[1]
    assert [rows[label]["name"] for label in THREE[1]] == ["", "Bryn", ""]
    assert rig.voiceprints.read_bytes() == voiceprints_before


def test_a_resplit_records_its_own_range_and_notes_and_rebuilds_the_transcript_and_the_hand_off(tmp_path):
    rig, proc = resplit_all_voices(tmp_path, notes=[CLUSTERS_NOTE, NOISE_NOTE])

    proc.run(resplit=4)

    data = rig.read_json("work/diarization.json")
    assert data["requested"] == {"min": 4, "max": 5, "source": "resplit", "players": 3}
    assert data["engine_notes"] == [CLUSTERS_NOTE]
    transcript = rig.text("transcript.md")
    assert "**Bryn:** Fine thanks" in transcript
    assert "Zed" not in transcript and "Ann" not in transcript
    assert transcript != "STALE transcript"
    assert rig.text("for_ai.md") != "STALE hand-off"
    assert "Bryn" in rig.text("for_ai.md")


@pytest.mark.parametrize("other", [{"relabel": True}, {"redo": True}], ids=["with-relabel", "with-redo"])
def test_a_resplit_combined_with_relabel_or_redo_is_refused_before_anything_is_touched(tmp_path, other):
    rig, proc = resplit_all_voices(tmp_path)
    before = snapshot(rig.root)

    with pytest.raises(ValueError):
        proc.run(resplit=4, **other)

    assert snapshot(rig.root) == before
    assert engine_calls(rig.log) == []


@pytest.mark.parametrize("count", [0, 21, True], ids=["zero", "twenty-one", "boolean-true"])
def test_a_resplit_count_outside_one_to_twenty_or_a_boolean_is_refused_before_anything_is_touched(
        tmp_path, count):
    rig, proc = resplit_all_voices(tmp_path)
    before = snapshot(rig.root)

    with pytest.raises(ValueError):
        proc.run(resplit=count)

    assert snapshot(rig.root) == before
    assert engine_calls(rig.log) == []


def test_a_resplit_whose_diarization_fails_leaves_the_session_byte_for_byte_as_it_was(tmp_path):
    from core.processing import ProcessingError
    rig, proc = resplit_all_voices(tmp_path)
    before = snapshot(rig.root)
    rig.engines.diarize_error = ProcessingError("diarization_model_unavailable", "model unavailable")

    with pytest.raises(ProcessingError) as caught:
        proc.run(resplit=4)

    assert caught.value.kind == "diarization_model_unavailable"
    assert snapshot(rig.root) == before


def test_a_resplit_cancelled_while_diarize_runs_leaves_the_session_byte_for_byte_as_it_was(tmp_path):
    from core.processing import ProcessingCancelled
    rig, proc = resplit_all_voices(tmp_path)
    before = snapshot(rig.root)
    rig.engines.diarize_hook = proc.cancel

    with pytest.raises(ProcessingCancelled):
        proc.run(resplit=4)

    assert snapshot(rig.root) == before


def test_a_resplit_of_a_session_whose_audio_was_deleted_is_refused_before_diarize_and_changes_nothing(tmp_path):
    from core.processing import ProcessingError
    rig, proc = resplit_all_voices(tmp_path)
    (rig.session_dir / "manifest.json").write_text(json.dumps(DELETED), encoding="utf-8")
    before = snapshot(rig.root)

    with pytest.raises(ProcessingError) as caught:
        proc.run(resplit=4)

    assert caught.value.kind == "audio_removed"
    assert engine_calls(rig.log) == []
    assert snapshot(rig.root) == before


def test_a_cancel_arriving_after_the_new_speakers_are_saved_does_not_stop_the_transcript_being_rebuilt(tmp_path):
    rig, proc = resplit_all_voices(tmp_path)
    rig.events.stage_hook = lambda stage, status: (
        proc.cancel() if (stage, status) == ("speakers", "done") else None)

    result = proc.run(resplit=4)

    assert result is not None
    assert proc.state == "done"
    assert "**Bryn:** Fine thanks" in rig.text("transcript.md")


def test_a_resplit_removes_only_the_clips_of_labels_that_are_gone_and_rewrites_the_ones_that_stay(tmp_path):
    rig = processed_rig(tmp_path, diarization=THREE)
    clips = rig.session_dir / "speakers"
    (clips / "SPEAKER_99.flac").write_bytes(b"unrelated")
    proc = prepare_resplit(rig, DIARIZATION)

    proc.run(resplit=2)

    assert not (clips / "SPEAKER_02.flac").exists()
    assert [(clips / f"{label}.flac").read_bytes() for label in LABELS] == [b"clip", b"clip"]
    assert (clips / "SPEAKER_99.flac").read_bytes() == b"unrelated"


def test_a_resplit_that_fails_while_writing_clips_leaves_no_diarization_file_so_the_next_run_redoes_the_stage(
        tmp_path):
    rig, proc = resplit_all_voices(tmp_path)
    rig.engines.clip_error = OSError("disk full")

    with pytest.raises(OSError):
        proc.run(resplit=4)

    assert not (rig.work / "diarization.json").exists()
    assert (rig.work / "mic_segments.json").exists() and (rig.work / "table_words.json").exists()
