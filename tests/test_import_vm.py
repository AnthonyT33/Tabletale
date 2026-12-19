from pathlib import Path

import pytest
from import_fakes import CANCELLED, CHOICE, JOIN_ORDER, NAME_AT_100, ImportHarness, done, error, progress


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def test_chosen_files_are_listed_oldest_first_with_a_case_blind_name_tiebreak_and_the_first_files_time_names_the_session(
        tmp_path):
    h = ImportHarness(tmp_path)
    assert h.tick().import_enabled is False

    state = h.choose(*CHOICE, state=True)

    assert list(state.files) == JOIN_ORDER
    assert state.name == NAME_AT_100
    assert state.import_enabled is True
    assert state.running is False
    assert state.progress == 0

    state = h.choose(("z.mp3", 500), ("y.mp3", 400), state=True)
    assert list(state.files) == ["y.mp3", "z.mp3"]
    assert state.name == "2026-12-14_2036"

    h.vm.choose_files([])
    state = h.tick()
    assert list(state.files) == ["y.mp3", "z.mp3"]
    assert state.name == "2026-12-14_2036"


def test_a_wrong_type_or_a_file_that_cannot_be_read_is_refused_by_name_and_the_list_stays_as_it_was(tmp_path):
    h = ImportHarness(tmp_path)
    state = h.choose(("x.doc", 50), state=True)
    assert state.status == msg("import_wrong_type", file="x.doc", type=".doc")
    assert list(state.files) == []
    assert state.import_enabled is False

    h.choose(("keep.wav", 10))
    for bad in (("x.doc", 50), ("x.m4a.txt", 50)):
        state = h.choose(("ok.wav", 20), bad, ("other.doc", 20), state=True)
        assert list(state.files) == ["keep.wav"], bad
        assert state.status == msg("import_wrong_type", file=bad[0], type=Path(bad[0]).suffix), bad

    state = h.choose(("X.M4A", 30), ("y.Wav", 30), state=True)
    assert list(state.files) == ["X.M4A", "y.Wav"]
    assert state.import_enabled is True

    state = h.choose(("gone.wav", None), state=True)
    assert state.status == msg("import_file_missing", file="gone.wav")
    assert list(state.files) == ["X.M4A", "y.Wav"]


def test_a_bad_name_is_refused_with_its_own_message_before_any_child_is_made_and_a_good_one_is_trimmed(
        tmp_path):
    cases = [("", "import_name_empty"), ("   ", "import_name_empty"), ("n" * 61, "import_name_long"),
             ("a/b", "import_name_invalid"), ("CON", "import_name_invalid"),
             (".x", "import_name_invalid"), ("x.", "import_name_invalid")]
    for number, (text, key) in enumerate(cases):
        h = ImportHarness(tmp_path / f"case{number}")
        h.choose(*CHOICE)
        h.vm.set_name(text)
        h.vm.start()
        state = h.tick()
        assert state.status == msg(key), repr(text)
        assert h.runners == [], repr(text)
        assert state.running is False and state.progress == 0, repr(text)
        assert state.import_enabled is True, repr(text)

    h = ImportHarness(tmp_path / "ok")
    h.choose(*CHOICE)
    h.vm.set_name("  Night one  ")
    h.vm.start()
    assert h.runner.starts[0][1] == "Night one"
    longest = ImportHarness(tmp_path / "sixty")
    longest.choose(*CHOICE)
    longest.vm.set_name("n" * 60)
    longest.vm.start()
    assert longest.runner.starts[0][1] == "n" * 60


def test_start_hands_the_child_the_campaign_name_first_files_time_and_absolute_paths_in_join_order_and_progress_scales_to_a_thousand(
        tmp_path):
    from app.messages import MESSAGES
    h = ImportHarness(tmp_path)
    h.choose(*CHOICE)
    h.vm.start()
    state = h.tick()

    assert h.runner.starts == [[str(h.campaign), NAME_AT_100, "100.0", h.path("b.wav"), h.path("C.wav"),
                                h.path("a.wav")]]
    assert state.running is True
    assert (state.choose_enabled, state.name_enabled, state.import_enabled) == (False, False, False)
    assert state.cancel_enabled is True
    assert state.status == MESSAGES["import_running"]

    h.runner.feed(progress(30, 120))
    assert h.tick().progress == 250
    h.runner.feed(progress(5, 0))
    state = h.tick()
    assert state.progress is None
    assert state.running is True


def test_a_done_event_reports_the_new_folder_once_closes_the_dialog_and_leaves_no_running_state(tmp_path):
    h = ImportHarness(tmp_path)
    h.start_chosen()
    h.runner.feed(progress(5, 0))
    h.tick()

    state = h.finish(done("Night one_2"))

    assert h.imported == [h.campaign / "sessions" / "Night one_2"]
    assert state.close_now is True
    assert state.running is False
    assert state.progress == 0
    h.tick()
    assert len(h.imported) == 1


START_FAILS = OSError("no python")
ERROR_CASES = [
    (None, [error("unreadable", 1)], "import_unreadable", {"file": "C.wav"}),
    (None, [error("no_audio", 0)], "import_no_audio", {"file": "b.wav"}),
    (None, [error("decoder_missing")], "import_decoder_missing", {}),
    (None, [error("disk_full")], "import_disk_full", {}),
    (None, [error("disk")], "import_disk", {}),
    (None, [error("zzz")], "import_failed", {}),
    (None, [error("unreadable", None)], "import_failed", {}),
    (None, [error("unreadable", 7)], "import_failed", {}),
    (None, [], "import_failed", {}),
    (START_FAILS, [], "import_start_failed", {}),
]


@pytest.mark.parametrize("start_error, events, key, fields", ERROR_CASES, ids=[
    "unreadable-names-the-file", "no-audio-names-the-file", "decoder-missing", "disk-full", "disk",
    "unknown-kind", "unreadable-without-a-file", "unreadable-with-a-file-out-of-range", "no-terminal-line",
    "child-cannot-be-started"])
def test_an_error_or_a_child_that_ends_silently_shows_its_message_and_leaves_the_dialog_ready_to_retry(
        tmp_path, start_error, events, key, fields):
    h = ImportHarness(tmp_path, start_error=start_error)
    if start_error is None:
        h.start_chosen()
        h.runner.feed(progress(5, 0))
        assert h.tick().progress is None
        state = h.finish(*events)
    else:
        h.choose(*CHOICE)
        h.vm.start()
        state = h.tick()

    assert state.status == msg(key, **fields)
    assert h.imported == []
    assert (state.running, state.progress) == (False, 0)
    assert state.import_enabled is True and state.cancel_enabled is True
    assert state.close_now is False


def test_cancel_asks_the_child_once_kills_it_after_ten_seconds_and_closing_while_running_asks_and_waits(
        tmp_path):
    from app.messages import MESSAGES
    idle = ImportHarness(tmp_path / "idle")
    assert idle.tick().cancel_enabled is True
    assert idle.vm.request_close() is True

    h = ImportHarness(tmp_path / "a")
    h.start_chosen()
    h.vm.cancel(100.0)
    state = h.vm.tick(100.5)
    assert h.runner.cancels == 1
    assert state.status == MESSAGES["import_stopping"]
    assert state.cancel_enabled is False
    h.vm.cancel(101.0)
    assert h.runner.cancels == 1
    h.vm.tick(109.9)
    assert h.runner.kills == 0
    h.vm.tick(110.0)
    assert h.runner.kills == 1
    h.vm.tick(120.0)
    assert h.runner.kills == 1
    h.runner.feed(progress(5, 0))
    h.runner.feed(CANCELLED, finished=True)
    state = h.vm.tick(121.0)
    assert state.status == MESSAGES["import_cancelled"]
    assert (state.running, state.progress) == (False, 0)
    assert state.cancel_enabled is True
    assert state.close_now is False

    closing = ImportHarness(tmp_path / "b")
    closing.start_chosen()
    assert closing.vm.request_close() is False
    assert closing.runner.cancels == 1
    assert closing.tick().close_now is False
    state = closing.finish(CANCELLED)
    assert state.close_now is True
