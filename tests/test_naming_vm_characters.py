import json

import pytest
from naming_fakes import KEY, NAMES, message, pick, same_as, selected_text
from processing_fakes import PROMPT, FakeEngines, make_cfg, snapshot
from voice_fakes import GRIMBLE_VOICE, character_rig

ABSENT = "<absent>"


def character_voice():
    return message("naming_character_voice", player="Dave", character="Grimble")


def written(rig, label):
    data = rig.speakers()[label]
    return (data["name"], data.get("character", ABSENT), data.get("character_id", ABSENT),
            data["matched_voiceprint"])


def test_a_character_voice_is_shown_as_player_as_character_and_never_offered_as_a_name(tmp_path):
    vm = character_rig(tmp_path).vm()
    cards = vm.state().cards

    assert cards[0].match == message("naming_matched", name=character_voice(), percent=81)
    assert cards[2].match == message("naming_matched", name="Dave", percent=70)
    for i in range(4):
        options = cards[i].options
        assert GRIMBLE_VOICE not in options
        assert options[1:5] == NAMES
    assert selected_text(vm, 0) == "Dave"


@pytest.mark.parametrize("field, value", [
    pytest.param("character", 5, id="character-is-a-number"),
    pytest.param("character_id", [], id="character-id-is-a-list"),
])
def test_a_character_field_of_the_wrong_type_makes_the_session_unreadable_and_writes_nothing(
        tmp_path, field, value):
    from app.naming_vm import NamingUnavailable
    rig = character_rig(tmp_path)
    data = rig.speakers()
    data["SPEAKER_01"][field] = value
    rig.speakers_path.write_text(json.dumps(data), encoding="utf-8")
    before = snapshot(tmp_path)

    with pytest.raises(NamingUnavailable) as caught:
        rig.vm()

    assert caught.value.kind == "naming_unreadable"
    assert snapshot(tmp_path) == before


GRIMBLE = ("Dave", "Grimble", "person-grimble", 0.812)
PLAIN_DAVE = ("Dave", ABSENT, ABSENT, 0.7)
UNNAMED = ("", ABSENT, ABSENT, None)


def edit_nothing(vm):
    pass


def rename_to_ann(vm):
    pick(vm, 0, "Ann")


def rename_and_restore(vm):
    pick(vm, 0, "Ann")
    pick(vm, 0, "Dave")


def copy_character_onto_an_unnamed_card(vm):
    pick(vm, 3, same_as("Speaker 1"))


def copy_character_onto_a_plain_dave(vm):
    pick(vm, 2, same_as("Speaker 1"))


@pytest.mark.parametrize("edit, clean, rows", [
    pytest.param(edit_nothing, True, {"SPEAKER_01": GRIMBLE, "SPEAKER_02": PLAIN_DAVE,
                                      "SPEAKER_03": UNNAMED}, id="a-no-edits-keep-the-character"),
    pytest.param(rename_to_ann, False, {"SPEAKER_01": ("Ann", "", "", None), "SPEAKER_02": PLAIN_DAVE,
                                        "SPEAKER_03": UNNAMED}, id="b-another-name-clears-the-character"),
    pytest.param(rename_and_restore, True, {"SPEAKER_01": GRIMBLE, "SPEAKER_02": PLAIN_DAVE,
                                            "SPEAKER_03": UNNAMED}, id="c-the-loaded-name-restores-it"),
    pytest.param(copy_character_onto_an_unnamed_card, False,
                 {"SPEAKER_01": GRIMBLE, "SPEAKER_02": PLAIN_DAVE,
                  "SPEAKER_03": ("Dave", "Grimble", "person-grimble", None)},
                 id="d-same-as-copies-the-character"),
    pytest.param(copy_character_onto_a_plain_dave, False,
                 {"SPEAKER_01": GRIMBLE, "SPEAKER_02": ("Dave", "Grimble", "person-grimble", None),
                  "SPEAKER_03": UNNAMED}, id="e-same-as-changes-a-plain-card-and-drops-its-match"),
])
def test_the_character_of_each_card_is_written_from_the_resolved_name_and_the_dialog_notices_a_change(
        tmp_path, edit, clean, rows):
    rig = character_rig(tmp_path)
    vm = rig.vm()

    edit(vm)
    assert vm.request_close() is clean
    if not clean:
        vm.answer_discard(False)
    vm.request_save()
    vm.answer_save(True)

    for label, expected in rows.items():
        assert written(rig, label) == expected, label
    assert rig.saved == [rig.session]


def modal_after(tmp_path, edit):
    rig = character_rig(tmp_path)
    vm = rig.vm()
    edit(vm)
    vm.request_save()
    return rig, vm, vm.state().modal_text


def zed_on_card_one(vm):
    pick(vm, 1, "Zed")


def music_on_card_two(vm):
    pick(vm, 2, message("naming_music"))


def ann_on_card_zero(vm):
    pick(vm, 0, "Ann")


@pytest.mark.parametrize("edit, expected", [
    pytest.param(zed_on_card_one, lambda: message("naming_save_confirm_voices", names="Dave, Zed",
                                                  characters=GRIMBLE_VOICE), id="a-players-and-characters"),
    pytest.param(music_on_card_two, lambda: message("naming_save_confirm_voices",
                                                    names=message("naming_none_listed"),
                                                    characters=GRIMBLE_VOICE), id="b-no-player-voices"),
    pytest.param(ann_on_card_zero, lambda: message("naming_save_confirm", names="Ann, Dave"),
                 id="c-no-character-keeps-the-old-text"),
])
def test_the_confirmation_names_the_players_own_voices_and_the_character_voices_apart(
        tmp_path, edit, expected):
    _, vm, text = modal_after(tmp_path, edit)

    assert vm.state().modal == "save_confirm"
    assert text == expected()


def test_the_list_the_dialog_confirmed_is_what_the_relabel_run_folds_for_players_and_characters(tmp_path):
    from core.processing import Processor
    rig = character_rig(tmp_path, dave_sources=["X/L9"])
    vm = rig.vm()
    pick(vm, 1, "Zed")
    vm.request_save()
    confirmed = vm.state().modal_text
    vm.answer_save(True)
    assert confirmed == message("naming_save_confirm_voices", names="Dave, Zed", characters=GRIMBLE_VOICE)

    log = []
    prompt = tmp_path / "summary_prompt.md"
    prompt.write_text(PROMPT, encoding="utf-8")
    notes = tmp_path / "campaign_notes.md"
    notes.write_text("notes", encoding="utf-8")
    Processor(rig.session, make_cfg(), engines=FakeEngines(log), voiceprints_path=rig.voiceprints,
              prompt_path=prompt, notes_path=notes, environ={},
              on_notice=lambda kind, detail: log.append(("notice", kind, detail))).run(relabel=True)

    assert [e for e in log if e[0] == "notice"] == [
        ("notice", "voiceprints_saved", ["Dave", GRIMBLE_VOICE, "Zed"])]
    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Dave"]["sources"] == ["X/L9", f"{KEY}/SPEAKER_02"]
    assert prints["Dave"]["count"] == 3
    assert prints[GRIMBLE_VOICE]["count"] == 2
    assert prints[GRIMBLE_VOICE]["sources"] == [f"{KEY}/SPEAKER_01"]
    assert (prints[GRIMBLE_VOICE]["player"], prints[GRIMBLE_VOICE]["character"]) == ("Dave", "Grimble")
