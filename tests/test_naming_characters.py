import copy

import numpy as np
import pytest
from voice_fakes import GRIMBLE_VOICE, char_row, eye, vp

from core.naming import build_speakers, planned_voiceprints, update_voiceprints

SESSION = "S"


def test_a_character_row_folds_into_its_own_entry_and_never_into_the_players_own():
    voiceprints = {"Dave": vp([0, 0, 1, 0], 2, ["X/L9"])}
    speakers = {"L0": char_row("Dave", "Grimble"), "L1": char_row("Dave")}

    saved = update_voiceprints(voiceprints, speakers, ["L0", "L1"], eye(), session=SESSION)

    assert saved == [GRIMBLE_VOICE, "Dave"]
    character = voiceprints[GRIMBLE_VOICE]
    assert list(character) == ["embedding", "count", "sources", "player", "character"]
    assert character["embedding"] == pytest.approx([1, 0, 0, 0])
    assert character["count"] == 1
    assert character["sources"] == ["S/L0"]
    assert (character["player"], character["character"]) == ("Dave", "Grimble")
    dave = voiceprints["Dave"]
    assert dave["count"] == 3
    assert dave["sources"] == ["X/L9", "S/L1"]
    assert dave["embedding"] == pytest.approx([0, 1 / 3, 2 / 3, 0])
    assert set(dave) == {"embedding", "count", "sources"}
    assert speakers["L0"]["saved_voiceprint"] == GRIMBLE_VOICE
    assert speakers["L1"]["saved_voiceprint"] == "Dave"


def test_a_second_character_save_folds_into_the_existing_character_entry_and_keeps_its_identity():
    voiceprints = {GRIMBLE_VOICE: vp([0, 1, 0, 0], 1, ["X/L9"], "Dave", "Grimble")}
    speakers = {"L0": char_row("Dave", "Grimble")}

    assert update_voiceprints(voiceprints, speakers, ["L0"], eye(), session=SESSION) == [GRIMBLE_VOICE]

    entry = voiceprints[GRIMBLE_VOICE]
    assert entry["count"] == 2
    assert entry["sources"] == ["X/L9", "S/L0"]
    assert entry["embedding"] == pytest.approx([0.5, 0.5, 0, 0])
    assert (entry["player"], entry["character"]) == ("Dave", "Grimble")


def entry_for(**kw):
    return vp([0, 1, 0, 0], 1, **kw)


def case_plain_row_over_a_character_entry():
    return ({GRIMBLE_VOICE: entry_for(player="Dave", character="Grimble")},
            char_row(GRIMBLE_VOICE), [], False)


def case_character_row_over_a_plain_entry():
    return {GRIMBLE_VOICE: entry_for()}, char_row("Dave", "Grimble"), [], False


def case_character_row_over_another_players_entry():
    return ({GRIMBLE_VOICE: entry_for(player="Ann", character="Grimble")},
            char_row("Dave", "Grimble"), [], False)


def case_a_recorded_source_is_repaired_not_recounted():
    return ({GRIMBLE_VOICE: entry_for(sources=["S/L0"], player="Dave", character="Grimble")},
            char_row("Dave", "Grimble"), [], GRIMBLE_VOICE)


def case_an_earlier_plain_save_does_not_block_the_character_key():
    return ({"Dave": entry_for(sources=["S/L0"])},
            char_row("Dave", "Grimble", saved_voiceprint="Dave"), [GRIMBLE_VOICE], GRIMBLE_VOICE)


def case_row_fields_never_name_the_entry():
    return {}, char_row("Dave", "Grimble", voice="Ann", player="Ann"), [GRIMBLE_VOICE], GRIMBLE_VOICE


@pytest.mark.parametrize("make", [
    pytest.param(case_plain_row_over_a_character_entry, id="a-identity-guard-plain-row"),
    pytest.param(case_character_row_over_a_plain_entry, id="b-identity-guard-plain-entry"),
    pytest.param(case_character_row_over_another_players_entry, id="c-identity-guard-other-player"),
    pytest.param(case_a_recorded_source_is_repaired_not_recounted, id="d-recorded-source-repaired"),
    pytest.param(case_an_earlier_plain_save_does_not_block_the_character_key, id="e-plain-save-first"),
    pytest.param(case_row_fields_never_name_the_entry, id="f-row-voice-and-player-ignored"),
])
def test_an_entry_whose_recorded_identity_differs_is_skipped_and_the_key_is_derived_from_the_row_alone(make):
    existing, speaker, returned, saved_after = make()
    voiceprints = copy.deepcopy(existing)
    speakers = {"L0": speaker}

    assert update_voiceprints(voiceprints, speakers, ["L0"], eye(), session=SESSION) == returned

    assert speakers["L0"]["saved_voiceprint"] == saved_after
    for key, entry in existing.items():
        assert voiceprints[key] == entry
    if returned:
        entry = voiceprints[GRIMBLE_VOICE]
        assert (entry["player"], entry["character"]) == ("Dave", "Grimble")
        assert entry["count"] == 1
        assert sorted(voiceprints) == sorted([*existing, GRIMBLE_VOICE])
    else:
        assert sorted(voiceprints) == sorted(existing)


def test_planned_voices_splits_players_from_character_voices_and_changes_nothing():
    from core.naming import planned_voices
    speakers = {"L0": char_row("Dave", "Grimble"), "L1": char_row("Dave"),
                "L2": char_row("Ann", "Zook"), "L3": char_row(GRIMBLE_VOICE)}
    labels = ["L0", "L1", "L2", "L3"]
    voiceprints = {}
    originals = copy.deepcopy((voiceprints, speakers))
    centroids = eye()
    before = centroids.copy()

    players, characters = planned_voices(voiceprints, speakers, labels, centroids, session=SESSION)

    assert list(players) == ["Dave"]
    assert [tuple(c) for c in characters] == [("Ann", "Zook"), ("Dave", "Grimble")]
    planned = planned_voiceprints(voiceprints, speakers, labels, centroids, session=SESSION)
    assert planned == ["Ann as Zook", "Dave", GRIMBLE_VOICE]
    assert planned == sorted(set(update_voiceprints(
        copy.deepcopy(voiceprints), copy.deepcopy(speakers), labels, centroids, session=SESSION)))
    assert (voiceprints, speakers) == originals
    assert np.array_equal(centroids, before)


def test_an_auto_matched_character_voice_becomes_the_player_name_plus_a_character():
    voiceprints = {"Dave": vp([1, 0, 0], 1),
                   GRIMBLE_VOICE: vp([0, 1, 0], 1, None, "Dave", "Grimble")}
    centroids = np.array([[1, 0, 0], [0, 1, 0]], np.float32)
    turns = [[0, 10, "L0"], [20, 40, "L1"]]

    speakers = build_speakers(["L0", "L1"], centroids, turns, voiceprints, 0.5)

    plain, character = speakers["L0"], speakers["L1"]
    assert list(plain) == ["name", "placeholder", "talk_minutes", "sample_clip", "matched_voiceprint",
                           "saved_voiceprint"]
    assert plain["name"] == "Dave"
    assert list(character) == ["name", "placeholder", "talk_minutes", "sample_clip", "matched_voiceprint",
                               "saved_voiceprint", "character", "character_id"]
    assert character["name"] == "Dave"
    assert character["character"] == "Grimble"
    assert character["character_id"] == ""
    assert character["matched_voiceprint"] == pytest.approx(1.0)
