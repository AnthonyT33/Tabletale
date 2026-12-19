import json

import pytest
from process_vm_fakes import CANCELLED, DONE, ORDER, Harness, label, stage
from session_tree import EXPECTED, add_session


def every_label():
    return [label(status, name) for name, status in EXPECTED]


def test_the_first_tick_lists_every_session_newest_first_selects_the_newest_and_validates_picks(tmp_path):
    h = Harness(tmp_path)
    state = h.tick()
    assert list(state.sessions) == every_label()
    assert state.selected == 0
    h.vm.select_session(1)
    assert h.tick().selected == 1
    for bad in (8, -1):
        with pytest.raises(ValueError):
            h.vm.select_session(bad)
    assert h.tick().selected == 1


def test_the_listing_refreshes_only_when_recording_stops_and_picks_the_new_newest_session(tmp_path):
    h = Harness(tmp_path)
    h.tick()
    add_session(h.campaign, "S9", 500)
    for _ in range(3):
        assert list(h.tick().sessions) == every_label()
    h.pick("S4")

    h.recording = True
    assert list(h.tick().sessions) == every_label()
    h.recording = False
    state = h.tick()

    assert list(state.sessions) == [label("new", "S9")] + every_label()
    assert state.selected == 0


def test_a_finished_run_refreshes_the_listing_and_a_campaign_switch_clears_the_outcome_and_bars(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    (h.session_path("S3") / "for_ai.md").write_bytes(b"x")
    state = h.finish(stage("mic", "started"), stage("mic", "done"), DONE)
    assert state.sessions[1] == label("done", "S3")
    assert state.selected == 1
    assert state.status == MESSAGES["process_done"].format(folder=str(h.session_path("S3")))
    assert state.bars == {"mic": 1000, "game": 1000, "speakers": 1000}

    other = tmp_path / "Other"
    add_session(other, "X1", 10)
    add_session(other, "X2", 20)
    h.dir = other
    state = h.tick()

    assert list(state.sessions) == [label("new", "X2"), label("new", "X1")]
    assert state.selected == 0
    assert state.status == ""
    assert state.bars == {"mic": 0, "game": 0, "speakers": 0}


@pytest.mark.parametrize("scenario, label_text, enabled, status_key", [
    pytest.param("S3", "Process now", True, None, id="new"),
    pytest.param("S2", "Carry on processing", True, None, id="partial"),
    pytest.param("S1", "Process again", True, None, id="done"),
    pytest.param("S7", "Process now", True, "process_unended", id="unended"),
    pytest.param("S8", "Process now", True, "process_unended", id="unended-with-a-string-ended-flag"),
    pytest.param("S7-recording", None, False, "process_while_recording", id="unended-while-recording"),
    pytest.param("empty", None, False, "process_no_sessions", id="a-campaign-with-no-sessions"),
    pytest.param("none", None, False, None, id="no-campaign"),
    pytest.param("recording", None, False, "process_while_recording", id="recording-the-session"),
])
def test_the_process_button_label_and_enabled_state_follow_the_selected_sessions_status(
        tmp_path, scenario, label_text, enabled, status_key):
    from app.messages import MESSAGES
    h = Harness(tmp_path, tree=scenario != "empty")
    if scenario == "none":
        h.dir = None
    elif scenario in ("S3", "S2", "S1", "S7", "S8", "S7-recording", "recording"):
        h.pick("S7" if scenario == "S7-recording" else "S3" if scenario == "recording" else scenario)
        h.recording = scenario in ("recording", "S7-recording")
    state = h.tick()

    assert state.process_enabled is enabled
    if label_text is not None:
        assert state.process_label == label_text
    if status_key is not None:
        assert state.status == MESSAGES[status_key]
    elif enabled:
        assert state.status == ""
    if scenario == "empty":
        assert state.selected == -1
    h.vm.start()
    assert (len(h.runners) == 1) is enabled


def test_start_opens_one_runner_on_the_selected_session_and_locks_everything_but_cancel(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    state = h.run("S3")

    assert len(h.runners) == 1
    assert h.runner.starts == [(h.session_path("S3"), h.settings_dir, False)]
    assert h.vm.running()
    assert state.sessions_enabled is False
    assert state.process_enabled is False
    assert state.cancel_enabled is True
    assert state.bars == {"mic": 0, "game": 0, "speakers": 0}
    assert state.status == MESSAGES["process_running"].format(session="S3")

    h.vm.start()
    h.vm.select_session(4)
    assert len(h.runners) == 1 and len(h.runner.starts) == 1
    assert h.tick().selected == 1


def manifest_of(folder):
    return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))


def ended_of(folder):
    return manifest_of(folder)["ended"]


def test_processing_an_unended_session_closes_it_then_notifies_then_launches_on_that_session(tmp_path):
    h = Harness(tmp_path, finished=True)
    s8 = h.session_path("S8")
    with_extra = {**manifest_of(s8), "future_key": 7}
    (s8 / "manifest.json").write_text(json.dumps(with_extra), encoding="utf-8")
    order, seen_by_callback, seen_by_runner = [], [], []
    h.finished_hook = lambda folder: (order.append("finished"), seen_by_callback.append(ended_of(s8)))
    h.start_hook = lambda: (order.append("launch"), seen_by_runner.append(ended_of(s8)))

    h.pick("S8")
    h.vm.start()

    assert manifest_of(s8) == {**with_extra, "ended": True}
    assert h.finished_calls == [s8]
    assert seen_by_callback == [True]
    assert h.runner.starts == [(s8, h.settings_dir, False)]
    assert seen_by_runner == [True]
    assert order == ["finished", "launch"]


def test_after_closing_the_row_is_relisted_as_closed_and_the_launch_stays_on_the_session_picked(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path, finished=True)
    h.pick("S8")
    h.vm.start()
    assert h.tick().sessions[ORDER.index("S8")] == label("new", "S8")

    other = Harness(tmp_path / "second", finished=True)
    other.tick()
    add_session(other.campaign, "X", 500)
    other.vm.select_session(ORDER.index("S7"))
    other.vm.start()
    state = other.tick()

    assert other.runner.starts == [(other.session_path("S7"), other.settings_dir, False)]
    assert state.status == MESSAGES["process_running"].format(session="S7")
    assert label("new", "X") in state.sessions


ODD_BYTES = {
    "S3": b'{"session_start_epoch": 300,   "chunks": {"mic": [], "table": []},\n "ended": true}\n\n',
    "S2": b'{"session_start_epoch": 300,   "chunks": {"mic": [], "table": []},\n "ended": true}\n\n',
    "S1": b'{"session_start_epoch": 100,   "chunks": {"mic": [], "table": []},\n "ended": true}\n\n',
}


@pytest.mark.parametrize("name", ["S3", "S2", "S1"], ids=["new", "partial", "done"])
def test_processing_a_session_that_is_not_unended_never_rewrites_its_manifest(tmp_path, name):
    h = Harness(tmp_path, finished=True)
    path = h.session_path(name) / "manifest.json"
    path.write_bytes(ODD_BYTES[name])

    h.pick(name)
    h.vm.start()

    assert path.read_bytes() == ODD_BYTES[name]
    assert h.finished_calls == []
    assert h.runner.starts == [(h.session_path(name), h.settings_dir, False)]


def break_with_junk(folder):
    (folder / "manifest.json").write_text("{not json", encoding="utf-8")


def break_with_a_list(folder):
    (folder / "manifest.json").write_text("[]", encoding="utf-8")


def break_by_deleting(folder):
    (folder / "manifest.json").unlink()


@pytest.mark.parametrize("break_it", [break_with_junk, break_with_a_list, break_by_deleting],
                         ids=["not-json", "not-an-object", "manifest-gone"])
def test_when_closing_fails_nothing_launches_the_dm_can_retry_and_the_manifest_is_untouched(
        tmp_path, break_it):
    from app.messages import MESSAGES
    h = Harness(tmp_path, finished=True)
    s7 = h.session_path("S7")
    h.pick("S7")
    break_it(s7)
    before = (s7 / "manifest.json").read_bytes() if (s7 / "manifest.json").exists() else None

    h.vm.start()
    state = h.tick()

    assert h.runners == []
    assert not h.vm.running()
    assert state.status == MESSAGES["process_finish_failed"]
    assert state.process_enabled is True
    assert h.finished_calls == []
    after = (s7 / "manifest.json").read_bytes() if (s7 / "manifest.json").exists() else None
    assert after == before


def test_when_the_child_cannot_start_after_closing_the_session_stays_closed_and_the_row_reads_closed(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path, finished=True)
    h.start_error = OSError("no python")

    h.pick("S8")
    h.vm.start()
    state = h.tick()

    assert state.status == MESSAGES["process_start_failed"]
    assert not h.vm.running()
    assert ended_of(h.session_path("S8")) is True
    assert h.finished_calls == [h.session_path("S8")]
    assert state.sessions[ORDER.index("S8")] == label("new", "S8")


def test_a_close_failure_message_is_dropped_when_another_row_is_picked_but_other_outcomes_stay(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.pick("S7")
    break_with_junk(h.session_path("S7"))
    h.vm.start()
    assert h.tick().status == MESSAGES["process_finish_failed"]

    h.vm.select_session(ORDER.index("S3"))
    assert h.tick().status == ""
    h.vm.select_session(ORDER.index("S7"))
    assert h.tick().status == MESSAGES["process_unended"]

    done = Harness(tmp_path / "second")
    done.run("S3")
    state = done.finish(DONE)
    assert state.status == MESSAGES["process_done"].format(folder=str(done.session_path("S3")))
    done.vm.select_session(ORDER.index("S2"))
    assert done.tick().status == MESSAGES["process_done"].format(folder=str(done.session_path("S3")))


def test_a_runner_that_cannot_start_leaves_the_screen_idle_with_the_start_failed_message(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.start_error = FileNotFoundError("no python")
    state = h.run("S3")
    assert not h.vm.running()
    assert state.status == MESSAGES["process_start_failed"]
    assert state.process_enabled is True
    assert state.cancel_enabled is False


def test_cancel_asks_the_child_once_kills_it_after_the_ten_second_grace_and_reports_cancelled(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    h.vm.cancel(100.0)
    state = h.vm.tick(100.5)
    assert h.runner.cancels == 1
    assert state.status == MESSAGES["process_stopping"]
    assert state.cancel_enabled is False
    h.vm.cancel(101.0)
    assert h.runner.cancels == 1

    h.vm.tick(109.9)
    assert h.runner.kills == 0
    h.vm.tick(110.0)
    assert h.runner.kills == 1
    h.vm.tick(120.0)
    assert h.runner.kills == 1

    h.runner.feed(finished=True)
    state = h.vm.tick(121.0)
    assert state.status == MESSAGES["process_cancelled"]
    assert not h.vm.running()


def test_a_cancelled_event_inside_the_grace_period_is_never_followed_by_a_kill(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    h.vm.cancel(100.0)
    h.runner.feed(CANCELLED, finished=True)
    h.vm.tick(105.0)
    h.vm.tick(110.0)
    h.vm.tick(200.0)
    assert h.runner.kills == 0


def test_closing_while_idle_is_allowed_and_while_running_asks_first_and_kills_only_when_confirmed(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.tick()
    assert h.vm.request_close() is True

    h.run("S3")
    assert h.vm.request_close() is False
    state = h.tick()
    assert state.modal == "process_close_confirm"
    assert state.modal_text == MESSAGES["process_close_confirm"]

    assert h.vm.answer_close(False) is False
    assert not h.tick().modal
    assert h.runner.kills == 0

    assert h.vm.request_close() is False
    assert h.vm.answer_close(True) is True
    assert h.runner.kills == 1

