import os
import threading
from pathlib import Path

import numpy as np
import pytest

RATE = 16000
A = 8192
B = -16384
PAYLOAD = b"fake-flac-payload"


def pcm(value, frames, channels=1):
    return np.full(frames * channels, value, np.int16).tobytes()


def wave(*runs):
    """Float32 samples for (int16 value, count) runs, as the writer should hand them to the encoder."""
    return np.concatenate([np.full(count, value / 32768.0, np.float32) for value, count in runs])


class FakeEncoder:
    def __init__(self, log=None):
        self.resampled = []
        self.written = []
        self.log = log

    def resample(self, samples, rate):
        self.resampled.append((len(samples), rate))
        return np.array(samples, dtype=np.float32)

    def write(self, f, audio16k):
        f.write(PAYLOAD)
        self.written.append(np.array(audio16k))
        if self.log is not None:
            self.log.append(("write", Path(f.name), f.fileno()))


class Rig:
    def __init__(self, session_dir, name="mic", rate=RATE, channels=1, chunk_seconds=1.0,
                 first_index=0, run_offset=0.0, encoder=None, report=None, **kwargs):
        from core.recorder import TrackWriter
        self.session_dir = session_dir
        self.rate = rate
        self.channels = channels
        self.encoder = encoder or FakeEncoder()
        self.chunks = []
        self.report = report
        self.writer = TrackWriter(name, rate, channels, session_dir, chunk_seconds, first_index,
                                  run_offset, self.on_chunk, encoder=self.encoder, **kwargs)

    def on_chunk(self, name, entry, path):
        self.chunks.append((name, entry, Path(path)))
        if self.report is not None:
            self.report(path)

    def block(self, start, value, frames):
        self.writer.feed(start + frames / self.rate, pcm(value, frames, self.channels))

    @property
    def entries(self):
        return [entry for _, entry, _ in self.chunks]

    @property
    def timeline(self):
        return np.concatenate(self.encoder.written) if self.encoder.written else np.zeros(0)


def track_files(session_dir, name="mic"):
    folder = session_dir / name
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def entry(index, start, duration, name="mic"):
    return {"index": index, "file": f"{name}/chunk_{index:05d}.flac", "start": start,
            "duration": duration}


def test_blocks_are_cut_into_whole_chunks_with_remainders_carried_over(tmp_path):
    rig = Rig(tmp_path)
    rig.writer.begin(0.0)
    for start, value in ((0.0, 1000), (0.625, 2000), (1.25, 3000), (1.875, 4000)):
        rig.block(start, value, 10000)
    rig.writer.close()
    assert rig.entries == [entry(0, 0.0, 1.0), entry(1, 1.0, 1.0), entry(2, 2.0, 0.5)]
    expected = [wave((1000, 10000), (2000, 6000)),
                wave((2000, 4000), (3000, 10000), (4000, 2000)),
                wave((4000, 8000))]
    assert len(rig.encoder.written) == 3
    for got, want in zip(rig.encoder.written, expected):
        assert np.array_equal(got, want)
    assert track_files(tmp_path) == ["chunk_00000.flac", "chunk_00001.flac", "chunk_00002.flac"]
    assert [(n, p) for n, _, p in rig.chunks] == [
        ("mic", tmp_path / "mic" / f"chunk_{i:05d}.flac") for i in range(3)]


@pytest.mark.parametrize("run_offset, starts", [(125.5, [125.5, 126.5]),
                                               (125.0004, [125.0, 126.0])])
def test_chunk_index_follows_first_index_and_start_is_offset_plus_rounded_position(
        tmp_path, run_offset, starts):
    rig = Rig(tmp_path, name="table", first_index=7, run_offset=run_offset)
    rig.writer.begin(0.0)
    rig.block(0.0, A, 32000)
    assert [e["index"] for e in rig.entries] == [7, 8]
    assert [e["file"] for e in rig.entries] == ["table/chunk_00007.flac", "table/chunk_00008.flac"]
    assert [e["start"] for e in rig.entries] == starts


def test_mid_session_silence_is_filled_with_zeros_up_to_the_next_blocks_start(tmp_path):
    rig = Rig(tmp_path)
    rig.writer.begin(0.0)
    rig.block(0.0, A, 4000)
    rig.block(2.0, B, 12000)
    rig.writer.close()
    assert np.array_equal(rig.timeline, wave((A, 4000), (0, 28000), (B, 12000)))
    assert [e["duration"] for e in rig.entries] == [1.0, 1.0, 0.75]


@pytest.mark.parametrize("late_start, zeros", [(0.5, 0), (0.5078125, 4125)],
                         ids=["exactly-tolerance-no-padding", "just-over-tolerance-padded"])
def test_a_gap_is_padded_only_when_it_exceeds_the_quarter_second_tolerance(
        tmp_path, late_start, zeros):
    rig = Rig(tmp_path)
    rig.writer.begin(0.0)
    rig.block(0.0, A, 4000)
    rig.block(late_start, B, 4000)
    rig.writer.close()
    assert np.array_equal(rig.timeline, wave((A, 4000), (0, zeros), (B, 4000)))


def test_tick_pads_silence_when_no_audio_arrives_and_does_nothing_before_begin(tmp_path):
    rig = Rig(tmp_path)
    rig.writer.begin(0.0)
    rig.block(0.0, A, 4000)
    rig.writer.tick(2.75)
    assert len(rig.chunks) == 2
    rig.writer.close()
    assert len(rig.chunks) == 3
    assert rig.entries[2]["duration"] == 0.5
    assert np.array_equal(rig.timeline, wave((A, 4000), (0, 36000)))

    idle = Rig(tmp_path / "idle")
    idle.writer.tick(5.0)
    assert idle.chunks == []
    assert track_files(tmp_path / "idle") == []


def test_two_tracks_sharing_a_run_start_stay_aligned_when_the_game_track_starts_silent(tmp_path):
    mic = Rig(tmp_path, name="mic")
    table = Rig(tmp_path, name="table")
    mic.writer.begin(50.0)
    table.writer.begin(50.0)
    mic.writer.feed(53.0, pcm(A, 48000))
    table.writer.feed(53.0, pcm(B, 16000))
    mic.writer.close()
    table.writer.close()
    for rig in (mic, table):
        assert [e["index"] for e in rig.entries] == [0, 1, 2]
        assert [e["start"] for e in rig.entries] == [0, 1, 2]
        assert [e["duration"] for e in rig.entries] == [1, 1, 1]
    assert np.array_equal(table.timeline, wave((0, 32000), (B, 16000)))


def test_a_final_piece_shorter_than_half_a_second_is_dropped(tmp_path):
    rig = Rig(tmp_path)
    rig.writer.begin(0.0)
    rig.block(0.0, A, 4000)
    rig.writer.close()
    assert rig.chunks == []
    assert track_files(tmp_path) == []


def test_stereo_frames_are_averaged_to_mono_before_encoding(tmp_path):
    rig = Rig(tmp_path, channels=2)
    rig.writer.begin(0.0)
    interleaved = np.concatenate([np.tile(np.array([16384, 0], np.int16), 8000),
                                  np.full(16000, -32768, np.int16)])
    rig.writer.feed(1.0, interleaved.tobytes())
    assert len(rig.chunks) == 1
    assert np.array_equal(rig.encoder.written[0], wave((8192, 8000), (-32768, 8000)))


def test_resampling_uses_the_device_rate_and_the_16k_output_sets_duration_and_clipping(tmp_path):
    class TripleEncoder(FakeEncoder):
        def resample(self, samples, rate):
            self.resampled.append((len(samples), rate))
            return (np.asarray(samples)[::3] * 3).astype(np.float32)

    rig = Rig(tmp_path, rate=48000, encoder=TripleEncoder())
    rig.writer.begin(0.0)
    rig.writer.feed(1.0, pcm(16384, 48000))
    assert rig.encoder.resampled == [(48000, 48000)]
    assert len(rig.encoder.written) == 1
    assert np.array_equal(rig.encoder.written[0], np.ones(16000, np.float32))
    assert rig.entries[0]["duration"] == 1.0


def test_chunk_is_flushed_synced_and_renamed_before_it_is_reported(tmp_path, monkeypatch):
    events = []
    real_fsync, real_replace = os.fsync, os.replace

    def spy_fsync(fd):
        events.append(("fsync", fd, os.fstat(fd).st_size))
        return real_fsync(fd)

    def spy_replace(src, dst, *args, **kwargs):
        events.append(("replace", Path(src), Path(dst)))
        return real_replace(src, dst, *args, **kwargs)

    rig = Rig(tmp_path, encoder=FakeEncoder(log=events),
              report=lambda path: events.append(("on_chunk", Path(path))))
    rig.writer.begin(0.0)
    monkeypatch.setattr(os, "fsync", spy_fsync)
    monkeypatch.setattr(os, "replace", spy_replace)
    rig.writer.feed(1.0, pcm(A, 16000))
    monkeypatch.undo()

    part = tmp_path / "mic" / "chunk_00000.flac.part"
    final = tmp_path / "mic" / "chunk_00000.flac"
    fd = events[0][2]
    assert events == [("write", part, fd), ("fsync", fd, len(PAYLOAD)),
                      ("replace", part, final), ("on_chunk", final)]
    assert final.read_bytes() == PAYLOAD


def test_an_encoder_failure_propagates_after_earlier_chunks_were_finished_and_reported(tmp_path):
    class FailingSecondWrite(FakeEncoder):
        def write(self, f, audio16k):
            super().write(f, audio16k)
            if len(self.written) == 2:
                raise RuntimeError("disk full")

    rig = Rig(tmp_path, encoder=FailingSecondWrite())
    rig.writer.begin(0.0)
    with pytest.raises(RuntimeError, match="disk full"):
        rig.block(0.0, A, 32000)
    assert (tmp_path / "mic" / "chunk_00000.flac").exists()
    assert not (tmp_path / "mic" / "chunk_00001.flac").exists()
    assert [e["index"] for e in rig.entries] == [0]


def test_an_encoder_failure_still_propagates_when_a_level_callback_is_set(tmp_path):
    class FailingSecondWrite(FakeEncoder):
        def write(self, f, audio16k):
            super().write(f, audio16k)
            if len(self.written) == 2:
                raise RuntimeError("disk full")

    rig = Rig(tmp_path, encoder=FailingSecondWrite(), on_level=lambda *a: None)
    rig.writer.begin(0.0)
    with pytest.raises(RuntimeError, match="disk full"):
        rig.block(0.0, A, 32000)
    assert (tmp_path / "mic" / "chunk_00000.flac").exists()
    assert not (tmp_path / "mic" / "chunk_00001.flac").exists()
    assert [e["index"] for e in rig.entries] == [0]


def test_threaded_writer_drains_pushed_blocks_and_flushes_the_tail_on_stop(tmp_path):
    threads_before = set(threading.enumerate())
    rig = Rig(tmp_path, clock=lambda: 10.0)
    rig.writer.start(10.0)
    rig.writer.push(10.5, pcm(A, 8000))
    rig.writer.push(11.0, pcm(B, 8000))
    rig.writer.push(11.5, pcm(A, 8000))
    rig.writer.stop()
    assert set(threading.enumerate()) == threads_before
    assert len(rig.encoder.written) == 2
    assert np.array_equal(rig.encoder.written[0], wave((A, 8000), (B, 8000)))
    assert np.array_equal(rig.encoder.written[1], wave((A, 8000)))


def test_real_encoder_writes_16k_mono_pcm16_flac_from_48k_stereo(tmp_path):
    pytest.importorskip("scipy.signal")
    sf = pytest.importorskip("soundfile")
    from core.recorder import FlacEncoder
    rig = Rig(tmp_path, rate=48000, channels=2, encoder=FlacEncoder())
    rig.writer.begin(0.0)
    tone = (8000 * np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)).astype(np.int16)
    rig.writer.feed(1.0, np.column_stack([tone, tone]).tobytes())
    rig.writer.close()
    info = sf.info(str(tmp_path / "mic" / "chunk_00000.flac"))
    assert (info.samplerate, info.channels, info.subtype, info.frames) == (16000, 1, "PCM_16", 16000)
    assert rig.entries[0]["duration"] == 1.0


class LevelSpy:
    def __init__(self, rig_getter=None):
        self.calls = []
        self.chunks_written_at_call = []
        self.rig_getter = rig_getter

    def __call__(self, name, t, peak, rms):
        self.calls.append((name, t, peak, rms))
        if self.rig_getter is not None:
            self.chunks_written_at_call.append(len(self.rig_getter().encoder.written))


def test_on_level_reports_peak_and_rms_of_each_fed_mono_mix_after_the_block_is_appended(tmp_path):
    spy = LevelSpy(lambda: rig)
    rig = Rig(tmp_path / "with", name="table", on_level=spy)
    plain = Rig(tmp_path / "plain", name="table")
    for r in (rig, plain):
        r.writer.begin(0.0)
        r.writer.feed(0.5, np.tile(np.array([A, -A], np.int16), 4000).tobytes())
        r.block(0.5, B, 8000)
        r.writer.feed(2.75, pcm(16384, 4000))
        r.writer.tick(5.0)
    assert spy.calls == [("table", 0.5, 0.25, 0.25), ("table", 1.0, 0.5, 0.5),
                         ("table", 2.75, 0.5, 0.5)]
    assert spy.chunks_written_at_call == [0, 1, 2]
    assert rig.entries == plain.entries
    assert len(rig.encoder.written) == len(plain.encoder.written)
    for got, want in zip(rig.encoder.written, plain.encoder.written):
        assert np.array_equal(got, want)

    stereo_spy = LevelSpy()
    mic = Rig(tmp_path / "stereo", name="mic", channels=2, on_level=stereo_spy)
    mic.writer.begin(0.0)
    mic.writer.feed(0.5, np.tile(np.array([16384, 0], np.int16), 8000).tobytes())
    assert stereo_spy.calls == [("mic", 0.5, 0.25, 0.25)]


def test_a_failing_on_level_callback_never_costs_audio_and_is_tried_again_for_the_next_block(
        tmp_path):
    attempts = []

    def failing(name, t, peak, rms):
        attempts.append(t)
        raise RuntimeError("meter bug")

    rig = Rig(tmp_path, on_level=failing)
    rig.writer.begin(0.0)
    rig.writer.feed(1.0, pcm(A, 16000))
    rig.writer.feed(2.0, pcm(B, 16000))
    assert rig.entries == [entry(0, 0.0, 1.0), entry(1, 1.0, 1.0)]
    assert np.array_equal(rig.encoder.written[0], wave((A, 16000)))
    assert np.array_equal(rig.encoder.written[1], wave((B, 16000)))
    assert attempts == [1.0, 2.0]


def test_on_level_runs_on_the_writer_thread_not_in_push(tmp_path):
    idents = []

    def spy(name, t, peak, rms):
        idents.append((t, threading.get_ident()))

    rig = Rig(tmp_path, clock=lambda: 10.0, on_level=spy)
    rig.writer.start(10.0)
    rig.writer.push(10.5, pcm(A, 8000))
    rig.writer.stop()
    assert [t for t, _ in idents] == [10.5]
    assert idents[0][1] != threading.get_ident()


class FailingEncoder(FakeEncoder):
    def __init__(self, exc):
        super().__init__()
        self.exc = exc

    def write(self, f, audio16k):
        raise self.exc


def test_a_writer_thread_killed_by_a_chunk_write_failure_records_why_and_a_clean_stop_records_none(
        tmp_path):
    import errno
    exc = OSError(errno.ENOSPC, "full")
    failing = Rig(tmp_path / "failing", encoder=FailingEncoder(exc), clock=lambda: 10.0)
    failing.writer.start(10.0)
    failing.writer.push(11.0, pcm(A, 16000))
    failing.writer.thread.join(2.0)
    assert not failing.writer.thread.is_alive()
    assert failing.writer.error is exc

    clean = Rig(tmp_path / "clean", clock=lambda: 10.0)
    clean.writer.start(10.0)
    clean.writer.push(11.0, pcm(A, 16000))
    clean.writer.stop()
    assert len(clean.entries) == 1
    assert clean.writer.error is None
