"""Build notes fixtures: a campaign and local AI folder on disk, and the notes child with a fake engine and server."""
import contextlib
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

from ai_pass_helpers import ClosableLines, chunk_obj, is_recap_schema, session_rows, write_transcript
from local_ai_fakes import Files, fetch
from process_job_fakes import StdinPipe, make_app_dir
from process_vm_fakes import Harness
from test_process_runner import FakePopen

from core.hardware import GpuInfo

SESSION = "2026-12-18_1900"
CAMPAIGN_PARTY = {"Anthony": "Dungeon Master", "Jordan": "", "Nolan": "Randy", "Brittany": "Aurora"}
ENGINE_KEY = "engine-key-0123456789abcdef"
EIGHT_GB = GpuInfo("RTX 3070", (8, 6), 8188)
TERMINAL = ("done", "cancelled", "error")


def write_party(campaign, party):
    campaign.mkdir(parents=True, exist_ok=True)
    rows = "".join(f"{json.dumps(player)} = {json.dumps(character)}\n" for player, character in party.items())
    (campaign / "campaign.toml").write_text("[party]\n" + rows, encoding="utf-8")


def write_game_master(campaign, name):
    (campaign / "game_master.json").write_text(json.dumps({"version": 1, "name": name}), encoding="utf-8")


def make_ai_root(root, *kinds):
    """A local AI folder holding what a download of each option kind leaves behind."""
    files = Files()
    ai_root = Path(root) / "local-ai"
    for kind in kinds:
        fetch(ai_root, kind, files)
    return ai_root, files


def wait_for(condition, what):
    deadline = time.monotonic() + 10
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.005)


class Out:
    """The child's stdout; `hooks[step id or event type]` runs as that line is written."""

    def __init__(self):
        self.lines = []
        self.hooks = {}

    def write(self, text):
        for line in text.splitlines():
            self.lines.append(line)
            event = json.loads(line)
            hook = self.hooks.get(event.get("step", event["type"]))
            if hook is not None:
                hook()

    def flush(self):
        pass


class FakeEngine:
    """The `run_engine` seam: records each start and counts entries and exits of the running server."""

    def __init__(self, job):
        self.job = job
        self.error = None
        self.on_start = None
        self.starts = []
        self.entered = self.exited = 0
        self.should_cancel = None

    @contextlib.contextmanager
    def __call__(self, binary, model, option, *, should_cancel=lambda: False, **_):
        self.should_cancel = should_cancel
        self.starts.append(SimpleNamespace(binary=Path(binary), model=Path(model), option=option,
                                           events=self.job.events()))
        if self.on_start is not None:
            self.on_start()
        if self.error is not None:
            raise self.error
        self.entered += 1
        try:
            yield SimpleNamespace(port=50123, key=ENGINE_KEY)
        finally:
            self.exited += 1


class Transport:
    """The HTTP seam under the real engine client; `replies[part]` is a record dict, raw text or an exception.

    `recap` takes the same three kinds for the recap request, which is kept in `recaps` only.
    """

    def __init__(self):
        self.replies = {}
        self.prompts = []
        self.parts = []
        self.timeouts = []
        self.recap = "no recap"
        self.recaps = []

    def open(self, url, headers, body, timeout):
        payload = body if isinstance(body, dict) else json.loads(body)
        user = payload["messages"][1]["content"]
        if is_recap_schema(payload["response_format"]["json_schema"]["schema"]):
            self.recaps.append(user)
            reply = self.recap
        else:
            part = int(re.search(r"^# Transcript part (\d+) of", user, re.M).group(1))
            self.prompts.append(user)
            self.parts.append(part)
            self.timeouts.append(timeout)
            reply = self.replies.get(part, chunk_obj(part))
        if isinstance(reply, BaseException):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)

        def event(delta, finish=None):
            return "data: " + json.dumps({"choices": [{"delta": delta, "finish_reason": finish}]})

        return ClosableLines([event({"content": text}), event({}, "stop"), "data: [DONE]"])


class NotesJob:
    """A campaign `<tmp>/Data/Camp` with one two-part session and the notes child's seams."""

    def __init__(self, tmp_path, *, gpu=EIGHT_GB, downloaded=("large_gpu", "small_gpu"), rows=None,
                 game_master="Jordan"):
        self.tmp = Path(tmp_path)
        self.campaign = self.tmp / "Data" / "Camp"
        self.session = self.campaign / "sessions" / SESSION
        self.session.mkdir(parents=True)
        write_transcript(self.session, session_rows()[:120] if rows is None else rows)
        write_party(self.campaign, CAMPAIGN_PARTY)
        if game_master is not False:
            write_game_master(self.campaign, game_master)
        self.app_dir = make_app_dir(self.tmp / "app")
        self.settings_dir = self.tmp / "settings"
        self.ai_root, self.files = make_ai_root(self.tmp, *downloaded)
        self.gpu = gpu
        self.engine = FakeEngine(self)
        self.transport = Transport()
        self.out = Out()
        self.pipe = None
        self.hooks = {}

    def events(self):
        """The protocol lines so far, without an error line's `trace`."""
        return [{k: v for k, v in json.loads(line).items() if k != "trace"} for line in self.out.lines]

    def cancel_now(self):
        """Send the cancel line and wait until the child has seen it."""
        self.pipe.write("cancel\n")
        wait_for(self.engine.should_cancel, "the cancel to reach the child")

    def run(self, model="large", session=None):
        from app.notes_job import main
        self.out, self.pipe = Out(), StdinPipe()
        self.out.hooks = self.hooks
        deps = SimpleNamespace(
            stdin=self.pipe.stdin, stdout=self.out, app_dir=self.app_dir, ai_root=self.ai_root,
            catalogue=self.files.catalogue, probe_gpu=lambda: self.gpu, cpu_count=lambda: 8,
            probe_ram_mb=lambda: 16301, run_engine=self.engine, transport=self.transport)
        try:
            main([str(session or self.session), str(self.settings_dir), "--model", model], deps)
        finally:
            self.pipe.close_write()
        return self.events()


def done_line(created=3, updated=1, facts=5, hooks=2, skipped=4, unusable=0):
    return {"type": "done", "created": created, "updated": updated, "facts": facts, "hooks": hooks,
            "skipped": skipped, "unusable": unusable}


class NotesHarness(Harness):
    """The view-model over the real process runner and a fake `popen`, so the child's own lines drive it."""

    def __init__(self, tmp_path, **kwargs):
        self.popen = FakePopen()
        super().__init__(tmp_path, notes=True, **kwargs)

    def make_runner(self):
        from app.process_runner import ProcessRunner
        self.runners.append(ProcessRunner(popen=self.popen))
        return self.runners[-1]

    def start_notes(self, name="S1", model="large"):
        self.pick(name)
        assert self.vm.open_notes() is self.notes_result
        self.notes_calls[-1][1](self.session_path(name), model)
        return self.tick()

    def tick_until(self, now, condition):
        found = []

        def reached():
            found.append(self.vm.tick(now))
            return condition(found[-1])

        wait_for(reached, "the view-model to show what the child said")
        return found[-1]

    def end(self, *lines, code=0):
        """The child writes `lines` and exits; returns the first idle state."""
        proc = self.popen.proc
        proc.stdout.feed(*lines)
        proc.stdout.eof()
        proc.stderr.eof()
        proc.exit(code)
        return self.tick_until(self.now + 1, lambda state: not state.busy)
