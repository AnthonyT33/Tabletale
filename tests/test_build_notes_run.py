"""The Build notes run on the Process tab: when it is offered, what is launched and what each ending says."""
import sys

import pytest
from build_notes_fakes import NotesHarness, done_line
from process_vm_fakes import ORDER, FakeChimePlayer, Harness, begin_relabel, step, step_progress
from test_process_runner import release_reader_threads  # noqa: F401

DONE_TEXT = ("Notes saved for S1. New entries: 3. Changed entries: 1. Facts: 5. Quests: 2. "
             "Open the Campaign tab to read them.")
CANCELLED_TEXT = "Stopped. The finished parts are kept: press Build notes to carry on."
FAILED_TEXT = "Something went wrong while building the notes. Finished parts are kept: press Build notes to carry on."
NOT_READY = ("The AI files for this PC aren't ready. Open Setup, choose Local AI and download them, "
             "then press Build notes again.")
NO_START = ("The AI couldn't start. Close games and other heavy programs, then press Build notes again. "
            "If it keeps failing, use the smaller model (download it in Setup, Local AI, then choose it in "
            "Build notes) or use AI hand-off.")
PARTWAY = ("The AI stopped working partway. Finished parts are kept: press Build notes to carry on. "
           "If it stops at the same place again, use the AI hand-off.")
TOO_SLOW = ("The AI is too slow on this PC for part of this session. Finished parts are kept: close other "
            "programs and press Build notes to carry on, or use the AI hand-off.")
BAD_MEMORY = ("Couldn't read or update the campaign memory. Open the Campaign tab: it names the file to fix. "
              "Then press Build notes again.")
ERROR_TEXTS = {
    "binary_missing": NOT_READY, "model_missing": NOT_READY, "no_usable_model": NOT_READY,
    "start_failed": NO_START, "exited": NO_START, "not_ready": NO_START,
    "key_not_enforced": ("The AI didn't accept its safety key, so it wasn't used. Restart the PC and try again. "
                         "If it keeps failing, use the AI hand-off."),
    "offline": PARTWAY, "server": PARTWAY, "stalled": TOO_SLOW, "deadline": TOO_SLOW,
    "transcript_unreadable": "Couldn't read this session's transcript. Press Process again, then Build notes.",
    "no_speech": "There is no speech in this transcript to make notes from. Check it with Open transcript.",
    "nothing_usable": ("The AI's answers couldn't be used for this session, and trying again won't change that. "
                       "Use the AI hand-off instead."),
    "game_master_unknown": "Couldn't read who the game master is. Press Build notes and choose again.",
    "campaign_file_unusable": ("Couldn't read this campaign's settings. Open Setup and choose \"Add a campaign\" "
                               "with the same name to save them again."),
    "memory_file_unusable": BAD_MEMORY, "memory_block_missing": BAD_MEMORY, "memory_block_unreadable": BAD_MEMORY,
    "memory_session_saved": "This session's notes are already in the Campaign tab. Open it to read them.",
    "backup_failed": ("Couldn't make a safety copy of the campaign memory, so nothing was changed. Free some disk "
                      "space and press Build notes again; the finished parts are kept."),
    "disk_failed": ("Couldn't save a file. Free some disk space, check that you can save in the campaign folder, "
                    "then press Build notes to carry on."),
    "failed": FAILED_TEXT, "a_kind_from_a_newer_child": FAILED_TEXT,
}


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def test_build_notes_is_enabled_exactly_when_naming_is(tmp_path):
    h = Harness(tmp_path, notes=True, naming=True)

    def offered():
        state = h.tick()
        assert state.notes_enabled is state.name_enabled
        return state.notes_enabled

    by_session = {}
    for name in ORDER:
        h.pick(name)
        by_session[name] = offered()
    assert by_session == {name: name == "S1" for name in ORDER}

    h.pick("S1")
    h.recording = True
    assert offered() is False
    h.recording = False
    assert offered() is True

    begin_relabel(h)
    assert offered() is False
    assert h.vm.request_close() is False
    assert offered() is False
    h.vm.answer_close(False)
    h.finish({"type": "done"})
    assert offered() is True

    h.dir = None
    assert offered() is False


@pytest.mark.parametrize("how, child, session, extra", [
    pytest.param("process", "app.process_job", "S3", [], id="process"),
    pytest.param("relabel", "app.process_job", "S1", ["--relabel"], id="save-names"),
    pytest.param("resplit", "app.process_job", "S1", ["--resplit", "4"], id="re-split"),
    pytest.param("large", "app.notes_job", "S1", ["--model", "large"], id="notes-large"),
    pytest.param("small", "app.notes_job", "S1", ["--model", "small"], id="notes-small"),
])
def test_only_build_notes_launches_the_notes_child_with_the_session_and_model(
        tmp_path, how, child, session, extra):
    import subprocess

    from app.child_log import processing_log_path
    h = NotesHarness(tmp_path, naming=True, resplit=True)
    if how == "process":
        h.run(session)
    elif how == "relabel":
        begin_relabel(h)
    elif how == "resplit":
        h.start_resplit(session, 4)
    else:
        state = h.start_notes(session, how)
        assert state.status == ("Building notes for S1. It can take a while before the first percentage "
                                "shows. You can keep using your PC.")
        assert state.cancel_enabled is True and state.notes_enabled is False

    ((args, kwargs),) = h.popen.calls
    assert list(args) == [sys.executable, "-m", child, str(h.session_path(session)), str(h.settings_dir), *extra]
    assert kwargs["stderr"] == subprocess.PIPE
    assert h.runners[-1].log_path == processing_log_path(h.session_path(session))


@pytest.mark.parametrize("how, expected", [
    pytest.param([done_line()], DONE_TEXT, id="done"),
    pytest.param([done_line(unusable=2)],
                 DONE_TEXT + " Parts of the session that couldn't be used: 2. Something may be missing.",
                 id="done-with-unusable-parts"),
    pytest.param([{"type": "cancelled"}], CANCELLED_TEXT, id="cancelled"),
    *(pytest.param([{"type": "error", "kind": kind}], text, id=kind) for kind, text in ERROR_TEXTS.items()),
    pytest.param([], FAILED_TEXT, id="no-closing-line"),
    pytest.param("cannot-launch", "Couldn't start building notes. Restart Tabletale and try again.",
                 id="cannot-launch"),
    pytest.param("killed", CANCELLED_TEXT, id="cancel-ended-in-a-kill"),
])
def test_each_way_a_notes_run_ends_has_its_own_status(tmp_path, how, expected):
    from app.process_run import CANCEL_GRACE
    h = NotesHarness(tmp_path)
    if how == "cannot-launch":
        h.popen.error = OSError("no python")
        state = h.start_notes()
        assert state.busy is False
    else:
        h.start_notes()
        if how == "killed":
            h.vm.cancel(h.now)
            h.now += CANCEL_GRACE
            h.vm.tick(h.now)
            assert h.popen.proc.kills == 1
            state = h.end(code=1)
        else:
            state = h.end(*how)

    # A child that died without a closing line may have its exit code added after the text.
    with_code = expected + " " + message("process_exit_code", code="0")
    assert state.status in ((expected, with_code) if how == [] else (expected,))


@pytest.mark.parametrize("line, recorded", [
    pytest.param({"type": "error", "kind": "nothing_usable"}, ("notes", "nothing_usable"), id="failed"),
    pytest.param({"type": "cancelled"}, None, id="cancelled"),
])
def test_a_failed_notes_run_is_recorded_for_diagnostics_and_a_cancelled_one_is_not(tmp_path, line, recorded):
    from app.diagnostics import LastErrorStore
    folder = tmp_path / "diagnostics"
    h = NotesHarness(tmp_path, on_error=LastErrorStore(folder).record)
    h.start_notes()

    h.end(line)

    kept = LastErrorStore(folder).last()
    assert (None if kept is None else (kept["area"], kept["kind"])) == recorded


@pytest.mark.parametrize("field, value", [
    pytest.param("unusable", None, id="missing"),
    pytest.param("skipped", -1, id="negative"),
    pytest.param("created", True, id="boolean"),
    pytest.param("facts", "5", id="text"),
])
def test_a_done_line_with_a_bad_count_is_dropped_and_the_run_counts_as_ended_without_one(
        tmp_path, field, value):
    h = NotesHarness(tmp_path)
    h.start_notes()
    line = done_line()
    if value is None:
        del line[field]
    else:
        line[field] = value

    state = h.end(line)

    assert state.status.startswith(FAILED_TEXT)


def test_a_notes_run_shows_percent_and_time_left_but_no_whole_run_time_or_stall_warning(tmp_path):
    h = NotesHarness(tmp_path)
    h.start_notes()
    said = h.popen.proc.stdout

    said.feed(step("write_notes"), step_progress(1, 4))
    state = h.tick_until(1000.0, lambda s: s.step_detail != "")
    assert state.step == "Writing notes…"
    assert state.step_detail == message("process_step_percent", percent=25)
    assert state.run_left == ""
    said.feed(step_progress(2, 4))
    state = h.tick_until(1060.0, lambda s: s.step_detail.startswith("50"))
    assert state.step_detail == message("process_step_percent_left", percent=50,
                                        left=message("time_left_minutes", minutes=2))

    state = h.vm.tick(1060.0 + 11 * 60)

    assert state.stalled is False
    assert state.run_left == ""
    assert state.status == message("build_notes_running", session="S1")


@pytest.mark.parametrize("cancel, plays", [
    pytest.param(False, 1, id="finished"),
    pytest.param(True, 0, id="cancelled"),
])
def test_the_done_chime_plays_after_a_finished_notes_run_and_not_after_a_cancel(tmp_path, cancel, plays):
    player = FakeChimePlayer()
    h = NotesHarness(tmp_path, chime=player, settings={"done_chime": True})
    h.start_notes()
    if cancel:
        h.vm.cancel(h.now)

    h.end({"type": "cancelled"} if cancel else done_line())

    assert len(player.paths) == plays
