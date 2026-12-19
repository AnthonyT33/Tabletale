import pytest


class FakeSession:
    run_start = 100.0
    state = "recording"
    devices = {"mic": "Headset Mic", "table": "Speakers [Loopback]"}

    def __init__(self, session_dir):
        self.session_dir = session_dir

    def start(self):
        self.session_dir.mkdir(parents=True)

    def stop(self):
        return []

    def poll(self, now):
        from core.recording import Poll
        return Poll({"mic": None, "table": None}, {"mic": "pass", "table": "pass"}, [], [])

    def elapsed(self, now):
        return now - self.run_start


class Rig:
    def __init__(self, tmp_path):
        from app.viewmodel import RecordingViewModel
        self.root = tmp_path / "root"
        (self.root / "A").mkdir(parents=True)
        self.settings_dir = tmp_path / "settings"
        self.session_dir = self.root / "A" / "sessions" / "s1"
        self.vm = RecordingViewModel(self.root, self.settings_dir, lambda campaign: FakeSession(self.session_dir))

    @property
    def notes_file(self):
        return self.session_dir / "session_notes.md"

    def recorded_and_stopped(self):
        self.vm.request_start(0.0)
        self.vm.request_stop(1.0)
        return self.vm.tick(2.0)


def pending_edit(rig, bound):
    rig.vm.edit_notes(bound.notes_epoch, "typed", 3.0)
    assert not rig.notes_file.exists()
    rig.vm.sync_notes(rig.session_dir)
    state = rig.vm.tick(4.0)
    assert rig.notes_file.read_text(encoding="utf-8") == "typed"
    assert state.notes == "typed"
    assert state.notes_epoch != bound.notes_epoch


def pending_edit_through_a_dotdot_path(rig, bound):
    rig.vm.edit_notes(bound.notes_epoch, "typed", 3.0)
    rig.vm.sync_notes(rig.session_dir / ".." / rig.session_dir.name)
    assert rig.notes_file.read_text(encoding="utf-8") == "typed"
    assert rig.vm.tick(4.0).notes_epoch != bound.notes_epoch


def changed_on_disk(rig, bound):
    rig.notes_file.write_text("from the dialog", encoding="utf-8")
    rig.vm.sync_notes(rig.session_dir)
    state = rig.vm.tick(4.0)
    assert state.notes == "from the dialog"
    assert state.notes_epoch != bound.notes_epoch
    rig.vm.edit_notes(bound.notes_epoch, "stale box text", 5.0)
    rig.vm.tick(60.0)
    assert rig.notes_file.read_text(encoding="utf-8") == "from the dialog"
    assert rig.vm.tick(61.0).notes == "from the dialog"


def another_folder(rig, bound):
    rig.vm.edit_notes(bound.notes_epoch, "typed", 3.0)
    other = rig.session_dir.with_name("s2")
    other.mkdir()
    rig.vm.sync_notes(other)
    assert rig.vm.tick(4.0).notes_epoch == bound.notes_epoch
    assert not rig.notes_file.exists()
    assert not (other / "session_notes.md").exists()


def unreadable_file(rig, bound):
    rig.notes_file.write_bytes(b"\xff")
    rig.vm.sync_notes(rig.session_dir)
    state = rig.vm.tick(4.0)
    assert state.notes_enabled is False
    from app.messages import MESSAGES
    assert MESSAGES["notes_unreadable"].format(session="s1") in state.banners
    assert rig.notes_file.read_bytes() == b"\xff"


def save_fails(rig, bound, monkeypatch):
    import app.viewmodel

    def disk_full(folder, text):
        raise OSError("disk full")
    monkeypatch.setattr(app.viewmodel, "save_notes", disk_full)
    rig.vm.edit_notes(bound.notes_epoch, "typed", 3.0)
    rig.notes_file.write_text("on disk", encoding="utf-8")
    rig.vm.sync_notes(rig.session_dir)
    state = rig.vm.tick(4.0)
    assert (state.notes_enabled, state.notes, state.notes_epoch) == (True, "typed", bound.notes_epoch)


def unbound(rig, bound, monkeypatch):
    rig.vm.sync_notes(rig.session_dir)
    state = rig.vm.tick(1.0)
    assert (state.notes_enabled, state.notes, state.notes_epoch) == (
        bound.notes_enabled, bound.notes, bound.notes_epoch)
    assert not rig.session_dir.exists()


@pytest.mark.parametrize("scenario", [
    pending_edit, pending_edit_through_a_dotdot_path, changed_on_disk, another_folder,
    unreadable_file, save_fails, unbound])
def test_syncing_the_recording_windows_notes_follows_the_file_for_the_same_session_only(
        tmp_path, monkeypatch, scenario):
    rig = Rig(tmp_path)
    if scenario is unbound:
        bound = rig.vm.tick(0.0)
    else:
        bound = rig.recorded_and_stopped()
        assert bound.notes_enabled is True
    if scenario in (save_fails, unbound):
        scenario(rig, bound, monkeypatch)
    else:
        scenario(rig, bound)
