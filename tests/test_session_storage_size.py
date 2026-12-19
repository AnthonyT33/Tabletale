import json

from storage_fakes import symlink_or_skip, write_sized

CHUNKS = {"mic/chunk_00000.flac": 101, "mic/chunk_00001.flac.part": 103, "table/chunk_00000.flac": 107}
MERGED = {"mic.flac": 109, "table.flac.part": 113}
OTHER = {"speakers/SPEAKER_00.flac": 127, "work/diarization.json": 131, "transcript.md": 137,
         "clips/x.wav": 139, "mic/notes.txt": 149, "chunk_00007.flac": 151}
MANIFEST_TEXT = json.dumps({"session_start_epoch": 1.0, "ended": True})


def make_session(folder, scale=1):
    for group in (CHUNKS, MERGED, OTHER):
        for rel, size in group.items():
            write_sized(folder / rel, size * scale)
    (folder / "manifest.json").write_text(MANIFEST_TEXT, encoding="utf-8")
    return (sum(CHUNKS.values()) * scale, sum(MERGED.values()) * scale,
            sum(OTHER.values()) * scale + len(MANIFEST_TEXT))


def test_session_size_splits_bytes_into_chunk_merged_and_other_by_position_and_name(tmp_path):
    from core.session_storage import session_size
    chunks, merged, other = make_session(tmp_path / "S")
    size = session_size(tmp_path / "S")
    assert (size.chunks, size.merged, size.other) == (chunks, merged, other)
    assert size.total == chunks + merged + other


def test_session_size_never_follows_or_counts_symlinks(tmp_path):
    from core.session_storage import session_size
    chunks, merged, other = make_session(tmp_path / "S")
    outside = tmp_path / "outside"
    write_sized(outside / "huge.bin", 100000)
    write_sized(tmp_path / "big_file.bin", 100000)
    symlink_or_skip(tmp_path / "S" / "linked_file.bin", tmp_path / "big_file.bin")
    symlink_or_skip(tmp_path / "S" / "linked_dir", outside, directory=True)
    symlink_or_skip(tmp_path / "S" / "table_link", outside, directory=True)
    size = session_size(tmp_path / "S")
    assert (size.chunks, size.merged, size.other) == (chunks, merged, other)


def test_session_size_of_a_missing_folder_is_all_zeros_and_does_not_raise(tmp_path):
    from core.session_storage import StorageSize, session_size
    assert session_size(tmp_path / "nowhere") == StorageSize(0, 0, 0)


def test_campaign_size_sums_real_sessions_and_counts_every_other_campaign_file_as_other(tmp_path):
    from core.session_storage import campaign_size
    a = make_session(tmp_path / "sessions" / "A", 1)
    b = make_session(tmp_path / "sessions" / "B", 2)
    campaign_level = (write_sized(tmp_path / "campaign.toml", 163)
                      + write_sized(tmp_path / "memory" / "log" / "A.toml", 167)
                      + write_sized(tmp_path / "mic" / "chunk_00000.flac", 173))
    outside = tmp_path.parent / (tmp_path.name + "_elsewhere")
    write_sized(outside / "mic" / "chunk_00000.flac", 99999)
    symlink_or_skip(tmp_path / "sessions" / "LINKED", outside, directory=True)
    size = campaign_size(tmp_path)
    assert size.chunks == a[0] + b[0]
    assert size.merged == a[1] + b[1]
    assert size.other == a[2] + b[2] + campaign_level
