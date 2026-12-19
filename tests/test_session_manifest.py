import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

EXISTING = {
    "session_start_epoch": 1000.0,
    "chunk_seconds": 30,
    "sample_rate": 16000,
    "runs": [{"start_offset": 0.0, "started": "2026-03-14T19:00:00"}],
    "chunks": {"mic": [{"index": 0, "file": "mic/chunk_00000.flac", "start": 0.0,
                        "duration": 30.0}],
               "table": []},
}


def entry(index):
    return {"index": index, "file": f"x/chunk_{index:05d}.flac", "start": float(index),
            "duration": 1.0}


def write_manifest(session_dir, mic, table):
    data = {"session_start_epoch": 1000.0, "chunk_seconds": 30, "sample_rate": 16000, "runs": [],
            "chunks": {"mic": [entry(i) for i in mic], "table": [entry(i) for i in table]}}
    (session_dir / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


def on_disk(session_dir):
    return json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))


def test_new_manifest_is_written_to_disk_at_once_with_the_session_clock_and_format(tmp_path):
    from core.session import Manifest
    before = time.time()
    Manifest(tmp_path, 30)
    after = time.time()
    data = on_disk(tmp_path)
    epoch = data.pop("session_start_epoch")
    assert before <= epoch <= after
    assert data == {"chunk_seconds": 30, "sample_rate": 16000, "runs": [],
                    "chunks": {"mic": [], "table": []}}


def test_existing_manifest_is_kept_unchanged_whatever_chunk_length_is_requested(tmp_path):
    from core.session import Manifest
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(EXISTING), encoding="utf-8")
    original_bytes = path.read_bytes()
    manifest = Manifest(tmp_path, 60)
    assert manifest.data == EXISTING
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize("mic, table, expected", [
    (range(0, 5), range(0, 3), 5),
    (range(0, 2), range(0, 4), 4),
    ((), (), 0),
], ids=["mic-ahead", "table-ahead", "empty"])
def test_next_index_is_one_past_the_highest_chunk_on_either_track(tmp_path, mic, table, expected):
    from core.session import Manifest
    write_manifest(tmp_path, mic, table)
    assert Manifest(tmp_path, 30).next_index() == expected


def test_start_run_records_rounded_offset_and_timestamp_on_disk(tmp_path):
    from core.session import Manifest
    manifest = Manifest(tmp_path, 30)
    manifest.start_run(12.34567)
    last = on_disk(tmp_path)["runs"][-1]
    assert set(last) == {"start_offset", "started"}
    assert last["start_offset"] == 12.346
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", last["started"])


def test_add_chunk_is_on_disk_before_the_call_returns(tmp_path):
    from core.session import Manifest
    manifest = Manifest(tmp_path, 30)
    e = {"index": 0, "file": "table/chunk_00000.flac", "start": 0.0, "duration": 30.0}
    manifest.add_chunk("table", e)
    assert on_disk(tmp_path)["chunks"]["table"] == [e]


REPO_ROOT = Path(__file__).resolve().parent.parent
NO_KEY = object()


def write_session(campaign, name, epoch, ended=NO_KEY):
    folder = campaign / "sessions" / name
    folder.mkdir(parents=True)
    data = {"session_start_epoch": epoch, "runs": [], "chunks": {"mic": [], "table": []}}
    if ended is not NO_KEY:
        data["ended"] = ended
    (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def test_ended_is_false_after_every_start_run_and_true_after_end_without_losing_data(tmp_path):
    from core.session import Manifest
    manifest = Manifest(tmp_path, 60)
    manifest.start_run(0.0)
    assert on_disk(tmp_path)["ended"] is False
    e = entry(0)
    manifest.add_chunk("mic", e)
    manifest.end()
    data = on_disk(tmp_path)
    assert data["ended"] is True
    assert data["chunks"]["mic"] == [e]
    assert len(data["runs"]) == 1
    assert Manifest(tmp_path, 60).data["ended"] is True
    resumed = Manifest(tmp_path, 60)
    resumed.start_run(42.0)
    data = on_disk(tmp_path)
    assert data["ended"] is False
    assert len(data["runs"]) == 2


@pytest.mark.parametrize("sessions, expected", [
    ([("2026-12-01_1900", 1000, True), ("2026-12-08_1900", 2000, NO_KEY)], "2026-12-08_1900"),
    ([("2026-12-01_1900", 1000, True), ("2026-12-08_1900", 2000, False)], "2026-12-08_1900"),
    ([("2026-12-01_1900", 1000, NO_KEY), ("2026-12-08_1900", 2000, True)], None),
    ([("2026-12-09_1900", 1500, True), ("2026-12-08_1900", 2000, NO_KEY)], "2026-12-08_1900"),
    ([("a", 2000, NO_KEY), ("b", 2000, True)], None),
], ids=["newer-unended", "newer-explicit-false", "older-unended-newer-ended",
        "latest-by-epoch-not-name", "epoch-tie-larger-name-ended"])
def test_find_unended_session_offers_only_the_latest_session_by_epoch_and_only_if_unended(
        tmp_path, sessions, expected):
    from core.session import find_unended_session
    for name, epoch, ended in sessions:
        write_session(tmp_path, name, epoch, ended)
    want = None if expected is None else tmp_path / "sessions" / expected
    assert find_unended_session(tmp_path) == want


def test_find_unended_session_skips_unusable_entries_and_tolerates_a_missing_sessions_folder(
        tmp_path):
    from core.session import find_unended_session
    good = write_session(tmp_path, "2026-12-08_1900", 2000)
    sessions = tmp_path / "sessions"
    (sessions / "zz_notes.txt").write_text("stray", encoding="utf-8")
    (sessions / "zz_empty").mkdir()
    bad = sessions / "zz_bad"
    bad.mkdir()
    (bad / "manifest.json").write_text("{not json", encoding="utf-8")
    noepoch = write_session(tmp_path, "zz_noepoch", 1)
    (noepoch / "manifest.json").write_text(json.dumps({"runs": []}), encoding="utf-8")
    strepoch = write_session(tmp_path, "zz_strepoch", 1)
    (strepoch / "manifest.json").write_text(json.dumps({"session_start_epoch": "3000"}),
                                            encoding="utf-8")
    assert find_unended_session(tmp_path) == good
    no_sessions = tmp_path / "no_sessions_campaign"
    no_sessions.mkdir()
    assert find_unended_session(no_sessions) is None
    empty = tmp_path / "empty_campaign"
    (empty / "sessions").mkdir(parents=True)
    assert find_unended_session(empty) is None


@pytest.mark.parametrize("bool_epoch", [True, False], ids=["true", "false"])
def test_find_unended_session_ignores_a_manifest_whose_epoch_is_a_json_boolean(
        tmp_path, bool_epoch):
    from core.session import find_unended_session
    good = write_session(tmp_path, "a_good", -5)
    boolean = write_session(tmp_path, "b_bool", 1)
    (boolean / "manifest.json").write_text(json.dumps({"session_start_epoch": bool_epoch}),
                                           encoding="utf-8")
    assert find_unended_session(tmp_path) == good


def test_notes_round_trip_utf8_with_newlines_folded_and_nothing_left_behind(tmp_path):
    from core.session import read_notes, save_notes
    folder = tmp_path / "session"
    folder.mkdir()
    assert read_notes(folder) == ""
    save_notes(folder, "Zoë: Ælfric’s sword\r\nline2\rline3")
    expected = "Zoë: Ælfric’s sword\nline2\nline3"
    assert read_notes(folder) == expected
    raw = (folder / "session_notes.md").read_bytes()
    assert raw.replace(b"\r\n", b"\n").decode("utf-8") == expected
    assert b"\r" not in raw.replace(b"\r\n", b"\n")
    assert [p.name for p in folder.iterdir()] == ["session_notes.md"]
    save_notes(folder, "second")
    assert read_notes(folder) == "second"
    missing = tmp_path / "missing"
    with pytest.raises(OSError):
        save_notes(missing, "x")
    assert not missing.exists()


def test_a_failed_notes_save_leaves_the_previous_notes_intact(tmp_path, monkeypatch):
    from core.session import read_notes, save_notes
    save_notes(tmp_path, "first")

    def broken_fsync(fd):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "fsync", broken_fsync)
    with pytest.raises(OSError):
        save_notes(tmp_path, "second")
    monkeypatch.undo()
    assert read_notes(tmp_path) == "first"


def test_notes_keep_non_ascii_text_when_the_process_locale_is_not_utf8(tmp_path):
    program = (
        "import sys\n"
        "from pathlib import Path\n"
        "from core.session import read_notes, save_notes\n"
        "folder = Path(sys.argv[1])\n"
        "save_notes(folder, 'Zo\\u00eb \\u00c6lfric')\n"
        "print(ascii(read_notes(folder)))\n"
    )
    env = {**os.environ, "PYTHONUTF8": "0", "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path)], cwd=REPO_ROOT,
                            env=env, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ascii("Zoë Ælfric")


def test_mark_ended_sets_only_ended_true_in_the_existing_manifest_and_leaves_no_temp_file(
        tmp_path, seeded_session):
    from core.session import find_unended_session, mark_ended
    folder = seeded_session(tmp_path)
    original = on_disk(folder)
    assert original["ended"] is False

    mark_ended(folder)

    assert on_disk(folder) == {**original, "ended": True}
    assert sorted(p.name for p in folder.iterdir()) == ["manifest.json", "mic", "table"]
    assert not list(folder.rglob("*.tmp"))
    assert find_unended_session(tmp_path) is None


def test_mark_ended_keeps_a_manifest_that_never_had_the_flag_and_is_idempotent(tmp_path):
    from core.session import mark_ended
    folder = write_session(tmp_path, "2026-12-08_1900", 2000)
    original = on_disk(folder)
    assert "ended" not in original

    mark_ended(folder)
    mark_ended(folder)

    assert on_disk(folder) == {**original, "ended": True}


def test_mark_ended_on_a_folder_without_a_manifest_raises_and_creates_nothing(tmp_path):
    from core.session import mark_ended
    folder = tmp_path / "2026-12-08_1900"
    folder.mkdir()

    with pytest.raises(FileNotFoundError):
        mark_ended(folder)

    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("content", ["[1]", '"text"', "7", "null"])
def test_mark_ended_refuses_a_manifest_that_is_not_a_json_object_and_leaves_it_untouched(
        tmp_path, content):
    from core.session import mark_ended
    (tmp_path / "manifest.json").write_text(content, encoding="utf-8")

    with pytest.raises(ValueError):
        mark_ended(tmp_path)

    assert (tmp_path / "manifest.json").read_text(encoding="utf-8") == content
    assert [p.name for p in tmp_path.iterdir()] == ["manifest.json"]
