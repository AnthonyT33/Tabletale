import string

import numpy as np
import pytest
from wizard_fakes import (SERVICE_USER, TOK, FakeAudioDeps, FakeStore, Held, build_wizard, dl,
                          settle)

import core.settings

SEEDED = {"mic_device": "Old USB Mic", "speaker_device": "Old Speakers"}
NEW_KEYS = {"audio_default": {"device"}, "audio_default_plain": set(), "audio_list_failed": set(),
            "audio_no_mic": set(), "audio_no_output": set(), "audio_no_loopback": {"device"},
            "audio_open_failed": {"device"}, "audio_open_failed_any": set(),
            "audio_test_failed": set(), "audio_lost": {"device"}}
AUDIO_PAGE = (
    "Check your microphone and headphones",
    "Choose your microphone and the speakers or headphones you hear Roll20 through, then press "
    "Test. Say something and play a sound, a video will do: both bars should move. Wear "
    "headphones while you play. With speakers, your microphone also picks up the other players, "
    "and the app treats everything on your microphone as you, the DM.")


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def pcm(*ints):
    return np.array(ints, np.int16).tobytes()


def audio_rig(tmp_path, listing=None, *, executor=None, clock=100.0, **kwargs):
    audio = FakeAudioDeps(listing)
    return build_wizard(tmp_path, "one", "audio", audio=audio, executor=executor, clock=clock,
                        **kwargs)


def listed(tmp_path, listing=None, **kwargs):
    rig = audio_rig(tmp_path, listing, **kwargs)
    settle(rig.vm)
    return rig


def saved(rig):
    return core.settings.load_settings(rig.settings_dir)


def files_under(folder):
    return {str(p): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def device_error(kind, device=None):
    from core.devices import DeviceError
    return DeviceError(kind, "x", device=device)


def test_entering_the_page_lists_the_devices_once_in_a_job_and_unlocks_the_dropdowns_when_it_is_done(
        tmp_path):
    held = Held()
    rig = audio_rig(tmp_path, executor=held)
    state = rig.vm.tick()
    assert state.step == "audio"
    assert len(held.queue) == 1
    assert state.busy is True
    assert (state.audio_enabled, state.next_enabled) == (False, False)
    assert (state.mic_options, state.output_options) == ((), ())
    assert state.meters == (0.0, 0.0)
    assert rig.audio.made == []

    held.run()
    state = rig.vm.tick()
    listing = dl()
    assert state.busy is False
    assert state.mic_options == ("Windows default: Mic Array (Realtek)", *listing.mics)
    assert state.output_options == ("Windows default: Speakers (Realtek)", *listing.outputs)
    assert (state.mic_index, state.output_index) == (0, 0)
    assert (state.audio_enabled, state.next_enabled) == (True, True)
    assert state.next_label == "Finish"
    assert state.testing is False
    assert state.audio_notice == ""
    assert held.queue == []


@pytest.mark.parametrize("seed, expected", [
    pytest.param({"mic_device": "Headset Mic", "speaker_device": "Headphones (USB)"}, (2, 2),
                 id="a-saved-names-are-preselected"),
    pytest.param(SEEDED, (0, 0), id="b-saved-names-no-longer-listed-fall-back-to-the-default"),
])
def test_the_saved_device_names_are_preselected_when_still_listed_else_the_windows_default(
        tmp_path, seed, expected):
    state = listed(tmp_path, seed=seed).vm.tick()
    assert (state.mic_index, state.output_index) == expected


@pytest.mark.parametrize("case", ["nothing", "no-mic", "no-output", "audio-missing", "runtime-error"])
def test_a_missing_device_or_failed_listing_shows_a_notice_but_next_still_saves_the_defaults_and_finishes(
        tmp_path, case):
    from core.devices import DeviceList
    full = dl()
    plain = msg("audio_default_plain")
    expected = {
        "nothing": (DeviceList((), (), None, None), (plain,), (plain,),
                    msg("audio_no_mic") + " " + msg("audio_no_output")),
        "no-mic": (DeviceList((), full.outputs, None, full.default_output), (plain,),
                   ("Windows default: Speakers (Realtek)", *full.outputs), msg("audio_no_mic")),
        "no-output": (DeviceList(full.mics, (), full.default_mic, None),
                      ("Windows default: Mic Array (Realtek)", *full.mics), (plain,),
                      msg("audio_no_output")),
        "audio-missing": (device_error("audio_missing"), (plain,), (plain,),
                          msg("audio_list_failed")),
        "runtime-error": (RuntimeError("boom"), (plain,), (plain,), msg("audio_list_failed")),
    }
    listing, mic_options, output_options, notice = expected[case]
    rig = listed(tmp_path, listing, seed=SEEDED)

    state = rig.vm.tick()
    assert (state.mic_options, state.output_options) == (mic_options, output_options)
    assert state.audio_notice == notice
    assert (state.audio_enabled, state.next_enabled) == (True, True)

    rig.vm.go_next()
    assert rig.vm.tick().finished is True
    assert (saved(rig)["mic_device"], saved(rig)["speaker_device"]) == ("", "")
    assert "audio" in saved(rig)["wizard_done"]


def test_a_test_shows_two_live_meters_that_fall_to_zero_after_the_hold_and_writes_no_file(tmp_path):
    from app.viewmodel import METER_HOLD, meter_level
    assert METER_HOLD == 0.5
    rig = listed(tmp_path)
    vm, clock = rig.vm, rig.clock
    vm.choose_mic(2)
    before = files_under(tmp_path)

    vm.start_test()
    source = rig.audio.sources[0]
    state = vm.tick()
    assert rig.audio.made == [("Headset Mic", "")]
    assert source.log == ["open", "start"]
    assert state.testing is True
    assert state.test_label == "Stop test"
    assert state.audio_line == msg("devices", mic="Headset Mic", table="Speakers [Loopback]")
    assert state.meters == (0.0, 0.0)
    assert (state.audio_enabled, state.next_enabled) == (True, True)

    clock.now = 100.25
    source.push("mic", pcm(16384))
    source.push("table", pcm(6554, 0))
    expected = (meter_level(0.5), meter_level(3277 / 32768))
    for now in (100.25, 100.75):
        clock.now = now
        assert vm.tick().meters == pytest.approx(expected, abs=1e-6), now
    clock.now = 100.875
    state = vm.tick()
    assert state.meters == (0.0, 0.0)
    assert state.testing is True

    vm.stop_test()
    state = vm.tick()
    assert source.log == ["open", "start", "close"]
    assert (state.testing, state.test_label) == (False, "Test")
    assert files_under(tmp_path) == before


@pytest.mark.parametrize("events", [
    pytest.param([(103.0, False, True), (103.125, False, False)], id="a-no-block-at-all"),
    pytest.param([(101.0, True, True), (104.0, False, True), (104.125, False, False)],
                 id="b-measured-from-the-last-mic-block"),
    pytest.param([(float(t), True, True) for t in range(101, 111)],
                 id="c-a-silent-game-track-never-stalls-the-test"),
])
def test_the_test_stops_with_a_lost_device_notice_only_when_the_mic_delivers_nothing_for_over_three_seconds(
        tmp_path, events):
    rig = listed(tmp_path)
    vm = rig.vm
    vm.start_test()
    source = rig.audio.sources[0]

    for now, mic_block, still_testing in events:
        rig.clock.now = now
        if mic_block:
            source.push("mic", pcm(16384))
        state = vm.tick()
        assert state.testing is still_testing, now
        if still_testing:
            assert state.meters[1] == 0.0
            assert state.audio_notice == ""

    if not events[-1][2]:
        assert source.log == ["open", "start", "close"]
        assert state.audio_notice == msg("audio_lost", device="Headset Mic")
        assert state.test_label == "Test"
        assert (state.audio_enabled, state.next_enabled) == (True, True)


@pytest.mark.parametrize("where, kind, device, key, notice_device", [
    pytest.param("open", "no_mic", None, "audio_no_mic", None, id="open-no-mic"),
    pytest.param("open", "no_output", None, "audio_no_output", None, id="open-no-output"),
    pytest.param("open", "no_loopback", "Speakers (Realtek)", "audio_no_loopback",
                 "Speakers (Realtek)", id="open-no-loopback"),
    pytest.param("open", "open_failed", "Headset Mic", "audio_open_failed", "Headset Mic",
                 id="open-failed-with-a-device"),
    pytest.param("open", "open_failed", None, "audio_open_failed_any", None,
                 id="open-failed-without-a-device"),
    pytest.param("open", "audio_missing", None, "audio_test_failed", None, id="open-audio-missing"),
    pytest.param("start", "open_failed", "Speakers [Loopback]", "audio_open_failed",
                 "Speakers [Loopback]", id="start-open-failed"),
    pytest.param("start", "RuntimeError", None, "audio_test_failed", None, id="start-runtime-error"),
    pytest.param("make", "RuntimeError", None, "audio_test_failed", None,
                 id="make-source-runtime-error"),
])
def test_a_failed_test_start_closes_the_source_once_shows_the_mapped_notice_and_can_be_retried(
        tmp_path, where, kind, device, key, notice_device):
    rig = listed(tmp_path)
    error = RuntimeError("boom") if kind == "RuntimeError" else device_error(kind, device)
    attribute = {"open": "open_error", "start": "start_error", "make": "make_error"}[where]
    setattr(rig.audio, attribute, error)
    expected = msg(key) if notice_device is None else msg(key, device=notice_device)

    rig.vm.start_test()
    state = rig.vm.tick()

    assert state.audio_notice == expected
    assert (state.testing, state.test_label) == (False, "Test")
    assert (state.audio_enabled, state.next_enabled) == (True, True)
    if where == "make":
        assert rig.audio.sources == []
    else:
        log = rig.audio.sources[0].log
        assert log.count("close") == 1 and log[-1] == "close"

    setattr(rig.audio, attribute, None)
    rig.vm.start_test()
    state = rig.vm.tick()
    assert state.audio_notice == ""
    assert state.testing is True


def second_run(tmp_path):
    from app.wizard_vm import PAGES
    done = [page for page in PAGES if page not in ("create_token", "audio")]
    audio = FakeAudioDeps()
    rig = build_wizard(tmp_path, "first_run", None, store=FakeStore({SERVICE_USER: TOK}),
                       seed={"wizard_done": done}, audio=audio, clock=100.0)
    assert rig.vm.tick().step == "create_token"
    rig.vm.go_next()
    assert rig.vm.tick().step == "audio"
    rig.vm.start_test()
    assert rig.vm.tick().testing is True
    return rig


@pytest.mark.parametrize("how", ["choose-output", "back", "next", "close"])
def test_a_running_test_stops_when_a_device_is_chosen_or_the_page_is_left_or_the_dialog_closes(
        tmp_path, how):
    rig = second_run(tmp_path)
    vm, audio = rig.vm, rig.audio

    if how == "choose-output":
        vm.choose_output(2)
        state = vm.tick()
        assert (audio.closes(), state.testing, state.output_index) == (1, False, 2)
        vm.start_test()
        assert audio.made[-1] == ("", "Headphones (USB)")
    elif how == "back":
        vm.go_back()
        state = vm.tick()
        assert (audio.closes(), state.step) == (1, "create_token")
        vm.choose_mic(2)
        vm.start_test()
        assert len(audio.made) == 1
        vm.go_next()
        state = vm.tick()
        assert (state.step, audio.list_calls) == ("audio", 1)
        assert (state.mic_index, state.testing) == (0, False)
    elif how == "next":
        vm.go_next()
        assert vm.tick().finished is True
        assert audio.closes() == 1
        assert "audio" in saved(rig)["wizard_done"]
    else:
        vm.close()
        assert (audio.closes(), vm.tick().testing) == (1, False)
        vm.close()
        assert audio.closes() == 1


@pytest.mark.parametrize("case", [
    pytest.param("a-named-choices", id="a-named-choices"),
    pytest.param("b-default-choices-overwrite-old-names", id="b-default-choices-overwrite-old-names"),
    pytest.param("c-save-fails", id="c-save-fails"),
    pytest.param("d-after-a-failed-test", id="d-after-a-failed-test"),
])
def test_next_saves_both_device_names_and_progress_whether_or_not_a_test_ran_or_worked(
        tmp_path, case):
    if case == "c-save-fails":
        blocker = tmp_path / "settings_is_a_file"
        blocker.write_text("not a folder", encoding="utf-8")
        rig = listed(tmp_path, settings_dir=blocker)
        rig.vm.go_next()
        state = rig.vm.tick()
        assert state.notice == msg("setup_save_failed", path=blocker)
        assert (state.step, state.finished, state.next_enabled) == ("audio", False, True)
        return

    rig = listed(tmp_path, seed=dict(SEEDED, wizard_done=["welcome"]))
    if case == "a-named-choices":
        rig.vm.choose_mic(2)
        rig.vm.choose_output(2)
        expected = ("Headset Mic", "Headphones (USB)")
    else:
        expected = ("", "")
    if case == "d-after-a-failed-test":
        rig.audio.open_error = device_error("no_mic")
        rig.vm.start_test()
        assert rig.vm.tick().audio_notice == msg("audio_no_mic")

    rig.vm.go_next()

    assert rig.vm.tick().finished is True
    settings = saved(rig)
    assert (settings["mic_device"], settings["speaker_device"]) == expected
    assert settings["wizard_done"] == ["welcome", "audio"]


def test_audio_controls_are_ignored_off_the_page_while_listing_and_after_finishing_and_reject_bad_indexes(
        tmp_path):
    off = build_wizard(tmp_path / "off", "all", None, audio=FakeAudioDeps())
    before = off.vm.tick()
    assert before.step == "welcome"
    off.vm.choose_mic(0)
    off.vm.start_test()
    off.vm.stop_test()
    assert off.vm.tick() == before
    assert off.audio.made == []

    held = Held()
    busy = audio_rig(tmp_path / "busy", executor=held)
    before = busy.vm.tick()
    busy.vm.choose_mic(0)
    busy.vm.start_test()
    assert busy.vm.tick() == before
    assert busy.audio.made == []

    rig = listed(tmp_path / "ready")
    vm = rig.vm
    options = len(vm.tick().mic_options)
    for call in (lambda: vm.choose_mic(-1), lambda: vm.choose_mic(options),
                 lambda: vm.choose_output(len(vm.tick().output_options))):
        with pytest.raises(ValueError):
            call()
    state = vm.tick()
    assert (state.mic_index, state.output_index) == (0, 0)
    vm.choose_mic(options - 1)
    assert vm.tick().mic_index == options - 1

    vm.start_test()
    vm.start_test()
    assert len(rig.audio.made) == 1
    vm.stop_test()
    vm.stop_test()
    assert rig.audio.closes() == 1

    vm.go_next()
    assert vm.tick().finished is True
    vm.start_test()
    assert len(rig.audio.made) == 1


def test_the_audio_messages_format_with_exactly_their_placeholders_and_the_page_covers_the_tip_and_names_no_assistant():
    from app.messages import MESSAGES, WIZARD_PAGES
    from app.wizard_vm import PAGES
    texts = list(MESSAGES.values())
    for key, fields in NEW_KEYS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == fields, key
        rendered = text.format(**{name: "x" for name in fields})
        assert rendered.strip() and "{" not in rendered and "}" not in rendered, key
    assert len(PAGES) == 10
    for page in PAGES:
        title, body = WIZARD_PAGES[page]
        assert title.strip() and body.strip(), page
        texts += [title, body]
    assert WIZARD_PAGES["audio"] == AUDIO_PAGE
    assert not [t for t in texts if "claude" in t.casefold()]
