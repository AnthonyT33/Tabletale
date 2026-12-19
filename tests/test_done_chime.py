import json
import os

import pytest
from process_vm_fakes import (CANCELLED, DONE, FakeChimePlayer, Harness, begin_relabel, error,
                              start_process)

ON = {"done_chime": True}


def text(key, h, session="S3"):
    from app.messages import MESSAGES
    return MESSAGES[key].format(folder=str(h.session_path(session)), session=session)


def chiming(tmp_path, player=None, **kw):
    return Harness(tmp_path, chime=player if player is not None else FakeChimePlayer(),
                   settings=ON, **kw)


def assert_played(player, count):
    from app.done_chime import CHIME_PATH
    assert len(player.paths) == count
    assert all(os.fspath(p) == os.fspath(CHIME_PATH) for p in player.paths)


def kill_after_grace(h):
    from app.process_run import CANCEL_GRACE
    h.vm.cancel(h.now)
    h.now += CANCEL_GRACE
    h.vm.tick(h.now)
    assert h.runner.kills == 1


def block_settings(h):
    h.settings_dir.write_text("not a folder", encoding="utf-8")


def unblock_settings(h):
    h.settings_dir.unlink()


@pytest.mark.parametrize("settings", [
    pytest.param(None, id="no-settings-file"),
    pytest.param({"done_chime": None}, id="stored-null"),
    pytest.param({"done_chime": "yes"}, id="stored-string"),
])
def test_the_chime_stays_silent_unless_the_stored_value_is_exactly_true(tmp_path, settings):
    player = FakeChimePlayer()
    h = Harness(tmp_path, chime=player, settings=settings)
    h.run("S3")
    state = h.finish(DONE)
    assert state.done_chime is False
    assert player.paths == []


@pytest.mark.parametrize("events, status_key", [
    pytest.param([DONE], "process_done", id="done"),
    pytest.param([error("no_token")], "process_no_token", id="error"),
    pytest.param([], "process_failed", id="no-terminal-line"),
])
def test_a_process_run_that_finishes_or_fails_plays_the_chime_once_and_keeps_its_outcome_text(
        tmp_path, events, status_key):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player)
    h.run("S3")
    state = h.finish(*events)
    assert_played(player, 1)
    assert state.status == text(status_key, h)


@pytest.mark.parametrize("ending", ["cancelled", "killed", "done", "error", "cancelled-unasked"])
def test_a_run_the_user_cancelled_never_chimes_whatever_the_child_reports_afterwards(
        tmp_path, ending):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player)
    h.run("S3")
    if ending == "killed":
        kill_after_grace(h)
        h.finish()
    elif ending == "cancelled-unasked":
        h.finish(CANCELLED)
    else:
        h.vm.cancel(h.now)
        h.finish({"cancelled": CANCELLED, "done": DONE, "error": error("no_token")}[ending])
    for _ in range(3):
        h.tick()
    assert player.paths == []


@pytest.mark.parametrize("answer, events, plays", [
    pytest.param(True, [], 0, id="stop-and-close-then-no-terminal-line"),
    pytest.param(True, [DONE], 0, id="stop-and-close-then-done"),
    pytest.param(False, [DONE], 1, id="keep-running-then-done"),
])
def test_stop_and_close_counts_as_a_cancel_but_a_declined_close_prompt_does_not(
        tmp_path, answer, events, plays):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player)
    h.run("S3")
    assert h.vm.request_close() is False
    h.vm.answer_close(answer)
    h.finish(*events)
    for _ in range(3):
        h.tick()
    assert_played(player, plays)


@pytest.mark.parametrize("events, cancels, plays", [
    pytest.param([DONE], False, 1, id="done"),
    pytest.param([error("no_token")], False, 1, id="error"),
    pytest.param([CANCELLED], True, 0, id="cancelled"),
])
def test_a_re_split_run_chimes_like_a_process_run_and_stays_silent_on_cancel(
        tmp_path, events, cancels, plays):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player, resplit=True)
    h.start_resplit("S1", 4)
    if cancels:
        h.vm.cancel(h.now)
    h.finish(*events)
    assert_played(player, plays)


@pytest.mark.parametrize("event", [DONE, error("campaign_file_unusable")],
                         ids=["done", "error"])
def test_saving_names_never_chimes(tmp_path, event):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player, naming=True)
    begin_relabel(h)
    h.finish(event)
    for _ in range(3):
        h.tick()
    assert_played(player, 0)


def test_a_run_that_never_starts_does_not_chime_and_keeps_its_start_failure_text(tmp_path):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player)
    h.start_error = OSError("no python")
    state = h.run("S3")
    for _ in range(3):
        state = h.tick()
    assert state.status == text("process_start_failed", h)
    assert player.paths == []


def test_an_unended_session_that_cannot_be_closed_does_not_chime_and_keeps_its_failure_text(
        tmp_path):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player)
    h.pick("S7")
    (h.session_path("S7") / "manifest.json").write_text("{not json", encoding="utf-8")
    h.vm.start()
    state = h.tick()
    for _ in range(3):
        state = h.tick()
    assert h.runners == []
    assert state.status == text("process_finish_failed", h)
    assert player.paths == []


def test_each_run_chimes_once_on_its_finishing_tick_and_not_before_or_after(tmp_path):
    player = FakeChimePlayer()
    h = chiming(tmp_path, player)
    h.run("S3")
    for _ in range(4):
        h.tick()
    assert player.paths == []

    h.finish(DONE)
    assert_played(player, 1)
    for _ in range(5):
        h.tick()
    assert_played(player, 1)

    h.run("S3")
    h.tick()
    assert_played(player, 1)
    h.finish(DONE)
    assert_played(player, 2)


def test_toggling_the_switch_saves_it_beside_the_other_settings_and_a_new_view_model_reads_it(
        tmp_path):
    from app.process_vm import ProcessViewModel
    from core.settings import load_settings
    h = Harness(tmp_path, settings={"mic_device": "Headset Mic", "zz": 1})
    h.tick()

    h.vm.set_done_chime(True)
    assert h.tick().done_chime is True
    assert load_settings(h.settings_dir)["done_chime"] is True
    assert load_settings(h.settings_dir)["mic_device"] == "Headset Mic"
    on_disk = json.loads((h.settings_dir / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["zz"] == 1
    again = ProcessViewModel(h.settings_dir, h.make_runner, lambda: h.dir, lambda: False)
    assert again.tick(1.0).done_chime is True

    h.vm.set_done_chime(False)
    assert h.tick().done_chime is False
    assert load_settings(h.settings_dir)["done_chime"] is False


@pytest.mark.parametrize("start_on, toggle_to, plays", [
    pytest.param(False, True, 1, id="turned-on-during-the-run"),
    pytest.param(True, False, 0, id="turned-off-during-the-run"),
])
def test_a_switch_change_during_a_run_applies_to_that_runs_end(tmp_path, start_on, toggle_to, plays):
    player = FakeChimePlayer()
    h = Harness(tmp_path, chime=player, settings={"done_chime": start_on})
    h.run("S3")
    h.vm.set_done_chime(toggle_to)
    h.tick()
    h.finish(DONE)
    assert len(player.paths) == plays


@pytest.mark.parametrize("scene", ["running", "recording", "no-sessions"])
def test_the_switch_works_and_is_saved_while_a_run_goes_while_recording_and_with_no_sessions(
        tmp_path, scene):
    from core.settings import load_settings
    h = Harness(tmp_path, tree=scene != "no-sessions", recording=scene == "recording")
    if scene == "running":
        h.run("S3")
    h.tick()

    h.vm.set_done_chime(True)

    assert h.tick().done_chime is True
    assert load_settings(h.settings_dir)["done_chime"] is True


def test_a_failed_save_while_idle_keeps_the_old_value_writes_nothing_and_says_so(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.tick()
    block_settings(h)

    h.vm.set_done_chime(True)
    state = h.tick()

    assert state.done_chime is False
    assert state.status == MESSAGES["process_chime_not_saved"]
    assert h.settings_dir.read_text(encoding="utf-8") == "not a folder"


def test_a_failed_save_during_a_run_leaves_the_run_status_and_its_outcome_alone(tmp_path):
    h, running = start_process(tmp_path)
    block_settings(h)

    h.vm.set_done_chime(True)
    state = h.tick()

    assert state.done_chime is False
    assert state.status == running
    assert h.finish(DONE).status == text("process_done", h)


def test_a_later_successful_save_brings_back_the_status_the_failed_one_replaced(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    done = text("process_done", h)
    assert h.finish(DONE).status == done
    assert h.tick().status == done
    block_settings(h)

    h.vm.set_done_chime(True)
    assert h.tick().status == MESSAGES["process_chime_not_saved"]
    unblock_settings(h)
    h.vm.set_done_chime(True)

    state = h.tick()
    assert state.status == done
    assert state.done_chime is True


def test_a_later_run_replaces_the_not_saved_message_with_its_own_status_and_outcome(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.tick()
    block_settings(h)
    h.vm.set_done_chime(True)
    assert h.tick().status == MESSAGES["process_chime_not_saved"]
    unblock_settings(h)

    assert h.run("S3").status == text("process_running", h)
    assert h.finish(DONE).status == text("process_done", h)


def test_two_failed_saves_in_a_row_still_restore_the_earlier_outcome_after_one_success(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    done = text("process_done", h)
    h.finish(DONE)
    block_settings(h)

    h.vm.set_done_chime(True)
    h.vm.set_done_chime(True)
    assert h.tick().status == MESSAGES["process_chime_not_saved"]
    unblock_settings(h)
    h.vm.set_done_chime(True)

    assert h.tick().status == done


@pytest.mark.parametrize("failure", [
    pytest.param({"result": False}, id="play-returns-false"),
    pytest.param({"error": OSError("no device")}, id="play-raises-oserror"),
    pytest.param({"error": RuntimeError("decoder")}, id="play-raises-runtimeerror"),
])
def test_a_chime_that_cannot_play_changes_nothing_visible_is_released_once_and_the_next_run_retries(
        tmp_path, failure):
    player = FakeChimePlayer(**failure)
    h = chiming(tmp_path, player)
    h.run("S3")

    state = h.finish(DONE)
    for _ in range(3):
        h.tick()

    assert state.status == text("process_done", h)
    assert len(player.paths) == 1
    assert player.closes == 1

    h.run("S3")
    h.finish(DONE)
    assert len(player.paths) == 2


def test_the_player_is_released_once_and_only_after_the_sound_has_stopped(tmp_path):
    player = FakeChimePlayer(busy=True)
    h = chiming(tmp_path, player)
    h.run("S3")
    h.finish(DONE)
    for _ in range(2):
        h.tick()
    assert_played(player, 1)
    assert player.closes == 0

    player.busy = False
    h.tick()
    assert player.closes == 1
    for _ in range(3):
        h.tick()
    assert player.closes == 1


def test_with_no_player_a_finished_run_still_shows_its_outcome_and_nothing_raises(tmp_path):
    h = Harness(tmp_path, chime=None, settings=ON)
    h.run("S3")
    assert h.finish(DONE).status == text("process_done", h)
