"""Finding and opening the microphone and the game-audio loopback through PyAudioWPatch."""
from dataclasses import dataclass

from core.session import TRACKS


class DeviceError(Exception):
    """A device problem the user can fix. `kind` names it; `device` is the device it concerns."""

    def __init__(self, kind, message, device=None):
        super().__init__(message)
        self.kind = kind
        self.device = device


@dataclass(frozen=True)
class DeviceList:
    """Names of the microphones and outputs the user can pick, and the Windows defaults (or None)."""
    mics: tuple
    outputs: tuple
    default_mic: str | None
    default_output: str | None


def _unique_names(devs):
    return tuple(dict.fromkeys(d["name"] for d in devs))


def list_devices(p, pyaudio):
    """The WASAPI microphones and outputs by name, in index order, with the Windows defaults."""
    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    devs = [d for d in (p.get_device_info_by_index(i) for i in range(p.get_device_count()))
            if d["hostApi"] == wasapi["index"] and not d.get("isLoopbackDevice")]

    def default_name(index):
        return p.get_device_info_by_index(index)["name"] if index >= 0 else None

    return DeviceList(
        _unique_names(d for d in devs if d["maxInputChannels"] > 0),
        _unique_names(d for d in devs if d["maxOutputChannels"] > 0),
        default_name(wasapi["defaultInputDevice"]), default_name(wasapi["defaultOutputDevice"]))


def enumerate_devices(pyaudio=None):
    """list_devices on a fresh audio host, which is always released again."""
    module = pyaudio
    if module is None:
        try:
            import pyaudiowpatch as module
        except ImportError as exc:
            raise DeviceError("audio_missing", "The audio library is not installed.") from exc
    try:
        p = module.PyAudio()
    except OSError as exc:
        raise DeviceError("open_failed", "Couldn't open the audio devices.") from exc
    try:
        return list_devices(p, module)
    finally:
        p.terminate()


def find_devices(p, pyaudio, mic_device="", speaker_device=""):
    """(mic_info, loopback_info) for the named devices, or the Windows defaults when a name is empty."""
    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    devs = [d for d in (p.get_device_info_by_index(i) for i in range(p.get_device_count()))
            if d["hostApi"] == wasapi["index"]]

    want_mic = mic_device.lower()
    if want_mic:
        mics = [d for d in devs if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice")
                and want_mic in d["name"].lower()]
        if not mics:
            raise DeviceError("no_mic", f"No microphone matching '{want_mic}'. Run with --list-devices.")
        mic = mics[0]
    else:
        if wasapi["defaultInputDevice"] < 0:
            raise DeviceError("no_mic", "No microphone found.")
        mic = p.get_device_info_by_index(wasapi["defaultInputDevice"])

    want_spk = speaker_device.lower()
    if want_spk:
        outs = [d for d in devs if d["maxOutputChannels"] > 0 and want_spk in d["name"].lower()]
        if not outs:
            raise DeviceError("no_output", f"No output device matching '{want_spk}'. Run with --list-devices.")
        speaker = outs[0]
    else:
        if wasapi["defaultOutputDevice"] < 0:
            raise DeviceError("no_output", "No speakers or headphones found.")
        speaker = p.get_device_info_by_index(wasapi["defaultOutputDevice"])

    loopback = None
    if speaker.get("isLoopbackDevice"):
        loopback = speaker
    else:
        for lb in p.get_loopback_device_info_generator():
            if speaker["name"] in lb["name"]:
                loopback = lb
                break
    if loopback is None:
        raise DeviceError("no_loopback", f"Couldn't find a loopback device for '{speaker['name']}'.",
                          device=speaker["name"])
    return mic, loopback


class PyAudioSource:
    """Opens the mic and loopback streams and hands every audio block to `push(track, data)`."""

    def __init__(self, mic_device="", speaker_device="", *, pyaudio=None):
        self.mic_device = mic_device
        self.speaker_device = speaker_device
        self._pyaudio = pyaudio
        self._p = None
        self._streams = []
        self._names = []

    def open(self, push):
        module = self._pyaudio
        if module is None:
            try:
                import pyaudiowpatch as module
            except ImportError as exc:
                raise DeviceError("audio_missing", "The audio library is not installed.") from exc
        try:
            self._p = module.PyAudio()
        except OSError as exc:
            raise DeviceError("open_failed", "Couldn't open the audio devices.") from exc
        try:
            mic_info, loop_info = find_devices(self._p, module, self.mic_device, self.speaker_device)
            devices = {}
            for track, info in zip(TRACKS, (mic_info, loop_info)):
                rate = int(info["defaultSampleRate"])
                channels = max(1, int(info["maxInputChannels"]))
                try:
                    stream = self._p.open(
                        format=module.paInt16, channels=channels, rate=rate, input=True,
                        input_device_index=info["index"], frames_per_buffer=1024,
                        stream_callback=_callback(track, push, module.paContinue), start=False)
                except OSError as exc:
                    raise DeviceError("open_failed", f"Couldn't open {info['name']}.",
                                      device=info["name"]) from exc
                self._streams.append(stream)
                self._names.append(info["name"])
                devices[track] = (info["name"], rate, channels)
        except Exception:
            self.close()
            raise
        return devices

    def start(self):
        for stream, name in zip(self._streams, self._names):
            try:
                stream.start_stream()
            except OSError as exc:
                raise DeviceError("open_failed", f"Couldn't start {name}.", device=name) from exc

    def close(self):
        """Stop and release everything; safe to call twice and never raises."""
        p, streams = self._p, self._streams
        self._p, self._streams, self._names = None, [], []
        for stream in streams:
            _quietly(stream.stop_stream)
            _quietly(stream.close)
        if p is not None:
            _quietly(p.terminate)


def _callback(track, push, keep_going):
    def callback(in_data, frame_count, time_info, status):
        push(track, in_data)
        return (None, keep_going)
    return callback


def _quietly(step):
    try:
        step()
    except Exception:
        pass  # closing must finish every step even when the device is already gone
