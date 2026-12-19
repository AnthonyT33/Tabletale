import pytest
from lean_fakes import MIB, SESSION, ReclaimRig, immediate, message, settle

CHUNKS_900 = dict(state="chunks", chunks=900 * MIB, other=2 * MIB)


def option(state, mode):
    return next(o for o in state.options if o[0] == mode)


def offered(state, mode):
    return option(state, mode)[3]


def test_opening_shows_the_title_and_a_loading_state_that_offers_nothing_and_changes_nothing():
    rig = ReclaimRig(**CHUNKS_900)

    state = rig.vm().tick()

    assert state.title == message("reclaim_title", session=SESSION)
    assert state.phase == "loading"
    assert (offered(state, "merge"), offered(state, "delete")) == (False, False)
    assert state.apply_enabled is False
    assert state.close_enabled is True
    assert state.options_enabled is False
    assert state.summary == message("reclaim_working")
    assert rig.reclaims == []


@pytest.mark.parametrize("raw_state, chunks, merged, merge_on, delete_on, size_text", [
    pytest.param("chunks", 900, 0, True, True, "900.0 MB", id="chunks-left"),
    pytest.param("merged", 0, 800, False, True, "800.0 MB", id="merged-only"),
    pytest.param("merged", 50, 800, True, True, "850.0 MB", id="merged-with-leftover-chunks"),
    pytest.param("deleted", 0, 0, False, False, "0 KB", id="deleted-nothing-left"),
    pytest.param("deleted", 50, 0, False, True, "50.0 MB", id="deleted-with-leftover-chunks"),
    pytest.param("chunks", 0, 0, False, False, "0 KB", id="chunks-state-but-no-bytes"),
])
def test_once_loaded_merge_and_delete_are_offered_only_where_there_is_something_to_act_on(
        raw_state, chunks, merged, merge_on, delete_on, size_text):
    rig = ReclaimRig(state=raw_state, chunks=chunks * MIB, merged=merged * MIB, other=2 * MIB)

    _, state = rig.loaded()

    assert state.phase == "ready"
    assert state.choice == "keep"
    assert state.apply_enabled is False
    assert state.close_enabled is True
    assert state.options_enabled is True
    assert [o[0] for o in state.options] == ["keep", "merge", "delete"]
    assert [o[1] for o in state.options] == [message("reclaim_keep"), message("reclaim_merge"),
                                             message("reclaim_delete")]
    assert option(state, "keep")[2] == message("reclaim_keep_note")
    assert option(state, "merge")[2] == message("reclaim_merge_note")
    assert size_text in option(state, "delete")[2]
    assert (offered(state, "keep"), offered(state, "merge"), offered(state, "delete")) == (
        True, merge_on, delete_on)
    assert (message("reclaim_nothing") in state.summary) is (not merge_on and not delete_on)


@pytest.mark.parametrize("current, measure_error, key", [
    pytest.param("manifest_unreadable", None, "reclaim_manifest_unreadable", id="the-manifest-cannot-be-read"),
    pytest.param(None, OSError("disk went away"), "reclaim_failed", id="measuring-fails"),
])
def test_a_load_failure_gives_its_message_offers_only_keep_and_reports_no_finished_job(
        current, measure_error, key):
    from core.session_storage import StorageError
    rig = ReclaimRig(**CHUNKS_900, measure_error=measure_error)
    if current is not None:
        rig.current = StorageError(current)

    _, state = rig.loaded()

    assert state.status == message(key)
    assert (offered(state, "keep"), offered(state, "merge"), offered(state, "delete")) == (True, False, False)
    assert state.apply_enabled is False
    assert rig.done == []


def test_applying_merge_runs_it_once_with_no_confirmation_and_locks_the_dialog_until_it_finishes():
    rig = ReclaimRig(**CHUNKS_900)
    vm, _ = rig.loaded()
    vm.choose("merge")
    assert vm.tick().apply_enabled is True

    vm.apply()
    state = vm.tick()

    assert state.modal is None
    assert rig.reclaims == [(rig.session, "merge")]
    assert state.running is True
    assert state.options_enabled is False
    assert state.apply_enabled is False
    assert state.close_enabled is False
    assert vm.request_close() is False
    assert state.status == message("reclaim_merging")

    vm.apply()
    assert rig.reclaims == [(rig.session, "merge")]


@pytest.mark.parametrize("freed, saved", [
    pytest.param(4096, True, id="space-was-freed"),
    pytest.param(0, False, id="nothing-freed"),
    pytest.param(-4096, False, id="the-merge-grew-the-session"),
])
def test_a_finished_merge_reports_the_space_freed_or_that_it_saved_none_and_tells_the_screen_once(
        freed, saved):
    rig = ReclaimRig(state="chunks", chunks=10000, other=2000, outcome=freed)
    vm, _ = rig.loaded()
    vm.choose("merge")
    vm.apply()

    state = settle(vm, rig.submit)

    if saved:
        assert "4 KB" in state.status and "8 KB" in state.status and "12 KB" not in state.status
    else:
        assert state.status == message("reclaim_merged_no_saving")
    assert rig.done == [rig.session]
    assert state.close_enabled is True
    assert state.running is False


def test_applying_delete_asks_first_and_runs_only_after_a_yes_then_reports_what_was_freed():
    asked = ReclaimRig(**CHUNKS_900)
    vm, _ = asked.loaded()
    vm.choose("delete")
    vm.apply()
    state = vm.tick()
    assert state.modal == "reclaim_delete_confirm"
    assert state.confirm_text == message("reclaim_delete_confirm", session=SESSION)
    assert SESSION in state.confirm_text
    assert asked.reclaims == []
    vm.answer_confirm(False)
    state = vm.tick()
    assert state.modal is None
    assert state.choice == "delete"
    assert state.running is False
    assert asked.reclaims == []

    rig = ReclaimRig(state="chunks", chunks=10000, other=2000, outcome=4096)
    vm, _ = rig.loaded()
    vm.choose("delete")
    vm.apply()
    vm.answer_confirm(True)
    state = vm.tick()
    assert rig.reclaims == [(rig.session, "delete")]
    assert state.modal is None
    assert state.status == message("reclaim_deleting")
    assert state.status != message("reclaim_merging")

    state = settle(vm, rig.submit)
    assert "4 KB" in state.status and "8 KB" in state.status
    assert state.status != message("reclaim_deleting")


def test_an_unknown_mode_is_refused_and_applying_keep_runs_nothing():
    rig = ReclaimRig(**CHUNKS_900)
    vm, _ = rig.loaded()

    with pytest.raises(ValueError):
        vm.choose("shrink")
    assert vm.tick().choice == "keep"

    vm.choose("merge")
    with pytest.raises(ValueError):
        vm.choose("shrink")
    assert vm.tick().choice == "merge"

    vm.choose("keep")
    submitted = len(rig.submit.futures)
    vm.apply()
    vm.tick()
    assert rig.reclaims == []
    assert len(rig.submit.futures) == submitted


KINDS = [("not_processed", "reclaim_not_processed"), ("manifest_unreadable", "reclaim_manifest_unreadable"),
         ("audio_unreadable", "reclaim_audio_unreadable"), ("no_audio", "reclaim_no_audio"),
         ("write_failed", "reclaim_write_failed"), ("remove_failed", "reclaim_remove_failed")]


@pytest.mark.parametrize("failure, key", [
    *[pytest.param(kind, key, id=kind) for kind, key in KINDS],
    pytest.param(RuntimeError("boom"), "reclaim_failed", id="any-other-exception"),
])
def test_each_way_a_job_can_fail_gives_its_own_message_tells_the_screen_and_reloads_the_session(failure, key):
    from core.session_storage import StorageError
    rig = ReclaimRig(**CHUNKS_900, outcome=StorageError(failure) if isinstance(failure, str) else failure)
    vm, _ = rig.loaded()
    vm.choose("merge")
    measured = rig.measures
    vm.apply()

    state = settle(vm, rig.submit)

    assert state.status == message(key)
    assert rig.done == [rig.session]
    assert rig.measures > measured
    assert state.choice == "keep"
    assert state.running is False
    assert state.close_enabled is True
    assert offered(state, "merge") is True


def test_the_reclaim_messages_are_distinct_and_non_empty():
    keys = [key for _, key in KINDS] + ["reclaim_failed"]
    texts = [message(key) for key in keys]
    assert all(text.strip() for text in texts)
    assert len(set(texts)) == len(keys) == 7


def test_after_a_failed_delete_that_already_removed_the_manifest_entries_it_offers_delete_again_for_the_leftovers():
    from core.session_storage import StorageError, StorageSize
    rig = ReclaimRig(**CHUNKS_900, after=("deleted", StorageSize(50 * MIB, 0, 2 * MIB)),
                     outcome=StorageError("remove_failed"))
    vm, _ = rig.loaded()
    vm.choose("delete")
    vm.apply()
    vm.answer_confirm(True)

    state = settle(vm, rig.submit)

    assert state.status == message("reclaim_remove_failed")
    assert offered(state, "delete") is True
    assert offered(state, "merge") is False
    assert "50.0 MB" in option(state, "delete")[2]


def test_deleting_a_real_session_leaves_the_manifest_saying_deleted_and_reports_the_measured_difference(tmp_path):
    from app.messages import MESSAGES
    from app.reclaim_vm import ReclaimViewModel
    from app.storage_sizes import format_size
    from core.session_storage import session_size
    from storage_fakes import build_session, read_manifest
    session = build_session(tmp_path / "Camp").session
    before = session_size(session).total
    done = []
    vm = ReclaimViewModel(session, submit=immediate, on_done=done.append)
    vm.tick()
    vm.choose("delete")
    vm.apply()
    vm.answer_confirm(True)

    vm.tick()
    state = vm.tick()

    after = session_size(session).total
    assert read_manifest(session)["raw_audio"] == "deleted"
    assert before > after
    assert format_size(before - after) in state.status
    assert format_size(after) in state.status
    assert state.status != MESSAGES["reclaim_failed"]
    assert done == [session]
