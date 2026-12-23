import datetime
import errno
import json
import threading
import time
from collections import namedtuple

import numpy as np
import pytest
from pause_fakes import refuse_the_pause_marker

A = 8192
B = -16384
LOCAL_NOW = datetime.datetime(2026, 12, 11, 19, 0, 5)


def pcm(value, frames, channels=1):
    return np.full(frames * channels, value, np.int16).tobytes()


def wave(*runs):
    return np.concatenate([np.full(count, value / 32768.0, np.float32) for value, count in runs])


def manifest_of(session_dir):
    return json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))


def writer_threads():
    return {t for t in threading.enumerate() if t.name.startswith("writer-")}


def spans(entries):
    return [(c["start"], c["duration"]) for c in entries]


@pytest.fixture(autouse=True)
def ambient_clock_near_the_fake_one(monkeypatch):
    monkeypatch.setattr(time, "monotonic", lambda: 12.0)


@pytest.fixture(autouse=True)
def baseline_threads():
    return writer_threads()


@pytest.fixture
def wall():
    # Real-epoch based: the manifest stamps session_start_epoch from the real clock, so a wall-clock
    # gap measured against it is only visible when the injected clock runs on the same scale.
    start = time.time()
    return {"now": start, "t0": start}


@pytest.fixture
def make_session(tmp_path, source, encoder, clock, wall):
    made = []

    def make(campaign=None, **kwargs):
        from core.recording import RecordingSession
        campaign = campaign if campaign is not None else tmp_path / "campaign"
        campaign.mkdir(exist_ok=True)
        kwargs.setdefault("local_now", lambda: LOCAL_NOW)
        kwargs.setdefault("wall_clock", lambda: wall["now"])
        session = RecordingSession(campaign, source=source, encoder=encoder, clock=clock, **kwargs)
        made.append(session)
        return session

    yield make
    for session in made:
        try:
            session.stop()
        except OSError:
            pass


Paused = namedtuple("Paused", "session session_dir returned")


@pytest.fixture
def paused(make_session, source, clock):
    """A fresh session paused at 1.5 s: mic [0,1.0) and [1.0,1.5), table [0,0.5)."""
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session_dir = session.start()
    clock.now = 10.5
    source.push("table", pcm(A, 8000, channels=2))
    clock.now = 11.0
    source.push("mic", pcm(A, 16000))
    clock.now = 11.5
    source.push("mic", pcm(B, 8000))
    return Paused(session, session_dir, session.pause())


def test_pause_ends_the_run_but_not_the_session_and_marks_where_the_timeline_paused(
        tmp_path, paused, source, baseline_threads, wall):
    from core.session import find_unended_session
    session, session_dir, returned = paused

    assert returned == []
    assert session.state == "paused"
    assert source.log == ["open", "start", "close"]
    assert writer_threads() <= baseline_threads
    data = manifest_of(session_dir)
    assert data["ended"] is False
    assert len(data["runs"]) == 1
    assert data["runs"][0]["started_epoch"] == wall["t0"]
    assert data["runs"][0]["paused_at"] == 1.5
    assert spans(data["chunks"]["mic"]) == [(0.0, 1.0), (1.0, 0.5)]
    assert spans(data["chunks"]["table"]) == [(0.0, 0.5)]
    for track in ("mic", "table"):
        for entry in data["chunks"][track]:
            assert (session_dir / entry["file"]).is_file()
    assert find_unended_session(tmp_path / "campaign") == session_dir


def test_continue_records_into_the_same_session_at_the_pause_without_storing_the_pause(
        paused, source, clock, wall, encoder):
    session, session_dir, _ = paused
    clock.now = 100.0
    wall["now"] = wall["t0"] + 90.0

    session.unpause()
    clock.now = 100.5
    source.push("mic", pcm(A, 8000))
    source.push("table", pcm(A, 8000, channels=2))
    assert session.stop() == []

    assert source.log == ["open", "start", "close", "open", "start", "close"]
    data = manifest_of(session_dir)
    assert len(data["runs"]) == 2
    assert data["runs"][1]["start_offset"] == 1.5
    assert data["runs"][1]["started_epoch"] == wall["t0"] + 90.0
    assert "paused_at" not in data["runs"][1]
    assert data["runs"][0]["paused_at"] == 1.5
    for track in ("mic", "table"):
        added = data["chunks"][track][-1]
        assert (added["index"], added["start"], added["duration"]) == (2, 1.5, 0.5)
    assert np.array_equal(encoder.timeline("mic"), wave((A, 16000), (B, 8000), (A, 8000)))
    assert data["ended"] is True


def test_elapsed_is_the_position_on_the_session_timeline_frozen_while_paused(
        tmp_path, make_session, source, clock, wall, seeded_session):
    session = make_session(chunk_seconds=1.0)
    assert session.elapsed(5.0) == 0.0
    clock.now = 10.0
    session.start()
    assert session.elapsed(10.75) == 0.75

    clock.now = 11.5
    source.push("mic", pcm(A, 24000))
    session.pause()
    assert session.elapsed(50.0) == 1.5
    assert session.elapsed(5000.0) == 1.5

    clock.now = 100.0
    wall["now"] = wall["t0"] + 90.0
    session.unpause()
    assert session.elapsed(100.25) == 1.75

    session.stop()
    assert session.elapsed(200.0) == 0.0

    campaign = tmp_path / "crashed"
    seeded = seeded_session(campaign)
    wall["now"] = 1100.0
    resumed = make_session(campaign)
    clock.now = 10.0
    resumed.start(resume_dir=seeded)
    assert resumed.elapsed(12.0) == 102.0


def test_polling_while_paused_is_empty_and_continue_restarts_the_alarm_and_the_preflight(
        make_session, source, clock, wall, wait_for):
    from core.recording import Poll
    session = make_session(chunk_seconds=60)
    clock.now = 10.0
    session.start()
    clock.now = 20.0
    source.push("mic", pcm(A, 8000))
    wait_for(lambda: (session.poll(20.0).levels["mic"] or (0, 0))[1] == 20.0)
    session.pause()

    assert session.poll(315.0) == Poll({"mic": None, "table": None}, None, [], [])

    clock.now = 400.0
    session.unpause()
    clock.now = 400.5
    source.push("mic", pcm(A, 8000))
    alarms, last = [], []

    def mic_seen():
        polled = session.poll(401.0)
        alarms.extend(polled.alarms)
        last.append(polled)
        return (polled.levels["mic"] or (0, 0))[1] == 400.5

    wait_for(mic_seen)
    assert alarms == []
    assert last[-1].preflight == {"mic": "pass", "table": "waiting"}

    clock.now = 700.5
    source.push("mic", pcm(A, 8000))
    wait_for(lambda: (session.poll(500.0).levels["mic"] or (0, 0))[1] == 700.5)
    assert session.poll(700.6).alarms == [("silent", "table")]


def test_stop_from_paused_ends_the_session_without_opening_a_device_or_writing_a_chunk(
        paused, source, encoder):
    session, session_dir, _ = paused
    written = list(encoder.written)

    assert session.stop() == []

    assert session.state == "stopped"
    data = manifest_of(session_dir)
    assert data["ended"] is True
    assert data["runs"][0]["paused_at"] == 1.5
    assert source.log.count("open") == 1
    assert encoder.written == written
    assert session.stop() == []


def make_new(session, source, clock):
    return session


def make_recording(session, source, clock):
    clock.now = 10.0
    session.start()
    return session


def make_paused(session, source, clock):
    make_recording(session, source, clock)
    session.pause()
    return session


def make_stopped(session, source, clock):
    make_recording(session, source, clock)
    session.stop()
    return session


@pytest.mark.parametrize("call, arrange", [
    ("pause", make_new), ("pause", make_paused), ("pause", make_stopped),
    ("unpause", make_new), ("unpause", make_recording), ("unpause", make_stopped),
], ids=["pause-new", "pause-paused", "pause-stopped", "unpause-new", "unpause-recording", "unpause-stopped"])
def test_pause_and_continue_in_the_wrong_state_do_nothing(make_session, source, clock, call, arrange):
    session = arrange(make_session(), source, clock)
    state = session.state
    log = list(source.log)
    manifest = (session.session_dir / "manifest.json").read_bytes() if session.session_dir else None

    result = getattr(session, call)()

    assert result == ([] if call == "pause" else None)
    assert session.state == state
    assert source.log == log
    if manifest is not None:
        assert (session.session_dir / "manifest.json").read_bytes() == manifest


def fail_open(source):
    from core.devices import DeviceError
    source.open_error = DeviceError("open_failed", "The microphone is busy.", device="Headset Mic")
    return source.open_error


def fail_start(source):
    source.start_error = OSError("stream refused")
    return source.start_error


@pytest.mark.parametrize("arrange", [fail_open, fail_start], ids=["open-fails", "devices-start-fails"])
def test_a_failed_continue_stays_paused_leaves_no_trace_and_can_be_retried(
        paused, source, clock, wall, arrange):
    session, session_dir, _ = paused
    before = manifest_of(session_dir)
    threads = writer_threads()
    clock.now = 100.0
    wall["now"] = wall["t0"] + 90.0
    error = arrange(source)

    with pytest.raises(type(error)) as raised:
        session.unpause()

    assert raised.value is error
    assert session.state == "paused"
    after = manifest_of(session_dir)
    assert after["runs"] == before["runs"]
    assert after["chunks"] == before["chunks"]
    assert writer_threads() <= threads
    if error is source.start_error:
        assert source.log[-1] == "close"

    source.open_error = None
    source.start_error = None
    session.unpause()
    clock.now = 100.5
    source.push("mic", pcm(A, 8000))
    assert session.stop() == []

    runs = manifest_of(session_dir)["runs"]
    assert len(runs) == 2
    assert runs[1]["start_offset"] == 1.5


@pytest.mark.parametrize("arrange", [fail_open, fail_start], ids=["open-fails", "devices-start-fails"])
def test_stop_straight_after_a_failed_continue_ends_the_session_cleanly(
        paused, source, clock, wall, arrange):
    session, session_dir, _ = paused
    clock.now = 100.0
    wall["now"] = wall["t0"] + 90.0
    error = arrange(source)
    with pytest.raises(type(error)):
        session.unpause()
    log = list(source.log)

    assert session.stop() == []

    assert session.state == "stopped"
    assert source.log == log
    data = manifest_of(session_dir)
    assert data["ended"] is True
    assert len(data["runs"]) == 1
    assert data["runs"][0]["paused_at"] == 1.5


def test_pause_returns_a_writer_failure_that_only_the_final_flush_hit(
        make_session, source, clock, encoder, baseline_threads):
    encoder.fail["table"] = OSError(errno.ENOSPC, "full")
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session.start()
    clock.now = 10.5
    source.push("table", pcm(A, 8000, channels=2))

    assert session.pause() == [("disk_full", "table")]

    assert session.state == "paused"
    assert source.log == ["open", "start", "close"]
    assert writer_threads() <= baseline_threads


def test_a_pause_whose_marker_write_fails_raises_yet_leaves_the_devices_closed_and_continue_still_resumes_at_the_pause(
        make_session, source, clock, wall, monkeypatch, baseline_threads):
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session_dir = session.start()
    clock.now = 11.5
    source.push("mic", pcm(A, 24000))

    refuse_the_pause_marker(monkeypatch)
    with pytest.raises(OSError):
        session.pause()

    assert session.state == "paused"
    assert source.log == ["open", "start", "close"]
    assert writer_threads() <= baseline_threads
    assert session.elapsed(50.0) == 1.5

    clock.now = 100.0
    wall["now"] = wall["t0"] + 90.0
    session.unpause()
    clock.now = 100.5
    source.push("mic", pcm(B, 8000))
    assert session.stop() == []

    data = manifest_of(session_dir)
    assert len(data["runs"]) == 2
    assert data["runs"][1]["start_offset"] == 1.5
    assert spans(data["chunks"]["mic"]) == [(0.0, 1.0), (1.0, 0.5), (1.5, 0.5)]


def test_a_writer_failure_reported_at_pause_is_reported_again_when_the_next_run_hits_it(
        make_session, source, clock, wall, encoder):
    encoder.fail["table"] = OSError(errno.ENOSPC, "full")
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session.start()
    clock.now = 10.5
    source.push("table", pcm(A, 8000, channels=2))
    assert session.pause() == [("disk_full", "table")]

    clock.now = 100.0
    wall["now"] = wall["t0"] + 90.0
    session.unpause()
    clock.now = 100.5
    source.push("table", pcm(A, 8000, channels=2))

    assert session.stop() == [("disk_full", "table")]


@pytest.mark.parametrize("next_call", [
    "poll-while-paused", "stop-while-paused", "poll-after-continue", "stop-after-continue"])
def test_a_track_failure_found_by_a_pause_that_cannot_be_saved_is_returned_once_by_the_next_call(
        make_session, source, clock, wall, encoder, monkeypatch, next_call):
    encoder.fail["table"] = OSError(errno.ENOSPC, "full")
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session.start()
    clock.now = 10.5
    source.push("table", pcm(A, 8000, channels=2))
    refuse_the_pause_marker(monkeypatch)
    with pytest.raises(OSError):
        session.pause()
    assert session.state == "paused"
    if next_call.endswith("after-continue"):
        # The disk has room again, so the only failure left to report is the one found before Continue.
        encoder.fail.clear()
        clock.now = 100.0
        wall["now"] = wall["t0"] + 90.0
        session.unpause()

    returned = session.poll(clock.now).errors if next_call.startswith("poll") else session.stop()

    assert returned == [("disk_full", "table")]
    assert session.poll(clock.now).errors == []
    assert session.stop() == []


def run_entry(offset, **extra):
    return {"start_offset": offset, "started": "2026-12-08T19:00:00", **extra}


@pytest.mark.parametrize("runs, wall_now, expected", [
    ([run_entry(0.0, started_epoch=1000.0, paused_at=2.5)], 9000.0, 2.5),
    ([run_entry(0.0, started_epoch=1000.0, paused_at=1.0)], 9000.0, 2.5),
    ([run_entry(0.0, started_epoch=1000.0, paused_at=2.0), run_entry(2.0, started_epoch=5000.0)],
     5100.0, 102.0),
    ([run_entry(0.0, started_epoch=1000.0, paused_at=2.0), run_entry(2.0, started_epoch=5000.0)],
     4000.0, 2.5),
    ([run_entry(0.0, paused_at="2.5")], 1100.0, 100.0),
    ([run_entry(0.0, paused_at=True)], 1100.0, 100.0),
    ([run_entry(0.0, started_epoch="5000")], 1100.0, 100.0),
    ([run_entry("0", started_epoch=1050.0)], 1100.0, 100.0),
], ids=["paused-at-wins", "paused-at-clamped-up-to-the-last-chunk-end", "later-run-uses-its-start-epoch",
        "later-run-clamped-up-to-the-last-chunk-end", "paused-at-string-is-ignored",
        "paused-at-bool-is-ignored", "started-epoch-string-is-ignored", "start-offset-string-is-ignored"])
def test_a_crash_resume_offset_follows_the_pause_marker_then_the_runs_epoch_then_the_session_epoch(
        tmp_path, make_session, wall, seeded_session, runs, wall_now, expected):
    campaign = tmp_path / "campaign"
    seeded = seeded_session(campaign)
    data = manifest_of(seeded)
    data["runs"] = runs
    (seeded / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    wall["now"] = wall_now
    session = make_session(campaign)

    session.start(resume_dir=seeded)

    resumed = manifest_of(seeded)["runs"]
    assert len(resumed) == len(runs) + 1
    assert resumed[-1]["start_offset"] == expected
