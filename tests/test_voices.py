import pytest


def named(name, character=None, placeholder="Speaker 1"):
    out = {"name": name, "placeholder": placeholder}
    if character is not None:
        out["character"] = character
    return out


@pytest.mark.parametrize("speaker, identity, display, key", [
    pytest.param(named(" Dave ", " Grimble  the\tOld "), ("Dave", "Grimble the Old"),
                 "Grimble the Old (Dave)", "Dave as Grimble the Old", id="a-folded-and-stripped"),
    pytest.param(named("Dave"), None, "Dave", None, id="b-no-character-key"),
    pytest.param(named("Dave", "  "), None, "Dave", None, id="c-blank-character"),
    pytest.param(named("Dave", 5), None, "Dave", None, id="d-non-string-character"),
    pytest.param(named("", "Grimble", "Speaker 7"), None, "Speaker 7", None, id="e-unnamed-player"),
    pytest.param(named("-", "Grimble"), None, "-", None, id="f-dropped-player"),
])
def test_a_row_is_a_character_row_only_with_a_real_player_and_a_non_blank_character(
        speaker, identity, display, key):
    from core.voices import row_identity, speaker_display, voice_key
    assert row_identity(speaker) == identity
    assert speaker_display(speaker) == display
    if key is not None:
        assert voice_key(*identity) == key
        assert voice_key("Dave", "Grimble") == "Dave as Grimble"


@pytest.mark.parametrize("entry, identity", [
    pytest.param({"embedding": [1], "count": 1, "player": "Dave", "character": "Grimble"},
                 ("Dave", "Grimble"), id="a-both-present"),
    pytest.param({"embedding": [1], "count": 1, "player": " Dave ", "character": " Grimble  Old "},
                 ("Dave", "Grimble Old"), id="b-stripped-and-folded"),
    pytest.param({"embedding": [1], "count": 1, "character": "Grimble"}, None, id="c-no-player"),
    pytest.param({"embedding": [1], "count": 1, "player": 3, "character": "Grimble"}, None,
                 id="d-player-is-a-number"),
    pytest.param({"embedding": [1], "count": 1, "player": "Dave", "character": "  "}, None,
                 id="e-blank-character"),
    pytest.param({"embedding": [1], "count": 1, "player": "  ", "character": "Grimble"}, None,
                 id="f-blank-player"),
    pytest.param(["Dave", "Grimble"], None, id="g-a-list"),
])
def test_a_voiceprint_entry_carries_an_identity_only_when_player_and_character_are_real_text(
        entry, identity):
    from core.voices import voice_identity
    assert voice_identity(entry) == identity


TURNS = [[0, 10, "A"], [30, 40, "A"], [10, 20, "B"], [35, 45, "C"], [50, 60, "D"]]
LABELS = ["A", "B", "C", "D", "E"]


@pytest.mark.parametrize("tracks, expected", [
    pytest.param({"A": "t1", "B": "t1", "C": "t1", "E": "t1", "D": "t2"}, [("A", "B"), ("B", "C")],
                 id="a-touching-turns-pair-overlapping-turns-and-other-tracks-do-not"),
    pytest.param({label: None for label in LABELS}, [], id="b-every-track-none"),
    pytest.param({}, [], id="c-no-tracks-known"),
    pytest.param({"A": "", "B": ""}, [], id="d-an-empty-track-id-is-no-track"),
])
def test_two_labels_on_one_per_person_track_whose_talk_never_overlaps_are_suggested_as_one_player(
        tracks, expected):
    from core.voices import suggest_same_player
    assert [tuple(pair) for pair in suggest_same_player(TURNS, LABELS, tracks)] == expected
