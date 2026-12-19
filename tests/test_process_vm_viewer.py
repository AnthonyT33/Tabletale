import pytest
from process_vm_fakes import ORDER, Harness


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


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


def scenario_close_confirmation_open(h):
    h.run("S3")
    assert h.vm.request_close() is False
    h.runner.feed(finished=True)
    h.tick()
    h.vm.select_session(ORDER.index("S1"))


@pytest.mark.parametrize("prepare, expected", [
    pytest.param(scenario_done, True, id="done-session"),
    pytest.param(scenario_new, False, id="new-session"),
    pytest.param(scenario_partial, False, id="partial-session"),
    pytest.param(scenario_unended, False, id="unended-session"),
    pytest.param(scenario_recording, False, id="recording"),
    pytest.param(scenario_plain_run_going, False, id="a-plain-run-is-going"),
    pytest.param(scenario_no_campaign, False, id="no-campaign"),
    pytest.param(scenario_close_confirmation_open, False, id="close-confirmation-is-open"),
])
def test_open_transcript_follows_the_name_the_voices_rule(tmp_path, prepare, expected):
    h = Harness(tmp_path, naming=True, viewer=True)
    h.tick()
    prepare(h)
    state = h.tick()
    assert state.view_enabled is expected
    assert state.view_enabled == state.name_enabled


def test_open_viewer_makes_the_viewer_for_the_selected_session_and_reports_why_it_cannot(tmp_path):
    from app.viewer_vm import ViewerUnavailable
    h = Harness(tmp_path, viewer=True)
    h.pick("S1")

    assert h.vm.open_viewer() is h.viewer_result
    assert h.viewer_calls == [(h.session_path("S1"),)]

    h.pick("S3")
    assert h.vm.open_viewer() is None
    assert len(h.viewer_calls) == 1

    h.pick("S1")
    h.viewer_error = ViewerUnavailable("viewer_unreadable")
    assert h.vm.open_viewer() is None
    assert len(h.viewer_calls) == 2
    state = h.tick()
    assert state.status == message("viewer_unreadable")
    assert not h.vm.running()
    assert state.process_enabled is True

    without = Harness(tmp_path / "bare")
    without.pick("S1")
    assert without.vm.open_viewer() is None
