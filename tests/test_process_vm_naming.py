import pytest
from process_vm_fakes import CANCELLED, DONE, ORDER, Harness, error


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def start_relabel(h, name="S1"):
    h.pick(name)
    h.vm.open_naming()
    on_saved = h.naming_calls[-1][2]
    on_saved(h.session_path(name))
    return h.tick()


def scenario_done(h):
    h.pick("S1")


def scenario_new(h):
    h.pick("S3")


def scenario_partial(h):
    h.pick("S2")


def scenario_unended(h):
    h.pick("S7")


def scenario_recording(h):
    h.pick("S1")
    h.recording = True


def scenario_plain_run_going(h):
    h.run("S1")


def scenario_no_campaign(h):
    h.pick("S1")
    h.dir = None


@pytest.mark.parametrize("prepare, expected", [
    pytest.param(scenario_done, True, id="done-session"),
    pytest.param(scenario_new, False, id="new-session"),
    pytest.param(scenario_partial, False, id="partial-session"),
    pytest.param(scenario_unended, False, id="unended-session"),
    pytest.param(scenario_recording, False, id="recording"),
    pytest.param(scenario_plain_run_going, False, id="a-plain-run-is-going"),
    pytest.param(scenario_no_campaign, False, id="no-campaign"),
])
def test_name_the_voices_is_enabled_only_for_a_done_session_while_idle_and_not_recording(
        tmp_path, prepare, expected):
    h = Harness(tmp_path, naming=True)
    h.tick()
    prepare(h)
    assert h.tick().name_enabled is expected


def test_name_the_voices_stays_off_while_a_confirmation_is_open_even_with_nothing_running(tmp_path):
    h = Harness(tmp_path, naming=True)
    h.run("S3")
    assert h.vm.request_close() is False
    h.runner.feed(finished=True)
    h.tick()
    h.vm.select_session(ORDER.index("S1"))
    state = h.tick()
    assert not h.vm.running()
    assert state.modal == "process_close_confirm"
    assert state.name_enabled is False

    h.vm.answer_close(False)
    assert h.tick().name_enabled is True


def test_open_naming_makes_the_naming_view_model_for_the_selected_session_and_reports_why_it_cannot(tmp_path):
    from app.naming_vm import NamingUnavailable
    h = Harness(tmp_path, naming=True)
    h.pick("S1")

    assert h.vm.open_naming() is h.naming_result
    assert len(h.naming_calls) == 1
    session, campaign, on_saved = h.naming_calls[0]
    assert (session, campaign) == (h.session_path("S1"), h.campaign)
    assert callable(on_saved)

    h.pick("S3")
    assert h.vm.open_naming() is None
    assert len(h.naming_calls) == 1

    h.pick("S1")
    h.naming_error = NamingUnavailable("naming_unreadable")
    assert h.vm.open_naming() is None
    assert len(h.naming_calls) == 2
    state = h.tick()
    assert state.status == message("naming_unreadable")
    assert not h.vm.running()

    without = Harness(tmp_path / "bare")
    without.pick("S1")
    assert without.vm.open_naming() is None


def test_the_save_callback_starts_a_relabel_run_that_locks_everything_but_cancel(tmp_path):
    h = Harness(tmp_path, naming=True)
    state = start_relabel(h)

    assert len(h.runners) == 1
    assert h.runner.starts == [(h.session_path("S1"), h.settings_dir, True)]
    assert h.vm.running()
    assert state.status == message("naming_saving")
    assert state.cancel_enabled is True
    assert state.process_enabled is False
    assert state.name_enabled is False
    assert state.sessions_enabled is False


def test_a_relabel_run_blocks_the_recording_view_model_until_it_ends(tmp_path):
    from app.viewmodel import RecordingViewModel
    h = Harness(tmp_path, naming=True)
    recorder = RecordingViewModel(tmp_path, h.settings_dir, lambda campaign_dir: None, blocked=h.vm.running)
    assert recorder.tick(0.0).campaign_enabled is True

    start_relabel(h)
    assert recorder.tick(0.0).campaign_enabled is False

    h.runner.feed(DONE, finished=True)
    h.tick()
    assert recorder.tick(0.0).campaign_enabled is True


def test_a_relabel_that_cannot_start_or_is_saved_while_recording_starts_nothing_and_says_so(tmp_path):
    h = Harness(tmp_path / "a", naming=True)
    h.start_error = FileNotFoundError("no python")
    state = start_relabel(h)
    assert state.status == message("process_start_failed")
    assert not h.vm.running()

    r = Harness(tmp_path / "b", naming=True)
    r.pick("S1")
    r.vm.open_naming()
    r.recording = True
    r.naming_calls[-1][2](r.session_path("S1"))
    assert r.runners == []
    assert not r.vm.running()
    r.recording = False
    assert r.tick().status == message("naming_save_stopped")


@pytest.mark.parametrize("events, status_key, fields", [
    pytest.param([DONE], "naming_saved", "folder", id="done"),
    pytest.param([CANCELLED], "naming_save_stopped", None, id="cancelled"),
    pytest.param([], "naming_save_stopped", None, id="no-terminal-event"),
    pytest.param([error("session_notes_unreadable")], "naming_notes_unreadable", None,
                 id="notes-unreadable"),
    pytest.param([error("campaign_file_unusable")], "naming_campaign_file", None,
                 id="campaign-file-unusable"),
    pytest.param([error("nothing_to_relabel")], "naming_save_stopped", None, id="nothing-to-relabel"),
    pytest.param([error("failed")], "naming_save_stopped", None, id="failed"),
    pytest.param([DONE, error("failed")], "naming_saved", "folder", id="the-first-terminal-wins"),
    pytest.param([error("voice_link_failed")], "naming_voice_link_failed", None, id="voice-link-failed"),
])
def test_a_relabel_outcome_uses_its_own_messages_and_every_run_ends_idle(
        tmp_path, events, status_key, fields):
    h = Harness(tmp_path, naming=True)
    start_relabel(h)
    h.runner.feed(*events, finished=True)
    state = h.tick()

    expected = message(status_key, folder=str(h.session_path("S1"))) if fields else message(status_key)
    assert state.status == expected
    assert not h.vm.running()
    assert state.cancel_enabled is False
    if status_key == "naming_saved":
        assert state.bars == {"mic": 1000, "game": 1000, "speakers": 1000}


def test_cancelling_a_relabel_run_shows_the_stopping_message(tmp_path):
    h = Harness(tmp_path, naming=True)
    start_relabel(h)
    h.vm.cancel(100.0)
    state = h.vm.tick(100.5)
    assert h.runner.cancels == 1
    assert state.status == message("process_stopping")
    assert state.cancel_enabled is False
