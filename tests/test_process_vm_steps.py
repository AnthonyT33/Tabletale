import pytest
from core.processing import STEPS
from process_vm_fakes import CANCELLED, DONE, Harness, error, progress, stage, step

IDS = STEPS


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def step_text(step_id):
    return text(f"process_step_{step_id}")


def test_a_fresh_view_model_is_not_busy_and_a_launched_run_starts_at_getting_ready(tmp_path):
    h = Harness(tmp_path)
    state = h.tick()
    assert state.busy is False
    assert state.step == ""

    state = h.run("S3")

    assert state.busy is True
    assert state.step == text("process_step_starting")


@pytest.mark.parametrize("step_id", IDS)
def test_a_step_event_replaces_the_step_with_that_ids_own_text(tmp_path, step_id):
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(step(step_id))
    assert h.tick().step == step_text(step_id)


@pytest.mark.parametrize("across_ticks", [False, True], ids=["one-tick", "across-ticks"])
def test_stage_progress_skipped_and_voices_events_never_change_the_step_or_end_busy(tmp_path, across_ticks):
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(step("find_speakers"))
    h.tick()
    events = [stage("speakers", "started"), progress("game", 1, 2), {"type": "skipped", "file": "x.flac"},
              {"type": "voices", "found": 2, "min": 3, "max": 4, "notes": 0, "players": 3},
              stage("speakers", "done")]
    if across_ticks:
        for event in events:
            h.runner.feed(event)
            state = h.tick()
            assert state.step == step_text("find_speakers")
            assert state.busy is True
    else:
        h.runner.feed(*events)
        state = h.tick()
    assert state.step == step_text("find_speakers")
    assert state.busy is True


@pytest.mark.parametrize("events, status_key", [
    pytest.param([DONE], None, id="done"),
    pytest.param([CANCELLED], "process_cancelled", id="cancelled"),
    pytest.param([error("failed")], "process_failed", id="failed"),
    pytest.param([], "process_failed", id="no-terminal-line"),
])
def test_every_way_a_run_ends_leaves_it_idle_with_no_step_and_the_next_run_starts_at_getting_ready(
        tmp_path, events, status_key):
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(step("find_speakers"))
    assert h.tick().step == step_text("find_speakers")

    state = h.finish(*events)

    assert state.busy is False
    assert state.step == ""
    expected = text("process_done", folder=str(h.session_path("S3"))) if status_key is None else text(status_key)
    assert state.status == expected

    state = h.run("S3")
    assert state.busy is True
    assert state.step == text("process_step_starting")


def test_cancel_keeps_the_run_busy_on_the_same_step_until_the_child_is_killed_and_reported_finished(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(step("find_speakers"))
    h.tick()

    h.vm.cancel(100.0)
    state = h.vm.tick(100.5)
    assert state.busy is True
    assert state.step == step_text("find_speakers")
    assert state.status == text("process_stopping")
    assert state.cancel_enabled is False

    state = h.vm.tick(110.0)
    assert h.runner.kills == 1
    assert state.busy is True
    assert state.step == step_text("find_speakers")

    h.runner.feed(finished=True)
    state = h.vm.tick(111.0)
    assert state.busy is False
    assert state.step == ""
    assert state.status == text("process_cancelled")


def test_a_child_that_cannot_start_never_shows_busy_or_a_step(tmp_path):
    h = Harness(tmp_path)
    h.start_error = OSError("no python")

    state = h.run("S3")

    assert state.busy is False
    assert state.step == ""
    assert state.status == text("process_start_failed")


def start_resplit(tmp_path):
    h = Harness(tmp_path, resplit=True)
    return h, h.start_resplit("S1", 4), "resplit_running", {"session": "S1"}, "read_game_audio"


def start_relabel(tmp_path):
    h = Harness(tmp_path, naming=True)
    h.pick("S1")
    h.vm.open_naming()
    h.naming_calls[-1][2](h.session_path("S1"))
    return h, h.tick(), "naming_saving", {}, "write_transcript"


@pytest.mark.parametrize("launch", [start_resplit, start_relabel], ids=["re-split", "save-names"])
def test_re_split_and_save_names_runs_show_the_indicator_and_steps_with_their_own_headline(tmp_path, launch):
    h, state, headline_key, fields, step_id = launch(tmp_path)
    headline = text(headline_key, **fields)

    assert state.busy is True
    assert state.step == text("process_step_starting")
    assert state.status == headline

    h.runner.feed(step(step_id))
    state = h.tick()
    assert state.step == step_text(step_id)
    assert state.status == headline

    state = h.finish(DONE)
    assert state.busy is False
    assert state.step == ""
