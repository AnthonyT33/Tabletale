import errno
import math
import time

import pytest
from import_fakes import NAME, SR, FakeFile, constant, tree_state

TERMINAL = ("done", "cancelled", "error")


@pytest.fixture
def rig(tmp_path):
    from import_fakes import JobRig
    made = []

    def build(**kwargs):
        made.append(JobRig(tmp_path, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def terminal(events):
    return [e for e in events if e["type"] in TERMINAL]


def test_a_run_prints_finite_progress_lines_then_one_done_line_and_lists_the_new_session(rig):
    pytest.importorskip("scipy.signal")
    from core.recorder import FlacEncoder
    from core.session import list_sessions
    r = rig(encoder=FlacEncoder())

    assert r.run() == 0

    events = r.events()
    assert len(events) >= 3
    assert all(e["type"] == "progress" for e in events[:-1])
    assert all(math.isfinite(e["done"]) and math.isfinite(e["total"]) for e in events[:-1])
    assert events[-1] == {"type": "done", "folder": NAME}
    session = r.campaign / "sessions" / NAME
    assert (session, "new") in list_sessions(r.campaign)


def unreadable_second_file(r):
    r.decoder.files[r.files[1]] = constant(-0.5, 20 * SR, 100000, fail_after=1)
    return {"type": "error", "kind": "unreadable", "file": 1}


def silent_first_file(r):
    r.decoder.files[r.files[0]] = constant(0.25, 0, 100000)
    return {"type": "error", "kind": "no_audio", "file": 0}


def decoder_cannot_be_built(r):
    def refuse(*args, **kwargs):
        raise ImportError("No module named 'av'")
    r.deps.make_decoder = refuse
    return {"type": "error", "kind": "decoder_missing", "file": None}


def disk_full(r):
    r.encoder.fail_on, r.encoder.error = 0, OSError(errno.ENOSPC, "No space left on device")
    return {"type": "error", "kind": "disk_full", "file": None}


def disk_refuses(r):
    r.encoder.fail_on, r.encoder.error = 0, OSError(errno.EACCES, "Permission denied")
    return {"type": "error", "kind": "disk", "file": None}


def decoder_crashes(r):
    r.decoder.files[r.files[1]] = FakeFile(r.decoder.files[r.files[1]].data, block=100000, duration=20.0,
                                           fail_after=0, error=RuntimeError("boom"))
    return {"type": "error", "kind": "failed", "file": None}


def bad_argv(change):
    def scenario(r):
        r.bad_argv = change(r)
        return {"type": "error", "kind": "failed", "file": None}
    return scenario


no_files = bad_argv(lambda r: r.argv()[:3])
nan_epoch = bad_argv(lambda r: [*r.argv()[:2], "nan", *r.argv()[3:]])
word_epoch = bad_argv(lambda r: [*r.argv()[:2], "abc", *r.argv()[3:]])
missing_campaign = bad_argv(lambda r: [str(r.tmp / "nope"), *r.argv()[1:]])
escaping_name = bad_argv(lambda r: [r.argv()[0], "../x", *r.argv()[2:]])

SCENARIOS = [unreadable_second_file, silent_first_file, decoder_cannot_be_built, disk_full, disk_refuses,
             decoder_crashes, no_files, nan_epoch, word_epoch, missing_campaign, escaping_name]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[
    "unreadable-second-file", "silent-first-file", "decoder-cannot-be-built", "disk-full", "disk-refuses",
    "decoder-crashes", "no-files", "nan-epoch", "word-epoch", "missing-campaign", "escaping-name"])
def test_every_failure_ends_with_one_error_line_of_its_own_kind_exit_code_one_and_nothing_added(
        rig, scenario):
    r = rig()
    before = tree_state(r.campaign)
    r.bad_argv = None
    expected = scenario(r)

    code = r.run(r.bad_argv)

    events = r.events()
    assert code == 1
    assert [e["type"] for e in terminal(events)] == ["error"]
    assert events[-1] == expected
    assert tree_state(r.campaign) == before
    assert not (r.tmp / "nope").exists()


@pytest.mark.parametrize("action", ["cancel", "eof"])
def test_a_cancel_line_or_the_end_of_stdin_after_the_first_progress_stops_the_run_and_adds_nothing(
        rig, action):
    r = rig()
    before = tree_state(r.campaign)
    fired = []

    def after_first_chunk(yielded):
        if yielded >= 62 * SR and not fired:
            fired.append(True)
            r.pipe.write("cancel\n") if action == "cancel" else r.pipe.close_write()
        if fired:
            time.sleep(0.01)
    r.decoder.files[r.files[0]] = constant(0.25, 400 * SR, SR)
    r.decoder.before_block = after_first_chunk

    code = r.run()

    events = r.events()
    assert fired
    assert events[-1] == {"type": "cancelled"}
    assert [e["type"] for e in terminal(events)] == ["cancelled"]
    assert any(e["type"] == "progress" for e in events)
    assert code != 0
    assert tree_state(r.campaign) == before
