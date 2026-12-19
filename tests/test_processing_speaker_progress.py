from pathlib import Path

import pytest
from processing_fakes import Rig, snapshot
from resplit_fakes import processed_rig

SEG, COUNT, EMB, GROUP, COMB = ("speakers_segmentation", "speakers_counting", "speakers_embeddings",
                                "speakers_grouping", "speakers_combining")
SCRIPT = [(SEG, 0, 4), (SEG, 2, 4), (SEG, 4, 4), (SEG, None, None), (COUNT, None, None),
          (EMB, 1, 3), (EMB, 3, 3), (GROUP, None, None), (COMB, None, None), (None, 1, 2)]
SPEAKER_LOG = [("step", SEG), ("step_progress", 0, 4), ("step_progress", 2, 4), ("step_progress", 4, 4),
               ("step", COUNT), ("step", EMB), ("step_progress", 1, 3), ("step_progress", 3, 3),
               ("step", GROUP), ("step", COMB)]
FRESH_STEPS = ["load_speech_model", "read_mic_audio", "transcribe_mic", "read_game_audio",
               "transcribe_game", "find_speakers", SEG, COUNT, EMB, GROUP, COMB, "write_transcript"]
RESPLIT_STEPS = ["read_game_audio", "find_speakers", SEG, COUNT, EMB, GROUP, COMB, "write_transcript"]


def wired(rig):
    return rig.processor(on_step=rig.events.on_step, on_step_progress=rig.events.on_step_progress)


def fresh(tmp_path):
    rig = Rig(tmp_path)
    return rig, wired(rig), lambda proc: proc.run()


def resplit(tmp_path):
    rig = processed_rig(tmp_path)
    rig.log.clear()
    return rig, wired(rig), lambda proc: proc.run(resplit=3)


@pytest.mark.parametrize("launch, steps", [
    pytest.param(fresh, FRESH_STEPS, id="fresh-run"),
    pytest.param(resplit, RESPLIT_STEPS, id="re-split"),
])
def test_a_scripted_diarize_makes_the_run_report_each_speaker_step_once_with_its_counts_in_order(
        tmp_path, launch, steps):
    rig, proc, go = launch(tmp_path)
    rig.engines.diarize_progress = SCRIPT

    go(proc)

    at = rig.log.index(("diarize",))
    assert rig.log[at + 1:at + 1 + len(SPEAKER_LOG)] == SPEAKER_LOG
    assert rig.log[at + 1 + len(SPEAKER_LOG)][0] == "write_clip"
    assert [e[1] for e in rig.log if e[0] == "step"] == steps
    assert [e for e in rig.log if e[0] == "step_progress"] == [e for e in SPEAKER_LOG if e[0] == "step_progress"]


@pytest.mark.parametrize("launch, cancel_before, tail", [
    pytest.param(fresh, 3, SPEAKER_LOG[:3], id="fresh-run-before-the-last-segmentation-batch"),
    pytest.param(resplit, 1, [], id="re-split-before-the-first-call"),
    pytest.param(fresh, 10, SPEAKER_LOG, id="fresh-run-before-a-call-with-no-step-id"),
])
def test_cancel_inside_diarize_stops_at_that_call_and_leaves_the_speaker_files_as_they_were(
        tmp_path, launch, cancel_before, tail):
    from core.processing import ProcessingCancelled
    rig, proc, go = launch(tmp_path)
    rig.engines.diarize_progress = SCRIPT
    rig.engines.diarize_progress_hook = lambda k: proc.cancel() if k == cancel_before else None
    before = snapshot(rig.root)

    with pytest.raises(ProcessingCancelled):
        go(proc)

    assert proc.state == "cancelled"
    at = rig.log.index(("diarize",))
    assert rig.log[at + 1:] == tail
    assert not [e for e in rig.log if e[0] in ("write_clip", "voice_embedding")]
    assert ("stage", "speakers", "done") not in rig.log
    if launch is resplit:
        assert snapshot(rig.root) == before
    else:
        assert sorted(p.name for p in rig.work.iterdir()) == ["mic_segments.json", "table_words.json"]
        assert not (rig.session_dir / "speakers.json").exists()
        assert not (rig.session_dir / "speakers").exists()


def portable(log, root):
    return [tuple(str(item.relative_to(root)) if isinstance(item, Path) else item for item in entry)
            for entry in log]


def test_step_callbacks_that_raise_on_every_call_change_nothing_about_the_run(tmp_path):
    plain = Rig(tmp_path / "plain")
    plain.engines.diarize_progress = SCRIPT
    expected = plain.run()
    calls = []

    def explode(kind):
        def callback(*args):
            calls.append(kind)
            raise RuntimeError("boom")
        return callback

    guarded = Rig(tmp_path / "guarded")
    guarded.engines.diarize_progress = SCRIPT
    result = guarded.processor(on_step=explode("step"), on_step_progress=explode("progress")).run()

    assert calls.count("progress") == 5
    assert calls.count("step") == len(FRESH_STEPS)
    assert (result.lines, result.unnamed) == (expected.lines, expected.unnamed)
    assert portable(guarded.log, guarded.root) == portable(plain.log, plain.root)
    assert snapshot(guarded.root) == snapshot(plain.root)
