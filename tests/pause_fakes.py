"""A pausable fake recording session and a view-model rig over it, shared by the pause view-model and window tests,
and the full-disk pause marker the real-session tests use."""
import errno

from core.recording import Poll

DEVICES = {"mic": "Headset Mic", "table": "Speakers [Loopback]"}
EMPTY = Poll({"mic": None, "table": None}, None, [], [])
ELAPSED = 3725.0


def refuse_the_pause_marker(monkeypatch):
    """The real `Manifest.pause` runs, but the save inside it fails as on a full disk; other saves still work."""
    from core.session import Manifest
    marker_write = Manifest.pause

    def disk_full_on_the_marker(self, at):
        def refuse(_):
            raise OSError(errno.ENOSPC, "full")

        with monkeypatch.context() as inner:
            inner.setattr(Manifest, "save", refuse)
            marker_write(self, at)

    monkeypatch.setattr(Manifest, "pause", disk_full_on_the_marker)


class PausableSession:
    """Mirrors the real session's contract: a paused poll is empty and `elapsed` is the timeline position."""

    def __init__(self, campaign_dir):
        self.campaign_dir = campaign_dir
        self.run_start = 100.0
        self.devices = dict(DEVICES)
        self.state = "new"
        self.session_dir = None
        self.recording_poll = EMPTY
        self.pause_result = []
        self.pause_error = None
        self.unpause_error = None
        self.pause_calls = 0
        self.unpause_calls = 0
        self.stop_calls = 0

    def start(self, **kwargs):
        self.session_dir = self.campaign_dir / "sessions" / "s1"
        self.session_dir.mkdir(parents=True)
        self.state = "recording"

    def pause(self):
        self.pause_calls += 1
        self.state = "paused"
        if self.pause_error is not None:
            raise self.pause_error
        return list(self.pause_result)

    def unpause(self):
        self.unpause_calls += 1
        if self.unpause_error is not None:
            raise self.unpause_error
        self.state = "recording"

    def stop(self):
        self.stop_calls += 1
        self.state = "stopped"
        return []

    def poll(self, now):
        return self.recording_poll if self.state == "recording" else EMPTY

    def elapsed(self, now):
        return ELAPSED


class PauseRig:
    def __init__(self, tmp_path):
        from app.viewmodel import RecordingViewModel
        self.root = tmp_path / "root"
        (self.root / "A").mkdir(parents=True)
        self.sessions = []
        self.vm = RecordingViewModel(self.root, tmp_path / "settings", self._make)
        self.vm.select_campaign("A")

    def _make(self, campaign_dir):
        self.sessions.append(PausableSession(campaign_dir))
        return self.sessions[-1]

    @property
    def session(self):
        return self.sessions[-1]

    def recording(self, now=100.0):
        self.vm.request_start(now)
        return self
