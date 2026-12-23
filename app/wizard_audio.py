"""The wizard's audio page, with no Qt: the device listing, the choices and the live sound test."""
from app.messages import MESSAGES
from app.viewmodel import METER_HOLD, meter_level
from app.wizard_errors import Attempt
from core.devices import DeviceError, DeviceList
from core.levels import LevelTap
from core.session import TRACKS
from core.settings import load_settings
from core.wizard import save_audio_devices

STALL_AFTER = 3.0  # seconds without a microphone block before the test is stopped; provisional


def _notice_for(exc):
    """The message key and its fields for a sound test that could not start."""
    if isinstance(exc, DeviceError):
        if exc.kind in ("no_mic", "no_output"):
            return f"audio_{exc.kind}", {}
        if exc.kind == "no_loopback":
            return "audio_no_loopback", {"device": exc.device}
        if exc.kind == "open_failed":
            if exc.device:
                return "audio_open_failed", {"device": exc.device}
            return "audio_open_failed_any", {}
    return "audio_test_failed", {}


def _options(names, default):
    label = MESSAGES["audio_default"].format(device=default) if default else MESSAGES["audio_default_plain"]
    return (label, *names)


class AudioPage:
    def __init__(self, deps, settings_dir, on_error):
        self._deps = deps
        self._settings_dir = settings_dir
        self._on_error = on_error
        self._requested = False
        self._listed = False
        self._names = {"mic": (), "output": ()}
        self._options = {"mic": (), "output": ()}
        self._index = {"mic": 0, "output": 0}
        self._notice = ""
        self._source = None
        self._tap = None
        self._started = None
        self._opened = {}

    def enter(self, submit):
        if not self._requested:
            self._requested = True
            submit(lambda: self._deps.list_devices())

    def devices_done(self, result, attempt):
        if isinstance(result, DeviceList):
            self._names = {"mic": result.mics, "output": result.outputs}
            self._options = {"mic": _options(result.mics, result.default_mic),
                             "output": _options(result.outputs, result.default_output)}
            saved = load_settings(self._settings_dir)
            for kind, key in (("mic", "mic_device"), ("output", "speaker_device")):
                names = self._names[kind]
                self._index[kind] = names.index(saved[key]) + 1 if saved[key] in names else 0
            missing = [MESSAGES[key] for key, names in
                       (("audio_no_mic", result.mics), ("audio_no_output", result.outputs))
                       if not names]
            self._notice = " ".join(missing)
        else:
            plain = (MESSAGES["audio_default_plain"],)
            self._options = {"mic": plain, "output": plain}
            self._notice = MESSAGES["audio_list_failed"]
            attempt.report("audio_list_failed")
        self._listed = True

    def _choose(self, kind, i, active):
        if not (active and self._listed):
            return
        if not 0 <= i < len(self._options[kind]):
            raise ValueError(f"no {kind} option {i}")
        self.stop_test()
        self._index[kind] = i

    def choose_mic(self, i, active):
        self._choose("mic", i, active)

    def choose_output(self, i, active):
        self._choose("output", i, active)

    def _value(self, kind):
        i = self._index[kind]
        return self._names[kind][i - 1] if i else ""

    def start_test(self, active):
        if not (active and self._listed) or self._source is not None:
            return
        self._notice = ""
        source = None
        try:
            source = self._deps.make_source(self._value("mic"), self._value("output"))
            tap = LevelTap(self._deps.clock)
            devices = source.open(tap.push)
            tap.channels = {track: info[2] for track, info in devices.items()}
            opened = {track: info[0] for track, info in devices.items()}
            source.start()
        except Exception as exc:
            if source is not None:
                source.close()
            key, fields = _notice_for(exc)
            self._notice = MESSAGES[key].format(**fields)
            attempt = Attempt(self._on_error)
            attempt.note(exc)
            attempt.report(key)
            return
        self._source, self._tap, self._opened = source, tap, opened
        self._started = self._deps.clock()

    def stop_test(self):
        source, self._source = self._source, None
        if source is not None:
            source.close()

    def save(self, on_failure):
        self.stop_test()
        return save_audio_devices(self._settings_dir, self._value("mic"), self._value("output"),
                                  on_failure=on_failure)

    def _stalled(self, now):
        mic = self._tap.latest()["mic"]
        return now - (mic[1] if mic else self._started) > STALL_AFTER

    def _meters(self, now):
        latest = self._tap.latest()
        return tuple(meter_level(latest[t][0]) if latest[t] and now - latest[t][1] <= METER_HOLD else 0.0
                     for t in TRACKS)

    def fields(self, page, locked):
        if page != "audio":
            return {}
        if self._source is not None and self._stalled(self._deps.clock()):
            self.stop_test()
            self._notice = MESSAGES["audio_lost"].format(device=self._opened["mic"])
            Attempt(self._on_error).report("audio_lost")
        testing = self._source is not None
        return dict(
            mic_options=self._options["mic"], output_options=self._options["output"],
            mic_index=self._index["mic"], output_index=self._index["output"],
            audio_enabled=self._listed and not locked, testing=testing,
            test_label="Stop test" if testing else "Test",
            meters=self._meters(self._deps.clock()) if testing else (0.0, 0.0),
            audio_line=MESSAGES["devices"].format(**self._opened) if testing else "",
            audio_notice=self._notice)
