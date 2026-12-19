import pytest
from resplit_fakes import make_resplit_session


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def build(session, **kwargs):
    from app.resplit_vm import ResplitViewModel
    calls = []
    vm = ResplitViewModel(session, lambda folder, count: calls.append((folder, count)), **kwargs)
    return vm, calls


def four_voices_looked_for_four_to_five(root, **kwargs):
    return make_resplit_session(root, labels=("A", "B", "C", "D"),
                                requested={"min": 4, "max": 5, "source": "campaign"}, **kwargs)


@pytest.mark.parametrize("source", [None, "import"], ids=["a-live-session", "b-import"])
def test_a_given_count_replaces_the_run_prefill_and_the_help_explains_why(tmp_path, source):
    session = four_voices_looked_for_four_to_five(tmp_path, source=source)
    assert build(session)[0].state().count == "4"

    state = build(session, count=5)[0].state()

    assert state.count == "5"
    assert state.help == message("resplit_help_split")
    assert state.title == message("resplit_title", session=session.name)


def test_an_import_with_a_given_count_still_shows_the_voice_sample_row(tmp_path):
    session = four_voices_looked_for_four_to_five(tmp_path, source="import")

    assert build(session, count=5)[0].state().sample_shown is True


def test_confirming_without_typing_starts_the_re_split_with_the_given_count(tmp_path):
    session = four_voices_looked_for_four_to_five(tmp_path)
    vm, calls = build(session, count=5)

    vm.request_start()
    assert vm.state().modal_text == message("resplit_confirm", low=5, high=6)
    vm.answer_start(True)

    assert calls == [(session, 5)]


@pytest.mark.parametrize("bad", [True, "5", 5.0], ids=["a-bool", "b-text", "c-float"])
def test_a_given_count_that_is_not_a_whole_number_type_is_a_programming_error(tmp_path, bad):
    session = four_voices_looked_for_four_to_five(tmp_path)

    with pytest.raises(ValueError):
        build(session, count=bad)
