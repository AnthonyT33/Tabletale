import pytest
from child_stdin_fakes import CANCEL, ReadRaises, ReadReturnsEmpty, run_poll


@pytest.mark.parametrize("chunks", [
    pytest.param([b"cancel\n"], id="plain-line"),
    pytest.param([b"  cancel \r\n"], id="padded-with-crlf"),
    pytest.param([b"can", b"cel\n"], id="split-across-two-chunks"),
])
def test_a_cancel_line_ends_the_poll_once_its_newline_has_arrived(chunks):
    outcome, pipe = run_poll(chunks)
    assert outcome == "returned"
    assert pipe.script == []
    assert pipe.peeks >= len(chunks)


@pytest.mark.parametrize("script, outcome", [
    pytest.param([b"hello\n"], "polling", id="unknown-line"),
    pytest.param([b"cancelled\n"], "polling", id="longer-word-starting-with-cancel"),
    pytest.param([b"xcancel\n"], "polling", id="longer-word-ending-with-cancel"),
    pytest.param([b"hello\ncancel\n"], "returned", id="cancel-after-another-line-in-one-chunk"),
    pytest.param([b"hello\n", 0, b"cancel\n"], "returned", id="cancel-in-a-later-chunk"),
])
def test_only_a_line_that_is_exactly_cancel_ends_the_poll(script, outcome):
    assert run_poll(script)[0] == outcome


def test_a_partial_cancel_with_no_newline_neither_cancels_nor_ends_the_poll():
    outcome, pipe = run_poll([b"cancel", 0, 0, 0])
    assert outcome == "polling"
    assert pipe.peeks > 3


def test_a_partial_line_followed_by_a_closed_pipe_ends_the_poll():
    assert run_poll([b"cancel", BrokenPipeError()])[0] == "returned"


@pytest.mark.parametrize("lead", [
    pytest.param([], id="on-the-first-peek"),
    pytest.param([b"hello\n"], id="after-one-unknown-line"),
])
@pytest.mark.parametrize("ending", [
    pytest.param(BrokenPipeError(), id="broken-pipe"),
    pytest.param(OSError("handle closed"), id="plain-os-error"),
    pytest.param(ValueError("closed file"), id="value-error"),
    pytest.param(ReadReturnsEmpty(), id="read-returns-end-of-input"),
    pytest.param(ReadRaises(OSError("read failed")), id="read-raises-os-error"),
    pytest.param(ReadRaises(ValueError("read of closed file")), id="read-raises-value-error"),
])
def test_end_of_input_or_a_broken_handle_ends_the_poll(lead, ending):
    assert run_poll([*lead, ending])[0] == "returned"


def test_nothing_is_read_until_bytes_are_waiting_and_then_only_as_many_as_wait():
    outcome, pipe = run_poll([0, 0, CANCEL])
    assert outcome == "returned"
    assert len(pipe.reads) == 1
    assert 1 <= pipe.reads[0] <= len(CANCEL)


def test_every_peek_that_finds_nothing_waiting_is_followed_by_one_sleep_of_the_poll_interval():
    from app.child_stdin import POLL_SECONDS
    outcome, pipe = run_poll([0, 0, 0, CANCEL])
    assert outcome == "returned"
    assert pipe.sleeps == [POLL_SECONDS] * 3


def test_a_given_interval_is_the_one_slept():
    outcome, pipe = run_poll([0, 0, CANCEL], interval=0.07)
    assert outcome == "returned"
    assert pipe.sleeps == [0.07, 0.07]


def test_the_poll_interval_is_short_enough_to_feel_immediate_and_never_zero():
    from app.child_stdin import POLL_SECONDS
    assert 0 < POLL_SECONDS <= 0.5
