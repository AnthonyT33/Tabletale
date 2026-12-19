import pytest
from process_vm_fakes import Harness, progress, step, step_progress

T0 = 1000.0
SEG, COUNT, EMB = "speakers_segmentation", "speakers_counting", "speakers_embeddings"


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def pct(percent):
    return text("process_step_percent", percent=percent)


def pct_left(percent, key, **fields):
    return text("process_step_percent_left", percent=percent, left=text(key, **fields))


def test_the_detail_shows_the_percent_from_the_first_event_and_a_time_left_that_is_smoothed_and_never_stale(
        tmp_path):
    h = Harness(tmp_path)
    h.run("S3")

    def at(t, *events):
        return h.tick_at(T0 + t, *events).step_detail

    assert at(0, step(SEG), step_progress(0, 100)) == pct(0)
    assert at(20, step_progress(16, 100)) == pct(16)
    assert at(40, step_progress(20, 100)) == pct_left(20, "time_left_minutes", minutes=3)
    assert at(50, step_progress(30, 100)) == pct_left(30, "time_left_minutes", minutes=3)
    assert at(80) == pct_left(30, "time_left_minute")
    assert at(81, step_progress(100, 100)) == pct(100)
    assert at(90, step(COUNT)) == ""
    assert at(91, step(EMB), step_progress(0, 50)) == pct(0)


@pytest.mark.parametrize("done, total, percent", [
    pytest.param(3, 7, 42, id="rounds-down-not-to-nearest"),
    pytest.param(9, 7, 100, id="done-past-total-is-clamped"),
    pytest.param(0, 7, 0, id="nothing-done"),
])
def test_the_percent_is_the_whole_percent_floor_of_done_over_total_capped_at_one_hundred(
        tmp_path, done, total, percent):
    h = Harness(tmp_path)
    h.run("S3")

    state = h.tick_at(T0, step(EMB), step_progress(done, total))

    assert state.step_detail == pct(percent)


@pytest.mark.parametrize("step_id, bar", [
    pytest.param("transcribe_game", "mic", id="a-mic-bar-event-at-the-game-step"),
    pytest.param("find_speakers", "game", id="a-game-bar-event-at-find-speakers"),
])
def test_a_step_progress_line_outside_the_five_speaker_sub_steps_shows_nothing_and_leaves_the_bars_alone(
        tmp_path, step_id, bar):
    h = Harness(tmp_path)
    h.run("S3")
    before = h.tick_at(T0, step(step_id), progress(bar, 1, 2))
    assert before.bars[bar] > 0

    after = h.tick_at(T0 + 1, step_progress(3, 7))

    assert after.step_detail == ""
    assert after.bars == before.bars
    assert after.step == before.step


def run_to_a_known_estimate(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    h.tick_at(100.0, step(EMB), step_progress(0, 100))
    h.tick_at(140.0, step_progress(20, 100))
    state = h.tick_at(184.0, step_progress(42, 100))
    assert state.step_detail == pct_left(42, "time_left_minutes", minutes=2)
    return h


def test_a_stalled_run_shows_the_percent_alone_and_the_time_left_returns_on_the_tick_the_stall_clears(tmp_path):
    h = run_to_a_known_estimate(tmp_path)

    state = h.vm.tick(784.0)
    assert state.stalled is True
    assert state.step_detail == pct(42)

    state = h.tick_at(790.0, step_progress(43, 100))
    assert state.stalled is False
    assert state.step_detail == pct_left(43, "time_left_minutes", minutes=15)


def test_after_cancel_the_detail_is_the_percent_alone_even_though_a_time_left_was_showing(tmp_path):
    h = run_to_a_known_estimate(tmp_path)

    h.vm.cancel(200.0)
    state = h.vm.tick(201.0)

    assert state.status == text("process_stopping")
    assert state.step_detail == pct(42)
