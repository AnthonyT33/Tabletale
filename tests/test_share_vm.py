import zipfile
from pathlib import Path

import pytest
from lean_fakes import MIB, SESSION, ShareRig, immediate, message, settle


@pytest.mark.parametrize("raw_state, chunks, merged, read_error, enabled, label_key, size, note_key", [
    pytest.param("chunks", 900, 0, None, True, "share_include", "900.0 MB", None, id="chunks-left"),
    pytest.param("merged", 0, 800, None, True, "share_include", "800.0 MB", None, id="merged"),
    pytest.param("deleted", 50, 0, None, False, "share_include_off", None, "share_include_deleted",
                 id="deleted-with-leftover-chunks"),
    pytest.param("chunks", 900, 0, "manifest_unreadable", False, "share_include_off", None,
                 "share_include_unknown", id="manifest-unreadable"),
])
def test_the_include_box_follows_what_audio_is_left_and_starts_unticked_with_save_ready_once_loaded(
        tmp_path, raw_state, chunks, merged, read_error, enabled, label_key, size, note_key):
    from core.session_storage import StorageError
    rig = ShareRig(tmp_path, state=raw_state, chunks=chunks * MIB, merged=merged * MIB, other=MIB,
                   read_error=StorageError(read_error) if read_error else None)
    vm = rig.vm()
    assert vm.tick().save_enabled is False

    _, state = rig.loaded()

    assert state.include_enabled is enabled
    assert state.include_label == (message(label_key, size=size) if size else message(label_key))
    if note_key:
        assert state.note == message(note_key)
    else:
        assert not state.note
    assert state.include_checked is False
    assert state.save_enabled is True
    assert state.close_enabled is True


@pytest.mark.parametrize("raw_state", [
    pytest.param("chunks", id="chunks"),
    pytest.param("merged", id="merged"),
])
def test_with_no_audio_bytes_left_the_box_is_disabled_without_a_size_and_says_why(tmp_path, raw_state):
    rig = ShareRig(tmp_path, state=raw_state, chunks=0, merged=0, other=MIB)

    _, state = rig.loaded()

    assert state.include_enabled is False
    assert state.include_label == message("share_include_off")
    assert state.note == message("share_include_none")


def test_the_title_names_the_session_and_the_suggested_file_is_its_name_in_the_default_folder(tmp_path):
    rig = ShareRig(tmp_path, state="chunks", chunks=MIB)
    vm = rig.vm()

    assert vm.tick().title == message("share_title", session=SESSION)
    assert vm.suggested_path() == rig.default_dir / f"{SESSION}.zip"


@pytest.mark.parametrize("typed, expected", [
    pytest.param("out", "out.zip", id="a-suffix-is-added"),
    pytest.param("out.ZIP", "out.ZIP", id="the-suffix-check-ignores-case"),
    pytest.param("manifest.json", "manifest.json.zip", id="a-session-file-name-cannot-be-overwritten"),
    pytest.param("", None, id="an-empty-name-does-nothing"),
    pytest.param(None, None, id="a-cancelled-picker-does-nothing"),
])
def test_saving_forces_a_zip_name_and_ignores_an_empty_or_cancelled_pick(tmp_path, typed, expected):
    rig = ShareRig(tmp_path, state="chunks", chunks=MIB)
    vm, _ = rig.loaded()

    vm.save(None if typed is None else (str(rig.out_dir / typed) if typed else ""))
    settle(vm, rig.submit)

    if expected is None:
        assert rig.builds == []
    else:
        assert [(s, o) for s, o, _ in rig.builds] == [(rig.session, rig.out_dir / expected)]


@pytest.mark.parametrize("raw_state, tick, expected", [
    pytest.param("chunks", None, False, id="by-default-no-audio"),
    pytest.param("chunks", True, True, id="ticked-includes-it"),
    pytest.param("deleted", True, False, id="a-disabled-box-ignores-the-tick"),
])
def test_the_recording_is_included_only_when_the_box_is_enabled_and_ticked(tmp_path, raw_state, tick, expected):
    rig = ShareRig(tmp_path, state=raw_state, chunks=50 * MIB, other=MIB)
    vm, _ = rig.loaded()
    if tick is not None:
        vm.set_include(tick)

    vm.save(str(rig.out_dir / "out.zip"))

    assert len(rig.builds) == 1
    assert rig.builds[0][2] is expected


def test_while_packing_save_and_close_are_locked_and_when_done_the_status_names_the_file_folder_and_size(tmp_path):
    rig = ShareRig(tmp_path, state="chunks", chunks=MIB)
    vm, _ = rig.loaded()
    vm.save(str(rig.out_dir / "out.zip"))

    state = vm.tick()

    assert state.save_enabled is False
    assert state.close_enabled is False
    assert vm.request_close() is False
    assert state.status == message("share_packing")

    state = settle(vm, rig.submit)

    assert "out.zip" in state.status
    assert str(rig.out_dir) in state.status
    assert "5 KB" in state.status
    assert state.save_enabled is True
    assert state.close_enabled is True
    assert vm.request_close() is True


def test_when_the_finished_zip_cannot_be_measured_the_status_leaves_the_size_out(tmp_path):
    rig = ShareRig(tmp_path, state="chunks", chunks=MIB, create=False)
    vm, _ = rig.loaded()
    vm.save(str(rig.out_dir / "out.zip"))

    state = settle(vm, rig.submit)

    assert "out.zip" in state.status
    assert str(rig.out_dir) in state.status
    assert "KB" not in state.status
    assert state.status != message("share_packing")


@pytest.mark.parametrize("failure, key", [
    pytest.param("not_processed", "share_not_processed", id="not-processed"),
    pytest.param("manifest_unreadable", "share_manifest_unreadable", id="manifest-unreadable"),
    pytest.param("bundle_failed", "share_bundle_failed", id="bundle-failed"),
    pytest.param(OSError("notes unreadable"), "share_failed", id="a-raw-os-error"),
    pytest.param(RuntimeError("boom"), "share_failed", id="any-other-exception"),
])
def test_each_way_a_build_can_fail_gives_a_plain_message_and_leaves_the_dialog_usable(tmp_path, failure, key):
    from core.session_storage import StorageError
    rig = ShareRig(tmp_path, state="chunks", chunks=MIB,
                   build_error=StorageError(failure) if isinstance(failure, str) else failure)
    vm, _ = rig.loaded()
    vm.save(str(rig.out_dir / "out.zip"))

    state = settle(vm, rig.submit)

    assert state.status == message(key)
    assert state.save_enabled is True
    assert state.close_enabled is True
    assert vm.request_close() is True


def test_the_share_messages_are_distinct_and_non_empty():
    keys = ["share_not_processed", "share_manifest_unreadable", "share_bundle_failed", "share_failed"]
    texts = [message(key) for key in keys]
    assert all(text.strip() for text in texts)
    assert len(set(texts)) == 4


def test_a_real_share_of_a_processed_session_writes_a_zip_without_audio_or_the_manifest(tmp_path):
    from app.share_vm import ShareViewModel
    from storage_fakes import build_session
    session = build_session(tmp_path / "Camp").session
    out = tmp_path / "shared.zip"
    vm = ShareViewModel(session, submit=immediate, default_dir=tmp_path)
    vm.tick()

    vm.save(str(out))
    vm.tick()

    assert out.is_file()
    names = zipfile.ZipFile(out).namelist()
    assert f"{session.name}/transcript.md" in names
    assert not [n for n in names if n.endswith(".flac")]
    assert not [n for n in names if Path(n).name == "manifest.json"]
