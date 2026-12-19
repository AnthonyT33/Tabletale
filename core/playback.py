"""Playing one short clip through the Windows default output with PyAudioWPatch, without any UI toolkit."""
from math import gcd

import numpy as np


class ClipPlayer:
    """Plays one clip at a time. `pyaudio` is the PortAudio module and `read(path)` returns `(samples, rate)`;
    both default to the real libraries, loaded on first use."""

    def __init__(self, *, pyaudio=None, read=None):
        self._module = pyaudio
        self._read = read
        self._p = None
        self._stream = None

    def play(self, path):
        """Start the clip, replacing any current one. False, with nothing left open, when it cannot play."""
        self.stop()
        try:
            return self._start(path)
        except Exception:
            self.close()
            return False

    def stop(self):
        """Stop and close the current stream; safe when nothing plays and never raises."""
        stream, self._stream = self._stream, None
        if stream is not None:
            _quietly(stream.stop_stream)
            _quietly(stream.close)

    def playing(self):
        """True until the clip has been delivered in full or stopped."""
        if self._stream is None:
            return False
        try:
            return bool(self._stream.is_active())
        except Exception:
            return False

    def close(self):
        """Stop, then release the audio host; a later `play` opens a new one."""
        self.stop()
        p, self._p = self._p, None
        if p is not None:
            _quietly(p.terminate)

    def _start(self, path):
        samples, rate = self._decode(path)
        if len(samples) == 0:
            return True
        module = self._pyaudio_module()
        if self._p is None:
            self._p = module.PyAudio()
        wasapi = self._p.get_host_api_info_by_type(module.paWASAPI)
        if wasapi["defaultOutputDevice"] < 0:
            self.close()
            return False
        info = self._p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        device_rate, channels = int(info["defaultSampleRate"]), max(1, int(info["maxOutputChannels"]))
        data = _to_device(samples, rate, device_rate, channels)
        self._stream = self._p.open(
            format=module.paFloat32, channels=channels, rate=device_rate, output=True,
            output_device_index=info["index"], stream_callback=_feeder(
                data, channels * 4, module.paContinue, module.paComplete), start=False)
        self._stream.start_stream()
        return True

    def _decode(self, path):
        read = self._read
        if read is None:
            import soundfile
            read = _soundfile_reader(soundfile)
        samples, rate = read(path)
        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim == 2:
            samples = samples.mean(axis=1)
        return samples, int(rate)

    def _pyaudio_module(self):
        if self._module is None:
            import pyaudiowpatch
            self._module = pyaudiowpatch
        return self._module


def _soundfile_reader(soundfile):
    def read(path):
        return soundfile.read(str(path), dtype="float32", always_2d=False)
    return read


def _to_device(mono, rate, device_rate, channels):
    """Mono float samples at `rate` as interleaved float32 bytes at `device_rate`, the same in every channel."""
    if rate != device_rate:
        from scipy.signal import resample_poly
        g = gcd(rate, device_rate)
        mono = resample_poly(mono, device_rate // g, rate // g)
    mono = np.clip(mono, -1.0, 1.0).astype(np.float32)
    return np.repeat(mono[:, None], channels, axis=1).tobytes()


def _feeder(data, frame_bytes, keep_going, complete):
    """A stream callback that hands out `data` a block at a time and says when it has all been given."""
    position = 0

    def callback(in_data, frame_count, time_info, status):
        nonlocal position
        block = data[position:position + frame_count * frame_bytes]
        position += len(block)
        return (block, complete if position >= len(data) else keep_going)
    return callback


def _quietly(step):
    try:
        step()
    except Exception:
        pass  # closing must finish every step even when the device is already gone
