import json

import pytest
from process_vm_fakes import DONE, FakeRunner


class FakeSession:
    def __init__(self, harness, campaign_dir, start_error=None):
        self.harness = harness
        self.campaign_dir = campaign_dir
        self.start_error = start_error
        self.start_kwargs = []
        self.run_start = 100.0
        self.devices = {"mic": "Mic", "table": "Speakers"}
        self.state = "new"
        self.session_dir = None

    def start(self, **kwargs):
        self.start_kwargs.append(dict(kwargs))
        if self.start_error is not None:
            raise self.start_error
        resume_dir = kwargs.get("resume_dir")
        if resume_dir is None:
            self.harness.fresh += 1
            resume_dir = self.campaign_dir / "sessions" / f"fresh{self.harness.fresh}"
            resume_dir.mkdir(parents=True)
        self.session_dir = resume_dir
        self.state = "recording"

    def stop(self):
        self.state = "stopped"
        return []

    def poll(self, now):
        from core.recording import Poll
        return Poll({"mic": None, "table": None}, {"mic": "pass", "table": "pass"}, [], [])

    def elapsed(self, now):
        return now - self.run_start


CHUNKS = {"mic": [{"index": 0, "file": "mic/chunk_00000.flac", "start": 0.0, "duration": 1.0}],
          "table": []}


def write_session(campaign_dir, name, epoch, ended=False):
    folder = campaign_dir / "sessions" / name
    folder.mkdir(parents=True)
    data = {"session_start_epoch": epoch, "runs": [], "chunks": CHUNKS, "ended": ended}
    (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


class Harness:
    def __init__(self, tmp_path, *, failed_resume=False):
        from app.viewmodel import RecordingViewModel
        from core.devices import DeviceError
        self.root = tmp_path / "root"
        self.campaign = self.root / "A"
        self.crashed = write_session(self.campaign, "crashed", 2000.0)
        self.other = write_session(self.campaign, "older", 1000.0, ended=True)
        (self.campaign / "sessions" / "x").mkdir()
        self.fresh = 0
        self.sessions = []
        self.errors = [DeviceError("no_mic", "x")] if failed_resume else []
        self.settings = tmp_path / "settings"
        self.vm = RecordingViewModel(self.root, self.settings, self.make)
        if failed_resume:
            self.vm.answer_resume("resume", 5.0)

    def make(self, campaign_dir):
        session = FakeSession(self, campaign_dir, self.errors.pop(0) if self.errors else None)
        self.sessions.append(session)
        return session

    def kwargs(self):
        return [s.start_kwargs for s in self.sessions]


@pytest.mark.parametrize("failed_resume, finished, resume_pending, button_key, calls", [
    pytest.param(True, "via-dot-dot", False, "shell_record_new",
                 lambda f: [[{"resume_dir": f}], [{}]],
                 id="an-armed-target-is-cleared-by-an-equivalent-path"),
    pytest.param(True, "other", True, "shell_record_resume",
                 lambda f: [[{"resume_dir": f}], [{"resume_dir": f}]],
                 id="a-different-folder-clears-nothing"),
    pytest.param(False, "via-dot-dot", False, "shell_record_new",
                 lambda f: [[{}]],
                 id="an-open-offer-is-withdrawn-and-answering-it-starts-nothing"),
])
def test_telling_the_recording_window_a_session_was_finished_clears_exactly_that_resume(
        tmp_path, failed_resume, finished, resume_pending, button_key, calls):
    from app.home_vm import record_button
    from app.messages import MESSAGES
    h = Harness(tmp_path, failed_resume=failed_resume)
    if not failed_resume:
        assert h.vm.tick(0.0).modal == "resume"
    manifest_before = (h.crashed / "manifest.json").read_bytes()
    folder = h.campaign / "sessions" / "x" / ".." / h.crashed.name if finished == "via-dot-dot" else h.other

    h.vm.session_finished(folder)
    state = h.vm.tick(6.0)
    started_before_answer = len(h.sessions)
    h.vm.answer_resume("resume", 6.5)
    started_after_answer = len(h.sessions)
    h.vm.request_start(7.0)

    assert state.resume_pending is resume_pending
    assert state.modal is None
    assert record_button(state).label == MESSAGES[button_key]
    assert started_after_answer == started_before_answer
    assert h.kwargs() == calls(h.crashed)
    assert (h.crashed / "manifest.json").read_bytes() == manifest_before


def test_processing_the_crashed_session_from_the_process_tab_stops_the_recording_window_resuming_into_it(
        tmp_path):
    from app.process_vm import ProcessViewModel
    h = Harness(tmp_path, failed_resume=True)
    assert h.vm.tick(5.0).resume_pending is True
    runners = []

    def make_runner():
        runners.append(FakeRunner())
        return runners[-1]

    process = ProcessViewModel(tmp_path / "process-settings", make_runner, lambda: h.campaign,
                               h.vm.is_recording, on_finished=h.vm.session_finished)
    listing = process.tick(1.0).sessions
    process.select_session(next(i for i, row in enumerate(listing) if "crashed" in row))
    chunks_before = json.loads((h.crashed / "manifest.json").read_text(encoding="utf-8"))["chunks"]

    process.start()
    runners[0].feed(DONE, finished=True)
    process.tick(2.0)

    assert runners[0].starts == [(h.crashed, tmp_path / "process-settings", False)]
    assert h.vm.tick(6.0).resume_pending is False
    h.vm.request_start(7.0)
    h.vm.request_stop(8.0)
    after = json.loads((h.crashed / "manifest.json").read_text(encoding="utf-8"))
    assert after["ended"] is True
    assert after["chunks"] == chunks_before
    assert (h.campaign / "sessions" / "fresh1").is_dir()
    assert h.kwargs() == [[{"resume_dir": h.crashed}], [{}]]
