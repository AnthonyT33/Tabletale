import pytest
from resplit_fakes import CLUSTERS_NOTE, make_resplit_session


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def build(session):
    from app.resplit_vm import ResplitViewModel
    calls = []
    vm = ResplitViewModel(session, lambda folder, count: calls.append((folder, count)))
    return vm, calls


def recorded(low, high, source="campaign"):
    return {"min": low, "max": high, "source": source}


@pytest.mark.parametrize("kwargs, count, voices, alert, help_key", [
    pytest.param({"requested": recorded(4, 5), "labels": ("A", "B")}, "4",
                 [("voices_below", {"found": 2, "low": 4, "high": 5}), ("voices_from_campaign", {})], True,
                 "resplit_help_live", id="a-found-fewer-than-asked-prefills-the-recorded-minimum"),
    pytest.param({"labels": ("A", "B", "C")}, "3", [("voices_found", {"found": 3})], False,
                 "resplit_help_live", id="b-an-old-file-prefills-the-found-count"),
    pytest.param({"requested": recorded(0, 0), "labels": ("A", "B", "C")}, "3",
                 [("voices_no_count", {"found": 3})], False, "resplit_help_live",
                 id="c-no-count-recorded-prefills-the-found-count"),
    pytest.param({"diarization": "missing"}, "", [("voices_unknown", {})], False, "resplit_help_live",
                 id="d-an-unreadable-file-leaves-the-box-empty"),
    pytest.param({"requested": recorded(4, 5, "resplit"), "labels": ("A", "B", "C", "D"), "source": "import"},
                 "4", [("voices_in_range", {"found": 4, "low": 4, "high": 5}), ("voices_from_resplit", {})],
                 False, "resplit_help_import", id="e-an-import-gets-the-import-help"),
    pytest.param({"manifest": "bad"}, "2", [("voices_found", {"found": 2})], False, "resplit_help_unknown",
                 id="f-an-unreadable-manifest-gets-the-neutral-help"),
])
def test_the_dialog_opens_with_the_voices_line_the_prefilled_count_and_the_help_for_its_kind_of_session(
        tmp_path, kwargs, count, voices, alert, help_key):
    session = make_resplit_session(tmp_path, **kwargs)
    parts = [message(key, **fields) for key, fields in voices]

    state = build(session)[0].state()

    assert state.title == message("resplit_title", session=session.name)
    assert state.count == count
    assert state.alert is alert
    assert state.help == message(help_key)
    assert state.voices.startswith(parts[0])
    assert [state.voices.index(part) for part in parts] == sorted(state.voices.index(part) for part in parts)
    if "requested" not in kwargs:
        assert state.voices == parts[0]
    assert state.notes == ""
    assert not state.notice and not state.modal and state.finished is False


def test_stored_notes_show_under_their_heading_one_per_line(tmp_path):
    session = make_resplit_session(tmp_path, notes=[CLUSTERS_NOTE, "Too few speakers"])

    state = build(session)[0].state()

    assert state.notes.splitlines() == [message("engine_notes_heading"), CLUSTERS_NOTE, "Too few speakers"]


def test_a_typed_count_is_confirmed_once_then_started_once_and_the_dialog_is_finished(tmp_path):
    session = make_resplit_session(tmp_path)
    vm, calls = build(session)

    vm.set_count(" 5 ")
    vm.request_start()
    state = vm.state()
    assert state.modal == "resplit_confirm"
    assert state.modal_text == message("resplit_confirm", low=5, high=6)
    assert calls == []

    vm.answer_start(True)
    assert calls == [(session, 5)]
    assert vm.state().finished is True

    vm.request_start()
    vm.answer_start(True)
    assert calls == [(session, 5)]


def test_answering_no_closes_the_question_without_starting_and_an_answer_with_no_question_does_nothing(tmp_path):
    vm, calls = build(make_resplit_session(tmp_path))
    vm.answer_start(True)
    assert calls == [] and vm.state().finished is False

    vm.set_count("5")
    vm.request_start()
    vm.answer_start(False)

    state = vm.state()
    assert calls == []
    assert not state.modal
    assert state.finished is False


@pytest.mark.parametrize("text", ["", "0", "21", "020", "4.5", "abc", "\u0664", "-3"])
def test_a_count_that_is_not_a_whole_number_from_1_to_20_shows_the_notice_and_opens_no_question(tmp_path, text):
    vm, calls = build(make_resplit_session(tmp_path))

    vm.set_count(text)
    vm.request_start()

    state = vm.state()
    assert state.notice == message("resplit_bad_count")
    assert not state.modal
    assert calls == []


def test_a_count_that_is_not_text_is_a_programming_error(tmp_path):
    vm, _ = build(make_resplit_session(tmp_path))
    with pytest.raises(ValueError):
        vm.set_count(4)


@pytest.mark.parametrize("text, low, high", [("1", 1, 2), ("20", 20, 21)])
def test_the_edge_counts_one_and_twenty_are_accepted(tmp_path, text, low, high):
    vm, calls = build(make_resplit_session(tmp_path))

    vm.set_count(text)
    vm.request_start()

    state = vm.state()
    assert state.modal == "resplit_confirm"
    assert state.modal_text == message("resplit_confirm", low=low, high=high)
    assert not state.notice
