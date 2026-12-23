import pytest
from handoff_fakes import KEY, HandoffRig, message
from notes_fakes import NotesRig, block_notes


class Monotonic:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def at(vm, clock, now):
    """Tick the dialog at monotonic time `now` and return its state."""
    clock.now = now
    vm.tick()
    return vm.state()


def saved_at():
    return message("notes_saved_at", time="10:30")


def failure(rig):
    return message("handoff_notes_failed", folder=rig.session)


def opened(tmp_path):
    rig, clock = HandoffRig(tmp_path), Monotonic()
    return rig, clock, rig.vm(monotonic=clock)


def test_the_dialog_saves_by_itself_two_seconds_after_the_last_edit(tmp_path):
    rig, clock, vm = opened(tmp_path)
    assert vm.state().notes_status == message("notes_saved")

    vm.edit_notes("Vael")
    clock.now = 101.5
    vm.edit_notes("Vael's road")
    assert vm.state().notes_status == message("notes_saving")
    at(vm, clock, 102.0)
    at(vm, clock, 103.25)
    assert (rig.notes_file.read_text(encoding="utf-8"), rig.saved) == ("Straße\n", [])

    state = at(vm, clock, 103.5)
    at(vm, clock, 110.0)

    assert rig.notes_file.read_text(encoding="utf-8") == "Vael's road"
    assert rig.saved == [rig.session]
    assert (state.notes_status, state.notice) == (saved_at(), "")


@pytest.mark.parametrize("content, enabled", [(None, True), (b" \n", True), (b"\xff", False)],
                         ids=["missing", "blank", "unreadable"])
def test_a_dialog_with_nothing_saved_starts_with_an_empty_status(tmp_path, content, enabled):
    rig = HandoffRig(tmp_path)
    rig.notes_file.unlink()
    if content is not None:
        rig.notes_file.write_bytes(content)

    state = rig.vm().state()

    assert (state.notes_enabled, state.notes_status) == (enabled, "")
    if not enabled:
        handed = rig.vm(unsaved_notes="typed").state()
        assert (handed.notes_enabled, handed.notes_status) == (False, "")


def test_an_autosave_leaves_another_actions_notice_in_place(tmp_path):
    rig, clock, vm = opened(tmp_path)
    vm.edit_notes("Vael")
    vm.edit_prompt("Recap it.")
    vm.save_prompt()
    assert vm.state().notice == message("handoff_prompt_saved")

    state = at(vm, clock, 102.0)

    assert rig.notes_file.read_text(encoding="utf-8") == "Vael"
    assert state.notice == message("handoff_prompt_saved")


def test_a_failing_autosave_says_so_retries_once_per_debounce_and_recovers(tmp_path):
    rig, clock, vm = opened(tmp_path)
    blocker = block_notes(rig.session)
    vm.edit_notes("Vael")

    state = at(vm, clock, 102.0)
    assert (state.notes_status, state.notice) == (message("notes_not_saved"), failure(rig))
    vm.edit_notes("Vael's road")
    assert vm.state().notes_status == message("notes_not_saved")

    blocker.rmdir()
    at(vm, clock, 102.5)
    at(vm, clock, 103.75)
    assert rig.notes_file.read_text(encoding="utf-8") == "Straße\n"
    state = at(vm, clock, 104.0)
    assert rig.notes_file.read_text(encoding="utf-8") == "Vael's road"
    assert (state.notes_status, state.notice) == (saved_at(), "")

    blocker = block_notes(rig.session)
    clock.now = 110.0
    vm.edit_notes("Vael's lantern")
    assert at(vm, clock, 112.0).notice == failure(rig)
    vm.edit_prompt("Recap it.")
    vm.save_prompt()
    at(vm, clock, 114.0)
    state = at(vm, clock, 116.0)
    assert (state.notes_status, state.notice) == (message("notes_not_saved"), message("handoff_prompt_saved"))

    blocker.rmdir()
    state = at(vm, clock, 118.0)
    assert rig.notes_file.read_text(encoding="utf-8") == "Vael's lantern"
    assert (state.notes_status, state.notice) == (saved_at(), message("handoff_prompt_saved"))


@pytest.mark.parametrize("box", ["notes", "paste", "prompt"])
def test_typing_in_any_box_keeps_the_failure_notice_until_the_notes_are_saved_again(tmp_path, box):
    rig, clock, vm = opened(tmp_path)
    block_notes(rig.session)
    vm.edit_notes("Vael")
    at(vm, clock, 102.0)
    type_in_box = {"notes": vm.edit_notes, "paste": vm.edit_paste, "prompt": vm.edit_prompt}[box]

    type_in_box("Vael's road")

    assert vm.state().notice == failure(rig)
    assert at(vm, clock, 110.0).notice == failure(rig)
    vm.edit_notes("Straße\n")
    assert vm.state().notice == ""
    vm.edit_notes("Vael's lantern")
    assert (vm.state().notice, vm.state().notes_status) == ("", message("notes_saving"))


def test_text_that_cannot_be_encoded_is_a_failed_save_and_not_a_crash(tmp_path):
    rig, clock, vm = opened(tmp_path)
    vm.edit_notes("Vael \ud800")

    state = at(vm, clock, 102.0)

    assert (state.notes_status, state.notice) == (message("notes_not_saved"), failure(rig))
    assert rig.notes_file.read_text(encoding="utf-8") == "Straße\n"


def test_emptied_notes_are_written_as_empty_and_copy_leaves_the_old_text_out(tmp_path):
    rig, clock, vm = opened(tmp_path)
    vm.edit_notes("")

    state = at(vm, clock, 102.0)

    assert rig.notes_file.read_bytes() == b""
    assert state.notes_status == saved_at()
    vm.copy()
    assert len(rig.copied) == 1
    assert "[00:00:01] **Ann:** hi" in rig.copied[0]
    assert "Straße" not in rig.copied[0]


def recorder_with_unsaved_text(tmp_path, *, held):
    """A Record card that typed T1 into the hand-off rig's session and could not save it."""
    rig = HandoffRig(tmp_path)
    rig.notes_file.write_bytes(b"T0")
    recorder = NotesRig(tmp_path, data_root=rig.root / "data", campaigns=("Camp", "Other"),
                        names=(KEY, "later"))
    recorder.vm.select_campaign("Camp")
    blocker = block_notes(rig.session)
    recorder.record("T1", 10.0)
    recorder.vm.request_stop(11.0)
    if held:
        recorder.vm.select_campaign("Other")
    return rig, recorder.vm, blocker


def open_dialog(rig, recorder, clock, session=None):
    from app.handoff_vm import make_handoff_vm
    return make_handoff_vm(recorder, session or rig.session, rig.campaign, monotonic=clock, **rig.seams())


@pytest.mark.parametrize("held", [False, True], ids=["bound", "held"])
def test_the_dialog_takes_over_unsaved_text_and_its_save_is_final_for_both(tmp_path, held):
    rig, recorder, blocker = recorder_with_unsaved_text(tmp_path, held=held)
    clock = Monotonic()
    session = rig.session / ".." / KEY if held else rig.session

    vm = open_dialog(rig, recorder, clock, session)

    state = vm.state()
    assert (state.notes, state.notes_status) == ("T1", message("notes_saving"))
    blocker.rmdir()
    vm.edit_notes("T2")
    at(vm, clock, 102.0)

    assert rig.notes_file.read_text(encoding="utf-8") == "T2"
    assert recorder.unsaved_notes(rig.session) is None
    later = recorder.tick(200.0)
    assert rig.notes_file.read_text(encoding="utf-8") == "T2"
    assert message("notes_failed", session=KEY) not in later.banners
    if not held:
        assert (later.notes, later.notes_enabled) == ("T2", True)


def test_taken_over_text_is_saved_even_when_nothing_is_typed_in_the_dialog(tmp_path):
    rig, recorder, blocker = recorder_with_unsaved_text(tmp_path, held=False)
    clock = Monotonic()
    vm = open_dialog(rig, recorder, clock)
    blocker.rmdir()

    state = at(vm, clock, 110.0)

    assert rig.notes_file.read_text(encoding="utf-8") == "T1"
    assert state.notes_status == saved_at()
    assert recorder.unsaved_notes(rig.session) is None


def test_typing_the_old_file_text_back_is_written_after_the_recorders_own_retry(tmp_path):
    rig, recorder, blocker = recorder_with_unsaved_text(tmp_path, held=False)
    clock = Monotonic()
    vm = open_dialog(rig, recorder, clock)
    blocker.rmdir()
    recorder.tick(200.0)
    assert rig.notes_file.read_text(encoding="utf-8") == "T1"

    vm.edit_notes("T0")
    at(vm, clock, 102.0)

    assert rig.notes_file.read_text(encoding="utf-8") == "T0"


def test_opening_the_dialog_right_after_typing_on_the_record_card_shows_and_keeps_that_text(tmp_path):
    rig = HandoffRig(tmp_path)
    recorder = NotesRig(tmp_path, data_root=rig.root / "data", campaigns=("Camp",), names=(KEY,))
    recorder.record("typed just now", 10.0)

    vm = open_dialog(rig, recorder.vm, Monotonic())

    assert vm.state().notes == "typed just now"
    assert rig.notes_file.read_text(encoding="utf-8") == "typed just now"
