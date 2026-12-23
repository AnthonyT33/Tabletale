import pytest
from naming_fakes import message
from processing_fakes import dump
from resplit_fakes import make_resplit_session, write_run
from test_naming_vm_voices import FOUR, rig_with_voices


def recorded(low, high, players=None, source="campaign"):
    record = {"min": low, "max": high, "source": source}
    return record if players is None else {**record, "players": players}


def build(session, **kwargs):
    from app.resplit_vm import ResplitViewModel
    return ResplitViewModel(session, lambda folder, count: None, **kwargs)


@pytest.mark.parametrize("kwargs, saved, count, expected", [
    pytest.param({"requested": recorded(4, 5, 4)}, 5, None, "5", id="live-changed"),
    pytest.param({"requested": recorded(5, 6, 4), "source": "import"}, 5, None, "6", id="import-changed"),
    pytest.param({"requested": recorded(7, 8, 5, "resplit")}, 5, None, "7", id="not-changed"),
    pytest.param({"requested": recorded(4, 5, 4)}, 5, 8, "8", id="split-further-wins"),
    pytest.param({"requested": recorded(4, 5)}, None, None, "4", id="none-saved"),
])
def test_the_resplit_box_opens_with_the_pending_headcount_unless_split_further_gave_a_count(
        tmp_path, kwargs, saved, count, expected):
    session = make_resplit_session(tmp_path, **kwargs)
    if saved is not None:
        dump(session / "session_players.json", {"players": saved})
    extra = {} if count is None else {"count": count}

    assert build(session, **extra).state().count == expected


def test_the_resplit_dialog_says_the_number_came_from_the_sessions_players(tmp_path):
    session = make_resplit_session(tmp_path, requested=recorded(5, 6, 5, "session"))

    assert message("voices_from_session") in build(session).state().voices


def test_the_naming_screen_says_the_number_came_from_the_sessions_players(tmp_path):
    rig = rig_with_voices(tmp_path, len(FOUR))
    write_run(rig.work, FOUR, requested=recorded(4, 5, 4, "session"))

    assert message("voices_from_session") in rig.vm().state().voices
