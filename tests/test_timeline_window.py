import numpy as np
import pytest

SR = 16000
STEREO_FILE = "mic/chunk_00002.flac"
VALUES = {"mic/chunk_00000.flac": 1.0, "mic/chunk_00001.flac": 2.0, STEREO_FILE: 3.0,
          "table/chunk_00000.flac": 4.0, "table/chunk_00001.flac": 5.0, "table/chunk_00002.flac": 6.0}


def chunk(track, index, start, duration=0.5):
    return {"index": index, "file": f"{track}/chunk_{index:05d}.flac", "start": start,
            "duration": duration}


def wf_manifest():
    return {"chunks": {
        "mic": [chunk("mic", 0, 0.0), chunk("mic", 1, 0.5), chunk("mic", 2, 2.0)],
        "table": [chunk("table", 0, 0.0), chunk("table", 1, 0.5), chunk("table", 2, 2.5)]}}


class Reader:
    """A chunk reader that honours `first` and `count`; called with an entry alone it returns the whole chunk."""

    def __init__(self, values=None, fail=()):
        self.values = dict(VALUES if values is None else values)
        self.fail = set(fail)
        self.asked = []
        self.calls = []

    def __call__(self, entry, first=0, count=None):
        self.asked.append(entry["file"])
        self.calls.append((entry["file"], first, count))
        if entry["file"] in self.fail:
            raise OSError(f"cannot decode {entry['file']}")
        n = int(round(entry["duration"] * SR))
        if entry["file"] == STEREO_FILE:
            data = np.tile(np.array([self.values[STEREO_FILE] * 2, 0.0], np.float32), (n, 1))
        else:
            data = np.full(n, self.values[entry["file"]], np.float32)
        return data[first:] if count is None else data[first:first + count]


@pytest.mark.parametrize("track, start, seconds", [
    pytest.param("mic", 0.0, 1.0, id="a-from-the-start"),
    pytest.param("mic", 0.40004, 1.0, id="b-fractional-sample-straddles-a-chunk-boundary"),
    pytest.param("mic", 0.8, 1.5, id="c-across-the-resume-gap"),
    pytest.param("mic", 1.9, 0.4, id="d-into-the-stereo-chunk"),
    pytest.param("table", 2.8, 1.0, id="e-past-the-end-is-shorter"),
    pytest.param("mic", 5.0, 1.0, id="f-entirely-past-the-end-is-empty"),
])
def test_a_window_equals_the_same_slice_of_the_whole_assembled_track(track, start, seconds):
    from core.timeline import assemble_track, window_track
    m = wf_manifest()
    whole = assemble_track(m, track, Reader())
    i0, n = int(round(start * SR)), int(round(seconds * SR))

    out = window_track(m, track, start, seconds, Reader())

    assert out.dtype == np.float32
    assert np.array_equal(out, whole[i0:i0 + n])


def test_a_window_reads_only_the_chunks_of_its_track_that_overlap_it_in_manifest_order():
    from core.timeline import window_track
    m = wf_manifest()
    rec = Reader()
    window_track(m, "mic", 0.6, 0.5, rec)
    assert rec.asked == ["mic/chunk_00001.flac"]

    rec = Reader()
    window_track(m, "mic", 0.4, 0.2, rec)
    assert rec.asked == ["mic/chunk_00000.flac", "mic/chunk_00001.flac"]


def test_an_unreadable_chunk_inside_the_window_is_reported_once_and_left_silent_and_outside_it_is_not():
    from core.timeline import window_track
    m = wf_manifest()
    seen = []
    bad = Reader(fail={"mic/chunk_00001.flac"})

    out = window_track(m, "mic", 0.0, 1.0, bad, on_unreadable=lambda e, exc: seen.append((e, exc)))

    expected = np.zeros(SR, np.float32)
    expected[:8000] = 1.0
    assert np.array_equal(out, expected)
    assert len(seen) == 1
    assert seen[0][0] == m["chunks"]["mic"][1]
    assert isinstance(seen[0][1], OSError)

    seen.clear()
    window_track(m, "mic", 2.0, 0.4, bad, on_unreadable=lambda e, exc: seen.append((e, exc)))
    assert seen == []
    assert np.array_equal(window_track(m, "mic", 0.0, 1.0, bad), expected)


def clip_case(mic_value, table_value, **kw):
    values = {**VALUES, "mic/chunk_00000.flac": mic_value, "table/chunk_00000.flac": table_value}
    return Reader(values, **kw)


@pytest.mark.parametrize("mic, table, expected", [
    pytest.param(0.25, 0.5, 0.75, id="a-the-tracks-are-summed-not-averaged"),
    pytest.param(0.75, 0.5, 1.0, id="b-clipped-at-plus-one"),
    pytest.param(-0.8, -0.6, -1.0, id="c-clipped-at-minus-one"),
])
def test_clip_at_sums_the_two_tracks_and_clips_to_unit_range(mic, table, expected):
    from core.timeline import clip_at
    out = clip_at(wf_manifest(), 0.1, 0.25, clip_case(mic, table))
    assert out.dtype == np.float32
    assert out.shape == (4000,)
    assert np.array_equal(out, np.full(4000, expected, np.float32))


def test_clip_at_with_one_track_unreadable_is_the_other_track_alone():
    from core.timeline import clip_at
    out = clip_at(wf_manifest(), 0.1, 0.25, clip_case(0.25, 0.5, fail={"table/chunk_00000.flac"}))
    assert np.array_equal(out, np.full(4000, 0.25, np.float32))


@pytest.mark.parametrize("manifest, start, fail", [
    pytest.param(wf_manifest(), 0.1, {"mic/chunk_00000.flac", "table/chunk_00000.flac"}, id="e-both-unreadable"),
    pytest.param(wf_manifest(), 5.0, (), id="f-past-the-end"),
    pytest.param(wf_manifest(), 1.2, (), id="g-inside-the-gap-with-no-chunk"),
    pytest.param({"chunks": {"mic": [], "table": []}}, 0.0, (), id="h-no-chunks"),
])
def test_clip_at_gives_none_when_no_overlapping_chunk_was_read(manifest, start, fail):
    from core.timeline import clip_at
    assert clip_at(manifest, start, 0.4, Reader(fail=fail)) is None


def test_a_window_asks_each_overlapping_chunk_for_only_the_frames_inside_the_window():
    from core.timeline import window_track
    rec = Reader()

    window_track(wf_manifest(), "mic", 0.40004, 1.0, rec)

    assert rec.calls == [("mic/chunk_00000.flac", 6401, 16000), ("mic/chunk_00001.flac", 0, 14401)]
    assert all(count <= 16000 for _, _, count in rec.calls)


def test_clip_at_on_a_merged_one_entry_per_track_manifest_reads_each_track_once_at_the_clip_offset():
    from core.timeline import clip_at
    merged = {"chunks": {t: [{"index": 0, "file": f"{t}.flac", "start": 0.0, "duration": 14400.0}]
                         for t in ("mic", "table")}}
    calls = []

    def reader(entry, first, count):
        calls.append((entry["file"], first, count))
        scale = 1e9 if entry["file"] == "mic.flac" else 2e9
        return ((first + np.arange(count)) / scale).astype(np.float32)

    out = clip_at(merged, 7200.0, 20.0, reader)

    assert sorted(calls) == [("mic.flac", 115200000, 320000), ("table.flac", 115200000, 320000)]
    k = 115200000 + np.arange(320000)
    expected = np.clip((k / 1e9).astype(np.float32) + (k / 2e9).astype(np.float32), -1.0, 1.0)
    assert out.dtype == np.float32
    assert np.array_equal(out, expected.astype(np.float32))


def test_a_clip_of_the_mic_alone_never_reads_the_table_and_is_none_without_readable_mic_audio():
    from core.timeline import clip_at
    reader = Reader({**VALUES, "mic/chunk_00000.flac": 0.125, "table/chunk_00000.flac": 0.25})

    out = clip_at(wf_manifest(), 0.1, 0.25, reader, tracks=("mic",))

    assert np.array_equal(out, np.full(4000, 0.125, np.float32))
    assert reader.asked == ["mic/chunk_00000.flac"]
    broken = Reader(fail={"mic/chunk_00000.flac"})
    assert clip_at(wf_manifest(), 0.1, 0.25, broken, tracks=("mic",)) is None
