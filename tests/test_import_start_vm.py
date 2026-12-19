from datetime import datetime

import pytest
from import_fakes import CANCELLED
from import_start_fakes import T0, StartHarness, at, epoch_utc2

FILE = ("a.m4a", 1000.0)


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def test_the_default_start_is_the_first_files_time_minus_that_files_own_length_at_full_precision(tmp_path):
    h = StartHarness(tmp_path, lengths={"a.m4a": 50.0, "b.m4a": 300.0})
    h.pick(("a.m4a", 2000.0), ("b.m4a", 1000.75))
    state = h.probe()

    assert state.start == "1970-01-01 02:11"
    assert state.name == "1970-01-01_0211"
    assert state.start_note == ""
    assert state.status == ""
    h.vm.start()
    assert h.runner.starts[0][2] == "700.75"


def test_the_length_is_read_off_the_calling_thread_and_import_waits_for_it(tmp_path):
    h = StartHarness(tmp_path, lengths={"a.m4a": 60.0})
    h.pick(FILE)
    state = h.tick()

    assert len(h.submit.calls) == 1
    assert h.duration_calls == []
    assert state.start == ""
    assert state.start_enabled is False and state.import_enabled is False
    assert state.start_hint == msg("import_start_working")
    h.vm.start()
    h.tick()
    assert h.runners == []

    state = h.probe()
    assert state.start_enabled is True and state.import_enabled is True
    assert state.start_hint == msg("import_start_format")
    h.vm.start()
    assert len(h.runners) == 1


UNKNOWN_LENGTHS = [None, float("nan"), float("inf"), -5.0, 0.0, True, RuntimeError("no av")]


@pytest.mark.parametrize("length", UNKNOWN_LENGTHS, ids=["none", "nan", "inf", "negative", "zero", "bool", "raises"])
def test_a_length_that_cannot_be_used_falls_back_to_the_saved_time_with_a_note_naming_the_file(tmp_path, length):
    h = StartHarness(tmp_path, lengths={"a.m4a": length})
    h.pick(FILE)
    state = h.probe()

    assert state.start == "1970-01-01 02:16"
    assert state.start_note == msg("import_start_from_file_time", file="a.m4a")
    assert state.status == ""
    h.vm.start()
    assert h.runner.starts[0][2] == "1000.0"


def test_editing_the_start_keeps_the_typed_text_clears_the_note_renames_the_session_and_sets_the_epoch(tmp_path):
    h = StartHarness(tmp_path)
    h.pick(FILE)
    assert h.probe().start_note != ""

    h.vm.set_start("  2026-12-16 19:30 ")
    state = h.tick()

    assert state.start == "  2026-12-16 19:30 "
    assert state.start_note == ""
    assert state.name == "2026-12-16_1930"
    h.vm.start()
    assert h.runner.starts[0][1] == "2026-12-16_1930"
    assert h.runner.starts[0][2] == repr(at(2026, 12, 16, 19, 30))


def test_a_name_the_user_typed_is_kept_when_the_start_is_edited_afterwards(tmp_path):
    h = StartHarness(tmp_path)
    h.choose_probed(FILE)
    h.vm.set_name("Game night")
    h.vm.set_start("2026-12-16 19:30")

    assert h.tick().name == "Game night"
    h.vm.start()
    assert h.runner.starts[0][1] == "Game night"
    assert h.runner.starts[0][2] == repr(at(2026, 12, 16, 19, 30))


def test_a_half_typed_start_leaves_the_name_and_the_status_alone_until_import(tmp_path):
    h = StartHarness(tmp_path)
    h.choose_probed(FILE)
    h.vm.set_start("2026-12-16 19:30")
    h.vm.set_start("2026-12-1")
    state = h.tick()

    assert state.start == "2026-12-1"
    assert state.name == "2026-12-16_1930"
    assert state.status == ""
    assert h.runners == []


BAD_STARTS = [("", False), ("   ", False), ("tomorrow", False), ("16/12/2026 19:30", False), ("2026-12-16", False),
              ("2026-12-16 19:30:15", False), ("2026-13-01 10:00", False), ("tomorrow", True)]


@pytest.mark.parametrize("text, name_empty", BAD_STARTS, ids=[
    "empty", "blank", "word", "other-order", "date-only", "seconds", "month-13", "start-checked-before-name"])
def test_a_start_that_is_not_a_date_and_time_is_refused_on_import_before_the_name_is_looked_at(
        tmp_path, text, name_empty):
    h = StartHarness(tmp_path)
    h.choose_probed(FILE)
    h.vm.set_start(text)
    if name_empty:
        h.vm.set_name("")
    state = h.go()

    assert state.status == msg("import_start_invalid")
    assert h.runners == []
    assert state.import_enabled is True


def far_future_epoch_of(naive):
    if naive.year > 3000:
        raise OverflowError("year out of range")
    return epoch_utc2(naive)


FUTURE_CASES = [
    ("2026-12-17 19:31", None, "import_start_future", far_future_epoch_of),
    ("2026-12-17 19:29", at(2026, 12, 17, 19, 29), None, far_future_epoch_of),
    ("5000-01-01 00:00", None, "import_start_future", far_future_epoch_of),
    (None, None, "import_start_future", far_future_epoch_of),
]


@pytest.mark.parametrize("text, epoch, key, epoch_of", FUTURE_CASES, ids=[
    "a-minute-past-a-day-ahead", "a-minute-inside-a-day-ahead", "year-the-computer-cannot-convert",
    "unedited-default-two-days-ahead"])
def test_a_start_more_than_a_day_after_now_is_refused_and_one_inside_the_slack_is_accepted(
        tmp_path, text, epoch, key, epoch_of):
    h = StartHarness(tmp_path, lengths={"a.m4a": 10.0}, epoch_of=epoch_of)
    h.choose_probed(("a.m4a", T0 + 172800.0) if text is None else FILE)
    if text is not None:
        h.vm.set_start(text)
    state = h.go()

    if key is None:
        assert h.runner.starts[0][2] == repr(epoch)
        return
    assert state.status == msg(key)
    assert h.runners == []


def epoch_of_failing_at_three(naive):
    if naive == datetime(1970, 1, 1, 3, 0):
        raise OSError("not a time this computer can use")
    return epoch_utc2(naive)


EARLY_CASES = [("1969-12-31 23:59", "import_start_too_early", None), ("1970-01-01 01:00", "import_start_too_early", None),
               ("1970-01-01 02:00", None, "0.0"), ("1970-01-01 03:00", "import_start_too_early", None)]


@pytest.mark.parametrize("text, key, argv_epoch", EARLY_CASES, ids=[
    "year-1969", "an-hour-before-epoch-zero", "epoch-zero-itself", "time-the-computer-cannot-convert"])
def test_a_start_before_the_unix_epoch_or_one_the_computer_cannot_convert_is_too_early_but_epoch_zero_is_allowed(
        tmp_path, text, key, argv_epoch):
    h = StartHarness(tmp_path, epoch_of=epoch_of_failing_at_three)
    h.choose_probed(FILE)
    h.vm.set_start(text)
    state = h.go()

    if key is None:
        assert h.runner.starts[0][2] == argv_epoch
        return
    assert state.status == msg(key)
    assert h.runners == []


def test_choosing_other_files_resets_the_start_and_the_name_edit_mark_and_the_default_is_not_rounded(tmp_path):
    h = StartHarness(tmp_path, lengths={"x1.m4a": 100.0, "y2.m4a": 100.0, "z3.m4a": 7.5})
    h.choose_probed(("x1.m4a", 3000.0))
    h.vm.set_name("X")
    h.vm.set_start("2026-12-16 19:30")

    state = h.choose_probed(("y2.m4a", 5000.0))
    assert state.start == "1970-01-01 03:21"
    assert state.name == "1970-01-01_0321"
    assert state.start_note == ""
    h.vm.set_start("2026-12-16 20:00")
    assert h.tick().name == "2026-12-16_2000"

    state = h.choose_probed(("z3.m4a", 3000.25))
    assert state.start == "1970-01-01 02:49"
    assert state.name == "1970-01-01_0249"
    h.vm.start()
    assert h.runner.starts[0][2] == "2992.75"


def test_a_length_that_arrives_for_files_that_were_since_replaced_is_ignored(tmp_path):
    h = StartHarness(tmp_path, lengths={"a1.m4a": 100.0, "b1.m4a": 30.0})
    h.pick(("a1.m4a", 1000.0))
    h.pick(("b1.m4a", 5000.0))
    assert len(h.submit.calls) == 2

    state = h.probe(0)
    assert state.start == ""
    assert state.start_enabled is False and state.import_enabled is False

    state = h.probe(1)
    assert state.start == "1970-01-01 03:22"
    assert state.import_enabled is True
    h.vm.start()
    assert h.runner.starts[0][2] == "4970.0"


def test_the_start_cannot_be_changed_while_importing_and_comes_back_unchanged_after_a_cancel(tmp_path):
    h = StartHarness(tmp_path)
    h.choose_probed(FILE)
    h.vm.set_start("2026-12-16 19:30")
    state = h.go()
    assert state.running is True
    assert state.start_enabled is False

    h.vm.set_start("2030-01-01 00:00")
    state = h.tick()
    assert state.start == "2026-12-16 19:30"
    assert state.name == "2026-12-16_1930"

    state = h.finish(CANCELLED)
    assert state.running is False
    assert state.start == "2026-12-16 19:30"
    assert state.start_enabled is True
    assert h.runner.starts[0][2] == repr(at(2026, 12, 16, 19, 30))


REFUSED = [(("x.txt", 50.0), "import_wrong_type", {"file": "x.txt", "type": ".txt"}),
           (("gone.m4a", None), "import_file_missing", {"file": "gone.m4a"})]


@pytest.mark.parametrize("entry, key, fields", REFUSED, ids=["wrong-type", "missing-file"])
def test_a_refused_choice_starts_no_new_probe_and_leaves_the_start_note_and_name_as_they_were(tmp_path, entry, key, fields):
    h = StartHarness(tmp_path)
    before = h.choose_probed(FILE)
    probes = len(h.submit.calls)
    assert before.start_note != ""

    state = h.choose(entry, state=True)

    assert len(h.submit.calls) == probes
    assert state.status == msg(key, **fields)
    assert (state.start, state.start_note, state.name) == (before.start, before.start_note, before.name)
    assert list(state.files) == list(before.files)


@pytest.mark.parametrize("typed", [True, False], ids=["name-typed-while-pending", "nothing-typed-while-pending"])
def test_the_name_is_empty_but_editable_while_the_length_is_read_and_a_typed_name_survives_the_default(tmp_path, typed):
    h = StartHarness(tmp_path, lengths={"old1.m4a": 10.0, "new1.m4a": 20.0})
    h.choose_probed(("old1.m4a", 1000.0))
    h.vm.set_name("Old")

    h.pick(("new1.m4a", 3000.0))
    state = h.tick()
    assert state.name == ""
    assert state.name_enabled is True
    if typed:
        h.vm.set_name("Table night")

    state = h.probe()
    assert state.start == "1970-01-01 02:49"
    assert state.name == ("Table night" if typed else "1970-01-01_0249")
    h.vm.start()
    assert h.runner.starts[0][1] == state.name
