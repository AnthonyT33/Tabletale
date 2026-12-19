import errno
import os

import pytest
from storage_fakes import (CHUNK_NAME, MODES, FakeAudio, build_session, chunk_files, hook_removals,
                           read_manifest, rewrite_manifest, snapshot, symlink_or_skip, tree_bytes,
                           write_sized)


def refuse(built, mode, kind):
    from core.session_storage import StorageError, reclaim_raw_audio
    before = snapshot(built.root)
    with pytest.raises(StorageError) as caught:
        reclaim_raw_audio(built.session, mode, audio=FakeAudio())
    assert caught.value.kind == kind
    assert snapshot(built.root) == before


def link_transcript(session):
    real = session.parent / "real_transcript.md"
    real.write_text("# Transcript\n", encoding="utf-8")
    (session / "transcript.md").unlink()
    symlink_or_skip(session / "transcript.md", real)


MISSING_FILE_ROWS = {
    "transcript_missing": "transcript.md", "for_ai_missing": "for_ai.md",
    "mic_cache_missing": "work/mic_segments.json", "words_cache_missing": "work/table_words.json",
    "diarization_cache_missing": "work/diarization.json", "embeddings_cache_missing": "work/embeddings.npy",
}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("row", ["ended_false", "ended_missing", "ended_string", "transcript_symlink",
                                 *MISSING_FILE_ROWS])
def test_an_unprocessed_session_is_refused_and_left_untouched(tmp_path, row, mode):
    built = build_session(tmp_path)
    if row == "ended_false":
        rewrite_manifest(built.session, lambda d: d.__setitem__("ended", False))
    elif row == "ended_missing":
        rewrite_manifest(built.session, lambda d: d.pop("ended"))
    elif row == "ended_string":
        rewrite_manifest(built.session, lambda d: d.__setitem__("ended", "true"))
    elif row == "transcript_symlink":
        link_transcript(built.session)
    else:
        (built.session / MISSING_FILE_ROWS[row]).unlink()
    refuse(built, mode, "not_processed")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("damage", ["invalid_json", "json_list", "unknown_raw_audio"])
def test_an_unreadable_manifest_or_unknown_raw_audio_value_is_refused_and_left_untouched(
        tmp_path, damage, mode):
    built = build_session(tmp_path)
    path = built.session / "manifest.json"
    if damage == "invalid_json":
        path.write_text("{not json", encoding="utf-8")
    elif damage == "json_list":
        path.write_text("[]", encoding="utf-8")
    else:
        rewrite_manifest(built.session, lambda d: d.__setitem__("raw_audio", "zipped"))
    refuse(built, mode, "manifest_unreadable")


@pytest.mark.parametrize("mode", ["Merge", "shrink"])
def test_a_mode_other_than_merge_or_delete_raises_value_error_before_touching_anything(tmp_path, mode):
    from core.session_storage import reclaim_raw_audio
    built = build_session(tmp_path)
    before = snapshot(built.root)
    with pytest.raises(ValueError):
        reclaim_raw_audio(built.session, mode, audio=FakeAudio())
    assert snapshot(built.root) == before


def test_merging_a_session_whose_audio_was_deleted_reports_no_audio_and_changes_nothing(tmp_path):
    built = build_session(tmp_path, spec={}, extra={"raw_audio": "deleted"})
    refuse(built, "merge", "no_audio")


@pytest.mark.parametrize("mode", MODES)
def test_the_manifest_is_final_before_the_first_chunk_file_is_removed(tmp_path, monkeypatch, mode):
    from core.session_storage import reclaim_raw_audio
    built = build_session(tmp_path)
    seen = []

    def hook(path):
        if CHUNK_NAME.match(path.name) and not seen:
            seen.append((read_manifest(built.session),
                         sorted(p.name for p in built.session.iterdir() if p.is_file())))
    hook_removals(monkeypatch, hook)
    reclaim_raw_audio(built.session, mode, audio=FakeAudio())
    assert seen, "no chunk file was removed"
    manifest, root_files = seen[0]
    if mode == "delete":
        assert manifest["raw_audio"] == "deleted"
        assert manifest["chunks"] == {"mic": [], "table": []}
    else:
        assert manifest["raw_audio"] == "merged"
        assert [e["file"] for e in manifest["chunks"]["mic"]] == ["mic.flac"]
        assert [e["file"] for e in manifest["chunks"]["table"]] == ["table.flac"]
        assert {"mic.flac", "table.flac"} <= set(root_files)


def test_a_chunk_that_cannot_be_removed_leaves_the_rest_removed_and_a_rerun_finishes_the_job(
        tmp_path, monkeypatch):
    from core.session_storage import StorageError, reclaim_raw_audio
    built = build_session(tmp_path)
    stuck = built.session / "mic" / "chunk_00001.flac"
    stuck_size = stuck.stat().st_size

    def hook(path):
        if path.name == "chunk_00001.flac" and path.parent.name == "mic":
            raise OSError(errno.EACCES, "Permission denied")
    with monkeypatch.context() as patched:
        hook_removals(patched, hook)
        with pytest.raises(StorageError) as caught:
            reclaim_raw_audio(built.session, "delete", audio=FakeAudio())
    assert caught.value.kind == "remove_failed"
    assert chunk_files(built.session) == [stuck]
    assert read_manifest(built.session)["raw_audio"] == "deleted"
    freed = reclaim_raw_audio(built.session, "delete", audio=FakeAudio())
    assert chunk_files(built.session) == []
    assert not (built.session / "mic").exists()
    assert freed == stuck_size


def settled_manifest(session, data):
    from core.fileio import atomic_write_json
    atomic_write_json(session / "manifest.json", data)


def test_merging_an_already_merged_session_only_cleans_up_leftovers_without_re_encoding(tmp_path):
    from core.session_storage import reclaim_raw_audio
    merged = {"raw_audio": "merged", "chunks": {
        "mic": [{"index": 4, "file": "mic.flac", "start": 0.0, "duration": 5.0}],
        "table": [{"index": 4, "file": "table.flac", "start": 0.0, "duration": 5.0}]}}
    built = build_session(tmp_path, spec={}, extra=merged)
    settled_manifest(built.session, read_manifest(built.session))
    write_sized(built.session / "mic.flac", 311, b"m")
    write_sized(built.session / "table.flac", 313, b"t")
    write_sized(built.session / "mic" / "chunk_00003.flac", 307)
    write_sized(built.session / "table.flac.part", 317)
    audio = FakeAudio()
    before = tree_bytes(built.session)
    freed = reclaim_raw_audio(built.session, "merge", audio=audio)
    assert audio.opened == []
    assert (built.session / "mic.flac").read_bytes() == b"m" * 311
    assert (built.session / "table.flac").read_bytes() == b"t" * 313
    assert not (built.session / "mic" / "chunk_00003.flac").exists()
    assert not (built.session / "table.flac.part").exists()
    assert freed == 307 + 317 == before - tree_bytes(built.session)


def test_deleting_a_session_with_no_audio_left_frees_nothing(tmp_path):
    from core.session_storage import reclaim_raw_audio
    built = build_session(tmp_path, spec={}, extra={"raw_audio": "deleted"})
    settled_manifest(built.session, read_manifest(built.session))
    assert reclaim_raw_audio(built.session, "delete", audio=FakeAudio()) == 0


def outside_audio_session(tmp_path):
    built = build_session(tmp_path, spec={})
    outside = tmp_path / "outside_tracks"
    write_sized(outside / "chunk_00000.flac", 401)
    write_sized(tmp_path / "sessions" / "outside.flac", 409)
    symlink_or_skip(built.session / "mic", outside, directory=True)

    def list_entries(data):
        data["chunks"]["mic"] = [{"index": 0, "file": "mic/chunk_00000.flac", "start": 0.0, "duration": 1.0}]
        data["chunks"]["table"] = [{"index": 0, "file": "../outside.flac", "start": 0.0, "duration": 1.0}]
    rewrite_manifest(built.session, list_entries)
    return built, outside / "chunk_00000.flac", tmp_path / "sessions" / "outside.flac"


def test_delete_never_removes_files_outside_the_session_even_when_the_manifest_points_there(tmp_path):
    from core.session_storage import StorageError, reclaim_raw_audio
    built, linked_chunk, escaped = outside_audio_session(tmp_path)
    try:
        reclaim_raw_audio(built.session, "delete", audio=FakeAudio())
    except StorageError:
        pass
    assert linked_chunk.read_bytes() == b"x" * 401
    assert escaped.read_bytes() == b"x" * 409
    assert os.path.islink(built.session / "mic")


def test_merge_refuses_a_symlinked_track_folder_and_an_entry_that_leaves_the_session(tmp_path):
    built, _, _ = outside_audio_session(tmp_path)
    refuse(built, "merge", "audio_unreadable")

