import datetime
import errno
import json
import threading
import time

import numpy as np
import pytest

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


@pytest.fixture(autouse=True)
def ambient_clock_near_the_fake_one(monkeypatch):
    # A controller that stamps pushes from the real monotonic clock instead of its own must fail
    # on a short timeline mismatch, not pad gigabytes of silence and hang the run.
    monkeypatch.setattr(time, "monotonic", lambda: 12.0)


@pytest.fixture
def make_session(tmp_path, source, encoder, clock):
    made = []

    def make(campaign=None, **kwargs):
        from core.recording import RecordingSession
        campaign = campaign if campaign is not None else tmp_path / "campaign"
        campaign.mkdir(exist_ok=True)
        kwargs.setdefault("local_now", lambda: LOCAL_NOW)
        session = RecordingSession(campaign, source=source, encoder=encoder, clock=clock, **kwargs)
        made.append(session)
        return session

    yield make
    for session in made:
        try:
            session.stop()
        except OSError:
            pass


def test_start_creates_the_dated_session_with_its_manifest_run_before_the_devices_start(
        tmp_path, make_session, source, clock):
    campaign = tmp_path / "campaign"
    session = make_session(campaign)
    seen = []
    source.on_start = lambda: seen.append(manifest_of(next(campaign.glob("sessions/*"))))
    clock.now = 10.0

    session_dir = session.start()

    assert session_dir == campaign / "sessions" / "2026-12-11_1900"
    assert {p.name for p in session_dir.iterdir()} >= {"manifest.json", "mic", "table"}
    assert len(seen) == 1
    assert [r["start_offset"] for r in seen[0]["runs"]] == [0.0]
    assert seen[0]["ended"] is False
    assert source.log == ["open", "start"]
    assert session.state == "recording"
    assert session.session_dir == session_dir
    assert session.run_start == 10.0
    assert session.devices == {"mic": "Headset Mic", "table": "Speakers [Loopback]"}


def test_start_never_reuses_a_session_folder_and_takes_the_first_free_suffix(tmp_path, make_session):
    campaign = tmp_path / "campaign"
    taken = [campaign / "sessions" / "2026-12-11_1900", campaign / "sessions" / "2026-12-11_1900_2"]
    for folder in taken:
        folder.mkdir(parents=True)
    session = make_session(campaign)

    assert session.start() == campaign / "sessions" / "2026-12-11_1900_3"
    assert [list(folder.iterdir()) for folder in taken] == [[], []]


def test_pushed_audio_is_stamped_with_the_controllers_clock_and_stop_flushes_closes_and_ends(
        make_session, source, encoder, clock):
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session_dir = session.start()
    clock.now = 10.5
    source.push("mic", pcm(A, 8000))
    source.push("table", pcm(A, 8000, channels=2))
    clock.now = 11.0
    source.push("mic", pcm(B, 8000))

    assert session.stop() == []

    assert np.array_equal(encoder.timeline("mic"), wave((A, 8000), (B, 8000)))
    assert np.array_equal(encoder.timeline("table"), wave((A, 8000)))
    data = manifest_of(session_dir)
    assert data["ended"] is True
    assert len(data["runs"]) == 1
    assert [(c["start"], c["duration"]) for c in data["chunks"]["mic"]] == [(0.0, 1.0)]
    assert [(c["start"], c["duration"]) for c in data["chunks"]["table"]] == [(0.0, 0.5)]
    assert source.log.count("close") == 1
    assert session.stop() == []
    assert source.log == ["open", "start", "close"]


def start_failure_open(source, campaign):
    from core.devices import DeviceError
    source.open_error = DeviceError("no_mic", "No microphone found.")
    return DeviceError, ["open"], 0


def start_failure_sessions_is_a_file(source, campaign):
    campaign.mkdir()
    (campaign / "sessions").write_text("in the way")
    return OSError, ["open", "close"], 0


def start_failure_devices_start(source, campaign):
    source.start_error = OSError("stream refused")
    return OSError, ["open", "start", "close"], 1


@pytest.mark.parametrize("arrange", [start_failure_open, start_failure_sessions_is_a_file,
                                     start_failure_devices_start])
def test_a_failed_start_cleans_up_in_order_and_leaves_the_session_new_and_never_resumable(
        tmp_path, make_session, source, arrange):
    campaign = tmp_path / "campaign"
    expected_exc, expected_log, manifests = arrange(source, campaign)
    session = make_session(campaign)
    before = writer_threads()

    with pytest.raises(expected_exc):
        session.start()

    assert source.log == expected_log
    assert writer_threads() <= before
    assert session.state == "new"
    found = list(campaign.glob("sessions/*/manifest.json"))
    assert len(found) == manifests
    if manifests:
        data = json.loads(found[0].read_text(encoding="utf-8"))
        assert len(data["runs"]) == 1
        assert data["ended"] is True
    else:
        assert not (campaign / "sessions").is_dir()


def test_poll_reports_each_tracks_latest_peak_and_preflight_from_rms_without_consuming_levels(
        make_session, source, clock, wait_for):
    from core import levels
    session = make_session()
    clock.now = 100.0
    session.start()
    quiet_table = np.zeros((8000, 2), np.int16)
    quiet_table[0] = (A, A)
    quiet_bytes = quiet_table.tobytes()
    peak, rms = levels.block_level(levels.pcm_to_mono(quiet_bytes, 2))
    assert rms < levels.SIGNAL_RMS <= peak
    clock.now = 100.5
    source.push("mic", pcm(A, 8000))
    source.push("table", quiet_bytes)
    clock.now = 101.0
    source.push("mic", pcm(16384, 8000))
    expected = {"mic": (0.5, 101.0), "table": (0.25, 100.5)}

    wait_for(lambda: session.poll(101.0).levels == expected)

    assert session.poll(101.0).preflight == {"mic": "pass", "table": "waiting"}
    assert session.poll(110.0078125).preflight == {"mic": "pass", "table": "fail"}
    assert session.poll(110.0078125).levels == expected


def test_poll_ticks_the_silence_alarm_with_its_own_now_and_reports_each_event_once(
        make_session, source, clock, wait_for):
    session = make_session()
    clock.now = 0.0
    session.start()
    clock.now = 290.0
    source.push("table", pcm(A, 8000, channels=2))
    wait_for(lambda: session.poll(290.0).levels["table"] is not None)

    assert session.poll(300.0).alarms == [("silent", "mic")]
    assert session.poll(301.0).alarms == []

    clock.now = 350.0
    source.push("mic", pcm(A, 8000))
    seen = []

    def recovered():
        seen.extend(session.poll(351.0).alarms)
        return ("recovered", "mic") in seen

    wait_for(recovered)
    assert seen == [("recovered", "mic")]
    assert session.poll(352.0).alarms == []


@pytest.mark.parametrize("exc, kind", [
    (OSError(errno.ENOSPC, "full"), "disk_full"),
    (OSError(errno.EACCES, "denied"), "disk"),
    (RuntimeError("bug"), "writer"),
])
def test_a_dead_table_writer_is_reported_once_while_the_mic_track_keeps_recording(
        make_session, source, clock, encoder, wait_for, exc, kind):
    encoder.fail["table"] = exc
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session_dir = session.start()
    clock.now = 11.0
    source.push("table", pcm(A, 16000, channels=2))
    seen = []

    def reported():
        seen.extend(session.poll(11.0).errors)
        return bool(seen)

    wait_for(reported)
    assert seen == [(kind, "table")]
    again = session.poll(11.0)
    assert again.errors == []
    assert session.state == "recording"
    source.push("mic", pcm(A, 16000))

    assert session.stop() == []

    data = manifest_of(session_dir)
    assert len(data["chunks"]["mic"]) >= 1
    assert data["chunks"]["table"] == []
    assert data["ended"] is True


@pytest.mark.parametrize("exc, kind", [
    (OSError(errno.ENOSPC, "full"), "disk_full"),
    (OSError(errno.EACCES, "denied"), "disk"),
    (RuntimeError("bug"), "writer"),
])
def test_stop_returns_a_writer_failure_that_only_the_final_flush_hit(
        make_session, source, clock, encoder, exc, kind):
    encoder.fail["table"] = exc
    session = make_session(chunk_seconds=1.0)
    clock.now = 10.0
    session.start()
    clock.now = 10.5
    source.push("table", pcm(A, 8000, channels=2))

    assert session.stop() == [(kind, "table")]


def test_a_session_outside_recording_is_inert_and_a_failed_end_still_leaves_everything_stopped(
        make_session, source, monkeypatch):
    from core.recording import Poll
    from core.session import Manifest
    session = make_session()
    assert session.poll(5.0) == Poll({"mic": None, "table": None}, None, [], [])
    assert session.stop() == []
    assert source.log == []

    before = writer_threads()
    session.start()
    with pytest.raises(RuntimeError):
        session.start()

    def failing_end(self):
        raise OSError("disk gone")

    monkeypatch.setattr(Manifest, "end", failing_end)
    with pytest.raises(OSError):
        session.stop()
    assert source.log[-1] == "close"
    assert writer_threads() <= before
    assert session.state == "stopped"


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None)
            for p in sorted(root.rglob("*"))}


def test_resume_continues_the_seeded_session_in_place_with_its_chunk_length_and_next_indexes(
        tmp_path, make_session, source, clock, seeded_session):
    campaign = tmp_path / "campaign"
    seeded = seeded_session(campaign)
    original = manifest_of(seeded)
    session = make_session(campaign, wall_clock=lambda: 1100.0)
    seen = []
    source.on_start = lambda: seen.append(manifest_of(seeded))
    clock.now = 10.0

    assert session.start(resume_dir=seeded) == seeded

    assert [p.name for p in (campaign / "sessions").iterdir()] == ["2026-12-08_1900"]
    assert session.session_dir == seeded
    assert len(seen) == 1
    assert [r["start_offset"] for r in seen[0]["runs"]] == [0.0, 100.0]
    assert seen[0]["ended"] is False
    clock.now = 12.0
    source.push("mic", pcm(A, 32000))
    source.push("table", pcm(A, 32000, channels=2))

    assert session.stop() == []

    data = manifest_of(seeded)
    for track in ("mic", "table"):
        kept = len(original["chunks"][track])
        assert data["chunks"][track][:kept] == original["chunks"][track]
        added = [(c["index"], c["file"], c["start"], c["duration"])
                 for c in data["chunks"][track][kept:]]
        assert added == [(2, f"{track}/chunk_00002.flac", 100.0, 1.0),
                         (3, f"{track}/chunk_00003.flac", 101.0, 1.0)]
        assert (seeded / track / "chunk_00002.flac").is_file()
        assert (seeded / track / "chunk_00003.flac").is_file()
    assert (seeded / "mic" / "chunk_00000.flac").read_bytes() == b"old"
    assert (seeded / "mic" / "chunk_00001.flac").read_bytes() == b"old-1"
    assert data["ended"] is True
    assert data["future_key"] == 7
    assert len(data["runs"]) == 2


@pytest.mark.parametrize("wall, with_chunks, expected", [
    (1001.0, True, 2.5),
    (999.0, True, 2.5),
    (1100.0, True, 100.0),
    (999.0, False, 0.0),
], ids=["clamped-up-to-the-last-chunk-end-on-the-table", "backwards-clock-clamped",
        "later-wall-clock-wins", "no-chunks-floors-at-zero"])
def test_the_resume_offset_is_the_wall_clock_gap_but_never_before_the_last_chunk_end_or_below_zero(
        tmp_path, make_session, seeded_session, wall, with_chunks, expected):
    campaign = tmp_path / "campaign"
    seeded = seeded_session(campaign, with_chunks=with_chunks)
    session = make_session(campaign, wall_clock=lambda: wall)

    session.start(resume_dir=seeded)

    assert [r["start_offset"] for r in manifest_of(seeded)["runs"]] == [0.0, expected]


def refuse_other_campaign(tmp_path, seeded_session):
    return seeded_session(tmp_path / "other", name="x")


def refuse_dot_dot(tmp_path, seeded_session):
    campaign = tmp_path / "campaign"
    (campaign / "sessions").mkdir(parents=True)
    scratch = seeded_session(tmp_path / "scratch")
    (campaign / "manifest.json").write_bytes((scratch / "manifest.json").read_bytes())
    return campaign / "sessions" / ".."


def refuse_session_without_manifest(tmp_path, seeded_session):
    folder = tmp_path / "campaign" / "sessions" / "empty"
    folder.mkdir(parents=True)
    return folder


def refuse_not_under_sessions(tmp_path, seeded_session):
    seeded = seeded_session(tmp_path / "scratch")
    folder = tmp_path / "campaign" / "x"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_bytes((seeded / "manifest.json").read_bytes())
    return folder


@pytest.mark.parametrize("arrange", [refuse_other_campaign, refuse_dot_dot,
                                     refuse_session_without_manifest, refuse_not_under_sessions])
def test_resume_refuses_a_folder_that_is_not_a_session_of_this_campaign_before_touching_anything(
        tmp_path, make_session, source, seeded_session, arrange):
    session = make_session(tmp_path / "campaign")
    target = arrange(tmp_path, seeded_session)
    before = snapshot(tmp_path)
    threads = writer_threads()

    with pytest.raises(ValueError):
        session.start(resume_dir=target)

    assert source.log == []
    assert session.state == "new"
    assert writer_threads() <= threads
    assert snapshot(tmp_path) == before


def test_a_resume_that_fails_to_start_the_devices_leaves_the_session_unended_and_offered_again(
        tmp_path, make_session, source, seeded_session):
    from core.session import find_unended_session
    campaign = tmp_path / "campaign"
    seeded = seeded_session(campaign)
    source.start_error = OSError("stream refused")
    session = make_session(campaign, wall_clock=lambda: 1100.0)
    threads = writer_threads()

    with pytest.raises(OSError):
        session.start(resume_dir=seeded)

    assert source.log == ["open", "start", "close"]
    assert writer_threads() <= threads
    assert manifest_of(seeded)["ended"] is False
    assert find_unended_session(campaign) == seeded
    assert session.state == "new"


def test_a_resume_whose_writers_cannot_be_built_leaves_the_session_unended_and_offered_again(
        tmp_path, make_session, source, seeded_session, monkeypatch):
    from core.session import find_unended_session
    campaign = tmp_path / "campaign"
    seeded = seeded_session(campaign)

    def refuse(*args, **kwargs):
        raise OSError("cannot create the chunk writer")

    monkeypatch.setattr("core.recording.TrackWriter", refuse)
    session = make_session(campaign, wall_clock=lambda: 1100.0)

    with pytest.raises(OSError):
        session.start(resume_dir=seeded)

    assert manifest_of(seeded)["ended"] is False
    assert find_unended_session(campaign) == seeded


def test_a_fresh_start_whose_writers_cannot_be_built_ends_its_runless_manifest_so_it_is_never_offered(
        tmp_path, make_session, monkeypatch):
    from core.session import find_unended_session
    campaign = tmp_path / "campaign"

    def refuse(*args, **kwargs):
        raise OSError("cannot create the chunk writer")

    monkeypatch.setattr("core.recording.TrackWriter", refuse)
    session = make_session(campaign)

    with pytest.raises(OSError):
        session.start()

    found = list(campaign.glob("sessions/*/manifest.json"))
    assert len(found) == 1
    data = json.loads(found[0].read_text(encoding="utf-8"))
    assert data["runs"] == []
    assert data["ended"] is True
    assert find_unended_session(campaign) is None


def set_ended(folder, value, remove=False):
    data = manifest_of(folder)
    if remove:
        del data["ended"]
    else:
        data["ended"] = value
    (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("value, remove, refused", [
    pytest.param(True, False, True, id="ended-exactly-true-is-refused"),
    pytest.param("true", False, False, id="the-string-true-still-resumes"),
    pytest.param(None, True, False, id="a-missing-flag-still-resumes"),
])
def test_resume_refuses_a_session_whose_ended_flag_is_exactly_true_and_nothing_else(
        tmp_path, make_session, source, seeded_session, value, remove, refused):
    campaign = tmp_path / "campaign"
    seeded = seeded_session(campaign)
    set_ended(seeded, value, remove)
    session = make_session(campaign, wall_clock=lambda: 1100.0)
    before = snapshot(tmp_path)

    if refused:
        with pytest.raises(ValueError):
            session.start(resume_dir=seeded)
        assert source.log == []
        assert snapshot(tmp_path) == before
        assert session.state == "new"
    else:
        assert session.start(resume_dir=seeded) == seeded
        assert source.log == ["open", "start"]
        assert len(manifest_of(seeded)["runs"]) == 2
