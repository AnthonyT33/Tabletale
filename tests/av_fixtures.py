"""Media files written by PyAV itself, so no binary fixture is committed, and a spectrum helper to read them back."""
from collections import namedtuple
from fractions import Fraction

import numpy as np

AudioTrack = namedtuple("AudioTrack", "codec rate hz seconds amplitude")


def track(codec, rate, hz, seconds, amplitude=0.5):
    return AudioTrack(codec, rate, hz, seconds, amplitude)


def sine_wave(rate, hz, seconds, amplitude):
    return (amplitude * np.sin(2 * np.pi * hz * np.arange(int(rate * seconds)) / rate)).astype(np.float32)


def _encoded_audio(av, output, spec):
    stream = output.add_stream(spec.codec, rate=spec.rate)
    stream.layout = "mono"
    if spec.codec == "wmav2":
        stream.bit_rate = 128000
    frame = av.AudioFrame.from_ndarray(sine_wave(spec.rate, spec.hz, spec.seconds, spec.amplitude).reshape(1, -1),
                                       format="flt", layout="mono")
    frame.sample_rate = spec.rate
    frame.pts = 0
    frame.time_base = Fraction(1, spec.rate)
    packets = list(stream.encode(frame)) + list(stream.encode(None))
    return packets


def _encoded_video(av, output, seconds, fps=10):
    stream = output.add_stream("mpeg4", rate=fps)
    stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
    packets = []
    for number in range(int(seconds * fps)):
        frame = av.VideoFrame.from_ndarray(np.zeros((48, 64, 3), np.uint8), format="rgb24")
        frame.pts = number
        packets += stream.encode(frame)
    return packets + list(stream.encode(None))


def write_media(path, audio=(), video_seconds=None, container=None):
    """Write `path` holding one stream per `track(...)` in `audio`, plus mpeg4 video when `video_seconds` is set."""
    import av
    output = av.open(str(path), "w", format=container)
    packets = []
    for spec in audio:
        packets += _encoded_audio(av, output, spec)
    if video_seconds:
        packets += _encoded_video(av, output, video_seconds)
    packets.sort(key=lambda p: float((p.pts if p.pts is not None else 0) * p.time_base))
    for packet in packets:
        output.mux(packet)
    output.close()
    return path


def amp(samples, hz, rate=16000):
    """Amplitude of the `hz` component of `samples` (2 * |bin| / n, best of the bin nearest `hz` and its neighbours)."""
    spectrum = np.abs(np.fft.rfft(np.asarray(samples, np.float64)))
    centre = int(round(hz * len(samples) / rate))
    return 2 * float(spectrum[max(centre - 1, 0):centre + 2].max()) / len(samples)


def dominant_hz(samples, rate=16000):
    return int(np.argmax(np.abs(np.fft.rfft(samples)))) * rate / len(samples)
