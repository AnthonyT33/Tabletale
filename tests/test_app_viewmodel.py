import json

import pytest

DEVICES = {"mic": "Headset Mic", "table": "Speakers [Loopback]"}
IDLE_LEVELS = {"mic": None, "table": None}
PASSED = {"mic": "pass", "table": "pass"}


def poll(levels=None, preflight=PASSED, alarms=(), errors=()):
    from core.recording import Poll
    return Poll(dict(levels or IDLE_LEVELS), preflight, list(alarms), list(errors))


class FakeSession:
    def __init__(self, harness, campaign_dir, start_error=None):
        self.harness = harness
        self.campaign_dir = campaign_dir
        self.start_error = start_error
        self.stop_error = None
        self.stop_result = []
        self.run_start = 100.0
        self.devices = dict(DEVICES)
        self.state = "new"
        self.session_dir = None
        self.start_calls = 0
        self.start_kwargs = []
        self.stop_calls = 0
        self.poll_result = poll()

    def start(self, *args, **kwargs):
        assert not args, "the resume target is passed by keyword"
        assert set(kwargs) <= {"resume_dir"}, kwargs
        self.start_calls += 1
        self.start_kwargs.append(dict(kwargs))
        if self.start_error is not None:
            raise self.start_error
        resume_dir = kwargs.get("resume_dir")
        if resume_dir is None:
            self.session_dir = self.harness.next_fresh_dir(self.campaign_dir)
            self.session_dir.mkdir(parents=True)
        else:
            self.session_dir = resume_dir
        self.state = "recording"

    def stop(self):
        self.stop_calls += 1
        self.state = "stopped"
        if self.stop_error is not None:
            raise self.stop_error
        return list(self.stop_result)

    def poll(self, now):
        return self.poll_result

    def elapsed(self, now):
        return now - self.run_start


class Harness:
    def __init__(self, tmp_path, campaigns=("A",), start_errors=(), settings_is_file=False,
                 settings_raw=None, seed=None):
        from app.viewmodel import RecordingViewModel
        self.root = tmp_path / "root"
        self.root.mkdir()
        for name in campaigns:
            (self.root / name).mkdir()
        if seed is not None:
            seed(self.root)
        self.settings_dir = tmp_path / "settings"
        if settings_is_file:
            self.settings_dir.write_text("a file, not a folder")
        elif settings_raw is not None:
            self.settings_dir.mkdir()
            (self.settings_dir / "settings.json").write_text(settings_raw, encoding="utf-8")
        self.sessions = []
        self.dirs = []
        self.fresh_sessions = 0
        self.start_errors = list(start_errors)
        self.vm = RecordingViewModel(self.root, self.settings_dir, self.make)

    def make(self, campaign_dir):
        self.dirs.append(campaign_dir)
        session = FakeSession(self, campaign_dir,
                              self.start_errors.pop(0) if self.start_errors else None)
        self.sessions.append(session)
        return session

    def next_fresh_dir(self, campaign_dir):
        self.fresh_sessions += 1
        return campaign_dir / "sessions" / f"s{self.fresh_sessions}"

    @property
    def session(self):
        return self.sessions[-1]

    @property
    def starts(self):
        return sum(s.start_calls for s in self.sessions)


def started(tmp_path, now=100.0, **kwargs):
    harness = Harness(tmp_path, **kwargs)
    harness.vm.request_start(now)
    return harness


@pytest.mark.parametrize("settings_raw, settings_is_file", [
    pytest.param(None, False, id="settings_absent"),
    pytest.param('{"hide_consent_reminder": false}', False, id="legacy_key_false"),
    pytest.param('{"hide_consent_reminder": true}', False, id="legacy_key_true"),
    pytest.param('{"hide_consent_reminder": "yes", "live_transcript": true}', False,
                 id="legacy_key_not_a_bool"),
    pytest.param(None, True, id="settings_path_is_a_regular_file"),
])
def test_start_records_at_once_whatever_the_settings_hold_and_leaves_them_untouched(
        tmp_path, settings_raw, settings_is_file):
    h = Harness(tmp_path, settings_raw=settings_raw, settings_is_file=settings_is_file)
    settings_path = h.settings_dir
    target = settings_path / "settings.json" if settings_raw is not None else settings_path
    before = target.read_bytes() if target.is_file() else None

    h.vm.request_start(0.0)

    state = h.vm.tick(0.0)
    assert (h.starts, len(h.sessions), h.session.start_kwargs) == (1, 1, [{}])
    assert (state.mode, state.modal, state.start_label, state.start_enabled) == (
        "recording", None, "Stop recording", True)
    if before is None:
        assert not settings_path.exists()
    else:
        assert target.read_bytes() == before


def test_start_and_stop_drive_the_session_and_the_state_shows_elapsed_meters_and_devices(tmp_path):
    from app.messages import MESSAGES
    from app.viewmodel import METER_HOLD
    h = Harness(tmp_path, campaigns=("A", "B"))
    vm = h.vm

    idle = vm.tick(0.0)
    assert (idle.mode, idle.start_label, idle.campaign_enabled, idle.elapsed, idle.meters,
            idle.devices) == ("idle", "Start recording", True, "", {"mic": 0.0, "table": 0.0}, "")
    assert idle.start_enabled is False
    vm.request_start(100.0)
    assert h.dirs == []
    vm.select_campaign("A")
    assert vm.tick(100.0).start_enabled is True
    vm.request_start(100.0)
    assert h.dirs == [h.root / "A"]
    assert h.session.start_calls == 1

    h.session.poll_result = poll({"mic": (1.0, 3825.9), "table": None})
    busy = vm.tick(3825.9)
    assert (busy.mode, busy.start_label, busy.campaign_enabled, busy.elapsed) == (
        "recording", "Stop recording", False, "1:02:05")
    assert busy.meters == {"mic": 1.0, "table": 0.0}
    assert busy.start_enabled is True
    assert busy.devices == MESSAGES["devices"].format(mic="Headset Mic", table="Speakers [Loopback]")
    assert vm.tick(36100.0).elapsed == "10:00:00"

    vm.select_campaign("B")
    vm.request_start(3900.0)
    assert vm.selected == "A"
    assert (h.dirs, h.starts) == ([h.root / "A"], 1)

    h.session.poll_result = poll({"mic": (0.5, 200.0), "table": None})
    assert vm.tick(200.0 + METER_HOLD).meters["mic"] > 0
    assert vm.tick(200.0078125 + METER_HOLD).meters["mic"] == 0.0

    vm.request_stop(4000.0)
    assert (h.session.stop_calls, vm.tick(4000.0).mode) == (1, "idle")
    vm.request_stop(4001.0)
    assert h.session.stop_calls == 1


@pytest.mark.parametrize("peak, level", [(1.0, 1.0), (10 ** -1.5, 0.5), (0.001, 0.0),
                                         (0.0001, 0.0), (0.0, 0.0)])
def test_meter_level_maps_peaks_onto_a_minus_60_to_0_dbfs_scale(peak, level):
    from app.viewmodel import meter_level
    assert meter_level(peak) == pytest.approx(level, rel=1e-9, abs=1e-12)


@pytest.mark.parametrize("preflight, expected", [
    ({"mic": "waiting", "table": "fail"}, ("check_waiting_mic", "check_fail_table")),
    ({"mic": "fail", "table": "waiting"}, ("check_fail_mic", "check_waiting_table")),
    ({"mic": "pass", "table": "pass"}, (None, None)),
    ("idle", (None, None)),
])
def test_preflight_statuses_become_one_check_line_per_track(tmp_path, preflight, expected):
    from app.messages import MESSAGES
    if preflight == "idle":
        h = Harness(tmp_path)
    else:
        h = started(tmp_path)
        h.session.poll_result = poll(preflight=preflight)
    checks = h.vm.tick(105.0).checks
    assert checks == {track: MESSAGES[key] if key else None
                      for track, key in zip(("mic", "table"), expected)}


def test_silence_banners_follow_alarm_events_in_track_order_and_the_beep_fires_once_per_silent(
        tmp_path):
    from app.messages import MESSAGES
    h = started(tmp_path)

    def step(alarms):
        h.session.poll_result = poll(alarms=alarms)
        state = h.vm.tick(200.0)
        return state.banners, state.play_alarm

    assert step([("silent", "table")]) == ([MESSAGES["silent_table"]], True)
    assert step([]) == ([MESSAGES["silent_table"]], False)
    assert step([("recovered", "table"), ("silent", "mic")]) == ([MESSAGES["silent_mic"]], True)
    assert step([("silent", "table")]) == (
        [MESSAGES["silent_mic"], MESSAGES["silent_table"]], True)
    h.vm.request_stop(210.0)
    assert h.vm.tick(211.0).banners == []


@pytest.mark.parametrize("failure", ["no_mic", "no_output", "no_loopback", "open_failed",
                                     "open_failed_any", "audio_missing", "folder_failed",
                                     "start_failed"])
def test_a_failed_start_shows_the_matching_plain_message_stays_idle_and_clears_on_the_next_start(
        tmp_path, failure):
    from app.messages import MESSAGES
    from core.devices import DeviceError
    errors = {
        "no_mic": DeviceError("no_mic", "x"),
        "no_output": DeviceError("no_output", "x"),
        "no_loopback": DeviceError("no_loopback", "x", device="Speakers"),
        "open_failed": DeviceError("open_failed", "x", device="Headset Mic"),
        "open_failed_any": DeviceError("open_failed", "x", device=None),
        "audio_missing": DeviceError("audio_missing", "x"),
        "folder_failed": OSError("no space"),
        "start_failed": RuntimeError("boom"),
    }
    devices = {"no_loopback": "Speakers", "open_failed": "Headset Mic"}
    h = Harness(tmp_path, start_errors=[errors[failure], None])

    h.vm.request_start(100.0)

    state = h.vm.tick(100.0)
    assert state.mode == "idle"
    assert state.banners == [MESSAGES[failure].format(device=devices.get(failure),
                                                      path=h.root / "A")]
    h.vm.request_start(101.0)
    assert h.vm.tick(101.0).banners == []
    assert h.vm.tick(101.0).mode == "recording"


def test_writer_failures_and_an_unfinished_stop_become_persistent_banners_naming_the_track(tmp_path):
    from app.messages import MESSAGES, TRACK_NAMES
    h = started(tmp_path)
    h.session.poll_result = poll(errors=[("disk_full", "table")])
    disk_full = MESSAGES["disk_full"].format(track=TRACK_NAMES["table"])
    first = h.vm.tick(110.0)
    assert (first.mode, disk_full in first.banners) == ("recording", True)
    h.session.poll_result = poll()
    assert disk_full in h.vm.tick(111.0).banners

    h.session.stop_result = [("writer", "mic")]
    h.vm.request_stop(120.0)
    assert MESSAGES["writer"].format(track=TRACK_NAMES["mic"]) in h.vm.tick(121.0).banners

    (tmp_path / "second").mkdir()
    unfinished = started(tmp_path / "second")
    unfinished.session.stop_error = OSError("disk gone")
    unfinished.vm.request_stop(120.0)
    after = unfinished.vm.tick(121.0)
    assert after.mode == "idle"
    assert MESSAGES["not_finished"] in after.banners


def test_closing_while_recording_asks_first_and_only_a_yes_stops_the_session_and_closes(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    assert h.vm.request_close(0.0) is True

    h.vm.request_start(100.0)
    assert h.vm.request_close(101.0) is False
    ask = h.vm.tick(101.0)
    assert (ask.modal, ask.modal_text) == ("close_confirm", MESSAGES["close_confirm"])

    assert h.vm.answer_close(False, 102.0) is False
    assert (h.session.stop_calls, h.vm.tick(102.0).modal, h.vm.tick(102.0).mode) == (
        0, None, "recording")

    assert h.vm.request_close(103.0) is False
    assert h.vm.answer_close(True, 104.0) is True
    assert h.session.stop_calls == 1


def write_session(campaign_dir, name, epoch, ended=False, **extra):
    folder = campaign_dir / "sessions" / name
    folder.mkdir(parents=True)
    data = {"session_start_epoch": epoch, "runs": [], "chunks": {"mic": [], "table": []},
            "ended": ended, **extra}
    (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def seed_unended_a_new(root):
    write_session(root / "A", "a_new", 2000.0, future_key=7)


def session_folder(h, campaign, name):
    return h.root / campaign / "sessions" / name


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def saved(folder):
    path = folder / "session_notes.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def notes_files(h):
    return sorted(h.root.rglob("session_notes.md"))


def offered(tmp_path, **kwargs):
    h = Harness(tmp_path, campaigns=("A", "B"), seed=seed_unended_a_new, **kwargs)
    h.vm.select_campaign("A")
    return h


@pytest.mark.parametrize("entry", ["construction", "select", "create"])
def test_the_resume_offer_names_the_crashed_session_whenever_its_campaign_becomes_selected(
        tmp_path, entry):
    from app.messages import MESSAGES
    if entry == "construction":
        h = Harness(tmp_path, campaigns=("A",), seed=seed_unended_a_new)
    else:
        h = Harness(tmp_path, campaigns=("A", "B"), seed=seed_unended_a_new)
        assert h.vm.tick(0.0).modal is None
        if entry == "select":
            h.vm.select_campaign("A")
        else:
            assert h.vm.create_campaign("a") is None

    state = h.vm.tick(0.0)

    assert h.vm.selected == "A"
    assert state.modal == "resume"
    assert state.modal_text == MESSAGES["resume"].format(session="a_new")
    assert state.start_enabled is False
    assert h.sessions == []


def seed_ended_latest_over_older_unended(root):
    write_session(root / "A", "a_old", 1000.0, ended=False)
    write_session(root / "A", "a_new", 2000.0, ended=True)


@pytest.mark.parametrize("seed, campaign", [
    (seed_unended_a_new, "B"),
    (seed_ended_latest_over_older_unended, "A"),
], ids=["a-campaign-with-no-sessions", "the-latest-session-ended-over-an-older-unended-one"])
def test_there_is_no_offer_for_a_campaign_without_sessions_or_whose_latest_session_ended(
        tmp_path, seed, campaign):
    h = Harness(tmp_path, campaigns=("A", "B"), seed=seed)

    h.vm.select_campaign(campaign)

    state = h.vm.tick(0.0)
    assert (h.vm.selected, state.modal, state.start_enabled) == (campaign, None, True)


def test_resume_goes_through_one_session_for_the_campaign_started_into_the_offered_folder_and_later_starts_are_fresh(
        tmp_path):
    h = offered(tmp_path)
    a_new = session_folder(h, "A", "a_new")

    h.vm.answer_resume("resume", 5.0)

    state = h.vm.tick(5.0)
    assert (state.mode, state.modal, state.start_label) == ("recording", None, "Stop recording")
    assert h.dirs == [h.root / "A"]
    assert [s.start_kwargs for s in h.sessions] == [[{"resume_dir": a_new}]]
    h.vm.request_stop(10.0)
    assert h.vm.tick(10.0).start_label == "Start recording"
    h.vm.request_start(11.0)
    assert h.dirs == [h.root / "A", h.root / "A"]
    assert h.sessions[1].start_kwargs == [{}]


def test_a_failed_resume_keeps_the_target_armed_so_pressing_start_again_continues_the_same_session(
        tmp_path):
    from app.messages import MESSAGES
    from core.devices import DeviceError
    h = offered(tmp_path, start_errors=[DeviceError("no_mic", "x"), None])
    a_new = session_folder(h, "A", "a_new")

    h.vm.answer_resume("resume", 5.0)

    state = h.vm.tick(5.0)
    assert state.banners == [MESSAGES["no_mic"].format(device=None, path=h.root / "A")]
    assert (state.mode, state.modal, state.start_label) == ("idle", None, "Resume recording")
    h.vm.request_start(6.0)
    assert h.vm.tick(6.0).mode == "recording"
    assert [s.start_kwargs for s in h.sessions] == [[{"resume_dir": a_new}],
                                                    [{"resume_dir": a_new}]]


def test_selecting_another_campaign_after_a_failed_resume_disarms_the_target(tmp_path):
    from core.devices import DeviceError
    h = offered(tmp_path, start_errors=[DeviceError("no_mic", "x"), None])
    h.vm.answer_resume("resume", 5.0)
    assert h.vm.tick(5.0).start_label == "Resume recording"

    h.vm.select_campaign("B")

    assert h.vm.tick(6.0).start_label == "Start recording"
    h.vm.request_start(7.0)
    assert h.dirs == [h.root / "A", h.root / "B"]
    assert h.sessions[1].start_kwargs == [{}]


def test_not_now_writes_and_arms_nothing_and_the_offer_returns_when_the_campaign_is_selected_again(
        tmp_path):
    from app.messages import MESSAGES
    h = offered(tmp_path)
    before = tree(h.root)

    h.vm.answer_resume("later", 5.0)

    state = h.vm.tick(5.0)
    assert (state.modal, state.mode, state.start_label, state.banners) == (
        None, "idle", "Start recording", [])
    assert tree(h.root) == before
    assert h.sessions == []
    h.vm.select_campaign("B")
    assert h.vm.tick(6.0).modal is None
    h.vm.select_campaign("A")
    again = h.vm.tick(7.0)
    assert (again.modal, again.modal_text) == ("resume", MESSAGES["resume"].format(session="a_new"))


def test_starting_after_not_now_is_a_fresh_session_with_no_resume_target(tmp_path):
    h = offered(tmp_path)

    h.vm.answer_resume("later", 5.0)
    h.vm.request_start(6.0)

    assert h.vm.tick(6.0).mode == "recording"
    assert [s.start_kwargs for s in h.sessions] == [[{}]]


def test_an_unknown_resume_answer_is_refused_and_changes_nothing(tmp_path):
    h = offered(tmp_path)
    before = tree(h.root)

    with pytest.raises(ValueError):
        h.vm.answer_resume("bogus", 5.0)

    assert (tree(h.root), h.sessions) == (before, [])


@pytest.mark.parametrize("first, second", [("later", "finish"), ("finish", "resume")],
                         ids=["finish-after-not-now", "resume-after-finish"])
def test_a_resume_answer_is_ignored_once_the_modal_is_closed(tmp_path, first, second):
    h = offered(tmp_path)
    h.vm.answer_resume(first, 5.0)
    before = tree(h.root)

    h.vm.answer_resume(second, 6.0)

    assert tree(h.root) == before
    assert h.sessions == []
    assert h.vm.tick(6.0).mode == "idle"


def test_finishing_is_ignored_once_a_resume_has_started_recording(tmp_path):
    h = offered(tmp_path)
    h.vm.answer_resume("resume", 5.0)
    before = tree(h.root)

    h.vm.answer_resume("finish", 6.0)

    state = h.vm.tick(6.0)
    assert tree(h.root) == before
    assert (state.mode, state.modal, len(h.sessions)) == ("recording", None, 1)


def test_finishing_marks_only_the_offered_session_even_if_another_campaign_is_selected_meanwhile(
        tmp_path):
    from app.messages import MESSAGES

    def seed(root):
        write_session(root / "A", "a_old", 1000.0, ended=True)
        write_session(root / "A", "a_new", 2000.0, future_key=7)
        write_session(root / "B", "b1", 1500.0)

    h = Harness(tmp_path, campaigns=("A", "B"), seed=seed)
    a_old, a_new = session_folder(h, "A", "a_old"), session_folder(h, "A", "a_new")
    b1 = session_folder(h, "B", "b1")
    old_bytes, new_bytes, b_bytes = (p / "manifest.json" for p in (a_old, a_new, b1))
    before = {p: p.read_bytes() for p in (old_bytes, new_bytes, b_bytes)}
    h.vm.select_campaign("A")
    assert h.vm.tick(1.0).modal == "resume"

    h.vm.select_campaign("B")
    h.vm.create_campaign("b")
    mid = h.vm.tick(2.0)
    assert (h.vm.selected, mid.modal) == ("A", "resume")
    assert mid.modal_text == MESSAGES["resume"].format(session="a_new")
    h.vm.answer_resume("finish", 3.0)

    done = h.vm.tick(3.0)
    assert h.vm.selected == "A"
    assert (done.modal, done.banners, h.sessions) == (None, [], [])
    assert json.loads(new_bytes.read_text(encoding="utf-8")) == {
        **json.loads(before[new_bytes]), "ended": True}
    assert json.loads(before[new_bytes])["ended"] is False
    assert old_bytes.read_bytes() == before[old_bytes]
    assert b_bytes.read_bytes() == before[b_bytes]
    h.vm.select_campaign("B")
    next_offer = h.vm.tick(4.0)
    assert next_offer.modal_text == MESSAGES["resume"].format(session="b1")
    assert b_bytes.read_bytes() == before[b_bytes]


@pytest.mark.parametrize("damage", ["deleted", "json_list"])
def test_a_finish_that_cannot_rewrite_the_manifest_shows_the_banner_and_closes_the_modal(
        tmp_path, damage):
    from app.messages import MESSAGES
    h = offered(tmp_path)
    manifest = session_folder(h, "A", "a_new") / "manifest.json"
    if damage == "deleted":
        manifest.unlink()
    else:
        manifest.write_text("[1]", encoding="utf-8")

    h.vm.answer_resume("finish", 5.0)

    state = h.vm.tick(5.0)
    assert state.modal is None
    assert state.banners == [MESSAGES["finish_failed"].format(session="a_new")]
    if damage == "deleted":
        assert not manifest.exists()
    else:
        assert manifest.read_text(encoding="utf-8") == "[1]"


class SaveSpy:
    def __init__(self, real):
        self.real = real
        self.calls = []
        self.fail = False

    def __call__(self, folder, text):
        self.calls.append((folder, text))
        if self.fail:
            raise OSError("disk full")
        return self.real(folder, text)


@pytest.fixture
def notes_spy(monkeypatch):
    import app.viewmodel
    from core.session import save_notes
    spy = SaveSpy(save_notes)
    monkeypatch.setattr(app.viewmodel, "save_notes", spy)
    return spy


def test_notes_bind_at_the_first_start_and_save_only_changed_text_after_the_debounce_even_after_stop(
        tmp_path, notes_spy):
    from app.messages import MESSAGES
    from app.viewmodel import NOTES_DEBOUNCE
    h = Harness(tmp_path)
    vm = h.vm
    s1 = session_folder(h, "A", "s1")
    idle = vm.tick(1.0)
    assert (idle.notes_enabled, idle.notes, idle.notes_title) == (False, "", "")
    vm.edit_notes(idle.notes_epoch, "typed before any start", 5.0)
    vm.tick(10.0)
    assert (notes_spy.calls, notes_files(h)) == ([], [])

    vm.request_start(11.0)
    bound = vm.tick(11.0)
    assert bound.notes_epoch != idle.notes_epoch
    assert (bound.notes_enabled, bound.notes) == (True, "")
    assert bound.notes_title == MESSAGES["notes_for"].format(session="s1")
    epoch = bound.notes_epoch

    vm.edit_notes(epoch, "hello", 20.0)
    vm.tick(20.0 + NOTES_DEBOUNCE - 0.0078125)
    assert (notes_spy.calls, saved(s1)) == ([], None)
    vm.tick(20.0 + NOTES_DEBOUNCE)
    assert (notes_spy.calls, saved(s1)) == ([(s1, "hello")], "hello")

    vm.edit_notes(epoch, "hello2", 30.0)
    vm.edit_notes(epoch, "hello3", 30.0 + NOTES_DEBOUNCE * 0.75)
    vm.tick(30.0 + NOTES_DEBOUNCE * 1.5)
    assert (len(notes_spy.calls), saved(s1)) == (1, "hello")
    vm.tick(30.0 + NOTES_DEBOUNCE * 0.75 + NOTES_DEBOUNCE)
    assert (notes_spy.calls[-1], saved(s1)) == ((s1, "hello3"), "hello3")
    assert len(notes_spy.calls) == 2

    vm.edit_notes(epoch, "hello3", 40.0)
    vm.tick(50.0)
    assert len(notes_spy.calls) == 2

    vm.edit_notes(epoch, "at stop", 60.0)
    vm.request_stop(60.5)
    assert saved(s1) == "at stop"
    stopped = vm.tick(60.5)
    assert (stopped.mode, stopped.notes_enabled, stopped.notes_epoch) == ("idle", True, epoch)

    vm.edit_notes(epoch, "after stop", 70.0)
    vm.tick(70.0 + NOTES_DEBOUNCE)
    assert saved(s1) == "after stop"
    assert notes_files(h) == [s1 / "session_notes.md"]


SWITCHES = ["start_again", "select_other", "create_other", "close_when_idle",
            "close_while_recording"]


def recorded_with_unsaved_notes(tmp_path, switch):
    h = Harness(tmp_path, campaigns=("A", "B"))
    h.vm.select_campaign("A")
    h.vm.request_start(0.0)
    epoch = h.vm.tick(1.0).notes_epoch
    if switch != "close_while_recording":
        h.vm.request_stop(50.0)
    h.vm.edit_notes(epoch, "for s1", 60.0)
    assert saved(session_folder(h, "A", "s1")) is None
    return h, epoch


def switch_session(h, switch, now):
    vm = h.vm
    if switch == "start_again":
        vm.request_start(now)
    elif switch == "select_other":
        vm.select_campaign("B")
    elif switch == "create_other":
        assert vm.create_campaign("C") is None
    elif switch == "close_when_idle":
        assert vm.request_close(now) is True
    else:
        assert vm.request_close(now) is False
        assert vm.answer_close(True, now) is True


@pytest.mark.parametrize("switch", SWITCHES)
def test_unsaved_notes_are_written_to_their_own_session_at_every_point_that_leaves_it(
        tmp_path, switch):
    h, _ = recorded_with_unsaved_notes(tmp_path, switch)

    switch_session(h, switch, 60.5)

    assert saved(session_folder(h, "A", "s1")) == "for s1"


@pytest.mark.parametrize("switch", ["start_again", "select_other", "create_other"])
def test_a_late_edit_for_the_old_session_is_dropped_and_never_saved_anywhere_else(tmp_path, switch):
    from app.viewmodel import NOTES_DEBOUNCE
    h, stale_epoch = recorded_with_unsaved_notes(tmp_path, switch)
    s1 = session_folder(h, "A", "s1")
    switch_session(h, switch, 60.5)
    after_switch = h.vm.tick(60.6)
    assert after_switch.notes_epoch != stale_epoch
    assert after_switch.notes == ""

    h.vm.edit_notes(stale_epoch, "late for s1", 61.0)
    after_late = h.vm.tick(61.0 + 2 * NOTES_DEBOUNCE)

    assert saved(s1) == "for s1"
    assert notes_files(h) == [s1 / "session_notes.md"]
    assert after_late.notes == ""
    if switch == "start_again":
        s2 = session_folder(h, "A", "s2")
        assert h.session.session_dir == s2
        assert after_late.notes_enabled is True
        h.vm.edit_notes(after_late.notes_epoch, "for s2", 70.0)
        h.vm.tick(70.0 + NOTES_DEBOUNCE)
        assert (saved(s2), saved(s1)) == ("for s2", "for s1")
        assert notes_files(h) == [s1 / "session_notes.md", s2 / "session_notes.md"]
    else:
        assert after_late.notes_enabled is False


@pytest.mark.parametrize("existing, shown", [("old notes", "old notes"), (None, "")],
                         ids=["saved-notes-are-loaded", "no-notes-file-starts-empty"])
def test_resuming_binds_the_resumed_sessions_own_notes_and_saves_edits_to_it_only(
        tmp_path, existing, shown):
    from app.messages import MESSAGES
    from app.viewmodel import NOTES_DEBOUNCE
    h = offered(tmp_path)
    a_new = session_folder(h, "A", "a_new")
    if existing is not None:
        (a_new / "session_notes.md").write_text(existing, encoding="utf-8")

    h.vm.answer_resume("resume", 5.0)

    state = h.vm.tick(5.0)
    assert (state.mode, state.notes_enabled, state.notes) == ("recording", True, shown)
    assert state.notes_title == MESSAGES["notes_for"].format(session="a_new")
    h.vm.edit_notes(state.notes_epoch, "typed after resume", 10.0)
    h.vm.tick(10.0 + NOTES_DEBOUNCE)
    assert saved(a_new) == "typed after resume"
    assert notes_files(h) == [a_new / "session_notes.md"]


def test_resuming_with_an_unreadable_notes_file_disables_the_box_and_never_overwrites_the_file(
        tmp_path):
    from app.messages import MESSAGES
    from app.viewmodel import NOTES_DEBOUNCE
    h = offered(tmp_path)
    notes_file = session_folder(h, "A", "a_new") / "session_notes.md"
    notes_file.write_bytes(b"\xffbad")

    h.vm.answer_resume("resume", 5.0)

    state = h.vm.tick(5.0)
    assert (state.mode, state.notes_enabled) == ("recording", False)
    assert MESSAGES["notes_unreadable"].format(session="a_new") in state.banners
    h.vm.edit_notes(state.notes_epoch, "typed after resume", 10.0)
    h.vm.tick(10.0 + NOTES_DEBOUNCE)
    assert notes_file.read_bytes() == b"\xffbad"
    assert notes_files(h) == [notes_file]


def test_a_failed_notes_save_stays_dirty_retries_each_debounce_with_one_banner_and_survives_a_start(
        tmp_path, notes_spy):
    from app.messages import MESSAGES
    from app.viewmodel import NOTES_DEBOUNCE
    h = Harness(tmp_path)
    vm = h.vm
    s1 = session_folder(h, "A", "s1")
    banner = MESSAGES["notes_failed"].format(session="s1")
    vm.request_start(0.0)
    epoch = vm.tick(1.0).notes_epoch
    notes_spy.fail = True

    vm.edit_notes(epoch, "unsaved", 10.0)
    first = vm.tick(10.0 + NOTES_DEBOUNCE)
    assert (first.banners.count(banner), len(notes_spy.calls)) == (1, 1)
    early = vm.tick(10.0 + 2 * NOTES_DEBOUNCE - 0.0078125)
    assert (early.banners.count(banner), len(notes_spy.calls)) == (1, 1)
    retry = vm.tick(10.0 + 2 * NOTES_DEBOUNCE)
    assert (retry.banners.count(banner), len(notes_spy.calls)) == (1, 2)
    assert saved(s1) is None

    notes_spy.fail = False
    ok = vm.tick(10.0 + 3 * NOTES_DEBOUNCE)
    assert banner not in ok.banners
    assert (len(notes_spy.calls), saved(s1)) == (3, "unsaved")

    notes_spy.fail = True
    vm.edit_notes(epoch, "again", 40.0)
    vm.request_stop(40.5)
    vm.request_start(41.0)
    later = vm.tick(41.0)
    assert later.mode == "recording"
    assert later.banners.count(banner) == 1
    assert saved(s1) == "unsaved"


def test_resume_pending_is_true_only_while_a_failed_resume_target_is_armed(tmp_path):
    from core.devices import DeviceError
    for name in ("plain", "offered"):
        (tmp_path / name).mkdir()
    plain = Harness(tmp_path / "plain", campaigns=("A",))
    plain.vm.select_campaign("A")
    assert plain.vm.tick(0.0).resume_pending is False

    h = offered(tmp_path / "offered", start_errors=[DeviceError("no_mic", "x"), None])
    h.vm.answer_resume("resume", 5.0)
    failed = h.vm.tick(5.0)
    assert (failed.resume_pending, failed.start_label, failed.mode) == (True, "Resume recording", "idle")

    h.vm.request_start(6.0)
    started = h.vm.tick(6.0)
    assert (started.mode, started.resume_pending) == ("recording", False)
