import json
import threading

import numpy as np
import pytest
from processing_fakes import (CENTROIDS, LABELS, MIC_JSON, TURNS, WORDS_JSON, Rig, engine_calls, make_cfg,
                              snapshot, stages)

REDO_FILES = ["work/mic_segments.json", "work/table_words.json", "work/diarization.json",
              "work/embeddings.npy", "speakers.json"]
KEPT_FILES = ["transcript.md", "for_ai.md", "session_notes.md", "speakers/OLD.flac"]
TOKEN = "hf_secretXYZ"
UNAVAILABLE = ("Couldn't download pyannote/speaker-diarization-3.1. Check the token and that you "
               "accepted the model terms (README, step 4).")


def seed_sentinels(rig, names):
    for name in names:
        path = rig.session_dir / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(f"SENTINEL {name}".encode())
    return {name: f"SENTINEL {name}".encode() for name in names}


def test_redo_cancelled_at_the_first_stage_deletes_exactly_the_five_cache_files(tmp_path):
    from core.processing import ProcessingCancelled
    rig = Rig(tmp_path)
    kept = seed_sentinels(rig, REDO_FILES + KEPT_FILES)
    proc = rig.processor()
    rig.events.stage_hook = lambda stage, status: proc.cancel() if (stage, status) == ("mic", "started") else None
    with pytest.raises(ProcessingCancelled):
        proc.run(redo=True)
    for name in REDO_FILES:
        assert not (rig.session_dir / name).exists(), name
    for name in KEPT_FILES:
        assert (rig.session_dir / name).read_bytes() == kept[name], name


def test_completed_redo_regenerates_every_cache_file_and_keeps_old_speaker_clips(tmp_path):
    rig = Rig(tmp_path)
    seed_sentinels(rig, REDO_FILES + KEPT_FILES)
    rig.run(redo=True)
    assert rig.read_json("work/mic_segments.json") == MIC_JSON
    assert rig.read_json("work/table_words.json") == WORDS_JSON
    assert rig.read_json("work/diarization.json") == {
        "turns": TURNS, "labels": LABELS,
        "requested": {"min": 3, "max": 4, "source": "campaign", "players": 3},
        "engine_notes": []}
    assert np.array_equal(np.load(rig.work / "embeddings.npy"), CENTROIDS)
    assert list(rig.read_json("speakers.json")) == LABELS
    assert (rig.session_dir / "speakers/OLD.flac").read_bytes() == b"SENTINEL speakers/OLD.flac"
    assert rig.text("transcript.md").startswith("# Session transcript:")


def test_cancel_before_run_stops_before_redo_deletes_anything(tmp_path):
    from core.processing import ProcessingCancelled, ProcessingError
    rig = Rig(tmp_path)
    seed_sentinels(rig, REDO_FILES + KEPT_FILES)
    before = snapshot(tmp_path)
    proc = rig.processor()
    proc.cancel()
    with pytest.raises(ProcessingCancelled) as caught:
        proc.run(redo=True)
    assert not isinstance(caught.value, ProcessingError)
    assert rig.log == []
    assert snapshot(tmp_path) == before
    assert proc.state == "cancelled"


def test_cancel_after_the_first_mic_segment_stops_pulling_discards_the_partial_and_frees_memory(tmp_path):
    from core.processing import ProcessingCancelled
    rig = Rig(tmp_path)
    proc = rig.processor()
    rig.events.progress_hook = lambda stage, done, total: proc.cancel()
    with pytest.raises(ProcessingCancelled):
        proc.run()
    assert rig.engines.pulled["mic"] == 1
    assert not (rig.work / "mic_segments.json").exists()
    assert [e for e in rig.log if e[0] == "release_memory"] == [("release_memory",)]
    assert stages(rig.log) == [("stage", "mic", "started")]
    assert proc.state == "cancelled"
    rig.events.progress_hook = None
    result = rig.run()
    assert result.lines == 4
    assert (rig.work / "mic_segments.json").exists()


def test_cancel_during_diarization_keeps_the_finished_speaker_work_and_skips_render(tmp_path):
    from core.processing import ProcessingCancelled
    rig = Rig(tmp_path)
    rig.seed(diar=False)
    rig.engines.diarize_release = threading.Event()
    proc = rig.processor()
    outcome = {}

    def target():
        try:
            outcome["result"] = proc.run()
        except BaseException as e:
            outcome["error"] = e

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    assert rig.engines.diarize_entered.wait(5)
    proc.cancel()
    rig.engines.diarize_release.set()
    worker.join(5)
    assert not worker.is_alive()
    assert isinstance(outcome.get("error"), ProcessingCancelled)
    assert (rig.work / "diarization.json").exists() and (rig.work / "embeddings.npy").exists()
    assert sorted(p.name for p in rig.engines.clips) == ["SPEAKER_00.flac", "SPEAKER_01.flac"]
    assert ("stage", "speakers", "done") in rig.log
    assert ("stage", "render", "started") not in rig.log
    assert not (rig.session_dir / "transcript.md").exists()
    assert proc.state == "cancelled"
    rig.log.clear()
    rig.run()
    assert engine_calls(rig.log) == []


def test_cancel_when_the_mic_stage_finishes_keeps_its_file_and_never_starts_the_game_stage(tmp_path):
    from core.processing import ProcessingCancelled
    rig = Rig(tmp_path)
    proc = rig.processor()
    rig.events.stage_hook = lambda stage, status: proc.cancel() if (stage, status) == ("mic", "done") else None
    with pytest.raises(ProcessingCancelled):
        proc.run()
    assert rig.read_json("work/mic_segments.json") == MIC_JSON
    assert stages(rig.log) == [("stage", "mic", "started"), ("stage", "mic", "done")]
    assert [e for e in rig.log if e[0] == "release_memory"] == [("release_memory",)]


def test_state_walks_new_running_done_and_a_second_run_is_refused_without_side_effects(tmp_path):
    rig = Rig(tmp_path)
    proc = rig.processor()
    seen = []
    rig.events.stage_hook = lambda stage, status: seen.append(proc.state)
    assert proc.state == "new"
    proc.run()
    assert set(seen) == {"running"}
    assert proc.state == "done"
    before, calls = snapshot(tmp_path), len(rig.log)
    with pytest.raises(RuntimeError):
        proc.run()
    assert len(rig.log) == calls
    assert snapshot(tmp_path) == before
    assert proc.state == "done"
    proc.cancel()
    assert proc.state == "done"


def test_an_engine_failure_propagates_unchanged_and_keeps_the_finished_transcription(tmp_path):
    rig = Rig(tmp_path, diarize_error=OSError("gpu fell off"))
    proc = rig.processor()
    with pytest.raises(OSError) as caught:
        proc.run()
    assert caught.value is rig.engines.diarize_error
    assert proc.state == "failed"
    assert (rig.work / "mic_segments.json").exists() and (rig.work / "table_words.json").exists()


def test_callbacks_that_raise_never_change_what_the_run_writes(tmp_path):
    quiet = Rig(tmp_path / "quiet")
    quiet.processor(on_stage=None, on_progress=None, on_notice=None).run()
    noisy = Rig(tmp_path / "noisy")
    calls = []

    def explode(kind):
        def callback(*args):
            calls.append(kind)
            raise RuntimeError("callback bug")
        return callback

    noisy.processor(on_stage=explode("stage"), on_progress=explode("progress"),
                    on_notice=explode("notice")).run()
    assert {"stage", "progress", "notice"} <= set(calls)
    assert snapshot(noisy.session_dir) == snapshot(quiet.session_dir)


def written_outside_allowed(before, after, session_dir, root, extra=()):
    session = session_dir.relative_to(root).as_posix()
    allowed_files = {f"{session}/{n}" for n in ("speakers.json", "transcript.md", "transcript.json",
                                                "for_ai.md")} | set(extra)
    prefixes = (f"{session}/work/", f"{session}/speakers/")
    touched = {p for p in after if before.get(p) != after[p]} | (set(before) - set(after))
    return sorted(p for p in touched if p not in allowed_files and not p.startswith(prefixes))


def leaks(rig, result=None):
    haystacks = [repr([e for e in rig.log if e[0] in {"stage", "progress", "notice"}]), repr(result)]
    haystacks += [b.decode("utf-8", "replace") for b in snapshot(rig.root).values()]
    return [h for h in haystacks if TOKEN in h]


def test_a_full_run_writes_only_inside_the_session_and_sends_the_token_nowhere_but_diarize(tmp_path):
    rig = Rig(tmp_path, cfg=make_cfg(hf_token=TOKEN))
    before = snapshot(tmp_path)
    result = rig.run()
    assert written_outside_allowed(before, snapshot(tmp_path), rig.session_dir, tmp_path) == []
    assert [c["token"] for c in rig.engines.diarize_calls] == [TOKEN]
    assert leaks(rig, result) == []


def test_a_relabel_run_also_touches_only_the_voiceprints_file_outside_the_session(tmp_path):
    rig = Rig(tmp_path, cfg=make_cfg(hf_token=TOKEN))
    rig.run()
    speakers = rig.read_json("speakers.json")
    speakers["SPEAKER_00"]["name"] = "Dave"
    (rig.session_dir / "speakers.json").write_text(json.dumps(speakers), encoding="utf-8")
    before = snapshot(tmp_path)
    result = rig.run(relabel=True)
    after = snapshot(tmp_path)
    assert written_outside_allowed(before, after, rig.session_dir, tmp_path, extra=["voiceprints.json"]) == []
    assert before["voiceprints.json"] != after["voiceprints.json"]
    assert len(rig.engines.diarize_calls) == 1
    assert leaks(rig, result) == []


def test_an_engine_error_message_comes_through_without_the_token(tmp_path):
    from core.processing import ProcessingError
    rig = Rig(tmp_path, cfg=make_cfg(hf_token=TOKEN),
              diarize_error=ProcessingError("diarization_model_unavailable", UNAVAILABLE))
    with pytest.raises(ProcessingError) as caught:
        rig.run()
    assert str(caught.value) == UNAVAILABLE
    assert caught.value.kind == "diarization_model_unavailable"
    assert leaks(rig) == []


def test_the_model_and_the_mic_array_are_freed_before_the_next_step_needs_the_memory(tmp_path):
    rig = Rig(tmp_path)
    rig.run()
    assert rig.engines.mic_dead_at_game is True
    assert rig.engines.model_dead_at_release is True
