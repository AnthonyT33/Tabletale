import pytest
from process_vm_fakes import CANCELLED, DONE, Harness, error, stage


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def voices(found, low, high, notes=0):
    return {"type": "voices", "found": found, "min": low, "max": high, "notes": notes, "players": low}


def test_re_split_is_offered_for_a_done_session_while_idle_and_opens_its_dialog_on_that_session(tmp_path):
    h = Harness(tmp_path, resplit=True)
    h.pick("S1")

    state = h.tick()

    assert state.resplit_enabled is True
    assert state.resplit_tip == ""
    assert h.vm.open_resplit() is h.resplit_result
    session, on_start = h.resplit_calls[-1]
    assert session == h.session_path("S1")
    assert callable(on_start)


def scenario_partial(h):
    h.pick("S2")


def scenario_new(h):
    h.pick("S3")


def scenario_unended(h):
    h.pick("S7")


def scenario_run_going(h):
    h.run("S1")


def scenario_recording(h):
    h.pick("S1")
    h.recording = True


def scenario_run_going_on_a_new_session(h):
    h.run("S3")


def scenario_recording_with_a_new_session(h):
    h.pick("S3")
    h.recording = True


def scenario_no_seam(h):
    h.pick("S1")


@pytest.mark.parametrize("prepare, resplit", [
    pytest.param(scenario_partial, True, id="partial-session"),
    pytest.param(scenario_new, True, id="new-session"),
    pytest.param(scenario_unended, True, id="unended-session"),
    pytest.param(scenario_run_going, True, id="a-run-is-going"),
    pytest.param(scenario_recording, True, id="recording"),
    pytest.param(scenario_no_seam, False, id="no-resplit-maker"),
])
def test_re_split_stays_off_and_opens_nothing_unless_a_done_session_is_idle_and_not_recording(
        tmp_path, prepare, resplit):
    h = Harness(tmp_path, resplit=resplit)
    h.tick()
    prepare(h)

    assert h.tick().resplit_enabled is False
    assert h.vm.open_resplit() is None
    assert h.resplit_calls == []


@pytest.mark.parametrize("prepare, tree, expected", [
    pytest.param(scenario_new, True, "resplit_not_ready", id="new-session"),
    pytest.param(scenario_partial, True, "resplit_not_ready", id="partial-session"),
    pytest.param(scenario_unended, True, "resplit_not_ready", id="unended-session"),
    pytest.param(lambda h: h.tick(), False, "", id="nothing-selected"),
    pytest.param(scenario_run_going, True, "", id="a-run-is-going-on-a-done-session"),
    pytest.param(scenario_recording, True, "", id="recording-with-a-done-session-selected"),
    pytest.param(scenario_run_going_on_a_new_session, True, "", id="a-run-is-going-on-the-new-session"),
    pytest.param(scenario_recording_with_a_new_session, True, "", id="recording-with-a-new-session-selected"),
])
def test_the_greyed_re_split_says_why_only_for_a_session_that_is_not_processed_yet(
        tmp_path, prepare, tree, expected):
    h = Harness(tmp_path, tree=tree, resplit=True)
    h.tick()
    prepare(h)

    assert h.tick().resplit_tip == (message(expected) if expected else "")


def test_confirming_a_re_split_starts_the_child_in_resplit_mode_and_shows_the_cached_stages_filling_the_bars(
        tmp_path):
    h = Harness(tmp_path, resplit=True)

    state = h.start_resplit("S1", 4)

    assert h.runner.starts == [(h.session_path("S1"), h.settings_dir, False)]
    assert h.runner.resplits == [4]
    assert h.vm.running()
    assert state.status == message("resplit_running", session="S1")
    assert state.cancel_enabled is True
    assert state.process_enabled is False and state.resplit_enabled is False
    assert state.sessions_enabled is False
    h.runner.feed(stage("mic", "cached"), stage("game", "cached"), stage("speakers", "started"))
    assert h.tick().bars == {"mic": 1000, "game": 1000, "speakers": None}


def test_a_re_split_confirmed_while_a_run_is_going_starts_no_second_child(tmp_path):
    h = Harness(tmp_path, resplit=True)
    h.pick("S1")
    h.vm.open_resplit()
    on_start = h.resplit_calls[-1][1]
    h.vm.start()
    h.tick()

    on_start(h.session_path("S1"), 4)

    state = h.tick()
    assert len(h.runners) == 1 and len(h.runner.starts) == 1
    assert h.runner.resplits == [None]
    assert h.vm.running()
    assert state.status != message("resplit_running", session="S1")


def test_a_re_split_confirmed_while_recording_starts_nothing_and_says_it_could_not_start_once_recording_stops(
        tmp_path):
    h = Harness(tmp_path, resplit=True)
    h.pick("S1")
    h.vm.open_resplit()
    on_start = h.resplit_calls[-1][1]
    h.recording = True

    on_start(h.session_path("S1"), 4)

    assert h.runners == []
    h.recording = False
    assert h.tick().status == message("resplit_not_started")


@pytest.mark.parametrize("kind, expected", [("resplit", "resplit_stopping"), ("plain", "process_stopping")])
def test_a_stopping_re_split_does_not_promise_the_old_speakers_are_kept_and_a_stopping_plain_run_still_does(
        tmp_path, kind, expected):
    h = Harness(tmp_path, resplit=True)
    if kind == "resplit":
        h.start_resplit("S1", 4)
    else:
        h.run("S1")

    h.vm.cancel(100.0)

    state = h.vm.tick(100.5)
    assert state.status == message(expected)
    assert state.cancel_enabled is False


@pytest.mark.parametrize("events, expected", [
    pytest.param([voices(2, 3, 4), DONE], ("resplit_done", {"session": "S1", "found": 2, "low": 3, "high": 4}),
                 id="a-done-with-a-voices-line"),
    pytest.param([DONE], ("resplit_done_plain", {"session": "S1"}), id="b-done-without-one"),
    pytest.param([CANCELLED], ("resplit_cancelled", {}), id="c-cancelled"),
    pytest.param([error("no_token")], ("resplit_no_token", {}), id="d-no-token"),
    pytest.param([error("diarization_model_unavailable")], ("resplit_model_unavailable", {}),
                 id="e-model-unavailable"),
    pytest.param([error("campaign_file_unusable")], ("resplit_campaign_file", {}), id="f-campaign-file"),
    pytest.param([error("audio_removed")], ("process_audio_removed", {}), id="g-recording-deleted"),
    pytest.param([error("session_notes_unreadable")], ("resplit_failed", {}), id="h-notes-unreadable"),
    pytest.param([], ("resplit_failed", {}), id="i-no-terminal-line"),
])
def test_a_re_split_ends_with_its_own_message_for_each_outcome_and_the_screen_goes_idle(
        tmp_path, events, expected):
    key, fields = expected
    h = Harness(tmp_path, resplit=True)
    h.start_resplit("S1", 4)

    state = h.finish(*events)

    assert state.status == message(key, **fields)
    assert not h.vm.running()
    assert state.cancel_enabled is False
    assert state.sessions_enabled is True


def plain_run(tmp_path, events):
    h = Harness(tmp_path)
    h.run("S3")
    return h, h.finish(*events)


CACHED = [stage("mic", "cached"), stage("game", "cached"), stage("speakers", "cached")]


def test_processing_a_session_again_when_all_three_stages_were_cached_says_there_was_nothing_new(tmp_path):
    h, state = plain_run(tmp_path, [*CACHED, stage("render", "started"), stage("render", "done"), DONE])

    assert state.status == message("process_nothing_new", folder=str(h.session_path("S3")))


@pytest.mark.parametrize("fresh", ["mic", "game", "speakers"])
def test_one_stage_that_ran_for_real_keeps_the_ordinary_done_message(tmp_path, fresh):
    events = [stage(name, "started" if name == fresh else "cached") for name in ("mic", "game", "speakers")]

    h, state = plain_run(tmp_path, [*events, stage(fresh, "done"), DONE])

    assert state.status.startswith(message("process_done", folder=str(h.session_path("S3"))))


@pytest.mark.parametrize("event, text, check", [
    pytest.param(voices(3, 3, 4), "voices_in_range", False, id="a-found-equals-the-minimum"),
    pytest.param(voices(4, 3, 4), "voices_in_range", False, id="b-found-equals-the-maximum"),
    pytest.param(voices(0, 0, 0), "voices_no_count", False, id="c-no-count-was-set"),
    pytest.param(voices(2, 3, 4), "voices_below", True, id="d-found-below-the-minimum"),
    pytest.param(voices(3, 3, 4, notes=1), "voices_in_range", True, id="e-in-range-with-a-note"),
])
def test_a_run_that_looked_for_speakers_appends_how_many_it_found_and_a_pointer_when_something_is_off(
        tmp_path, event, text, check):
    h, state = plain_run(tmp_path, [stage("speakers", "started"), stage("speakers", "done"), event, DONE])

    fields = {"found": event["found"], "low": event["min"], "high": event["max"]}
    voices_text = message(text, **fields)
    done_text = message("process_done", folder=str(h.session_path("S3")))
    assert state.status.startswith(done_text)
    assert voices_text in state.status
    assert state.status.index(done_text) < state.status.index(voices_text)
    assert (message("voices_check") in state.status) is check
