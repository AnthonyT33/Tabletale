import sys
import types

import numpy as np

SR = 16000


def chunk(track, index, start, duration=0.5):
    return {"index": index, "file": f"{track}/chunk_{index:05d}.flac", "start": start,
            "duration": duration}


def manifest(mic, table):
    return {"chunks": {"mic": mic, "table": table}}


def reader(values):
    """Fake chunk reader: each file's samples are its value repeated for the entry's duration."""
    def read(entry):
        return np.full(int(round(entry["duration"] * SR)), values[entry["file"]], np.float32)
    return read


def test_resume_gap_between_runs_stays_silent_and_chunks_land_at_their_recorded_start():
    from core.timeline import assemble_track
    mic = [chunk("mic", 0, 0.0), chunk("mic", 1, 0.5), chunk("mic", 2, 2.0)]
    table = [chunk("table", 0, 0.0), chunk("table", 1, 0.5), chunk("table", 2, 2.0)]
    values = {mic[0]["file"]: 1, mic[1]["file"]: 2, mic[2]["file"]: 3}
    out = assemble_track(manifest(mic, table), "mic", reader(values))
    expected = np.zeros(40001, np.float32)
    expected[0:8000] = 1
    expected[8000:16000] = 2
    expected[32000:40000] = 3
    assert out.dtype == np.float32
    assert np.array_equal(out, expected)


def test_track_length_follows_the_longest_track_and_stereo_chunks_are_averaged():
    from core.timeline import assemble_track
    mic = [chunk("mic", 0, 0.0), chunk("mic", 1, 2.0)]
    table = [chunk("table", 0, 0.0), chunk("table", 1, 2.5)]
    values = {mic[0]["file"]: 1, table[0]["file"]: 1, table[1]["file"]: 1}

    def read(entry):
        if entry["file"] == mic[1]["file"]:
            return np.tile(np.array([0.5, 0.0], np.float32), (8000, 1))
        return reader(values)(entry)

    out = assemble_track(manifest(mic, table), "mic", read)
    assert len(out) == 48001
    assert np.array_equal(out[32000:40000], np.full(8000, 0.25, np.float32))
    assert not out[40000:].any()


def test_chunk_running_past_the_end_of_the_timeline_is_truncated_without_error():
    from core.timeline import assemble_track
    mic = [chunk("mic", 0, 0.0)]
    table = [chunk("table", 0, 0.0), chunk("table", 1, 2.5)]

    def read(entry):
        if entry["file"] == table[1]["file"]:
            return np.full(8100, 7, np.float32)
        return np.full(8000, 1, np.float32)

    out = assemble_track(manifest(mic, table), "table", read)
    assert len(out) == 48001
    assert np.array_equal(out[40000:], np.full(8001, 7, np.float32))
    assert np.array_equal(out[:8000], np.full(8000, 1, np.float32))
    assert not out[8000:40000].any()


def test_unreadable_chunk_is_reported_and_skipped_and_the_rest_are_placed():
    from core.timeline import assemble_track
    mic = [chunk("mic", 0, 0.0), chunk("mic", 1, 0.5), chunk("mic", 2, 2.0)]
    values = {mic[0]["file"]: 1, mic[1]["file"]: 2, mic[2]["file"]: 3}
    failure = OSError("bad header")

    def read(entry):
        if entry["index"] == 1:
            raise failure
        return reader(values)(entry)

    reported = []
    expected = np.zeros(40001, np.float32)
    expected[0:8000] = 1
    expected[32000:40000] = 3
    with_spy = assemble_track(manifest(mic, []), "mic", read,
                              on_unreadable=lambda e, exc: reported.append((e, exc)))
    without_spy = assemble_track(manifest(mic, []), "mic", read)
    assert len(reported) == 1
    assert reported[0][0] == mic[1]
    assert reported[0][1] is failure
    assert np.array_equal(with_spy, expected)
    assert np.array_equal(without_spy, expected)


def test_manifest_without_chunks_gives_an_empty_float32_track_and_never_reads():
    from core.timeline import assemble_track
    reads = []
    out = assemble_track(manifest([], []), "mic", lambda e: reads.append(e))
    assert out.dtype == np.float32
    assert out.shape == (0,)
    assert reads == []


def test_process_wrapper_reads_session_files_and_prints_the_skip_line(tmp_path, monkeypatch, capsys):
    import process
    from core.timeline import assemble_track
    mic = [chunk("mic", 0, 0.0), chunk("mic", 1, 0.5), chunk("mic", 2, 1.0)]
    table = [chunk("table", 0, 0.0)]
    data = {mic[0]["file"]: 1.0, mic[2]["file"]: 3.0, table[0]["file"]: 5.0}
    calls = []

    def read(path, **kwargs):
        calls.append((path, kwargs))
        file = path.relative_to(tmp_path).as_posix()
        if file == "mic/chunk_00001.flac":
            raise OSError("bad header")
        return np.full(8000, data[file], np.float32), SR

    monkeypatch.setitem(sys.modules, "soundfile", types.SimpleNamespace(read=read))
    out = process.assemble_track(tmp_path, manifest(mic, table), "mic")

    assert capsys.readouterr().out == "  skipping unreadable mic/chunk_00001.flac: bad header\n"
    assert calls == [(tmp_path / e["file"], {"dtype": "float32"}) for e in mic]
    expected = np.zeros(24001, np.float32)
    expected[0:8000] = 1
    expected[16000:24000] = 3
    assert np.array_equal(out, expected)

    def same_data(entry):
        if entry["index"] == 1:
            raise OSError("bad header")
        return np.full(8000, data[entry["file"]], np.float32)

    assert np.array_equal(out, assemble_track(manifest(mic, table), "mic", same_data))
