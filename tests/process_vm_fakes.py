"""A scripted runner and a view-model harness over the shared session tree."""
import json

from process_job_fakes import make_app_dir
from session_tree import EXPECTED, build_sl1

ORDER = [name for name, _ in EXPECTED]


def stage(name, status):
    return {"type": "stage", "stage": name, "status": status}


def progress(name, done, total):
    return {"type": "progress", "stage": name, "done": done, "total": total}


def step(step_id):
    return {"type": "step", "step": step_id}


def step_progress(done, total):
    return {"type": "step_progress", "done": done, "total": total}


def estimate(stages):
    return {"type": "estimate", "stages": dict(stages)}


DONE = {"type": "done"}
CANCELLED = {"type": "cancelled"}


def error(kind):
    return {"type": "error", "kind": kind}


def label(status, name):
    from app.messages import MESSAGES
    return MESSAGES[f"session_{status}"].format(session=name)


class FakeRunner:
    def __init__(self, start_error=None, on_start=None):
        self.on_start = on_start
        self.starts = []
        self.resplits = []
        self.cancels = 0
        self.kills = 0
        self.start_error = start_error
        self.queued = []
        self.finished = False
        self.log_path = None
        self.code = None

    def exit_code(self):
        return self.code

    def start(self, session_dir, settings_dir, relabel=False, resplit=None):
        if self.on_start is not None:
            self.on_start()
        if self.start_error is not None:
            raise self.start_error
        self.starts.append((session_dir, settings_dir, relabel))
        self.resplits.append(resplit)

    def feed(self, *events, finished=False):
        self.queued += events
        self.finished = self.finished or finished

    def poll(self):
        events, self.queued = self.queued, []
        return events, self.finished

    def cancel(self):
        self.cancels += 1

    def kill(self):
        self.kills += 1


class FakeChimePlayer:
    """The ClipPlayer shape the done chime plays through. `busy` is what `playing()` reports after a good play."""

    def __init__(self, result=True, error=None, busy=False):
        self.paths = []
        self.closes = 0
        self.result = result
        self.error = error
        self.busy = busy
        self.sounding = False

    def play(self, path):
        self.paths.append(path)
        if self.error is not None:
            raise self.error
        self.sounding = self.busy and self.result
        return self.result

    def playing(self):
        return self.sounding and self.busy

    def close(self):
        self.closes += 1
        self.sounding = False


UNSET = object()


class Harness:
    def __init__(self, tmp_path, *, tree=True, recording=False, naming=False, viewer=False,
                 handoff=False, finished=False, resplit=False, chime=UNSET, settings=None,
                 open_file=False, log_path=None, players=False, real_resplit=False, on_error=None,
                 notes=False):
        from app.process_vm import ProcessViewModel
        self.campaign = tmp_path / "Camp"
        self.settings_dir = tmp_path / "settings"
        if settings is not None:
            self.settings_dir.mkdir(parents=True)
            (self.settings_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        if tree:
            build_sl1(self.campaign)
        else:
            self.campaign.mkdir()
        self.dir = self.campaign
        self.recording = recording
        self.start_error = None
        self.runners = []
        self.now = 0.0
        self.ticked = False
        self.naming_calls = []
        self.naming_extra = []
        self.naming_error = None
        self.naming_result = object()
        self.viewer_calls = []
        self.viewer_error = None
        self.viewer_result = object()
        self.handoff_calls = []
        self.handoff_result = object()
        self.resplit_calls = []
        self.resplit_result = object()
        self.real_resplit = real_resplit
        self.notes_calls = []
        self.notes_result = object()
        self.app_dir = tmp_path / "app"
        self.log_path = log_path
        self.opened = []
        self.open_result = True
        self.open_error = None
        extra = {"make_naming": self.make_naming} if naming else {}
        if open_file:
            extra["open_file"] = self.open_file
        if on_error is not None:
            extra["on_error"] = on_error
        if chime is not UNSET:
            extra["chime"] = chime
        if resplit:
            extra["make_resplit"] = self.make_resplit
        if notes:
            extra["make_notes"] = self.make_notes
        if players:
            extra["players"] = self.make_players()
        if viewer:
            extra["make_viewer"] = self.make_viewer
        if handoff:
            extra["make_handoff"] = self.make_handoff
        self.finished_calls = []
        self.finished_hook = None
        self.start_hook = None
        if finished:
            extra["on_finished"] = self.on_finished
        self.vm = ProcessViewModel(self.settings_dir, self.make_runner, lambda: self.dir,
                                   lambda: self.recording, **extra)

    def make_players(self):
        from app.players_box import PlayersBox
        if not self.app_dir.exists():
            make_app_dir(self.app_dir)
        return PlayersBox(self.app_dir)

    def on_finished(self, folder):
        self.finished_calls.append(folder)
        if self.finished_hook is not None:
            self.finished_hook(folder)

    def open_file(self, path):
        self.opened.append(path)
        if self.open_error is not None:
            raise self.open_error
        return self.open_result

    def make_naming(self, session_dir, campaign_dir, on_saved, *extra):
        self.naming_calls.append((session_dir, campaign_dir, on_saved))
        self.naming_extra.append(extra)
        if self.naming_error is not None:
            raise self.naming_error
        return self.naming_result

    def make_viewer(self, session_dir):
        self.viewer_calls.append((session_dir,))
        if self.viewer_error is not None:
            raise self.viewer_error
        return self.viewer_result

    def make_resplit(self, session_dir, on_start):
        self.resplit_calls.append((session_dir, on_start))
        if self.real_resplit:
            from app.resplit_vm import ResplitViewModel
            return ResplitViewModel(session_dir, on_start)
        return self.resplit_result

    def start_resplit(self, name="S1", count=4):
        """Opens Re-split on the session, as the button does, then confirms `count` as the dialog does."""
        self.pick(name)
        assert self.vm.open_resplit() is self.resplit_result
        self.resplit_calls[-1][1](self.session_path(name), count)
        return self.tick()

    def make_notes(self, session_dir, on_start):
        self.notes_calls.append((session_dir, on_start))
        return self.notes_result

    def make_handoff(self, session_dir, campaign_dir):
        self.handoff_calls.append((session_dir, campaign_dir))
        return self.handoff_result

    def make_runner(self):
        self.runners.append(FakeRunner(self.start_error, self.start_hook))
        self.runners[-1].log_path = self.log_path
        return self.runners[-1]

    @property
    def runner(self):
        return self.runners[-1]

    def tick(self):
        self.now += 1.0
        self.ticked = True
        return self.vm.tick(self.now)

    def tick_at(self, now, *events):
        """Feeds the events and ticks the view-model at an exact clock time, as the panel's timer would."""
        self.runner.feed(*events)
        return self.vm.tick(now)

    def pick(self, name):
        if not self.ticked:
            self.tick()
        self.vm.select_session(ORDER.index(name))

    def run(self, name="S3"):
        self.pick(name)
        self.vm.start()
        return self.tick()

    def finish(self, *events):
        self.runner.feed(*events, finished=True)
        return self.tick()

    def session_path(self, name="S3"):
        return self.campaign / "sessions" / name


def _headline(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def start_process(tmp_path):
    """A process run of S3 under way; returns the harness and the status line it shows."""
    h = Harness(tmp_path)
    h.run("S3")
    return h, _headline("process_running", session="S3")


def start_resplit(tmp_path):
    h = Harness(tmp_path, resplit=True)
    h.start_resplit("S1", 4)
    return h, _headline("resplit_running", session="S1")


def begin_relabel(h):
    """Starts a Save names run of S1 on a harness built with `naming=True`."""
    h.pick("S1")
    h.vm.open_naming()
    h.naming_calls[-1][2](h.session_path("S1"))
    return h.tick()


def start_relabel(tmp_path):
    h = Harness(tmp_path, naming=True)
    begin_relabel(h)
    return h, _headline("naming_saving")
