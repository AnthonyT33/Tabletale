"""A recording rig with a settable wall clock and a failable notes save, shared by the notes tests."""
import json
from datetime import datetime

PASSED = {"mic": "pass", "table": "pass"}
DEVICES = {"mic": "Microphone (2- SteelSeries Arctis Nova Pro Wireless X Chat Mix Headset)",
           "table": "CABLE Input (VB-Audio Virtual Cable A Voicemeeter Auxiliary Playback)"}


class WallClock:
    def __init__(self, value=datetime(2026, 12, 2, 19, 42, 10)):
        self.value = value

    def __call__(self):
        return self.value


class NotesSession:
    def __init__(self, rig, campaign_dir):
        self.rig = rig
        self.campaign_dir = campaign_dir
        self.run_start = 100.0
        self.devices = dict(DEVICES)
        self.preflight = dict(PASSED)
        self.state = "new"
        self.session_dir = None

    def start(self, resume_dir=None):
        if resume_dir is None:
            self.session_dir = self.campaign_dir / "sessions" / self.rig.names.pop(0)
            self.session_dir.mkdir(parents=True, exist_ok=True)
        else:
            self.session_dir = resume_dir
        self.state = "recording"

    def pause(self):
        self.state = "paused"
        return []

    def unpause(self):
        self.state = "recording"

    def stop(self):
        self.state = "stopped"
        return []

    def poll(self, now):
        from core.recording import Poll
        checks = dict(self.preflight) if self.state == "recording" else None
        return Poll({"mic": None, "table": None}, checks, [], [])

    def elapsed(self, now):
        return 3725.0


class NotesRig:
    """`names` are the folders that successive fresh recordings get."""

    def __init__(self, root, *, data_root=None, campaigns=("A",), names=("s1", "s2"), seed=None, **vm_seams):
        from app.viewmodel import RecordingViewModel
        self.root = data_root or root / "data"
        for name in campaigns:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        if seed is not None:
            seed(self.root)
        self.names = list(names)
        self.sessions = []
        self.vm = RecordingViewModel(self.root, root / "settings", self._make, **vm_seams)

    def _make(self, campaign_dir):
        self.sessions.append(NotesSession(self, campaign_dir))
        return self.sessions[-1]

    @property
    def session(self):
        return self.sessions[-1]

    def folder(self, name, campaign="A"):
        return self.root / campaign / "sessions" / name

    def notes_files(self):
        return sorted(self.root.rglob("session_notes.md"))

    def record(self, text, now):
        """Start a recording at `now` and type `text` into its notes; returns the notes epoch."""
        self.vm.request_start(now)
        epoch = self.vm.tick(now).notes_epoch
        self.vm.edit_notes(epoch, text, now)
        return epoch


def unended_session(campaign, name, notes=None):
    """Seed a crashed session in campaign folder `campaign`; `notes` is bytes or None for no file."""
    def seed(root):
        folder = root / campaign / "sessions" / name
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(json.dumps({"session_start_epoch": 1000}), encoding="utf-8")
        if notes is not None:
            (folder / "session_notes.md").write_bytes(notes)
    return seed


def read(folder):
    path = folder / "session_notes.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def block_notes(folder):
    """Make every real write of `folder`'s notes fail; returns the blocker, whose `rmdir` lets writes work again."""
    blocker = folder / "session_notes.md.tmp"
    blocker.mkdir()
    return blocker


class SaveSpy:
    """Stands in for the Record card's save: counts attempts per folder and fails while `error` is set."""

    def __init__(self, real):
        self.real = real
        self.calls = []
        self.error = None

    def __call__(self, folder, text):
        self.calls.append((folder.name, text))
        if self.error is not None:
            raise self.error("cannot write")
        self.real(folder, text)

    def attempts(self, name):
        return len([call for call in self.calls if call[0] == name])
