import pytest
from process_vm_fakes import (CANCELLED, DONE, start_process, start_relabel, start_resplit, stage, step,
                              step_progress)

EMB = "speakers_embeddings"
VOICES = {"type": "voices", "found": 2, "min": 3, "max": 4, "notes": 0, "players": 3}


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def stalled_text(minutes):
    return text("process_stalled", minutes=minutes)


def test_ten_silent_minutes_at_a_speaker_step_raise_the_stall_warning_and_its_minutes_count_up_whole(tmp_path):
    h, running = start_process(tmp_path)
    h.tick_at(100.0, step(EMB), step_progress(10, 100))

    state = h.vm.tick(699.0)
    assert (state.stalled, state.status) == (False, running)
    state = h.vm.tick(700.0)
    assert (state.stalled, state.status) == (True, stalled_text(10))
    assert h.vm.tick(759.0).status == stalled_text(10)
    assert h.vm.tick(760.0).status == stalled_text(11)

    state = h.tick_at(800.0, step_progress(20, 100))
    assert (state.stalled, state.status) == (False, running)


@pytest.mark.parametrize("launch, first_events, noise", [
    pytest.param(start_process, [step("find_speakers")], [], id="find-speakers-counts-before-its-sub-steps"),
    pytest.param(start_process, [step(EMB), step_progress(10, 100)], [stage("speakers", "started"), VOICES],
                 id="stage-and-voices-events-do-not-reset-the-clock"),
    pytest.param(start_resplit, [step(EMB), step_progress(10, 100)], [],
                 id="a-re-split-run-is-watched-too"),
])
def test_the_stall_clock_starts_at_the_last_step_or_progress_event_whatever_the_mode_and_ignores_other_events(
        tmp_path, launch, first_events, noise):
    h, running = launch(tmp_path)
    h.tick_at(100.0, *first_events)
    if noise:
        assert h.tick_at(650.0, *noise).stalled is False

    state = h.vm.tick(699.0)
    assert (state.stalled, state.status) == (False, running)
    state = h.vm.tick(700.0)
    assert (state.stalled, state.status) == (True, stalled_text(10))


@pytest.mark.parametrize("launch, step_id", [
    pytest.param(start_process, "transcribe_game", id="a-long-transcription-is-not-a-stall"),
    pytest.param(start_relabel, "write_transcript", id="a-save-names-run-is-never-watched"),
])
def test_a_step_outside_the_speaker_stage_never_raises_the_stall_warning_however_long_it_takes(
        tmp_path, launch, step_id):
    h, headline = launch(tmp_path)
    h.tick_at(100.0, step(step_id))

    state = h.vm.tick(100.0 + 7200.0)

    assert (state.stalled, state.status) == (False, headline)


def test_pressing_cancel_while_stalled_shows_stopping_and_clears_the_warning(tmp_path):
    h, _ = start_process(tmp_path)
    h.tick_at(100.0, step(EMB), step_progress(10, 100))
    assert h.vm.tick(700.0).stalled is True

    h.vm.cancel(700.0)
    state = h.vm.tick(701.0)

    assert state.status == text("process_stopping")
    assert state.stalled is False


@pytest.mark.parametrize("events", [
    pytest.param([DONE], id="done"),
    pytest.param([CANCELLED], id="cancelled"),
    pytest.param([], id="no-terminal-line-after-the-kill"),
])
def test_every_way_a_stalled_run_ends_clears_the_detail_and_the_warning_and_the_next_run_starts_clean(
        tmp_path, events):
    h, _ = start_process(tmp_path)
    h.tick_at(100.0, step(EMB), step_progress(42, 100))
    state = h.vm.tick(700.0)
    assert (state.stalled, state.step_detail) == (True, text("process_step_percent", percent=42))

    h.runner.feed(*events, finished=True)
    state = h.vm.tick(701.0)
    assert (state.step_detail, state.stalled) == ("", False)

    h.now = 800.0
    state = h.run("S3")
    assert (state.step_detail, state.stalled) == ("", False)
    h.tick_at(810.0, step(EMB), step_progress(5, 100))
    assert h.vm.tick(1409.0).stalled is False
    assert h.vm.tick(1410.0).stalled is True
