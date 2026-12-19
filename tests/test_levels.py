import numpy as np
import pytest


def collector():
    events = []
    return events, lambda kind, track, now: events.append((kind, track, now))


def test_pcm_to_mono_scales_int16_by_32768_and_averages_interleaved_stereo_frames():
    from core.levels import pcm_to_mono
    mono = pcm_to_mono(np.array([-32768, 16384], np.int16).tobytes(), 1)
    stereo = pcm_to_mono(np.array([16384, 0, -32768, -32768], np.int16).tobytes(), 2)
    assert mono.dtype == np.float32 and stereo.dtype == np.float32
    assert mono.tolist() == [-1.0, 0.5]
    assert stereo.tolist() == [0.25, -1.0]


@pytest.mark.parametrize("samples, peak, rms", [
    ([0.5, 0.0, 0.0, 0.0], 0.5, 0.25),
    ([-1.0, 0.0], 1.0, pytest.approx(0.70710678, rel=1e-6)),
    ([], 0.0, 0.0),
], ids=["sparse-positive", "negative-peak", "empty"])
def test_block_level_returns_python_float_peak_of_absolute_values_and_root_mean_square(
        samples, peak, rms):
    from core.levels import block_level
    got_peak, got_rms = block_level(np.array(samples, np.float32))
    assert got_peak == peak
    assert got_rms == rms
    assert type(got_peak) is float
    assert type(got_rms) is float


def test_preflight_stays_waiting_through_the_window_then_fails_only_after_its_last_instant():
    from core.levels import PreflightCheck
    check = PreflightCheck(100.0, threshold=0.25)
    waiting = {"mic": "waiting", "table": "waiting"}
    assert check.status(105.0) == waiting
    assert check.status(110.0) == waiting
    assert check.status(110.0078125) == {"mic": "fail", "table": "fail"}


def test_preflight_passes_each_track_on_its_own_and_a_late_observation_rescues_a_failed_track():
    from core.levels import PreflightCheck
    check = PreflightCheck(100.0, threshold=0.25)
    check.observe("mic", 103.0, 0.25)
    assert check.status(104.0) == {"mic": "pass", "table": "waiting"}
    assert check.status(111.0) == {"mic": "pass", "table": "fail"}
    check.observe("table", 110.0, 0.3)
    assert check.status(120.0) == {"mic": "pass", "table": "pass"}


def test_preflight_ignores_quiet_observations_and_ones_outside_the_start_and_deadline_bounds():
    from core.levels import PreflightCheck
    check = PreflightCheck(100.0, threshold=0.25)
    check.observe("mic", 104.0, 0.2499)
    check.observe("table", 99.9921875, 0.5)
    check.observe("table", 110.0078125, 0.5)
    assert check.status(111.0) == {"mic": "fail", "table": "fail"}


def test_preflight_defaults_use_the_signal_rms_threshold_and_a_ten_second_window():
    from core import levels
    check = levels.PreflightCheck(0.0)
    check.observe("mic", 1.0, levels.SIGNAL_RMS)
    check.observe("table", 1.0, levels.SIGNAL_RMS * 0.99)
    assert check.status(10.0) == {"mic": "pass", "table": "waiting"}
    assert check.status(10.0078125) == {"mic": "pass", "table": "fail"}


@pytest.mark.parametrize("watcher", ["preflight", "alarm"])
def test_watchers_reject_an_observation_for_a_track_that_does_not_exist(watcher):
    from core import levels
    if watcher == "preflight":
        obj = levels.PreflightCheck(0.0)
    else:
        obj = levels.SilenceAlarm(0.0, lambda *args: None)
    with pytest.raises(ValueError):
        obj.observe("game", 1.0, 0.5)


@pytest.mark.parametrize("flat, active", [("mic", "table"), ("table", "mic")])
def test_alarm_fires_once_when_one_track_is_flat_for_the_full_period_while_the_other_is_not(
        flat, active):
    from core.levels import SilenceAlarm
    events, callback = collector()
    alarm = SilenceAlarm(1000.0, callback, flat_after=300.0, threshold=0.25)
    alarm.observe(active, 1290.0, 0.5)
    alarm.tick(1299.9921875)
    assert events == []
    alarm.tick(1300.0)
    alarm.tick(1400.0)
    assert events == [("silent", flat, 1300.0)]


def test_alarm_stays_quiet_when_both_tracks_are_flat():
    from core.levels import SilenceAlarm
    events, callback = collector()
    alarm = SilenceAlarm(0.0, callback, flat_after=300.0, threshold=0.25)
    alarm.tick(300.0)
    alarm.tick(600.0)
    assert events == []


def test_alarm_recovery_is_reported_by_tick_and_the_alarm_rearms_afterwards():
    from core.levels import SilenceAlarm
    events, callback = collector()
    alarm = SilenceAlarm(0.0, callback, flat_after=300.0, threshold=0.25)
    alarm.observe("table", 290.0, 0.5)
    alarm.tick(300.0)
    before = list(events)
    alarm.observe("mic", 350.0, 0.25)
    assert events == before
    alarm.tick(351.0)
    alarm.observe("table", 640.0, 0.5)
    alarm.tick(650.0)
    assert events == [("silent", "mic", 300.0), ("recovered", "mic", 351.0),
                      ("silent", "mic", 650.0)]


def test_alarm_ignores_quiet_observations_and_never_moves_a_tracks_last_activity_backwards():
    from core.levels import SilenceAlarm
    events, callback = collector()
    alarm = SilenceAlarm(0.0, callback, flat_after=300.0, threshold=0.25)
    alarm.observe("mic", 200.0, 0.5)
    alarm.observe("table", 250.0, 0.5)
    alarm.observe("table", 10.0, 0.5)
    alarm.observe("mic", 299.0, 0.2)
    alarm.tick(500.0)
    assert events == [("silent", "mic", 500.0)]


def test_alarm_defaults_use_the_signal_rms_threshold_and_a_five_minute_flat_period():
    from core import levels
    events, callback = collector()
    alarm = levels.SilenceAlarm(0.0, callback)
    alarm.observe("table", 10.0, levels.SIGNAL_RMS)
    alarm.tick(299.9921875)
    assert events == []
    alarm.tick(300.0)
    assert events == [("silent", "mic", 300.0)]


def test_a_raising_alarm_callback_never_escapes_tick_drops_a_later_event_or_rolls_back_state():
    from core.levels import SilenceAlarm
    calls = []

    def on_event(kind, track, now):
        calls.append((kind, track, now))
        raise RuntimeError("callback bug")

    alarm = SilenceAlarm(0.0, on_event, threshold=0.25)
    alarm.observe("table", 290.0, 0.5)
    alarm.tick(300.0)
    alarm.observe("mic", 350.0, 0.5)
    alarm.tick(590.0)
    assert calls == [("silent", "mic", 300.0), ("recovered", "mic", 590.0),
                     ("silent", "table", 590.0)]
    alarm.tick(591.0)
    assert len(calls) == 3
    alarm.observe("table", 600.0, 0.5)
    alarm.tick(601.0)
    assert calls[3:] == [("recovered", "table", 601.0)]


def test_level_tap_stamps_each_blocks_peak_with_the_clock_when_it_arrived_and_counts_channels(clock):
    from core.levels import LevelTap
    tap = LevelTap(clock)
    assert tap.latest() == {"mic": None, "table": None}

    clock.now = 5.0
    tap.push("mic", np.array([16384, -8192], np.int16).tobytes())
    clock.now = 9.0
    assert tap.latest() == {"mic": (0.5, 5.0), "table": None}

    tap.channels = {"table": 2}
    tap.push("table", np.array([16384, 0], np.int16).tobytes())
    assert tap.latest()["table"] == (0.25, 9.0)

    with pytest.raises(ValueError):
        tap.push("x", b"\x00\x00")
