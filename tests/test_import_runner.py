import json
import subprocess
import time
from pathlib import Path

import pytest
from import_fakes import FakePopen

PREFIX = ("py", "-m", "app.import_job")
FOLDER_DONE = {"type": "done", "folder": "Night one"}
STAGE_LINE = {"type": "stage", "stage": "mic", "status": "started"}


@pytest.fixture
def popen():
    fake = FakePopen()
    yield fake
    if fake.proc is not None:
        fake.proc.stdout.eof()
        fake.proc.exit(0)


def valid_shapes():
    return [{"type": "progress", "done": 1.5, "total": 3},
            {"type": "progress", "done": 0, "total": 0},
            {"type": "done", "folder": "Night one"},
            {"type": "cancelled"},
            {"type": "error", "kind": "unreadable", "file": 1},
            {"type": "error", "kind": "disk_full", "file": None}]


def test_the_import_parser_keeps_the_valid_shapes_and_drops_separators_bools_nan_and_non_objects():
    from app.process_runner import parse_import_event
    for event in valid_shapes():
        assert parse_import_event(json.dumps(event)) == event, event

    def dumped(**fields):
        return json.dumps(fields)
    rejected = [
        dumped(type="done", folder=""), dumped(type="done", folder="."), dumped(type="done", folder=".."),
        dumped(type="done", folder="a/b"), dumped(type="done", folder="a\\b"), dumped(type="done"),
        dumped(type="progress", done=float("nan"), total=3), dumped(type="progress", done=True, total=3),
        dumped(type="progress", done=1, total="3"), dumped(type="progress", done="1", total=3),
        dumped(type="error", kind="unreadable", file=True), dumped(type="error", kind="unreadable", file=-1),
        dumped(type="error", kind="unreadable", file="1"), dumped(type="error", kind=7, file=None),
        "[1, 2]", "5", "garbage", "", dumped(type="stage", stage="mic", status="started")]
    for line in rejected:
        assert parse_import_event(line) is None, line


def test_start_args_runs_the_given_arguments_with_start_flags_and_the_import_parser_decides_which_lines_pass(
        popen, tmp_path):
    from app.process_runner import ProcessRunner, parse_import_event
    runner = ProcessRunner(prefix=PREFIX, popen=popen, parse=parse_import_event)
    plain = FakePopen()

    runner.start_args(["a", "b"])
    ProcessRunner(prefix=PREFIX, popen=plain).start(tmp_path / "S", tmp_path / "settings")

    args, kwargs = popen.calls[0]
    assert list(args) == [*PREFIX, "a", "b"]
    assert kwargs == plain.calls[0][1]
    assert Path(kwargs["cwd"]).resolve() == Path(__file__).resolve().parent.parent
    assert kwargs["stdin"] == subprocess.PIPE and kwargs["text"] is True
    popen.proc.stdout.feed(STAGE_LINE, FOLDER_DONE)
    popen.proc.stdout.eof()
    popen.proc.exit(0)
    seen, deadline = [], time.monotonic() + 30
    while True:
        events, finished = runner.poll()
        seen += events
        if finished:
            break
        assert time.monotonic() < deadline, seen
        time.sleep(0.005)
    assert seen == [FOLDER_DONE]
    plain.proc.stdout.eof()
    plain.proc.exit(0)
