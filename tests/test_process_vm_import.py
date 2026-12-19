from import_fakes import ImportProcessHarness
from process_vm_fakes import label
from session_tree import add_session


def count_text(count):
    from app.messages import MESSAGES
    return MESSAGES["process_unprocessed_only"].format(count=count)


def test_import_is_offered_only_with_a_campaign_and_nothing_else_going_on_and_opens_one_import_per_click(
        tmp_path):
    h = ImportProcessHarness(tmp_path)

    assert h.tick().import_enabled is True
    assert h.vm.open_import() is h.import_result
    assert len(h.import_calls) == 1
    assert h.import_calls[0][0] == h.campaign
    assert callable(h.import_calls[0][1])

    h.recording = True
    assert h.tick().import_enabled is False
    assert h.vm.open_import() is None
    h.recording = False

    h.run("S3")
    assert h.tick().import_enabled is False
    assert h.vm.open_import() is None
    h.finish({"type": "done"})
    assert h.tick().import_enabled is True

    h.dir = None
    assert h.tick().import_enabled is False
    assert h.vm.open_import() is None
    assert len(h.import_calls) == 1


def test_an_imported_folder_of_this_campaign_is_selected_by_name_even_when_a_newer_row_exists_and_any_other_folder_is_ignored(
        tmp_path):
    from app.messages import MESSAGES
    h = ImportProcessHarness(tmp_path)
    h.tick()
    h.vm.set_unprocessed_only(True)
    h.tick()
    h.vm.select_session(1)
    assert h.tick().unprocessed_label == count_text(7)
    add_session(h.campaign, "I", 1, ended=True)
    add_session(h.campaign, "X", 900, ended=True)
    (h.campaign / "sessions" / "x").mkdir()

    h.vm.imported(h.campaign / "sessions" / "x" / ".." / "I")
    state = h.tick()

    assert state.sessions[state.selected] == label("new", "I")
    assert state.sessions[0] == label("new", "X")
    assert state.unprocessed_label == count_text(9)
    assert state.status == MESSAGES["import_done"].format(session="I")

    other = ImportProcessHarness(tmp_path / "other")
    other.tick()
    other.vm.select_session(2)
    before = other.tick()
    elsewhere = tmp_path / "Elsewhere"
    add_session(elsewhere, "I", 1, ended=True)
    for stranger in (elsewhere / "sessions" / "I", other.campaign, other.campaign / "sessions",
                     other.campaign / "sessions" / "S3" / "inner"):
        other.vm.imported(stranger)
        after = other.tick()
        assert (after.selected, after.status, list(after.sessions)) == (
            before.selected, before.status, list(before.sessions)), stranger
