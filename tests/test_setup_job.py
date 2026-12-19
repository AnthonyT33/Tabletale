"""The setup runner: step order, state text, drained lines, failure wording, cancel, commit point, retry and log."""
import importlib
import re
import subprocess
import sys
import time

import pytest
from setup_fakes import FakeProc, Rig
from test_bootstrap import DIGEST, marker_path, put_files

CREATE_NO_WINDOW = 0x08000000
CREATE_SUSPENDED = 0x00000004
ENVIRON = {"PATH": "p", "KEEP": "me"}


@pytest.fixture
def sj():
    return importlib.import_module("core.setup_job")


@pytest.fixture
def bs():
    return importlib.import_module("core.bootstrap")


def ok(count=3):
    return [FakeProc() for _ in range(count)]


def make_job(sj, bs, tmp_path, script, mode="first", environ=ENVIRON, guard_error=None, **files):
    put_files(tmp_path, pythonw=False, **files)
    lay = bs.layout(tmp_path)
    rig = Rig(lay, script, guard_error)
    job = sj.SetupJob(lay, mode, spawn=rig.spawn, guard=rig.guard, resume=rig.resume, environ=environ)
    return job, rig, lay


def run_to_end(job):
    job.start()
    job.join(10)
    return job.drain()


def step_line(sj, n, key):
    return sj.TEXT["step_count"].format(n=n) + ": " + sj.TEXT[key]


def log_lines(lay):
    return lay.setup_log.read_text(encoding="utf-8").splitlines()


def drain_until(job, phase, timeout=10):
    lines, end = [], time.monotonic() + timeout
    while time.monotonic() < end:
        state, batch = job.drain()
        lines.extend(batch)
        if state.phase == phase:
            return state, lines
        time.sleep(0.01)
    raise AssertionError(f"never reached {phase}: {state.phase}")


def test_a_run_spawns_the_three_steps_in_order_each_after_the_last_exited_and_writes_the_marker_last(
        sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, ok(3))

    state, _ = run_to_end(job)

    assert rig.spawned == list(bs.setup_steps(lay, ENVIRON))
    assert rig.snapshots == [(True, False)] * 3
    assert marker_path(tmp_path).read_text() == DIGEST
    assert state.phase == "done"
    assert [guard.closes for guard in rig.guards] == [1, 1, 1]


@pytest.mark.parametrize("platform, flags", [("win32", CREATE_NO_WINDOW | CREATE_SUSPENDED), ("linux", 0)])
def test_popen_step_merges_stderr_pipes_text_and_on_windows_hides_the_console_and_starts_suspended(
        sj, bs, monkeypatch, platform, flags):
    step = bs.SetupStep(key="prepare", argv=["python.exe", "-m", "venv", "v"], cwd="C:/app",
                        env={"A": "b"})
    calls, child = [], object()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: calls.append((a, k)) or child)
    with monkeypatch.context() as patched:
        patched.setattr(sys, "platform", platform)
        result = sj.popen_step(step)

    assert result is child
    (args, kwargs), = calls
    argv = args[0] if args else kwargs.pop("args")
    assert list(argv) == ["python.exe", "-m", "venv", "v"]
    assert kwargs == dict(cwd="C:/app", env={"A": "b"}, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", close_fds=True, creationflags=flags)


@pytest.mark.parametrize("mode", ["first", "refresh"])
def test_the_state_names_each_step_and_carries_the_mode_wording(sj, bs, tmp_path, mode):
    seen, procs = [], ok(3)
    job, rig, lay = make_job(sj, bs, tmp_path, procs, mode=mode)
    for proc in procs:
        proc.on_read = lambda: seen.append(job.drain()[0])

    run_to_end(job)

    statuses = [sj.TEXT["step_prepare"], sj.TEXT["step_tool"], sj.TEXT["step_packages_" + mode]]
    assert [(s.phase, s.step, s.status, s.step_label) for s in seen] == [
        ("running", n, statuses[n - 1], f"Step {n} of 3") for n in (1, 2, 3)]
    assert {(s.title, s.intro) for s in seen} == {(sj.TEXT["title_" + mode], sj.TEXT["intro_" + mode])}
    mentions_size = ["3 GB" in text for s in seen for text in (s.title, s.intro, s.status, s.step_label)]
    assert any(mentions_size) is (mode == "first")


def test_each_step_is_spawned_then_guarded_then_resumed_and_only_then_read(sj, bs, tmp_path):
    procs = ok(3)
    job, rig, lay = make_job(sj, bs, tmp_path, procs)
    for proc in procs:
        proc.on_read = lambda: rig.events.append("read")

    state, _ = run_to_end(job)

    assert rig.events == ["spawn", "guard", "resume", "read"] * 3
    assert state.phase == "done"


def test_a_guard_that_cannot_be_attached_still_resumes_the_step_and_the_run_completes(sj, bs, tmp_path):
    procs = ok(3)
    job, rig, lay = make_job(sj, bs, tmp_path, procs, guard_error=OSError("no job object"))
    for proc in procs:
        proc.on_read = lambda: rig.events.append("read")

    state, _ = run_to_end(job)

    assert rig.events == ["spawn", "guard-error", "resume", "read"] * 3
    assert state.phase == "done"


def test_the_resume_receives_each_spawned_process_exactly_once_including_after_a_retry(sj, bs, tmp_path):
    script = [FakeProc(), FakeProc(code=1), FakeProc(), FakeProc(), FakeProc()]
    job, rig, lay = make_job(sj, bs, tmp_path, script)
    job.start()
    job.join(10)
    assert job.retry() is True
    drain_until(job, "done")

    assert len(rig.procs) == 5
    assert rig.resumed == rig.procs


def test_a_spawn_that_fails_resumes_nothing(sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, [OSError("spawn failed")])

    state, _ = run_to_end(job)

    assert state.phase == "failed"
    assert rig.resumed == []


def drained(sj, tmp_path, bs, script):
    job, _, _ = make_job(sj, bs, tmp_path, script)
    return run_to_end(job)[1]


def test_drained_lines_are_the_step_lines_and_the_children_output_without_line_ends(sj, bs, tmp_path):
    lines = drained(sj, tmp_path, bs, [FakeProc(["a\n", "b\r\n"]), FakeProc(), FakeProc()])

    assert lines == (step_line(sj, 1, "step_prepare"), "a", "b", step_line(sj, 2, "step_tool"),
                     step_line(sj, 3, "step_packages_first"))


def test_a_huge_unterminated_line_arrives_in_pieces_of_at_most_line_chars(sj, bs, tmp_path):
    text = "0123456789" * 1000
    lines = drained(sj, tmp_path, bs, [FakeProc([text]), FakeProc(), FakeProc()])

    assert lines[0] == step_line(sj, 1, "step_prepare")
    assert max(len(line) for line in lines) <= sj.LINE_CHARS
    child = [line for line in lines if not line.startswith("Step ")]
    assert "".join(child) == text


def test_a_drain_returns_only_the_newest_detail_lines_and_never_the_step_line_among_them(
        sj, bs, tmp_path):
    chatty = FakeProc([f"c{i}\n" for i in range(1, 701)], block=True)
    job, rig, lay = make_job(sj, bs, tmp_path, [chatty, FakeProc(), FakeProc()])
    job.start()
    assert chatty.blocked.wait(5)

    state, lines = job.drain()

    assert lines == tuple(f"c{i}" for i in range(201, 701))
    job.cancel()
    job.join(10)


def test_a_step_that_prints_nothing_still_shows_its_step_line_on_the_first_drain(sj, bs, tmp_path):
    silent = FakeProc(block=True)
    job, rig, lay = make_job(sj, bs, tmp_path, [silent, FakeProc(), FakeProc()])
    job.start()
    assert silent.blocked.wait(5)

    state, lines = job.drain()

    assert lines == (step_line(sj, 1, "step_prepare"),)
    job.cancel()
    job.join(10)


def test_drain_and_cancel_never_wait_for_a_step_that_is_blocked_reading(sj, bs, tmp_path):
    blocked = FakeProc(block=True)
    job, rig, lay = make_job(sj, bs, tmp_path, [blocked, FakeProc(), FakeProc()])
    job.start()
    assert blocked.blocked.wait(5)

    began = time.perf_counter()
    state, _ = job.drain()
    took = time.perf_counter() - began

    assert took < 0.2
    assert state.phase == "running"
    job.cancel()
    job.join(10)


FAILURES = [
    pytest.param(lambda: [FakeProc(code=1)], "install_failed", 1, {}, id="a_step1_exits_1"),
    pytest.param(lambda: [FakeProc(), FakeProc(["Failed to establish a new connection\n"], code=1)],
                 "install_offline", 2, {}, id="b_step2_offline_text"),
    pytest.param(lambda: [FakeProc(), FakeProc(), FakeProc(["dns error\n"], code=2)],
                 "install_offline", 3, {}, id="c_step3_dns_error"),
    pytest.param(lambda: [FakeProc(), FakeProc(), FakeProc(["os error 112\n"], code=2)],
                 "install_disk", 3, {}, id="d_step3_disk_full"),
    pytest.param(lambda: [OSError("[WinError 112] There is not enough space on the disk")],
                 "install_disk", 1, {}, id="e_spawn_oserror_with_disk_text"),
    pytest.param(lambda: [FakeProc(), FakeProc(), FakeProc()], "install_failed", 3,
                 dict(marker_dir=True), id="f_marker_write_fails"),
    pytest.param(lambda: [RuntimeError("boom")], "install_failed", 1, {}, id="g_unexpected_exception"),
    pytest.param(lambda: [FakeProc(["dns error\n"], code=0), FakeProc(code=1)], "install_failed", 2, {},
                 id="h_earlier_steps_output_is_not_classified"),
]


@pytest.mark.parametrize("script, kind, spawns, files", FAILURES)
def test_a_failed_step_stops_the_run_with_the_wording_for_that_steps_own_failure(
        sj, bs, tmp_path, script, kind, spawns, files):
    job, rig, lay = make_job(sj, bs, tmp_path, script(), **files)

    state, _ = run_to_end(job)

    assert state.phase == "failed"
    assert state.message == sj.TEXT[sj.FAILURE_TEXT[kind]]
    assert len(rig.spawned) == spawns
    assert not marker_path(tmp_path).is_file()
    assert log_lines(lay)[-1] == f"== Result: failed ({kind})"


def test_a_failure_with_the_log_written_names_the_log_path_in_the_state(sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, [FakeProc(code=1)])

    state, _ = run_to_end(job)

    assert state.log_path == str(lay.setup_log)


def wait_for(predicate, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return False


def blocked_second_step():
    return [FakeProc(), FakeProc(block=True, hold_kill=True), FakeProc()]


def test_cancel_returns_at_once_closes_the_guard_and_the_run_ends_cancelled_without_a_marker(
        sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, blocked_second_step())
    job.start()
    assert wait_for(lambda: len(rig.procs) == 2)
    assert rig.procs[1].blocked.wait(5)

    began = time.perf_counter()
    first = job.cancel()
    took = time.perf_counter() - began

    assert first is True
    assert took < 0.2
    assert rig.guards[1].closes >= 1
    assert job.drain()[0].phase == "stopping"
    rig.procs[1].release.set()
    job.join(10)
    state, _ = job.drain()
    assert state.phase == "cancelled"
    assert len(rig.spawned) == 2
    assert not marker_path(tmp_path).is_file()
    assert log_lines(lay)[-1] == "== Result: cancelled"
    assert job.cancel() is False


def test_without_a_guard_cancel_kills_the_child_directly_and_the_log_says_so(sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, blocked_second_step(),
                             guard_error=OSError("no job object"))
    job.start()
    assert wait_for(lambda: len(rig.procs) == 2)
    assert rig.procs[1].blocked.wait(5)

    assert job.cancel() is True

    assert rig.procs[1].kills == 1
    rig.procs[1].release.set()
    job.join(10)
    assert job.drain()[0].phase == "cancelled"
    notices = [line for line in log_lines(lay)
               if line and not line.startswith(("== Step ", "== Result: "))]
    assert notices


def test_cancel_after_done_changes_nothing(sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, ok(3))
    run_to_end(job)

    assert job.cancel() is False

    assert marker_path(tmp_path).read_text() == DIGEST
    assert job.drain()[0].phase == "done"


def test_a_cancel_that_arrives_after_the_last_step_exited_beats_the_commit_and_no_marker_is_written(
        sj, bs, tmp_path):
    procs, results = ok(3), []
    job, rig, lay = make_job(sj, bs, tmp_path, procs)
    procs[2].on_wait = lambda: results.append(job.cancel())

    state, _ = run_to_end(job)

    assert results == [True]
    assert state.phase == "cancelled"
    assert not marker_path(tmp_path).is_file()
    assert log_lines(lay)[-1] == "== Result: cancelled"


def test_retry_restarts_from_step_one_drops_the_old_lines_and_rewrites_the_log(sj, bs, tmp_path):
    gate = FakeProc(block=True)
    script = [FakeProc(), FakeProc(["attempt-1-line\n"], code=1), FakeProc(), gate, FakeProc()]
    job, rig, lay = make_job(sj, bs, tmp_path, script)
    job.start()
    job.join(10)

    assert job.retry() is True
    assert gate.blocked.wait(5)
    assert job.retry() is False
    gate.release.set()
    state, lines = drain_until(job, "done")

    assert [step.key for step in rig.spawned] == ["prepare", "tool", "prepare", "tool", "packages"]
    assert lines[0] == step_line(sj, 1, "step_prepare")
    assert "attempt-1-line" not in lines
    assert "attempt-1-line" not in lay.setup_log.read_text(encoding="utf-8")
    assert job.retry() is False


def test_the_log_holds_each_step_header_and_every_line_but_never_the_environment(sj, bs, tmp_path):
    environ = {"PATH": "p", "HF_TOKEN": "hf_secretvalue123"}
    script = [FakeProc(["one\n"]), FakeProc(["two\n", "three\n"]), FakeProc(["four\n"])]
    job, rig, lay = make_job(sj, bs, tmp_path, script, environ=environ)

    run_to_end(job)

    text = lay.setup_log.read_text(encoding="utf-8")
    lines = text.splitlines()
    for n, step in enumerate(rig.spawned, start=1):
        assert f"== Step {n} of 3: " + " ".join(str(a) for a in step.argv) in lines
    assert [line for line in lines if not line.startswith("== ")] == ["one", "two", "three", "four"]
    assert lines[-1] == "== Result: done"
    assert "hf_secretvalue123" not in text


def test_the_log_is_capped_with_one_notice_and_still_ends_with_the_result_while_lines_keep_arriving(
        sj, bs, tmp_path):
    chunk = [f"L{i:04d}" + "x" * 994 + "\n" for i in range(3000)]
    job, rig, lay = make_job(sj, bs, tmp_path, [FakeProc(), FakeProc(), FakeProc(chunk)])

    state, lines = run_to_end(job)

    log = log_lines(lay)
    assert lay.setup_log.stat().st_size <= sj.LOG_MAX_BYTES + 4096
    others = [line for line in log
              if not re.fullmatch(r"L\d{4}x+", line) and not line.startswith(("== Step ", "== Result: "))]
    assert len(others) == 1
    assert log[-1] == "== Result: done"
    assert lines[-1] == chunk[-1].rstrip("\n")
    assert state.phase == "done"


def test_a_log_that_cannot_be_written_does_not_stop_setup_and_leaves_no_log_path(sj, bs, tmp_path):
    job, rig, lay = make_job(sj, bs, tmp_path, ok(3))
    lay.setup_log.mkdir()

    state, _ = run_to_end(job)

    assert state.phase == "done"
    assert state.log_path is None


def test_the_window_copy_is_plain_ascii_and_every_failure_wording_names_the_next_step(sj, bs):
    banned = ("claude", "d&d", "dnd", "dungeons")
    retry = sj.TEXT["button_retry"]
    retry_unbroken = retry.replace(" ", "\u00a0")
    assert retry.isascii() and retry_unbroken != retry
    for key, value in sj.TEXT.items():
        assert value.replace(retry_unbroken, retry).isascii(), key
        assert not any(word in value.lower() for word in banned), key
    assert "3 GB" in sj.TEXT["intro_first"]
    assert "internet" in sj.TEXT["failed_offline"].lower()
    assert "disk" in sj.TEXT["failed_disk"].lower()
    failed = [key for key in sj.TEXT if key.startswith("failed_")]
    assert len(failed) == 3
    assert all(retry_unbroken in sj.TEXT[key] for key in failed)
    kinds = {importlib.import_module("core.install").failure_kind(text)
             for text in ("os error 112", "dns error", "something else")}
    assert set(sj.FAILURE_TEXT) == kinds
    assert all(value in sj.TEXT for value in sj.FAILURE_TEXT.values())


def test_a_failure_text_never_names_the_retry_button_with_a_breakable_space(sj):
    retry = sj.TEXT["button_retry"]
    retry_unbroken = retry.replace(" ", "\u00a0")

    for key in (key for key in sj.TEXT if key.startswith("failed_")):
        assert retry not in sj.TEXT[key].replace(retry_unbroken, ""), key
