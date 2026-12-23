from pathlib import Path

import pytest
from process_vm_fakes import FakeRunner

NTSTATUS = 3221225477
FAILED = {"type": "error", "kind": "failed"}
NO_TOKEN = {"type": "error", "kind": "no_token"}


def text(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def expected_text(key, code_text):
    if code_text is None:
        return text(key)
    return text(key) + " " + text("process_exit_code", code=code_text)


def run_of(mode, *, code=None, cancel_at=None):
    from app.process_run import Run
    run = Run(FakeRunner(), Path("S1"), mode)
    run.exit_code = code
    run.cancel_at = cancel_at
    return run


def test_a_new_run_has_no_exit_code_yet():
    from app.process_run import Run
    assert Run(FakeRunner(), Path("S1"), "process").exit_code is None


@pytest.mark.parametrize("terminal, cancel_at, offered", [
    pytest.param(FAILED, None, True, id="an-error-ending"),
    pytest.param(NO_TOKEN, None, True, id="a-well-explained-error-ending"),
    pytest.param(None, None, True, id="no-terminal-line"),
    pytest.param({"type": "done"}, None, False, id="done"),
    pytest.param({"type": "cancelled"}, None, False, id="cancelled"),
    pytest.param(None, 5.0, False, id="no-terminal-line-after-cancel"),
])
def test_the_log_is_offered_after_an_error_or_a_run_that_ended_unannounced_and_never_after_done_or_cancel(
        terminal, cancel_at, offered):
    from app.process_outcomes import log_offered
    assert log_offered(run_of("process", cancel_at=cancel_at), terminal) is offered


@pytest.mark.parametrize("terminal, cancel_at, code, key, code_text", [
    pytest.param(None, None, NTSTATUS, "process_failed", "3221225477 (0xC0000005)", id="no-terminal-adds-the-code"),
    pytest.param(None, None, None, "process_failed", None, id="an-unknown-code-adds-nothing"),
    pytest.param(None, 5.0, 1, "process_cancelled", None, id="cancel-adds-nothing"),
    pytest.param(FAILED, None, 1, "process_failed", None, id="an-error-line-adds-nothing"),
])
def test_a_process_outcome_adds_the_error_code_only_when_the_child_ended_with_no_terminal_line_and_no_cancel(
        terminal, cancel_at, code, key, code_text):
    from app.process_outcomes import plain_outcome
    outcome = plain_outcome(run_of("process", code=code, cancel_at=cancel_at), terminal)
    assert outcome == expected_text(key, code_text)


@pytest.mark.parametrize("cancel_at, code_text", [
    pytest.param(None, "7", id="no-terminal-adds-the-code"),
    pytest.param(5.0, None, id="cancel-adds-nothing"),
])
def test_a_re_split_outcome_adds_the_error_code_only_when_the_child_ended_with_no_terminal_line_and_no_cancel(
        cancel_at, code_text):
    from app.process_outcomes import resplit_outcome
    outcome = resplit_outcome(run_of("resplit", code=7, cancel_at=cancel_at), None)
    assert outcome == expected_text("resplit_failed", code_text)


@pytest.mark.parametrize("terminal, key, code_text", [
    pytest.param(None, "naming_save_stopped", "7", id="no-terminal-adds-the-code"),
    pytest.param({"type": "error", "kind": "voice_link_failed"}, "naming_voice_link_failed", None,
                 id="an-error-line-adds-nothing"),
])
def test_a_save_names_outcome_adds_the_error_code_only_when_the_child_ended_with_no_terminal_line(
        terminal, key, code_text):
    from app.process_outcomes import relabel_outcome
    assert relabel_outcome(run_of("relabel", code=7), terminal) == expected_text(key, code_text)


def test_the_four_new_strings_exist_with_their_placeholders_and_the_open_failure_note_names_no_path():
    from app.messages import MESSAGES
    assert MESSAGES["process_log_button"].strip()
    assert "C:\\x\\y.txt" in MESSAGES["process_log_tip"].format(path="C:\\x\\y.txt")
    assert "42 (0x2A)" in MESSAGES["process_exit_code"].format(code="42 (0x2A)")
    assert "{" not in MESSAGES["process_log_open_failed"]
    assert "\\" not in MESSAGES["process_log_open_failed"]
