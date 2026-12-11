import json
import re
import time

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
