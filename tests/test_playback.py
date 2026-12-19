import sys

import numpy as np
import pytest
from playback_fakes import SPEAKERS, FakeHost, failing_reader, reader, sine

CLIP = "speakers/SPEAKER_01.flac"


def player(host, read):
    from core.playback import ClipPlayer
    return ClipPlayer(pyaudio=host, read=read)


def mono_16k():
    return sine(1600, 16000), 16000


def mono_48k():
    return sine(2400, 48000), 48000


def stereo_16k():
    return np.stack([np.full(1600, 0.2), np.full(1600, 0.6)], axis=1), 16000


def check_resampled_sine(out):
    expected = np.interp(np.arange(4800) / 3.0, np.arange(1600), sine(1600, 16000))
    assert out.shape == (4800, 2)
    assert np.allclose(out[100:-100, 0], expected[100:-100], atol=0.05)


def check_same_samples(out):
    assert out.shape == (2400, 2)
    assert np.allclose(out[:, 0], sine(2400, 48000), atol=2e-4)


def check_mixed_down(out):
    assert out.shape == (4800, 2)
    assert np.allclose(out[500:-500], 0.4, atol=0.02)


@pytest.mark.parametrize("clip, check", [
    pytest.param(mono_16k, check_resampled_sine, id="a-mono-16k-is-resampled-to-the-device-rate"),
    pytest.param(mono_48k, check_same_samples, id="b-a-clip-at-the-device-rate-is-not-resampled"),
    pytest.param(stereo_16k, check_mixed_down, id="c-stereo-is-mixed-to-the-average-of-both-channels"),
])
def test_a_clip_plays_on_the_default_output_at_its_rate_and_channels_with_the_same_sound_in_every_channel(
        clip, check):
    host = FakeHost()
    samples, rate = clip()
    p = player(host, reader(samples, rate))

    assert p.play(CLIP) is True

    assert p.playing() is True
    [stream] = host.open_streams()
    assert stream.kwargs["output_device_index"] == SPEAKERS
    assert stream.kwargs["rate"] == 48000
    assert stream.kwargs["channels"] == 2
    assert stream.kwargs.get("output") is True
    out = stream.pump()
    assert np.array_equal(out[:, 0], out[:, 1])
    check(out)


def test_playing_another_clip_stops_and_closes_the_first_stream_before_the_next_one_starts():
    host = FakeHost()
    p = player(host, reader(*mono_16k()))
    assert p.play("a.flac") is True

    assert p.play("b.flac") is True

    first_done = max(host.log.index(("stop", 1)), host.log.index(("close", 1)))
    assert first_done < host.log.index(("start", 2))
    assert [s.number for s in host.open_streams()] == [2]
    assert p.playing() is True


def stop_while_playing(host, p):
    p.stop()
    assert p.playing() is False
    assert ("stop", 1) in host.log and ("close", 1) in host.log


def stop_with_nothing_playing(host, p):
    p.stop()
    assert p.playing() is False
    assert host.streams == []


def stop_when_stop_stream_raises(host, p):
    host.streams[0].stop_error = OSError("device gone")
    p.stop()
    assert p.playing() is False
    assert host.streams[0].closed is True


def clip_ended_then_next_play(host, p):
    host.streams[0].active = False
    assert p.playing() is False
    assert host.streams[0].closed is False
    assert p.play("again.flac") is True
    assert host.streams[0].closed is True


def clip_ended_then_stop(host, p):
    host.streams[0].active = False
    assert p.playing() is False
    p.stop()
    assert host.streams[0].closed is True


def clip_ended_then_close(host, p):
    host.streams[0].active = False
    assert p.playing() is False
    p.close()
    assert host.streams[0].closed is True


@pytest.mark.parametrize("start_playing, check", [
    pytest.param(True, stop_while_playing, id="a-stop-while-playing"),
    pytest.param(False, stop_with_nothing_playing, id="b-stop-with-nothing-playing"),
    pytest.param(True, stop_when_stop_stream_raises, id="c-stop-stream-failing-still-closes"),
    pytest.param(True, clip_ended_then_next_play, id="d-ended-clip-is-closed-by-the-next-play"),
    pytest.param(True, clip_ended_then_stop, id="d-ended-clip-is-closed-by-stop"),
    pytest.param(True, clip_ended_then_close, id="d-ended-clip-is-closed-by-close"),
])
def test_stop_is_safe_always_releases_the_stream_and_a_clip_that_ran_out_is_no_longer_playing(
        start_playing, check):
    host = FakeHost()
    p = player(host, reader(*mono_16k()))
    if start_playing:
        assert p.play(CLIP) is True

    check(host, p)


def no_library(host, monkeypatch):
    monkeypatch.setitem(sys.modules, "pyaudiowpatch", None)


def host_fails(host, monkeypatch):
    host.pyaudio_error = OSError("no audio service")


def no_default_output(host, monkeypatch):
    host.default_out = -1


def open_fails(host, monkeypatch):
    host.open_error = OSError("device busy")


def start_fails(host, monkeypatch):
    host.start_error = OSError("device lost")


def untouched(host, monkeypatch):
    pass


@pytest.mark.parametrize("setup, read, opened", [
    pytest.param(no_library, None, 0, id="pyaudio-library-missing"),
    pytest.param(host_fails, None, 0, id="audio-host-fails"),
    pytest.param(no_default_output, None, 0, id="no-default-output"),
    pytest.param(open_fails, None, 0, id="open-fails"),
    pytest.param(start_fails, None, 1, id="start-fails"),
    pytest.param(untouched, failing_reader(RuntimeError("bad flac")), 0, id="read-raises-runtime-error"),
    pytest.param(untouched, failing_reader(FileNotFoundError("gone")), 0, id="read-raises-file-not-found"),
])
def test_a_clip_that_cannot_play_returns_false_raises_nothing_and_leaves_no_stream_open(
        monkeypatch, setup, read, opened):
    from core.playback import ClipPlayer
    host = FakeHost()
    setup(host, monkeypatch)
    read = read or reader(*mono_16k())
    p = ClipPlayer(read=read) if setup is no_library else ClipPlayer(pyaudio=host, read=read)

    assert p.play(CLIP) is False

    assert p.playing() is False
    assert len(host.streams) == opened
    assert host.open_streams() == []
    p.stop()
    p.close()


def test_no_audio_host_exists_until_the_first_play():
    host = FakeHost()
    p = player(host, reader(*mono_16k()))

    assert p.playing() is False
    p.stop()
    p.close()

    assert host.instances == 0


def test_close_releases_the_stream_and_the_host_twice_is_safe_and_a_later_play_opens_a_new_host():
    host = FakeHost()
    p = player(host, reader(*mono_16k()))
    assert p.play(CLIP) is True

    p.close()

    assert host.streams[0].closed is True
    assert host.terminated == 1
    assert p.playing() is False
    p.close()

    assert p.play(CLIP) is True
    assert host.instances == 2
    assert [s.number for s in host.open_streams()] == [2]
    assert p.playing() is True


def test_a_clip_with_no_frames_counts_as_played_and_is_over_at_once_without_opening_a_stream():
    host = FakeHost()
    p = player(host, reader(np.zeros(0, np.float32), 16000))

    assert p.play(CLIP) is True

    assert p.playing() is False
    assert host.streams == []


def test_the_real_clip_format_is_decoded_and_a_missing_file_is_a_failed_play(tmp_path):
    soundfile = pytest.importorskip("soundfile")
    clip = tmp_path / "SPEAKER_01.flac"
    soundfile.write(str(clip), sine(1600, 16000), 16000, subtype="PCM_16")
    host = FakeHost()
    from core.playback import ClipPlayer
    p = ClipPlayer(pyaudio=host)

    assert p.play(clip) is True

    out = host.open_streams()[0].pump()
    assert out.shape == (4800, 2)
    assert np.abs(out).max() == pytest.approx(0.5, abs=0.06)
    assert p.play(tmp_path / "missing.flac") is False
    assert p.playing() is False
    assert host.open_streams() == []


def default_output_comes_back(host):
    host.default_out = SPEAKERS


def open_error_clears(host):
    host.default_out = SPEAKERS
    host.open_error = None


@pytest.mark.parametrize("fail, recover", [
    pytest.param(no_default_output, default_output_comes_back, id="no-default-output-then-one-appears"),
    pytest.param(open_fails, open_error_clears, id="stream-open-fails-then-the-device-works"),
])
def test_a_play_after_a_failed_play_returns_true_on_a_new_audio_host(monkeypatch, fail, recover):
    host = FakeHost()
    fail(host, monkeypatch)
    p = player(host, reader(*mono_16k()))
    assert p.play(CLIP) is False
    assert host.instances == 1

    recover(host)

    assert p.play(CLIP) is True
    assert host.instances == 2
    assert p.playing() is True
    [stream] = host.open_streams()
    assert stream.kwargs["output_device_index"] == SPEAKERS
