from functools import partial

import pytest
from process_vm_fakes import (CANCELLED, DONE, Harness, error, estimate, stage, start_process, start_relabel,
                              start_resplit, step, step_progress)

T0 = 1000.0
EMB = "speakers_embeddings"
EST = {"mic": 600, "game": 1800, "speakers": 1200, "render": 60}
MIC_CACHED, GAME_CACHED = stage("mic", "cached"), stage("game", "cached")


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def whole(key, **fields):
    return text("process_run_left", left=text(key, **fields))


def estimating():
    return text("process_run_estimating")


def run_left(h, t, *events):
    return h.tick_at(T0 + t, *events).run_left


def test_a_fresh_view_model_has_no_whole_run_text_and_a_started_process_run_says_estimating(tmp_path):
    h = Harness(tmp_path)
    assert h.tick().run_left == ""

    assert h.run("S3").run_left == estimating()


def test_the_whole_run_left_counts_down_from_the_history_floors_the_overrun_stage_and_refreshes_every_thirty_seconds(
        tmp_path):
    h, _ = start_process(tmp_path)

    assert run_left(h, 0, estimate(EST)) == estimating()
    assert run_left(h, 5, stage("mic", "started")) == whole("time_left_hour")
    assert run_left(h, 1205) == whole("time_left_minutes", minutes=50)
    assert run_left(h, 1240, stage("mic", "done"), stage("game", "started")) == whole(
        "time_left_minutes", minutes=50)
    assert run_left(h, 1250, stage("game", "done"), stage("speakers", "started")) == whole(
        "time_left_minutes", minutes=50)
    assert run_left(h, 1255) == whole("time_left_minutes", minutes=50)
    assert run_left(h, 1270) == whole("time_left_minutes", minutes=20)
    assert run_left(h, 2470, stage("speakers", "done"), stage("render", "started")) == whole("time_left_minute")


@pytest.mark.parametrize("launch, script", [
    pytest.param(start_process, [
        (0, [estimate({"game": 1800, "speakers": 1200, "render": 60})], estimating),
        (5, [stage("mic", "started")], estimating),
        (20, [stage("mic", "done"), stage("game", "started")], partial(whole, "time_left_minutes", minutes=50)),
    ], id="a-stage-with-no-history-keeps-it-estimating-until-it-is-behind-us"),
    pytest.param(start_process, [
        (0, [estimate({})], estimating),
        (5, [stage("mic", "started")], estimating),
        (5000, [], estimating),
    ], id="an-empty-estimate-never-shows-a-time"),
    pytest.param(start_resplit, [
        (0, [estimate(EST)], estimating),
        (5, [MIC_CACHED, GAME_CACHED, stage("speakers", "started")], partial(whole, "time_left_minutes", minutes=20)),
    ], id="cached-stages-are-not-still-to-run"),
    pytest.param(start_process, [
        (0, [estimate(EST)], estimating),
        (1, [estimate({"mic": 6, "game": 6, "speakers": 6, "render": 6})], estimating),
        (5, [stage("mic", "started")], partial(whole, "time_left_hour")),
    ], id="a-second-estimate-line-is-ignored"),
])
def test_missing_cached_and_repeated_estimates_decide_when_the_whole_run_text_is_known(tmp_path, launch, script):
    h, _ = launch(tmp_path)

    for t, events, expected in script:
        assert run_left(h, t, *events) == expected(), t


def test_a_relabel_run_never_shows_a_whole_run_text_even_when_an_estimate_line_arrives(tmp_path):
    h, _ = start_relabel(tmp_path)

    assert run_left(h, 0, estimate(EST)) == ""
    assert run_left(h, 5, stage("render", "started")) == ""
    assert run_left(h, 100) == ""


def test_a_stalled_run_shows_no_whole_run_text_until_the_next_progress_event_and_then_a_fresh_one(tmp_path):
    h, _ = start_process(tmp_path)
    run_left(h, 0, estimate(EST))
    first = run_left(h, 5, MIC_CACHED, GAME_CACHED, stage("speakers", "started"), step(EMB))
    assert first == whole("time_left_minutes", minutes=20)

    state = h.vm.tick(T0 + 605)
    assert (state.stalled, state.run_left) == (True, "")

    assert run_left(h, 700, step_progress(1, 100)) == whole("time_left_minutes", minutes=9)


def test_pressing_cancel_clears_the_whole_run_text_from_that_tick_on(tmp_path):
    h, _ = start_process(tmp_path)
    run_left(h, 0, estimate(EST))
    assert run_left(h, 5, stage("mic", "started")) == whole("time_left_hour")

    h.vm.cancel(T0 + 10)

    assert h.vm.tick(T0 + 11).run_left == ""


def test_a_re_split_run_shows_the_whole_run_text_like_a_process_run(tmp_path):
    h, _ = start_resplit(tmp_path)

    assert run_left(h, 0, estimate(EST)) == estimating()


@pytest.mark.parametrize("ending", [
    pytest.param([DONE], id="done"),
    pytest.param([CANCELLED], id="cancelled"),
    pytest.param([error("failed")], id="error"),
    pytest.param([], id="no-terminal-line-after-the-kill"),
])
def test_every_way_a_run_ends_clears_the_whole_run_text_and_the_next_run_starts_with_nothing_held(tmp_path, ending):
    h, _ = start_process(tmp_path)
    run_left(h, 0, estimate(EST))
    assert run_left(h, 5, stage("mic", "started")) == whole("time_left_hour")

    h.runner.feed(*ending, finished=True)
    assert h.vm.tick(T0 + 10).run_left == ""

    h.now = T0 + 20
    assert h.run("S3").run_left == estimating()
    assert run_left(h, 25, estimate({"mic": 60, "game": 0, "speakers": 0, "render": 0}),
                    stage("mic", "started")) == whole("time_left_minute")
