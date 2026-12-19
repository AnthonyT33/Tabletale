"""A fake PortAudio module for the clip player: output streams that record their lifecycle and decode what the callback delivers."""
import numpy as np

SPEAKERS = 2
MIC = 1
FIRST_OUTPUT = 0


def device(index, name, outputs=0, inputs=0, rate=48000.0):
    return {"index": index, "name": name, "hostApi": 0, "maxInputChannels": inputs,
            "maxOutputChannels": outputs, "defaultSampleRate": rate}


def default_devices():
    return [device(FIRST_OUTPUT, "Headphones (Other)", outputs=1, rate=44100.0),
            device(MIC, "Headset Mic", inputs=1, rate=16000.0),
            device(SPEAKERS, "Speakers (Realtek)", outputs=2, rate=48000.0)]


class FakeStream:
    def __init__(self, host, number, kwargs):
        self.host = host
        self.number = number
        self.kwargs = kwargs
        self.active = False
        self.closed = False
        self.stop_error = None

    def start_stream(self):
        self.host.log.append(("start", self.number))
        if self.host.start_error is not None:
            raise self.host.start_error
        self.active = True

    def stop_stream(self):
        self.host.log.append(("stop", self.number))
        if self.stop_error is not None:
            raise self.stop_error
        self.active = False

    def close(self):
        self.host.log.append(("close", self.number))
        self.closed = True
        self.active = False

    def is_active(self):
        return self.active

    def is_stopped(self):
        return not self.active

    def pump(self, frames=1024):
        """Play the stream to its end the way PortAudio would, and return what it was given as (frames, channels) floats."""
        callback = self.kwargs["stream_callback"]
        decode = {self.host.paInt16: lambda raw: np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0,
                  self.host.paFloat32: lambda raw: np.frombuffer(raw, np.float32)}[self.kwargs["format"]]
        parts = []
        for _ in range(5000):
            data, flag = callback(None, frames, {}, 0)
            if data:
                parts.append(decode(bytes(data)))
            if flag != self.host.paContinue:
                self.active = False
                break
        else:
            raise AssertionError("the stream callback never said the clip was over")
        flat = np.concatenate(parts) if parts else np.zeros(0, np.float32)
        return flat.reshape(-1, self.kwargs["channels"])


class FakeHost:
    """Stands in for the pyaudio module and the PyAudio instance it builds."""
    paWASAPI = 13
    paInt16 = 8
    paFloat32 = 1
    paContinue = 0
    paComplete = 1
    paAbort = 2

    def __init__(self, devices=None, default_out=SPEAKERS):
        self.devices = default_devices() if devices is None else devices
        self.default_out = default_out
        self.instances = 0
        self.terminated = 0
        self.streams = []
        self.log = []
        self.pyaudio_error = None
        self.open_error = None
        self.start_error = None

    def PyAudio(self):
        self.instances += 1
        if self.pyaudio_error is not None:
            raise self.pyaudio_error
        return self

    def get_host_api_info_by_type(self, host_type):
        assert host_type == self.paWASAPI
        return {"index": 0, "defaultInputDevice": MIC, "defaultOutputDevice": self.default_out}

    def get_device_count(self):
        return len(self.devices)

    def get_device_info_by_index(self, index):
        if not 0 <= index < len(self.devices):
            raise OSError(f"Invalid device index {index}")
        return self.devices[index]

    def get_default_output_device_info(self):
        return self.get_device_info_by_index(self.default_out)

    def get_default_wasapi_device_info(self):
        return self.get_device_info_by_index(self.default_out)

    def open(self, **kwargs):
        if self.open_error is not None:
            raise self.open_error
        stream = FakeStream(self, len(self.streams) + 1, kwargs)
        self.streams.append(stream)
        self.log.append(("open", stream.number))
        return stream

    def terminate(self):
        self.terminated += 1
        self.log.append(("terminate", 0))

    def open_streams(self):
        return [s for s in self.streams if not s.closed]


def reader(samples, rate, seen=None):
    def read(path):
        if seen is not None:
            seen.append(path)
        return np.asarray(samples, dtype=np.float32), rate
    return read


def failing_reader(error):
    def read(path):
        raise error
    return read


def sine(count, rate, hz=440.0, amplitude=0.5):
    return (amplitude * np.sin(2 * np.pi * hz * np.arange(count) / rate)).astype(np.float32)
