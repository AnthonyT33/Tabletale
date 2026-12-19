import pytest


@pytest.mark.parametrize("fields, expected", [
    pytest.param({"mode": "idle", "start_enabled": True}, ("Record new session", True, True),
                 id="idle-and-ready-offers-a-new-session"),
    pytest.param({"mode": "idle", "start_enabled": False}, ("Record new session", False, True),
                 id="idle-but-blocked-is-disabled"),
    pytest.param({"mode": "idle", "start_enabled": True, "resume_pending": True}, ("Resume recording", True, True),
                 id="idle-with-a-failed-resume-offers-to-resume"),
    pytest.param({"mode": "recording", "start_enabled": True}, ("Go to recording", True, False),
                 id="recording-goes-to-the-recording-and-starts-nothing"),
])
def test_the_top_bar_button_reads_enables_and_says_whether_it_starts_from_the_view_state(fields, expected):
    from app.home_vm import RecordButton, record_button
    from app.viewmodel import ViewState
    button = record_button(ViewState(**fields))
    assert isinstance(button, RecordButton)
    assert (button.label, button.enabled, button.starts) == expected
