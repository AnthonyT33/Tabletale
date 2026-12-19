import pytest
from pause_fakes import PauseRig

from core.devices import DeviceError
from core.recording import Poll

LOUD = Poll({"mic": (0.5, 199.9), "table": (0.25, 199.9)}, {"mic": "pass", "table": "waiting"}, [], [])


def test_pause_and_continue_drive_the_session_and_the_state_shows_the_frozen_timeline_position(tmp_path):
    from app.messages import MESSAGES
    from app.viewmodel import ViewState
    rig = PauseRig(tmp_path)
    vm = rig.vm
    rig.vm.request_pause(1.0)
    idle = vm.tick(1.0)
    assert (idle.pause_label, idle.pause_enabled, idle.paused, idle.pause_note) == ("", False, False, "")
    assert (ViewState().paused, ViewState().pause_label, ViewState().pause_enabled,
            ViewState().pause_note) == (False, "", False, "")

    rig.recording()
    session = rig.session
    session.recording_poll = LOUD
    recording = vm.tick(200.0)
    assert (recording.pause_label, recording.pause_enabled, recording.paused, recording.pause_note) == (
        MESSAGES["pause"], True, False, "")
    assert recording.elapsed == "1:02:05"
    assert recording.meters["mic"] > 0.0
    assert recording.checks["table"] is not None

    vm.request_pause(200.0)
    paused = vm.tick(200.0)
    assert session.pause_calls == 1
    assert (paused.mode, paused.paused, paused.pause_label, paused.pause_enabled) == (
        "recording", True, MESSAGES["unpause"], True)
    assert paused.pause_note == MESSAGES["paused_note"]
    assert (paused.start_label, paused.start_enabled) == ("Stop recording", True)
    assert paused.elapsed == "1:02:05"
    assert paused.meters == {"mic": 0.0, "table": 0.0}
    assert paused.checks == {"mic": None, "table": None}
    assert paused.play_alarm is False
    assert (paused.campaign_enabled, paused.setup_enabled, paused.notes_enabled) == (False, False, True)
    assert vm.is_recording() is True

    vm.request_pause(201.0)
    assert session.pause_calls == 1

    vm.request_unpause(202.0)
    resumed = vm.tick(202.0)
    assert session.unpause_calls == 1
    assert (resumed.paused, resumed.pause_label, resumed.pause_note) == (False, MESSAGES["pause"], "")

    vm.request_unpause(203.0)
    assert session.unpause_calls == 1

    vm.request_pause(204.0)
    vm.request_stop(205.0)
    stopped = vm.tick(205.0)
    assert session.stop_calls == 1
    assert (stopped.mode, stopped.pause_label, stopped.paused) == ("idle", "", False)


def test_pausing_clears_a_silence_banner_and_its_alarm_sound(tmp_path):
    from app.messages import MESSAGES
    rig = PauseRig(tmp_path).recording()
    rig.session.recording_poll = Poll({"mic": None, "table": None}, None, [("silent", "table")], [])
    shown = rig.vm.tick(200.0)
    assert MESSAGES["silent_table"] in shown.banners
    assert shown.play_alarm is True

    rig.vm.request_pause(201.0)

    after = rig.vm.tick(202.0)
    assert MESSAGES["silent_table"] not in after.banners
    assert after.play_alarm is False


@pytest.mark.parametrize("error", [
    DeviceError("open_failed", "The microphone is busy.", device="Headset Mic"),
    OSError("stream refused"),
    RuntimeError("bug"),
], ids=["device-error", "os-error", "unexpected-error"])
def test_a_failed_continue_shows_one_plain_banner_stays_paused_and_a_later_success_clears_it(tmp_path, error):
    from app.messages import MESSAGES
    rig = PauseRig(tmp_path).recording()
    rig.vm.request_pause(200.0)
    rig.session.unpause_error = error

    rig.vm.request_unpause(300.0)

    failed = rig.vm.tick(300.0)
    assert failed.banners == [MESSAGES["unpause_failed"]]
    assert failed.paused is True
    assert failed.pause_label == MESSAGES["unpause"]
    assert rig.vm.is_recording() is True

    rig.session.unpause_error = None
    rig.vm.request_unpause(310.0)

    assert rig.vm.tick(310.0).banners == []
    assert rig.session.state == "recording"


@pytest.mark.parametrize("result, error, key", [
    pytest.param([("disk_full", "table")], None, "disk_full", id="writer-failure-found-at-pause"),
    pytest.param([], OSError("disk gone"), "pause_not_saved", id="marker-not-saved"),
])
def test_a_failure_at_pause_shows_its_banner_and_the_session_still_reads_as_paused(
        tmp_path, result, error, key):
    from app.messages import MESSAGES, TRACK_NAMES
    rig = PauseRig(tmp_path).recording()
    rig.session.pause_result = result
    rig.session.pause_error = error

    rig.vm.request_pause(200.0)

    state = rig.vm.tick(200.0)
    assert state.banners == [MESSAGES[key].format(track=TRACK_NAMES["table"])]
    assert state.paused is True
    assert state.pause_label == MESSAGES["unpause"]


@pytest.mark.parametrize("fields, key", [
    pytest.param({"mode": "recording", "start_enabled": True, "paused": True}, "shell_record_paused",
                 id="paused-says-so"),
    pytest.param({"mode": "recording", "start_enabled": True}, "shell_record_show", id="recording-unchanged"),
])
def test_the_top_bar_button_says_paused_while_paused_and_still_goes_to_the_recording(fields, key):
    from app.home_vm import RecordButton, record_button
    from app.messages import MESSAGES
    from app.viewmodel import ViewState

    assert record_button(ViewState(**fields)) == RecordButton(MESSAGES[key], True, False)
