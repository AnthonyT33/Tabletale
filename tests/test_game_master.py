"""Who the game master is: the saved choice, the suggestion and the party the local AI is given."""
import json

import pytest

NOTHING = (False, None)
NOT_IN_LIST = (True, None)
PARTY = {"Anthony": "Ra", "Jordan": "Dungeon Master", "Nolan": "Randy"}


def chosen(name):
    return (True, name)


@pytest.mark.parametrize("party, sample, saved, expected", [
    pytest.param(PARTY, "Nolan", chosen("Anthony"), chosen("Anthony"), id="saved-name-wins"),
    pytest.param(PARTY, "Brittany", chosen("Brittany"), chosen("Brittany"), id="saved-name-is-the-sample-person"),
    pytest.param(PARTY, "Nolan", chosen("Gone"), chosen("Nolan"), id="saved-name-no-longer-listed"),
    pytest.param(PARTY, "Nolan", NOT_IN_LIST, NOT_IN_LIST, id="saved-not-in-the-list"),
    pytest.param(PARTY, "Nolan", NOTHING, chosen("Nolan"), id="sample-beats-title"),
    pytest.param(PARTY, "unreadable", NOTHING, chosen("Jordan"), id="unreadable-sample-ignored"),
    pytest.param({"Anthony": "Ra", "Jordan": "game-master"}, None, NOTHING, chosen("Jordan"), id="hyphenated-title"),
    pytest.param({"Anthony": "Ra", "Jordan": "DM"}, None, NOTHING, chosen("Jordan"), id="short-title"),
    pytest.param({"Anthony": "Ra", "Jordan": "G.M."}, None, NOTHING, chosen("Jordan"), id="dotted-title"),
    pytest.param({"Anthony": "DM", "Jordan": "Game Master"}, None, NOTHING, NOTHING, id="two-title-rows"),
])
def test_the_suggestion_prefers_the_saved_choice_then_the_voice_sample_then_the_only_title_row(
        party, sample, saved, expected):
    from core.game_master import suggest

    assert suggest(party, sample, saved) == expected


def test_nothing_is_suggested_from_the_first_row_or_from_an_ordinary_character():
    from core.game_master import suggest
    party = {"Anthony": "Ra", "Jordan": "", "Nolan": "Randy"}

    assert suggest(party, None, NOTHING) == NOTHING


def test_the_party_for_the_ai_blanks_every_title_and_keeps_characters_order_and_the_campaign_file(tmp_path):
    from core.game_master import party_for_ai
    campaign_file = tmp_path / "campaign.toml"
    written = b'[party]\n"Anthony" = "Dungeon Master"\n"Jordan" = ""\n"Nolan" = "Randy"\n'
    campaign_file.write_bytes(written)
    party = {"Anthony": "Dungeon Master", "Jordan": "", "Nolan": "Randy"}

    prepared = party_for_ai(party, "Jordan")

    assert list(prepared.items()) == [("Anthony", ""), ("Jordan", ""), ("Nolan", "Randy")]
    assert campaign_file.read_bytes() == written


@pytest.mark.parametrize("stored, expected", [
    pytest.param(("save", "Zoë Ünal"), chosen("Zoë Ünal"), id="name-with-accents"),
    pytest.param(("save", None), NOT_IN_LIST, id="not-in-the-list"),
    pytest.param(("raw", None), NOTHING, id="missing"),
    pytest.param(("raw", b"{not json"), NOTHING, id="damaged"),
    pytest.param(("raw", b"[1]"), NOTHING, id="not-an-object"),
    pytest.param(("raw", json.dumps({"version": 2, "name": "Jordan"}).encode()), NOTHING, id="wrong-version"),
    pytest.param(("raw", json.dumps({"version": 1, "name": "  "}).encode()), NOTHING, id="blank-name"),
    pytest.param(("raw", json.dumps({"version": 1, "name": "-"}).encode()), NOTHING, id="dash-name"),
    pytest.param(("raw", json.dumps({"version": 1, "name": 7}).encode()), NOTHING, id="number-name"),
    pytest.param(("raw", json.dumps({"version": 1}).encode()), NOTHING, id="no-name"),
])
def test_a_saved_choice_reads_back_as_it_was_and_an_unusable_file_is_no_choice(tmp_path, stored, expected):
    from core.game_master import save_choice, saved_choice
    how, value = stored
    if how == "save":
        save_choice(tmp_path, value)
        assert json.loads((tmp_path / "game_master.json").read_text(encoding="utf-8")) == {
            "version": 1, "name": value}
    elif value is not None:
        (tmp_path / "game_master.json").write_bytes(value)

    assert saved_choice(tmp_path) == expected
