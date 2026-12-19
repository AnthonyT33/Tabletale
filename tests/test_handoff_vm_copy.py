import pytest
from handoff_fakes import OLD_NOTES, PARTY, HandoffRig, message
from processing_fakes import snapshot


def test_copy_saves_pending_notes_then_rebuilds_for_ai_md_from_the_files_and_copies_that_text(tmp_path):
    rig = HandoffRig(tmp_path)
    vm = rig.vm()
    vm.edit_notes("Zoë")

    vm.copy()

    assert rig.notes_file.read_bytes() == "Zoë".encode("utf-8")
    assert rig.saved == [rig.session]
    assert len(rig.copied) == 1
    text = rig.copied[0]
    from core.handoff_files import handoff_text
    assert text == handoff_text(rig.session, rig.campaign, rig.app, PARTY)
    assert text.startswith("DEFAULT")
    assert "- Ann: Zoë the Bard" in text
    assert "Zoë" in text
    assert "Quinn: DM" not in text
    assert "OLD NOTES" in text
    assert "[00:00:01] **Ann:** hi" in text
    assert "STALE" not in text
    assert rig.for_ai.read_bytes() == text.encode("utf-8")
    assert vm.state().notice == message("handoff_copied")


def no_transcript(rig):
    (rig.session / "transcript.md").unlink()


def broken_campaign_file(rig):
    (rig.campaign / "campaign.toml").write_text("[party", encoding="utf-8")


def clipboard_refuses(rig):
    rig.copy_ok = False


def for_ai_is_a_directory(rig):
    rig.for_ai.unlink()
    rig.for_ai.mkdir()


def notes_tmp_is_a_directory(rig):
    (rig.session / "session_notes.md.tmp").mkdir()


@pytest.mark.parametrize("prepare, edits, notice, copies, file_after", [
    pytest.param(no_transcript, False,
                 lambda rig: message("handoff_copy_failed", folder=rig.session), 0, b"STALE",
                 id="no-transcript"),
    pytest.param(broken_campaign_file, False, lambda rig: message("process_campaign_file"), 0,
                 b"STALE", id="unusable-campaign-file"),
    pytest.param(clipboard_refuses, False,
                 lambda rig: message("handoff_clipboard_failed", path=rig.for_ai), 1, "REWRITTEN",
                 id="clipboard-refuses-but-the-file-is-rewritten"),
    pytest.param(for_ai_is_a_directory, False,
                 lambda rig: message("handoff_copied_file_failed", path=rig.for_ai), 1, "DIRECTORY",
                 id="file-cannot-be-written-but-the-copy-goes-on"),
    pytest.param(notes_tmp_is_a_directory, True,
                 lambda rig: message("handoff_notes_failed", folder=rig.session), 0, b"STALE",
                 id="notes-save-fails"),
])
def test_copy_reports_each_failure_and_never_hides_a_clipboard_or_file_problem(
        tmp_path, prepare, edits, notice, copies, file_after):
    rig = HandoffRig(tmp_path)
    prepare(rig)
    vm = rig.vm()
    if edits:
        vm.edit_notes("Zoë")

    vm.copy()

    assert vm.state().notice == notice(rig)
    assert len(rig.copied) == copies
    if file_after == "DIRECTORY":
        assert rig.for_ai.is_dir()
    elif file_after == "REWRITTEN":
        assert rig.for_ai.read_bytes() == rig.copied[0].encode("utf-8")
        assert rig.for_ai.read_bytes() != b"STALE"
    else:
        assert rig.for_ai.read_bytes() == file_after


def prompt_tmp_is_a_directory(rig):
    (rig.campaign / "summary_prompt.md.tmp").mkdir()


@pytest.mark.parametrize("prepare, typed, written, notice, custom", [
    pytest.param(None, "Mine\r\n", b"Mine\n", lambda rig: message("handoff_prompt_saved"), True,
                 id="save-then-copy-uses-it"),
    pytest.param(None, "  \n", None, lambda rig: message("handoff_prompt_empty"), False,
                 id="blank-prompt-is-refused"),
    pytest.param(prompt_tmp_is_a_directory, "Mine", None,
                 lambda rig: message("handoff_prompt_failed", folder=rig.campaign), False,
                 id="write-fails"),
])
def test_saving_the_prompt_writes_the_campaign_file_and_reports_blank_and_failed_saves(
        tmp_path, prepare, typed, written, notice, custom):
    rig = HandoffRig(tmp_path)
    if prepare is not None:
        prepare(rig)
    vm = rig.vm()
    vm.edit_prompt(typed)

    vm.save_prompt()

    state = vm.state()
    assert state.notice == notice(rig)
    assert state.prompt_custom is custom
    assert state.reset_enabled is custom
    assert rig.app_prompt.read_bytes() == b"DEFAULT\n"
    if written is None:
        assert not rig.campaign_prompt.exists()
        return
    assert rig.campaign_prompt.read_bytes() == written
    vm.copy()
    assert rig.copied[0].startswith("Mine")


def test_the_memory_instructions_are_in_the_copied_text_but_never_in_the_prompt_the_editor_shows_or_saves(
        tmp_path):
    from core.memory_paste import MEMORY_INSTRUCTIONS
    rig = HandoffRig(tmp_path)
    rig.campaign_prompt.write_bytes(b"CAMP\n")
    vm = rig.vm()

    assert vm.state().prompt == "CAMP\n"
    vm.copy()
    assert rig.copied[0].count(MEMORY_INSTRUCTIONS) == 1
    assert rig.for_ai.read_bytes() == rig.copied[0].encode("utf-8")
    vm.edit_prompt("Mine")
    vm.save_prompt()
    assert rig.campaign_prompt.read_bytes() == b"Mine"


def test_reset_to_default_asks_first_deletes_only_on_yes_and_ignores_stray_answers(tmp_path):
    rig = HandoffRig(tmp_path)
    rig.campaign_prompt.write_bytes(b"CAMP\n")
    vm = rig.vm()

    vm.answer_reset(True)
    assert rig.campaign_prompt.read_bytes() == b"CAMP\n"

    vm.request_reset()
    assert vm.state().modal_text == message("handoff_reset_confirm")
    vm.answer_reset(False)
    assert rig.campaign_prompt.read_bytes() == b"CAMP\n"
    assert not vm.state().modal

    vm.request_reset()
    vm.answer_reset(True)
    state = vm.state()
    assert not rig.campaign_prompt.exists()
    assert (state.prompt, state.prompt_custom, state.reset_enabled) == ("DEFAULT\n", False, False)
    assert state.notice == message("handoff_reset_done")
    assert not state.modal
    assert rig.app_prompt.read_bytes() == b"DEFAULT\n"

    vm.request_reset()
    assert not vm.state().modal


def no_campaign_notes(rig):
    rig.campaign_notes.unlink()


def backups_is_a_file(rig):
    rig.backups.write_bytes(b"in the way")


CLEARED, KEPT, ANY = "", "kept", None


def no_block():
    return " " + message("handoff_memory_none")


@pytest.mark.parametrize("prepare, pasted, notice, notes_after, backup_made, paste_after", [
    pytest.param(None, "NEW\r\n", lambda rig: message("handoff_paste_saved", backup=rig.backup()) + no_block(),
                 b"NEW\n", True, CLEARED, id="replace-with-a-backup"),
    pytest.param(None, " \n", lambda rig: message("handoff_paste_empty"), OLD_NOTES, False, ANY,
                 id="blank-paste-never-wipes-the-notes"),
    pytest.param(None, "OLD NOTES\n", lambda rig: message("handoff_paste_unchanged") + no_block(),
                 OLD_NOTES, False, CLEARED, id="identical-paste-writes-nothing"),
    pytest.param(no_campaign_notes, "NEW", lambda rig: message("handoff_paste_saved_first") + no_block(),
                 b"NEW\n", False, CLEARED, id="first-ever-save"),
    pytest.param(backups_is_a_file, "NEW",
                 lambda rig: message("handoff_paste_failed", folder=rig.campaign), OLD_NOTES, None,
                 KEPT, id="backup-cannot-be-made"),
])
def test_pasting_updated_notes_saves_with_a_backup_and_refuses_blank_identical_and_failed_pastes(
        tmp_path, prepare, pasted, notice, notes_after, backup_made, paste_after):
    rig = HandoffRig(tmp_path)
    if prepare is not None:
        prepare(rig)
    vm = rig.vm()
    vm.edit_paste(pasted)

    vm.save_paste()

    state = vm.state()
    assert state.notice == notice(rig)
    assert rig.campaign_notes.read_bytes() == notes_after
    assert not (rig.campaign / "memory").exists()
    if backup_made:
        assert rig.backup().read_bytes() == OLD_NOTES
        assert list(rig.backups.iterdir()) == [rig.backup()]
    elif backup_made is False:
        assert not rig.backups.exists()
    if paste_after is not ANY:
        assert state.paste == (pasted if paste_after == KEPT else "")


def edit_prompt(rig, vm):
    vm.edit_prompt("changed")


def edit_prompt_back(rig, vm):
    vm.edit_prompt("changed")
    vm.edit_prompt("DEFAULT\n")


def save_prompt_after_edit(rig, vm):
    vm.edit_prompt("Mine\n")
    vm.save_prompt()


def edit_paste(rig, vm):
    vm.edit_paste("x")


def edit_paste_blank(rig, vm):
    vm.edit_paste("  ")


def edit_notes(rig, vm):
    vm.edit_notes("Zoë")


def edit_notes_unwritable(rig, vm):
    (rig.session / "session_notes.md.tmp").mkdir()
    vm.edit_notes("Zoë")


@pytest.mark.parametrize("act, closes", [
    pytest.param(lambda rig, vm: None, True, id="nothing-edited"),
    pytest.param(edit_prompt_back, True, id="prompt-edited-back-to-the-loaded-text"),
    pytest.param(save_prompt_after_edit, True, id="prompt-saved-is-not-unsaved"),
    pytest.param(edit_paste_blank, True, id="whitespace-paste-does-not-ask"),
    pytest.param(edit_notes, True, id="unsaved-notes-are-saved-on-close"),
    pytest.param(edit_notes_unwritable, False, id="notes-that-cannot-be-saved-keep-it-open"),
    pytest.param(edit_prompt, False, id="unsaved-prompt-asks"),
    pytest.param(edit_paste, False, id="non-blank-paste-asks"),
])
def test_closing_saves_notes_and_asks_before_discarding_an_unsaved_prompt_or_paste(
        tmp_path, act, closes):
    rig = HandoffRig(tmp_path)
    vm = rig.vm()
    act(rig, vm)

    assert vm.request_close() is closes

    state = vm.state()
    if act is edit_notes:
        assert rig.notes_file.read_bytes() == "Zoë".encode("utf-8")
        assert rig.saved == [rig.session]
    if act is edit_notes_unwritable:
        assert state.notice == message("handoff_notes_failed", folder=rig.session)
        assert state.notes == "Zoë"
        assert rig.saved == []
        assert not state.modal
    if act in (edit_prompt, edit_paste):
        assert state.modal_text == message("handoff_discard_confirm")
        typed = (state.prompt, state.paste)
        before = snapshot(tmp_path)
        assert vm.answer_discard(False) is False
        assert not vm.state().modal
        assert (vm.state().prompt, vm.state().paste) == typed
        assert vm.request_close() is False
        assert vm.answer_discard(True) is True
        assert not vm.state().modal
        assert snapshot(tmp_path) == before
    elif act is not edit_notes_unwritable:
        assert not state.modal


def test_copy_with_an_unreadable_memory_store_still_copies_and_names_no_path_or_file(tmp_path):
    from memory_select_fakes import HEADING, UNREADABLE, break_memory

    from core.handoff import MEMORY_SO_FAR_INTRO
    rig = HandoffRig(tmp_path)
    broken = break_memory(rig.campaign)
    vm = rig.vm()

    vm.copy()

    assert vm.state().notice == message("handoff_copied")
    text = rig.copied[0]
    assert text == rig.for_ai.read_text(encoding="utf-8")
    assert HEADING + "\n\n" + MEMORY_SO_FAR_INTRO + "\n\n" + UNREADABLE in text
    for leaked in (str(rig.campaign), broken.name):
        assert leaked not in text
