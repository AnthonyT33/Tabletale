import pytest
from process_vm_fakes import ORDER, Harness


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
def test_ai_hand_off_follows_the_name_the_voices_rule(tmp_path, prepare, expected):
    h = Harness(tmp_path, naming=True, handoff=True)
    h.tick()
    prepare(h)
    state = h.tick()
    assert state.handoff_enabled is expected
    assert state.handoff_enabled == state.name_enabled


def test_open_handoff_makes_it_for_the_selected_session_and_campaign_only_when_enabled(tmp_path):
    h = Harness(tmp_path, handoff=True)
    h.pick("S1")

    assert h.vm.open_handoff() is h.handoff_result
    assert h.handoff_calls == [(h.session_path("S1"), h.campaign)]

    h.pick("S3")
    assert h.vm.open_handoff() is None
    assert len(h.handoff_calls) == 1

    without = Harness(tmp_path / "bare")
    without.pick("S1")
    assert without.vm.open_handoff() is None
