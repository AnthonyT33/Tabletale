import errno
import json

import pytest
from pause_fakes import PausableSession, refuse_the_pause_marker

from core.recording import Poll, RecordingSession

NOTES = "the dragon woke up"


class StopSession(PausableSession):
    """A PausableSession with a folder of its own per recording and one-shot track failures."""

    def __init__(self, campaign_dir, number):
        super().__init__(campaign_dir)
        self.number = number
        self.tick_errors = []
        self.stop_result = []
        self.stop_error = None

    def start(self, resume_dir=None):
        self.session_dir = resume_dir or self.campaign_dir / "sessions" / f"s{self.number}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.state = "recording"

    def stop(self):
        super().stop()
        if self.stop_error is not None:
            raise self.stop_error
        return list(self.stop_result)

    def poll(self, now):
        errors, self.tick_errors = self.tick_errors, []
        return Poll({"mic": None, "table": None}, None, [], errors)


class StopRig:
    def __init__(self, tmp_path, seed=None):
        from app.viewmodel import RecordingViewModel
        self.campaign = tmp_path / "root" / "A"
        self.campaign.mkdir(parents=True)
        self.seeded = seed(self.campaign) if seed is not None else None
        self.sessions = []
        self.calls = []
        self.at_call = []
        self.now = 100.0
        self.vm = RecordingViewModel(tmp_path / "root", tmp_path / "settings", self._make,
                                     on_stopped=self._on_stopped)

    def _make(self, campaign_dir):
        self.sessions.append(StopSession(campaign_dir, len(self.sessions) + 1))
        return self.sessions[-1]

    def _on_stopped(self, folder, failed):
        notes = folder / "session_notes.md"
        self.at_call.append((self.vm.is_recording(),
                             notes.read_text(encoding="utf-8") if notes.exists() else None))
        self.calls.append((folder, failed))

    @property
    def session(self):
        return self.sessions[-1]

    def tick(self):
        self.now += 1.0
        return self.vm.tick(self.now)

    def start(self):
        self.vm.request_start(self.now)
        return self.session

    def stop(self):
        self.vm.request_stop(self.now)

    def folder(self, number):
        return self.campaign / "sessions" / f"s{number}"


@pytest.mark.parametrize("paused", [False, True], ids=["running", "paused"])
def test_stop_hands_over_the_folder_once_after_the_recording_is_over_and_the_notes_are_saved(tmp_path, paused):
    rig = StopRig(tmp_path)
    rig.start()
    state = rig.tick()
    if paused:
        rig.vm.request_pause(rig.now)
        state = rig.tick()
    rig.vm.edit_notes(state.notes_epoch, NOTES, rig.now)

    rig.stop()
    rig.tick()

    assert rig.calls == [(rig.folder(1), False)]
    recording_at_call, notes_at_call = rig.at_call[0]
    assert recording_at_call is False
    assert notes_at_call is not None and notes_at_call.strip() == NOTES


@pytest.mark.parametrize("when", ["tick", "pause-then-continue", "stop"])
def test_a_track_failure_since_start_marks_the_stop_as_failed(tmp_path, when):
    rig = StopRig(tmp_path)
    session = rig.start()
    if when == "tick":
        session.tick_errors = [("disk_full", "table")]
        rig.tick()
    elif when == "pause-then-continue":
        session.pause_result = [("writer", "mic")]
        rig.vm.request_pause(rig.now)
        rig.tick()
        rig.vm.request_unpause(rig.now)
    else:
        session.stop_result = [("writer", "mic")]
    rig.tick()

    rig.stop()

    assert rig.calls == [(rig.folder(1), True)]


def test_a_clean_recording_made_after_a_failed_one_is_not_marked_as_failed(tmp_path):
    rig = StopRig(tmp_path)
    rig.start().tick_errors = [("disk_full", "table")]
    rig.tick()
    rig.stop()
    rig.start()
    rig.tick()

    rig.stop()

    assert rig.calls == [(rig.folder(1), True), (rig.folder(2), False)]


def test_a_stop_that_cannot_mark_the_session_finished_hands_nothing_over_and_shows_the_banner(tmp_path):
    from app.messages import MESSAGES
    rig = StopRig(tmp_path)
    rig.start().stop_error = OSError("disk full")

    rig.stop()

    assert MESSAGES["not_finished"] in rig.tick().banners
    assert rig.calls == []


def test_stopping_through_the_close_question_hands_nothing_over(tmp_path):
    rig = StopRig(tmp_path)
    session = rig.start()
    rig.tick()
    assert rig.vm.request_close(rig.now) is False

    assert rig.vm.answer_close(True, rig.now) is True

    assert session.stop_calls == 1
    assert rig.vm.is_recording() is False
    assert rig.calls == []


def test_a_second_stop_with_nothing_recording_hands_nothing_more_over(tmp_path):
    rig = StopRig(tmp_path)
    rig.start()
    rig.stop()
    assert len(rig.calls) == 1

    rig.stop()
    rig.tick()

    assert len(rig.calls) == 1


@pytest.mark.parametrize("answer, ended", [("finish", True), ("later", False)], ids=["its-finished", "not-now"])
def test_answering_the_resume_question_without_resuming_hands_nothing_over(tmp_path, seeded_session, answer, ended):
    rig = StopRig(tmp_path, seed=seeded_session)
    assert rig.tick().modal == "resume"

    rig.vm.answer_resume(answer, rig.now)
    rig.stop()
    rig.tick()

    manifest = json.loads((rig.seeded / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ended"] is ended
    assert rig.calls == []


def test_stopping_a_resumed_recording_hands_over_the_resumed_folder(tmp_path, seeded_session):
    rig = StopRig(tmp_path, seed=seeded_session)
    rig.tick()
    rig.vm.answer_resume("resume", rig.now)
    rig.tick()

    rig.stop()

    assert rig.calls == [(rig.seeded, False)]


class RealSessionRig(StopRig):
    """A StopRig whose view-model records through real RecordingSessions built by `make_real`."""

    def __init__(self, tmp_path, make_real):
        self.make_real = make_real
        super().__init__(tmp_path)

    def _make(self, campaign_dir):
        self.sessions.append(self.make_real(campaign_dir))
        return self.sessions[-1]


@pytest.mark.parametrize("tick_before_stop", [True, False], ids=["tick-before-stop", "straight-to-stop"])
def test_a_dead_track_found_by_a_pause_that_cannot_be_saved_is_shown_and_marks_the_stop_as_failed(
        tmp_path, source, encoder, clock, monkeypatch, tick_before_stop):
    from app.messages import MESSAGES, TRACK_NAMES
    encoder.fail["table"] = OSError(errno.ENOSPC, "full")
    rig = RealSessionRig(tmp_path, lambda campaign: RecordingSession(
        campaign, source=source, encoder=encoder, clock=clock, chunk_seconds=1.0))
    clock.now = rig.now
    session = rig.start()
    # Half a chunk of stereo audio, so the writer first hits the full disk when Pause flushes it.
    source.push("table", bytes(8000 * 2 * 2))
    refuse_the_pause_marker(monkeypatch)

    rig.vm.request_pause(rig.now)
    if tick_before_stop:
        rig.tick()
    rig.stop()
    state = rig.tick()

    assert rig.calls == [(session.session_dir, True)]
    assert MESSAGES["pause_not_saved"] in state.banners
    assert MESSAGES["disk_full"].format(track=TRACK_NAMES["table"]) in state.banners
