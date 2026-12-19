import errno
import zipfile
from pathlib import Path

import pytest
from storage_fakes import NAME, build_session, symlink_or_skip, write_sized

TEXT = ["transcript.md", "session_notes.md", "summary.md", "for_ai.md"]
SUMMARY = "They found the map."
MERGED = {"raw_audio": "merged", "chunks": {
    "mic": [{"index": 4, "file": "mic.flac", "start": 0.0, "duration": 5.0}],
    "table": [{"index": 4, "file": "table.flac", "start": 0.0, "duration": 5.0}]}}


def write_log(root, summary=SUMMARY):
    log = Path(root) / "memory" / "log"
    log.mkdir(parents=True, exist_ok=True)
    (log / f"{NAME}.toml").write_text(
        f'session = "{NAME}"\nsaved_at = "2026-11-01T22:00:00"\nin_world_date = ""\nsummary = "{summary}"\n',
        encoding="utf-8")


def make(tmp_path, spec=None, extra=None, summary=SUMMARY):
    built = build_session(tmp_path, spec, extra=extra)
    for rel, text in (("transcript.md", "# Transcript\nZed: hello\n"), ("session_notes.md", "Notes ö\n"),
                      ("for_ai.md", "Hand-off text\n")):
        (built.session / rel).write_text(text, encoding="utf-8")
    if summary is not None:
        write_log(tmp_path, summary)
    (tmp_path / "share").mkdir()
    built.out = tmp_path / "share" / "bundle.zip"
    return built


def members(out):
    with zipfile.ZipFile(out) as zf:
        return zf.namelist()


def bundle(built, **kwargs):
    from core.share_bundle import build_share_bundle
    return build_share_bundle(built.session, built.out, **kwargs)


def named(*rels):
    return [f"{NAME}/{rel}" for rel in rels]


def test_a_default_bundle_holds_transcript_notes_summary_and_hand_off_byte_for_byte_in_that_order(tmp_path):
    built = make(tmp_path)
    write_sized(built.session / "mic.flac", 311)
    returned = bundle(built)
    expected = named(*TEXT)
    assert members(built.out) == expected
    assert returned == tuple(expected)
    with zipfile.ZipFile(built.out) as zf:
        for rel in ("transcript.md", "session_notes.md", "for_ai.md"):
            assert zf.read(f"{NAME}/{rel}") == (built.session / rel).read_bytes()
        assert zf.read(f"{NAME}/summary.md") == b"They found the map.\n"


@pytest.mark.parametrize("case", ["blank_notes", "no_log_entry", "malformed_log_file", "no_hand_off"])
def test_a_member_whose_rule_does_not_hold_is_left_out_and_the_rest_keep_their_order(tmp_path, case):
    built = make(tmp_path, summary=None if case == "no_log_entry" else SUMMARY)
    if case == "blank_notes":
        (built.session / "session_notes.md").write_text("  \n", encoding="utf-8")
    elif case == "malformed_log_file":
        (tmp_path / "memory" / "log" / "broken.toml").write_text("{{{ not toml", encoding="utf-8")
    elif case == "no_hand_off":
        (built.session / "for_ai.md").unlink()
    gone = {"blank_notes": "session_notes.md", "no_log_entry": "summary.md",
            "malformed_log_file": "summary.md", "no_hand_off": "for_ai.md"}[case]
    bundle(built)
    assert members(built.out) == named(*[rel for rel in TEXT if rel != gone])


@pytest.mark.parametrize("damage", ["missing", "symlink"])
def test_a_session_without_a_real_transcript_is_refused_before_anything_is_written(tmp_path, damage):
    from core.session_storage import StorageError
    built = make(tmp_path)
    transcript = built.session / "transcript.md"
    transcript.unlink()
    if damage == "symlink":
        real = tmp_path / "elsewhere.md"
        real.write_text("# Transcript\n", encoding="utf-8")
        symlink_or_skip(transcript, real)
    with pytest.raises(StorageError) as caught:
        bundle(built)
    assert caught.value.kind == "not_processed"
    assert not built.out.exists()
    assert not Path(str(built.out) + ".part").exists()


def audio_session(tmp_path, state):
    if state == "merged":
        built = make(tmp_path, {}, MERGED)
        write_sized(built.session / "mic.flac", 311, b"m")
        write_sized(built.session / "table.flac", 313, b"t")
        return built, ["manifest.json", "mic.flac", "table.flac"]
    if state == "chunks":
        built = make(tmp_path)
        write_sized(built.session / "mic" / "chunk_00099.flac", 61)
        (built.session / "table" / "chunk_00004.flac").unlink()
        return built, ["manifest.json", "mic/chunk_00000.flac", "mic/chunk_00001.flac",
                       "mic/chunk_00004.flac", "table/chunk_00000.flac"]
    built = make(tmp_path, {}, {"raw_audio": "deleted"})
    write_sized(built.session / "mic.flac", 311)
    write_sized(built.session / "mic" / "chunk_00003.flac", 307)
    return built, []


@pytest.mark.parametrize("state", ["merged", "chunks", "deleted"])
def test_including_audio_adds_the_manifest_and_the_audio_the_session_still_has_stored_not_deflated(
        tmp_path, state):
    built, audio = audio_session(tmp_path, state)
    returned = bundle(built, include_audio=True)
    expected = named(*TEXT, *audio)
    assert members(built.out) == expected
    assert returned == tuple(expected)
    with zipfile.ZipFile(built.out) as zf:
        for info in zf.infolist():
            rel = info.filename.removeprefix(f"{NAME}/")
            want = zipfile.ZIP_STORED if rel.endswith(".flac") else zipfile.ZIP_DEFLATED
            assert info.compress_type == want, rel
            if rel != "summary.md":
                assert zf.read(info) == (built.session / rel).read_bytes(), rel


def test_audio_and_the_manifest_are_left_out_unless_asked_for(tmp_path):
    built, _ = audio_session(tmp_path, "merged")
    bundle(built)
    assert members(built.out) == named(*TEXT)


def test_a_failure_while_writing_keeps_the_old_bundle_and_leaves_no_part_file(tmp_path, monkeypatch):
    from core.session_storage import StorageError
    built = make(tmp_path)
    built.out.write_bytes(b"OLD BUNDLE")
    real_open, writes = zipfile.ZipFile.open, []

    def flaky(self, name, mode="r", *args, **kwargs):
        if mode == "w":
            writes.append(name)
            if len(writes) == 2:
                raise OSError(errno.ENOSPC, "No space left on device")
        return real_open(self, name, mode, *args, **kwargs)
    monkeypatch.setattr(zipfile.ZipFile, "open", flaky)
    with pytest.raises(StorageError) as caught:
        bundle(built)
    assert caught.value.kind == "bundle_failed"
    assert built.out.read_bytes() == b"OLD BUNDLE"
    assert not Path(str(built.out) + ".part").exists()


def test_a_symlink_left_at_the_part_path_is_not_written_through(tmp_path):
    built = make(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"PRECIOUS")
    symlink_or_skip(Path(str(built.out) + ".part"), victim)
    bundle(built)
    assert victim.read_bytes() == b"PRECIOUS"
    assert not built.out.is_symlink()
    assert members(built.out) == named(*TEXT)


def test_a_successful_bundle_replaces_an_existing_file_at_the_output_path(tmp_path):
    built = make(tmp_path)
    built.out.write_bytes(b"OLD BUNDLE")
    bundle(built)
    assert members(built.out) == named(*TEXT)
