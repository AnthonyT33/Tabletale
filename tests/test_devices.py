import sys

import pytest

WASAPI = 0
OTHER_HOST = 1


def dev(index, name, host=WASAPI, inputs=0, outputs=0, loopback=False, rate=48000.0):
    info = {"index": index, "name": name, "hostApi": host, "maxInputChannels": inputs,
            "maxOutputChannels": outputs, "defaultSampleRate": rate}
    if loopback:
        info["isLoopbackDevice"] = True
    return info


class FakeStream:
    def __init__(self, label, log):
        self.label = label
        self.log = log

    def start_stream(self):
        self.log.append((self.label, "start_stream"))

    def stop_stream(self):
        self.log.append((self.label, "stop_stream"))

    def close(self):
        self.log.append((self.label, "close"))


class FakeAudio:
    """Stands in for both the pyaudio module and the PyAudio instance it builds."""
    paWASAPI = 13
    paInt16 = 8
    paContinue = 0

    def __init__(self, devices, default_in, default_out, loopbacks=(), fail_open_number=None):
        self.devices = devices
        self.default_in = default_in
        self.default_out = default_out
        self.loopbacks = loopbacks
        self.fail_open_number = fail_open_number
        self.open_calls = []
        self.streams = {}
        self.log = []
        self.terminated = 0

    def PyAudio(self):
        return self

    def get_host_api_info_by_type(self, host_type):
        assert host_type == self.paWASAPI
        return {"index": WASAPI, "defaultInputDevice": self.default_in,
                "defaultOutputDevice": self.default_out}

    def get_device_count(self):
        return len(self.devices)

    def get_device_info_by_index(self, index):
        if not 0 <= index < len(self.devices):
            raise OSError(f"Invalid device index {index}")
        return self.devices[index]

    def get_loopback_device_info_generator(self):
        if self.loopbacks is None:
            raise AssertionError("the loopback generator must not be consulted")
        yield from self.loopbacks

    def open(self, **kwargs):
        self.open_calls.append(kwargs)
        number = len(self.open_calls)
        if number == self.fail_open_number:
            raise OSError("device busy")
        label = "mic" if number == 1 else "table"
        stream = FakeStream(label, self.log)
        self.streams[label] = stream
        return stream

    def terminate(self):
        self.terminated += 1
        self.log.append(("p", "terminate"))


def find(audio, **kwargs):
    from core.devices import find_devices
    return find_devices(audio, audio, **kwargs)


def case_defaults():
    audio = FakeAudio(
        [dev(0, "Filler"), dev(1, "Headset Mic", inputs=1), dev(2, "Speakers (Realtek)", outputs=2)],
        1, 2, [dev(10, "Speakers (Realtek) [Loopback]", inputs=2, loopback=True)])
    return audio, {}, (1, "Speakers (Realtek) [Loopback]")


def case_named_mic_must_be_wasapi_and_not_a_loopback_and_match_any_case():
    audio = FakeAudio(
        [dev(0, "Speakers (Realtek)", outputs=2), dev(1, "Mic Array", inputs=1), dev(2, "Filler"),
         dev(3, "Headset Mic", host=OTHER_HOST, inputs=1),
         dev(4, "Headset Mic [Loopback]", inputs=2, loopback=True),
         dev(5, "USB Headset Mic", inputs=1)],
        1, 0, [dev(10, "Speakers (Realtek) [Loopback]", inputs=2, loopback=True)])
    return audio, {"mic_device": "HEADSET"}, (5, "Speakers (Realtek) [Loopback]")


def case_named_speaker_beats_the_default_output():
    audio = FakeAudio(
        [dev(0, "Headphones (Other)", outputs=2), dev(1, "Headset Mic", inputs=1),
         dev(2, "Speakers (Realtek)", outputs=2)],
        1, 0, [dev(10, "Headphones (Other) [Loopback]", inputs=2, loopback=True),
               dev(11, "Speakers (Realtek) [Loopback]", inputs=2, loopback=True)])
    return audio, {"speaker_device": "realtek"}, (1, "Speakers (Realtek) [Loopback]")


def case_default_output_that_is_already_a_loopback_is_used_without_the_generator():
    audio = FakeAudio(
        [dev(0, "Filler"), dev(1, "Headset Mic", inputs=1),
         dev(2, "Speakers [Loopback]", inputs=2, loopback=True)],
        1, 2, loopbacks=None)
    return audio, {}, (1, "Speakers [Loopback]")


@pytest.mark.parametrize("build", [
    case_defaults,
    case_named_mic_must_be_wasapi_and_not_a_loopback_and_match_any_case,
    case_named_speaker_beats_the_default_output,
    case_default_output_that_is_already_a_loopback_is_used_without_the_generator,
])
def test_find_devices_picks_the_microphone_and_loopback_the_old_recorder_picked(build):
    audio, kwargs, (mic_index, loopback_name) = build()
    mic, loopback = find(audio, **kwargs)
    assert (mic["index"], loopback["name"]) == (mic_index, loopback_name)


def stereo_realtek(**overrides):
    base = dict(devices=[dev(0, "Speakers (Realtek)", outputs=2), dev(1, "Headset Mic", inputs=1)],
                default_in=1, default_out=0,
                loopbacks=[dev(10, "Other [Loopback]", inputs=2, loopback=True)])
    base.update(overrides)
    return FakeAudio(**base)


@pytest.mark.parametrize("audio, kwargs, kind, text, device", [
    (stereo_realtek(), {"mic_device": "ZZZ"}, "no_mic",
     "No microphone matching 'zzz'. Run with --list-devices.", None),
    (stereo_realtek(), {"speaker_device": "ZZZ"}, "no_output",
     "No output device matching 'zzz'. Run with --list-devices.", None),
    (stereo_realtek(), {}, "no_loopback",
     "Couldn't find a loopback device for 'Speakers (Realtek)'.", "Speakers (Realtek)"),
    (stereo_realtek(default_in=-1), {}, "no_mic", "No microphone found.", None),
    (stereo_realtek(default_out=-1), {}, "no_output", "No speakers or headphones found.", None),
], ids=["named_mic_missing", "named_output_missing", "no_loopback", "no_default_mic",
        "no_default_output"])
def test_find_devices_raises_a_device_error_with_the_exact_kind_text_and_device(
        audio, kwargs, kind, text, device):
    from core.devices import DeviceError
    with pytest.raises(DeviceError) as caught:
        find(audio, **kwargs)
    assert caught.value.kind == kind
    assert str(caught.value) == text
    assert caught.value.device == device


def test_record_find_devices_still_exits_with_the_same_text_for_a_missing_named_microphone():
    import record
    from core.devices import DeviceError  # noqa: F401  (the wrapper's contract is built on it)
    audio = stereo_realtek()
    cfg = {"audio": {"mic_device": "ZZZ", "speaker_device": ""}}
    with pytest.raises(SystemExit) as caught:
        record.find_devices(audio, audio, cfg)
    assert caught.value.code == "No microphone matching 'zzz'. Run with --list-devices."


def usb_audio(**kwargs):
    return FakeAudio(
        [dev(0, "Filler"), dev(1, "Headset Mic", inputs=1, rate=48000.0),
         dev(2, "Speakers", outputs=2)],
        1, 2, [dev(10, "Speakers [Loopback]", inputs=2, loopback=True, rate=44100.0)], **kwargs)


def test_pyaudio_source_opens_unstarted_callback_streams_then_starts_and_closes_them_in_order():
    from core.devices import PyAudioSource
    audio = usb_audio()
    pushes = []
    source = PyAudioSource(pyaudio=audio)

    devices = source.open(lambda track, data: pushes.append((track, data)))

    assert devices == {"mic": ("Headset Mic", 48000, 1), "table": ("Speakers [Loopback]", 44100, 2)}
    callbacks = [call.pop("stream_callback") for call in audio.open_calls]
    assert audio.open_calls == [
        {"format": audio.paInt16, "channels": 1, "rate": 48000, "input": True, "input_device_index": 1,
         "frames_per_buffer": 1024, "start": False},
        {"format": audio.paInt16, "channels": 2, "rate": 44100, "input": True, "input_device_index": 10,
         "frames_per_buffer": 1024, "start": False},
    ]
    assert audio.log == []
    assert callbacks[0](b"xy", 1, {}, 0) == (None, audio.paContinue)
    assert callbacks[1](b"zz", 1, {"inputBufferAdcTime": 5.0}, 0) == (None, audio.paContinue)
    assert pushes == [("mic", b"xy"), ("table", b"zz")]

    source.start()
    assert audio.log == [("mic", "start_stream"), ("table", "start_stream")]

    audio.log.clear()
    source.close()
    for label in ("mic", "table"):
        assert audio.log.index((label, "stop_stream")) < audio.log.index((label, "close"))
    assert sorted(audio.log, key=str) == sorted(
        [("mic", "stop_stream"), ("mic", "close"), ("table", "stop_stream"),
         ("table", "close"), ("p", "terminate")], key=str)
    assert audio.log[-1] == ("p", "terminate")
    audio.log.clear()
    source.close()
    assert audio.log == []


def test_pyaudio_source_failures_become_device_errors_and_leave_nothing_open(monkeypatch):
    from core.devices import DeviceError, PyAudioSource

    monkeypatch.setitem(sys.modules, "pyaudiowpatch", None)
    with pytest.raises(DeviceError) as missing:
        PyAudioSource().open(lambda track, data: None)
    assert missing.value.kind == "audio_missing"

    audio = usb_audio(fail_open_number=2)
    source = PyAudioSource(pyaudio=audio)
    with pytest.raises(DeviceError) as failed:
        source.open(lambda track, data: None)
    assert (failed.value.kind, failed.value.device) == ("open_failed", "Speakers [Loopback]")
    assert [e for e in audio.log if e[0] == "mic"] == [("mic", "stop_stream"), ("mic", "close")]
    assert audio.terminated == 1
    source.close()

    nothing = FakeAudio([dev(0, "Speakers", outputs=2)], -1, 0)
    with pytest.raises(DeviceError) as no_mic:
        PyAudioSource(pyaudio=nothing).open(lambda track, data: None)
    assert no_mic.value.kind == "no_mic"
    assert nothing.terminated == 1
    assert nothing.open_calls == []


class RefusingStream(FakeStream):
    def start_stream(self):
        raise OSError("device busy")


class TableRefusesToStart(FakeAudio):
    def open(self, **kwargs):
        stream = super().open(**kwargs)
        if len(self.open_calls) == 2:
            stream = RefusingStream("table", self.log)
            self.streams["table"] = stream
        return stream


class AudioHostUnavailable(FakeAudio):
    def PyAudio(self):
        self.error = OSError("host api unavailable")
        raise self.error


def test_an_os_error_from_creating_the_audio_host_becomes_an_open_failed_device_error_without_a_device():
    from core.devices import DeviceError, PyAudioSource
    audio = AudioHostUnavailable([], -1, -1)

    with pytest.raises(DeviceError) as caught:
        PyAudioSource(pyaudio=audio).open(lambda track, data: None)

    assert caught.value.kind == "open_failed"
    assert caught.value.device is None
    assert caught.value.__cause__ is audio.error
    assert audio.terminated == 0
    assert audio.open_calls == []


def test_an_os_error_from_starting_the_loopback_stream_names_that_device_and_close_still_releases_both():
    from core.devices import DeviceError, PyAudioSource
    audio = TableRefusesToStart(
        [dev(0, "Filler"), dev(1, "Headset Mic", inputs=1), dev(2, "Speakers", outputs=2)],
        1, 2, [dev(10, "Speakers [Loopback]", inputs=2, loopback=True)])
    source = PyAudioSource(pyaudio=audio)
    source.open(lambda track, data: None)

    with pytest.raises(DeviceError) as caught:
        source.start()

    assert caught.value.kind == "open_failed"
    assert caught.value.device == "Speakers [Loopback]"
    assert isinstance(caught.value.__cause__, OSError)
    assert audio.log == [("mic", "start_stream")]

    source.close()

    for label in ("mic", "table"):
        assert audio.log.index((label, "stop_stream")) < audio.log.index((label, "close"))
    assert audio.log[-1] == ("p", "terminate")


def listing_audio(**kwargs):
    return FakeAudio(
        [dev(0, "Speakers (Realtek)", outputs=2),
         dev(1, "Mic Array (Realtek)", inputs=2),
         dev(2, "Line In (Other API)", host=OTHER_HOST, inputs=1),
         dev(3, "Headset Mic", inputs=1),
         dev(4, "Speakers (Realtek) [Loopback]", inputs=2, loopback=True),
         dev(5, "Headphones (USB)", outputs=2),
         dev(6, "Headset Mic", inputs=1),
         dev(7, "USB Headset", inputs=1, outputs=2),
         dev(8, "Headphones (USB)", outputs=2)],
        3, 5, **kwargs)


LISTED = (("Mic Array (Realtek)", "Headset Mic", "USB Headset"),
          ("Speakers (Realtek)", "Headphones (USB)", "USB Headset"),
          "Headset Mic", "Headphones (USB)")


def test_list_devices_names_wasapi_mics_and_outputs_once_each_in_index_order_with_the_windows_defaults():
    from core.devices import DeviceList, list_devices
    audio = listing_audio()

    found = list_devices(audio, audio)

    assert found == DeviceList(*LISTED)
    assert (found.mics, found.outputs) == LISTED[:2]

    nothing = FakeAudio([], -1, -1)
    assert list_devices(nothing, nothing) == DeviceList((), (), None, None)


def test_enumerate_devices_lists_then_releases_the_audio_host_exactly_once_even_when_listing_fails():
    from core.devices import DeviceList, enumerate_devices
    audio = listing_audio()
    assert enumerate_devices(audio) == DeviceList(*LISTED)
    assert audio.terminated == 1

    broken = FakeAudio(listing_audio().devices, 3, 9)
    with pytest.raises(OSError, match="Invalid device index 9"):
        enumerate_devices(broken)
    assert broken.terminated == 1


def test_enumerate_devices_turns_an_unavailable_host_or_missing_audio_library_into_device_errors(
        monkeypatch):
    from core.devices import DeviceError, enumerate_devices
    audio = AudioHostUnavailable([], -1, -1)
    with pytest.raises(DeviceError) as caught:
        enumerate_devices(audio)
    assert caught.value.kind == "open_failed"
    assert caught.value.device is None

    monkeypatch.setitem(sys.modules, "pyaudiowpatch", None)
    with pytest.raises(DeviceError) as missing:
        enumerate_devices()
    assert missing.value.kind == "audio_missing"
