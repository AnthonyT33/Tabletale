from datetime import datetime

import pytest
from handoff_fakes import message
from notes_fakes import NotesRig, SaveSpy, WallClock, read, unended_session


@pytest.fixture
def spy(monkeypatch):
    import app.viewmodel
    from core.session import save_notes
    spy = SaveSpy(save_notes)
    monkeypatch.setattr(app.viewmodel, "save_notes", spy)
    return spy


@pytest.fixture
def clock():
    return WallClock()


def saving():
    return message("notes_saving")


def saved_at(time):
    return message("notes_saved_at", time=time)


def not_saved():
    return message("notes_not_saved")


def failed(session):
    return message("notes_failed", session=session)


def resumed(tmp_path, clock, notes):
    """A rig recording into the crashed session `old`, whose notes file holds `notes`."""
    rig = NotesRig(tmp_path, clock=clock, seed=unended_session("A", "old", notes))
    rig.vm.answer_resume("resume", 1.0)
    return rig


def test_the_status_says_saving_until_the_debounce_then_the_time_of_that_save(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock)
    vm = rig.vm
    vm.request_start(0.0)
    empty = vm.tick(0.0)
    assert empty.notes_status == ""
    epoch = empty.notes_epoch

    vm.edit_notes(epoch, "Vael", 10.0)
    assert vm.tick(10.0).notes_status == saving()
    vm.edit_notes(epoch, "Vael's road", 11.5)
    assert vm.tick(13.25).notes_status == saving()
    assert read(rig.folder("s1")) is None

    assert vm.tick(13.5).notes_status == saved_at("19:42")
    assert read(rig.folder("s1")) == "Vael's road"

    clock.value = datetime(2026, 12, 2, 19, 50)
    assert vm.tick(500.0).notes_status == saved_at("19:42")

    clock.value = datetime(2026, 12, 3, 7, 5)
    vm.edit_notes(epoch, "Vael's road, Lantern", 600.0)
    assert vm.tick(600.0).notes_status == saving()
    assert vm.tick(602.0).notes_status == saved_at("07:05")


@pytest.mark.parametrize("notes, status_key", [
    pytest.param(b"Captain Vael\n", "notes_saved", id="non-blank"),
    pytest.param(b"  \n\t\n", None, id="blank"),
    pytest.param(None, None, id="missing"),
    pytest.param(b"\xff", None, id="unreadable"),
])
def test_loaded_notes_say_saved_without_a_time_only_when_there_is_text(tmp_path, clock, notes, status_key):
    rig = resumed(tmp_path, clock, notes)

    assert rig.vm.tick(2.0).notes_status == (message(status_key) if status_key else "")


def test_editing_back_to_the_loaded_text_is_saved_again_with_no_write(tmp_path, clock, spy):
    rig = resumed(tmp_path, clock, b"old")
    epoch = rig.vm.tick(2.0).notes_epoch

    rig.vm.edit_notes(epoch, "older", 10.0)
    assert rig.vm.tick(10.5).notes_status == saving()
    rig.vm.edit_notes(epoch, "old", 11.0)

    assert rig.vm.tick(11.0).notes_status == message("notes_saved")
    assert rig.vm.tick(60.0).notes_status == message("notes_saved")
    assert spy.calls == []


def test_a_flush_saves_before_the_debounce_and_a_second_flush_writes_nothing(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock)
    rig.record("Vael", 10.0)

    rig.vm.flush_notes(10.5)

    assert read(rig.folder("s1")) == "Vael"
    assert rig.vm.tick(10.5).notes_status == saved_at("19:42")
    clock.value = datetime(2026, 12, 2, 19, 43, 10)
    rig.vm.flush_notes(70.0)
    assert spy.calls == [("s1", "Vael")]
    assert rig.vm.tick(70.0).notes_status == saved_at("19:42")


@pytest.mark.parametrize("blank", ["", " \n \t"], ids=["empty", "whitespace"])
def test_blanking_saved_notes_writes_exactly_the_blank_text(tmp_path, clock, blank):
    rig = NotesRig(tmp_path, clock=clock)
    epoch = rig.record("Vael", 10.0)
    rig.vm.tick(12.0)
    clock.value = datetime(2026, 12, 2, 19, 44)

    rig.vm.edit_notes(epoch, blank, 20.0)
    state = rig.vm.tick(22.0)

    assert read(rig.folder("s1")) == blank
    assert state.notes_status == saved_at("19:44")


@pytest.mark.parametrize("error", [OSError, ValueError])
def test_a_failed_save_says_not_saved_until_the_newest_text_is_written(tmp_path, clock, spy, error):
    rig = NotesRig(tmp_path, clock=clock)
    spy.error = error
    epoch = rig.record("Vael", 10.0)

    first = rig.vm.tick(12.0)
    assert (first.notes_status, first.banners) == (not_saved(), [failed("s1")])
    rig.vm.edit_notes(epoch, "Vael and the road", 13.0)
    typing = rig.vm.tick(13.5)
    assert (typing.notes_status, typing.banners, typing.notes) == (
        not_saved(), [failed("s1")], "Vael and the road")

    spy.error = None
    done = rig.vm.tick(15.0)

    assert read(rig.folder("s1")) == "Vael and the road"
    assert (done.notes_status, done.banners) == (saved_at("19:42"), [])


def test_typing_back_to_the_saved_text_ends_a_failure_with_no_further_attempt(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock)
    epoch = rig.record("Vael", 10.0)
    rig.vm.tick(12.0)
    spy.error = OSError
    rig.vm.edit_notes(epoch, "Vael and the road", 20.0)
    assert rig.vm.tick(22.0).banners == [failed("s1")]
    spy.calls.clear()

    rig.vm.edit_notes(epoch, "Vael", 23.0)
    back = rig.vm.tick(23.0)
    later = rig.vm.tick(60.0)

    assert (back.notes_status, back.banners) == (saved_at("19:42"), [])
    assert (later.banners, spy.calls) == ([], [])
    rig.vm.edit_notes(epoch, "Vael's lantern", 70.0)
    typing = rig.vm.tick(70.0)
    assert (typing.notes_status, typing.banners) == (saving(), [])


def next_recording(rig, tmp_path):
    rig.vm.request_start(20.0)


def other_campaign(rig, tmp_path):
    rig.vm.select_campaign("B")


def created_campaign(rig, tmp_path):
    assert rig.vm.create_campaign("C") is None


def setup_leaves_no_campaign(rig, tmp_path):
    (tmp_path / "empty").mkdir()
    rig.vm.reload(tmp_path / "empty")


@pytest.mark.parametrize("leave", [next_recording, other_campaign, created_campaign, setup_leaves_no_campaign])
def test_text_that_cannot_be_saved_is_kept_for_its_own_session_after_the_card_leaves_it(
        tmp_path, clock, spy, leave):
    rig = NotesRig(tmp_path, clock=clock, campaigns=("A", "B"))
    rig.vm.select_campaign("A")
    spy.error = OSError
    rig.record("for s1", 10.0)
    rig.vm.request_stop(11.0)
    s1 = rig.folder("s1")

    leave(rig, tmp_path)
    state = rig.vm.tick(20.0)

    fresh = leave is next_recording
    assert failed("s1") in state.banners
    assert (state.notes_enabled, state.notes_title, state.notes, state.notes_status) == (
        fresh, message("notes_for", session="s2") if fresh else "", "", "")
    assert rig.vm.unsaved_notes(s1) == "for s1"

    spy.error = None
    rig.vm.tick(21.0)
    done = rig.vm.tick(30.0)

    assert read(s1) == "for s1"
    assert failed("s1") not in done.banners
    assert rig.notes_files() == [s1 / "session_notes.md"]
    assert rig.vm.unsaved_notes(s1) is None


def held_and_bound(tmp_path, clock, spy):
    """s1's text is held, s2's is bound and unsaved, and every save fails."""
    rig = NotesRig(tmp_path, clock=clock)
    spy.error = OSError
    rig.record("for s1", 10.0)
    rig.vm.request_stop(11.0)
    rig.record("for s2", 20.0)
    return rig


def test_two_failing_sessions_each_get_one_banner_and_one_retry_per_debounce(tmp_path, clock, spy):
    rig = held_and_bound(tmp_path, clock, spy)
    spy.calls.clear()

    for step in range(1, 101):
        state = rig.vm.tick(20.0 + step / 10)

    assert (state.banners.count(failed("s1")), state.banners.count(failed("s2"))) == (1, 1)
    assert 4 <= spy.attempts("s1") <= 6
    assert 4 <= spy.attempts("s2") <= 6

    spy.error = None
    rig.vm.tick(40.0)
    done = rig.vm.tick(50.0)

    assert (read(rig.folder("s1")), read(rig.folder("s2"))) == ("for s1", "for s2")
    assert done.banners == []


def test_resuming_a_session_with_held_text_shows_that_text_and_not_the_older_file(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock, campaigns=("A", "B"), seed=unended_session("A", "old", b"older"))
    rig.vm.select_campaign("A")
    rig.vm.answer_resume("resume", 1.0)
    spy.error = OSError
    rig.vm.edit_notes(rig.vm.tick(1.0).notes_epoch, "newer", 10.0)
    rig.vm.request_stop(11.0)
    rig.vm.select_campaign("B")
    assert rig.vm.tick(12.0).notes == ""

    rig.vm.select_campaign("A")
    rig.vm.answer_resume("resume", 20.0)
    state = rig.vm.tick(20.0)

    assert (state.mode, state.notes, state.notes_status) == ("recording", "newer", not_saved())
    assert read(rig.folder("old")) == "older"
    spy.error = None
    rig.vm.tick(40.0)
    assert read(rig.folder("old")) == "newer"


def bound_while_idle(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock)
    spy.error = OSError
    rig.record("for s1", 10.0)
    rig.vm.request_stop(11.0)
    return rig, ["s1"]


def held_only(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock, campaigns=("A", "B"))
    rig.vm.select_campaign("A")
    spy.error = OSError
    for start, name in ((10.0, "s1"), (20.0, "s2")):
        rig.record(f"for {name}", start)
        rig.vm.request_stop(start + 1)
    rig.vm.select_campaign("B")
    return rig, ["s1", "s2"]


def while_recording(tmp_path, clock, spy):
    rig = NotesRig(tmp_path, clock=clock)
    spy.error = OSError
    rig.record("for s1", 10.0)
    assert rig.vm.request_close(11.0) is False
    assert rig.vm.tick(11.0).modal == "close_confirm"
    rig.vm.answer_close(True, 12.0)
    assert rig.vm.tick(12.0).mode == "idle"
    return rig, ["s1"]


def assert_asks_about(rig, now, sessions):
    assert rig.vm.request_close(now) is False
    state = rig.vm.tick(now)
    assert state.modal == "notes_close_confirm"
    assert all(name in state.modal_text for name in sessions)
    orders = (sessions, sessions[::-1])
    assert state.modal_text in [message("notes_close_confirm", sessions=", ".join(o)) for o in orders]


@pytest.mark.parametrize("arrange", [bound_while_idle, held_only, while_recording])
def test_closing_with_notes_that_cannot_be_saved_asks_each_time_before_losing_them(
        tmp_path, clock, spy, arrange):
    rig, sessions = arrange(tmp_path, clock, spy)

    assert_asks_about(rig, 30.0, sessions)
    assert rig.vm.answer_close(False, 31.0) is False
    assert rig.vm.tick(31.0).modal is None
    assert [rig.vm.unsaved_notes(rig.folder(name)) for name in sessions] == [f"for {n}" for n in sessions]
    spy.calls.clear()
    rig.vm.tick(40.0)
    rig.vm.tick(50.0)
    assert all(spy.attempts(name) >= 1 for name in sessions)

    assert_asks_about(rig, 60.0, sessions)
    assert rig.vm.answer_close(True, 61.0) is True
    assert rig.vm.request_close(61.0) is True
    assert_asks_about(rig, 62.0, sessions)
    rig.vm.answer_close(False, 63.0)

    spy.error = None
    assert rig.vm.request_close(63.0) is True
    assert rig.vm.tick(63.0).modal is None
    assert [read(rig.folder(name)) for name in sessions] == [f"for {n}" for n in sessions]
