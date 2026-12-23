from pathlib import Path

import pytest
from process_vm_fakes import CANCELLED, DONE, Harness, begin_relabel, error, step, step_progress

EMB = "speakers_embeddings"
LOG = Path("elsewhere") / "work" / "processing-log.txt"


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def fresh(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    return folder


def tip():
    return text("process_log_tip", path=str(LOG))


def coded(key, code):
    return text(key) + " " + text("process_exit_code", code=code)


def stalled_run(tmp_path, **kwargs):
    h = Harness(tmp_path, log_path=LOG, open_file=True, **kwargs)
    h.run("S3")
    h.tick_at(100.0, step(EMB), step_progress(10, 100))
    return h


def failed_run(tmp_path, mode="process", **kwargs):
    """A run that ended with no terminal line; returns the harness and the state after it."""
    kwargs.setdefault("log_path", LOG)
    kwargs.setdefault("open_file", True)
    if mode == "process":
        h = Harness(tmp_path, **kwargs)
        h.run("S3")
    elif mode == "resplit":
        h = Harness(tmp_path, resplit=True, **kwargs)
        h.start_resplit("S1", 4)
    else:
        h = Harness(tmp_path, naming=True, **kwargs)
        begin_relabel(h)
    h.runner.code = 5
    return h, h.finish()


@pytest.mark.parametrize("mode, key", [
    pytest.param("process", "process_failed", id="process"),
    pytest.param("resplit", "resplit_failed", id="re-split"),
    pytest.param("relabel", "naming_save_stopped", id="save-names"),
])
def test_a_run_that_ended_with_no_terminal_line_shows_the_log_button_and_the_outcome_with_the_error_code(
        tmp_path, mode, key):
    h, state = failed_run(tmp_path, mode)

    assert state.log_shown is True
    assert state.log_tip == tip()
    assert state.status == coded(key, "5")


def test_a_process_run_that_ended_with_an_error_line_shows_the_log_button_and_the_plain_outcome(tmp_path):
    h = Harness(tmp_path, log_path=LOG, open_file=True)
    h.run("S3")
    h.runner.code = 1

    state = h.finish(error("failed"))

    assert state.log_shown is True
    assert state.log_tip == tip()
    assert state.status == text("process_failed")


@pytest.mark.parametrize("events, cancel", [
    pytest.param([DONE], False, id="done"),
    pytest.param([CANCELLED], False, id="cancelled"),
    pytest.param([], True, id="no-terminal-line-after-cancel"),
])
def test_a_run_that_was_done_or_cancelled_shows_no_log_button(tmp_path, events, cancel):
    h = Harness(tmp_path, log_path=LOG, open_file=True)
    h.run("S3")
    if cancel:
        h.vm.cancel(h.now)

    state = h.finish(*events)

    assert state.log_shown is False
    assert state.log_tip == ""


def test_selecting_another_session_keeps_the_button_and_it_still_opens_the_failed_runs_log(tmp_path):
    h, _ = failed_run(tmp_path)
    h.vm.select_session(0)

    state = h.tick()
    h.vm.open_log()

    assert state.log_shown is True
    assert h.opened == [LOG]


def test_a_failed_chime_save_replaces_the_outcome_and_the_button_goes(tmp_path):
    h, _ = failed_run(tmp_path)
    h.settings_dir.write_text("not a folder", encoding="utf-8")

    h.vm.set_done_chime(True)
    state = h.tick()
    h.vm.open_log()

    assert state.status == text("process_chime_not_saved")
    assert (state.log_shown, state.log_tip) == (False, "")
    assert h.opened == []


def test_switching_campaign_hides_the_button(tmp_path):
    h, _ = failed_run(tmp_path)
    other = tmp_path / "Other"
    other.mkdir()

    h.dir = other
    state = h.tick()

    assert (state.log_shown, state.log_tip) == (False, "")


def test_a_recording_starting_hides_the_button(tmp_path):
    h, _ = failed_run(tmp_path)

    h.recording = True
    state = h.tick()

    assert (state.log_shown, state.log_tip) == (False, "")


def test_starting_a_new_run_hides_the_button_while_that_run_is_not_stalled(tmp_path):
    h, _ = failed_run(tmp_path)

    state = h.run("S1")

    assert state.status == text("process_running", session="S1")
    assert (state.log_shown, state.log_tip) == (False, "")


def test_the_button_shows_only_while_the_stall_warning_shows_and_the_whole_run_caption_is_empty(tmp_path):
    h = stalled_run(tmp_path)

    before = h.vm.tick(699.0)
    assert before.stalled is False
    assert (before.log_shown, before.log_tip) == (False, "")

    for now in (700.0, 760.0, 1300.0):
        state = h.vm.tick(now)
        assert state.stalled is True
        assert state.log_shown is True
        assert state.log_tip == tip()
        assert state.run_left == ""

    after = h.tick_at(1400.0, step_progress(20, 100))
    assert after.stalled is False
    assert (after.log_shown, after.log_tip) == (False, "")


def test_pressing_cancel_while_stalled_takes_the_button_away_even_though_no_progress_came_for_ten_minutes(
        tmp_path):
    h = stalled_run(tmp_path)
    assert h.vm.tick(700.0).log_shown is True

    h.vm.cancel(700.0)
    state = h.vm.tick(701.0)

    assert state.status == text("process_stopping")
    assert (state.log_shown, state.log_tip) == (False, "")
    assert state.run_left == ""


def test_open_log_opens_the_runs_log_once_while_the_button_shows_after_a_failure_and_during_a_stall(tmp_path):
    h, _ = failed_run(tmp_path)
    h.vm.open_log()
    assert h.opened == [LOG]

    stalled = stalled_run(fresh(tmp_path, "second"))
    assert stalled.vm.tick(700.0).log_shown is True
    stalled.vm.open_log()
    assert stalled.opened == [LOG]


@pytest.mark.parametrize("situation", ["idle-no-failure", "running", "done"])
def test_open_log_does_nothing_while_the_button_is_not_shown(tmp_path, situation):
    h = Harness(tmp_path, log_path=LOG, open_file=True)
    if situation == "running":
        h.run("S3")
    elif situation == "done":
        h.run("S3")
        h.finish(DONE)
    else:
        h.tick()

    h.vm.open_log()

    assert h.opened == []


@pytest.mark.parametrize("failure", [
    pytest.param({"open_result": False}, id="the-opener-says-no"),
    pytest.param({"open_error": OSError("no app")}, id="the-opener-raises"),
])
@pytest.mark.parametrize("when", ["after-a-failure", "during-a-stall"])
def test_a_log_that_cannot_be_opened_adds_a_note_to_the_status_and_keeps_the_button(tmp_path, when, failure):
    if when == "after-a-failure":
        h, state = failed_run(tmp_path)
        now = None
    else:
        h = stalled_run(tmp_path)
        state, now = h.vm.tick(700.0), 700.0
    previous = state.status
    for name, value in failure.items():
        setattr(h, name, value)

    h.vm.open_log()
    state = h.tick() if now is None else h.vm.tick(701.0)

    assert state.status == previous + " " + text("process_log_open_failed")
    assert state.log_shown is True
    assert state.log_tip == tip()


def test_the_open_failure_note_goes_once_the_stall_ends_or_a_new_run_starts(tmp_path):
    h = stalled_run(tmp_path)
    assert h.vm.tick(700.0).log_shown is True
    h.open_result = False
    h.vm.open_log()
    assert text("process_log_open_failed") in h.vm.tick(701.0).status
    running = text("process_running", session="S3")

    assert h.tick_at(800.0, step_progress(20, 100)).status == running

    h2, _ = failed_run(fresh(tmp_path, "second"))
    h2.open_result = False
    h2.vm.open_log()
    assert text("process_log_open_failed") in h2.tick().status
    assert h2.run("S1").status == text("process_running", session="S1")


def situations(tmp_path, **kwargs):
    """The two states that would show the button: a failed run and a stalled one; yields their states."""
    h, state = failed_run(fresh(tmp_path, "failure"), **kwargs)
    yield state
    h = Harness(fresh(tmp_path, "stall"), **{"log_path": LOG, "open_file": True, **kwargs})
    h.run("S3")
    h.tick_at(100.0, step(EMB), step_progress(10, 100))
    yield h.vm.tick(700.0)


@pytest.mark.parametrize("withheld", [
    pytest.param({"open_file": False}, id="no-opener-given"),
    pytest.param({"log_path": None}, id="the-runner-has-no-log"),
])
def test_without_an_opener_or_a_log_the_button_never_shows(tmp_path, withheld):
    states = list(situations(tmp_path, **withheld))
    assert len(states) == 2
    for state in states:
        assert (state.log_shown, state.log_tip) == (False, "")


def test_a_run_that_could_not_be_started_never_shows_the_button(tmp_path):
    h = Harness(tmp_path, log_path=LOG, open_file=True)
    h.start_error = OSError("no python")

    state = h.run("S3")

    assert state.status == text("process_start_failed")
    assert (state.log_shown, state.log_tip) == (False, "")


def test_a_re_split_run_is_watched_for_a_stall_and_shows_the_button_the_same_way(tmp_path):
    h = Harness(tmp_path, resplit=True, log_path=LOG, open_file=True)
    h.start_resplit("S1", 4)
    h.tick_at(100.0, step(EMB), step_progress(10, 100))

    assert h.vm.tick(699.0).log_shown is False
    state = h.vm.tick(700.0)
    assert (state.log_shown, state.log_tip) == (True, tip())
    assert state.run_left == ""
