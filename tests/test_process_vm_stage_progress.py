import pytest
from process_vm_fakes import Harness, progress, step, step_progress

T0 = 1000.0
EMB = "speakers_embeddings"


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def pct(percent):
    return text("process_step_percent", percent=percent)


def at(h, t, *events):
    return h.tick_at(T0 + t, *events)


@pytest.mark.parametrize("step_id, track", [
    pytest.param("transcribe_game", "game", id="g1-game-transcription"),
    pytest.param("transcribe_mic", "mic", id="g2-mic-transcription"),
])
def test_a_transcription_step_shows_the_percent_and_a_smoothed_time_left_from_its_own_progress_events(
        tmp_path, step_id, track):
    h = Harness(tmp_path)
    h.run("S3")

    at(h, 0, step(step_id), progress(track, 0.0, 1000.0))
    state = at(h, 40, progress(track, 200.0, 1000.0))

    assert state.step_detail == text("process_step_percent_left", percent=20,
                                     left=text("time_left_minutes", minutes=3))


@pytest.mark.parametrize("done, total, expected", [
    pytest.param(336.7, 1000.0, 33, id="g3-float-counts-floor-to-a-whole-percent"),
    pytest.param(1, 1, 100, id="g4-the-final-one-of-one-is-a-hundred"),
])
def test_the_transcription_percent_is_a_whole_number_floored_whatever_the_count_type(tmp_path, done, total, expected):
    h = Harness(tmp_path)
    h.run("S3")

    state = at(h, 0, step("transcribe_game"), progress("game", done, total))

    assert state.step_detail == pct(expected)


def test_a_mic_progress_during_game_transcription_updates_the_mic_bar_but_shows_no_detail(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")

    state = at(h, 0, step("transcribe_game"), progress("mic", 1, 2))

    assert state.step_detail == ""
    assert state.bars["mic"] > 0


def test_a_game_progress_at_a_speaker_step_leaves_the_speaker_percent_alone(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    assert at(h, 0, step(EMB), step_progress(3, 7)).step_detail == pct(42)

    state = at(h, 1, progress("game", 500.0, 1000.0))

    assert state.step_detail == pct(42)


def test_a_transcription_progress_with_a_zero_total_shows_no_detail_and_does_not_raise(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")

    state = at(h, 0, step("transcribe_game"), progress("game", 0.0, 0.0))

    assert state.step_detail == ""
