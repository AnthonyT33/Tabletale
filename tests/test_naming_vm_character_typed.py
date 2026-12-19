import json

import pytest
from naming_fakes import message, pick, same_as
from processing_fakes import dump, snapshot
from voice_fakes import ABSENT, add_people, cc_rig, character_rig, vp, written


def own():
    return message("naming_own_voice")


def save(vm):
    vm.request_save()
    text = vm.state().modal_text
    vm.answer_save(True)
    return text


def character_text(vm, i):
    card = vm.state().cards[i]
    return card.character_options[card.character_selected]


def memory_rig(tmp_path):
    return cc_rig(tmp_path)


def plain_rig(tmp_path):
    return character_rig(tmp_path)


def rig_with_another_players_zook(tmp_path):
    rig = character_rig(tmp_path)
    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    prints["Ann as ZOOK"] = vp([0, 0, 0, 1], 1, None, "Ann", "ZOOK")
    dump(rig.voiceprints, prints)
    return rig


@pytest.mark.parametrize("setup, typed, shown, row", [
    pytest.param(memory_rig, "  Old   Tom ", "Old Tom", ("Dave", "Old Tom", "", None),
                 id="a-typed-text-is-folded-and-becomes-a-new-option"),
    pytest.param(memory_rig, "THORIN", "Thorin", ("Dave", "Thorin", "person-thorin", None),
                 id="b-a-typed-name-matches-an-option-without-case-and-takes-its-id"),
    pytest.param(memory_rig, "person-thorin", "person-thorin", ("Dave", "person-thorin", "", None),
                 id="c-typed-text-is-never-an-id"),
    pytest.param(plain_rig, "grimble", "Grimble", ("Dave", "Grimble", "", None),
                 id="d-a-typed-name-merges-with-the-players-voiceprint-character"),
    pytest.param(memory_rig, "Mira", "Mira", ("Dave", "Mira", "", None),
                 id="e-another-players-person-is-not-matched"),
    pytest.param(rig_with_another_players_zook, "zook", "zook", ("Dave", "zook", "", None),
                 id="f-another-players-voiceprint-character-is-not-merged"),
    pytest.param(memory_rig, "  OWN VOICE (NOT A CHARACTER) ", own(), ("Dave", ABSENT, ABSENT, 0.7),
                 id="g-the-own-voice-text-in-any-case-is-own-voice-not-a-new-character"),
])
def test_a_typed_character_merges_with_what_is_known_for_that_player_and_never_becomes_an_id(
        tmp_path, setup, typed, shown, row):
    rig = setup(tmp_path)
    vm = rig.vm()
    options_before = list(vm.state().cards[2].character_options)
    memory_before = snapshot(rig.campaign / "memory") if (rig.campaign / "memory").exists() else None

    vm.type_character(2, typed)

    state = vm.state()
    assert state.modal is None and state.notice == ""
    assert character_text(vm, 2) == shown
    options = state.cards[2].character_options
    assert options.count(shown) == 1
    assert len(options) in (len(options_before), len(options_before) + 1)
    assert options[0] == own()
    assert state.cards[2].character_names == options[1:]
    save(vm)
    assert written(rig, "SPEAKER_02") == row
    if memory_before is not None:
        assert snapshot(rig.campaign / "memory") == memory_before


@pytest.mark.parametrize("blank", ["", "   ", "\t\n "])
def test_a_blank_character_entry_changes_nothing_and_clears_an_old_notice_without_setting_a_new_one(
        tmp_path, blank):
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    vm.type_character(2, "Thorin")
    rig.player.play_result = False
    vm.play(1)
    assert vm.state().notice == message("naming_clip_failed")
    cards_before, names_before = vm.state().cards, vm.state().names

    vm.type_character(2, blank)

    state = vm.state()
    assert state.cards == cards_before
    assert state.names == names_before
    assert state.modal is None
    assert state.notice == ""
    assert character_text(vm, 2) == "Thorin"


def open_new_name(vm):
    pick(vm, 3, message("naming_new"))


def open_save_confirm(vm):
    vm.request_save()


def open_discard_confirm(vm):
    vm.type_character(2, "Thorin")
    assert vm.request_close() is False


def finish(vm):
    vm.request_save()
    vm.answer_save(True)
    assert vm.state().finished is True


@pytest.mark.parametrize("make_busy", [
    pytest.param(open_new_name, id="while-the-new-name-question-is-open"),
    pytest.param(open_save_confirm, id="while-the-save-question-is-open"),
    pytest.param(open_discard_confirm, id="while-the-discard-question-is-open"),
    pytest.param(finish, id="after-the-screen-finished"),
])
def test_a_typed_character_is_ignored_while_a_question_is_open_and_after_finishing_but_bad_input_still_raises(
        tmp_path, make_busy):
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    make_busy(vm)
    before, written_bytes = vm.state(), rig.bytes()

    vm.type_character(0, "Thorin")
    assert vm.state() == before
    assert rig.bytes() == written_bytes

    for card, text in ((4, "x"), (-1, "x"), (0, 3), (0, None)):
        with pytest.raises(ValueError):
            vm.type_character(card, text)
        assert vm.state() == before
        assert rig.bytes() == written_bytes


@pytest.mark.parametrize("make_off", [
    pytest.param(lambda vm: pick(vm, 1, message("naming_music")), id="music-card"),
    pytest.param(lambda vm: pick(vm, 1, same_as("Speaker 1")), id="same-as-card"),
])
def test_typing_a_character_on_a_card_whose_box_is_off_changes_nothing(tmp_path, make_off):
    vm = cc_rig(tmp_path).vm()
    make_off(vm)
    before = vm.state()
    assert before.cards[1].character_enabled is False

    vm.type_character(1, "Pip")

    assert vm.state() == before


def test_choosing_a_character_past_the_end_is_refused_and_no_choice_on_an_enabled_card_opens_a_question(tmp_path):
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    before = rig.bytes()
    with pytest.raises(ValueError):
        vm.choose_character(0, len(vm.state().cards[0].character_options))
    assert rig.bytes() == before

    for i, card in enumerate(vm.state().cards):
        for k in range(len(card.character_options)):
            vm.choose_character(i, k)
            assert vm.state().modal is None, (i, k)


def a_type_thorin_then_pick_dave(vm):
    vm.type_character(1, "Thorin")
    pick(vm, 1, "Dave")


def b_pick_grimble_then_type_the_player_ann(vm):
    vm.choose_character(1, vm.state().cards[1].character_options.index("Grimble"))
    vm.type_name(1, "Ann")


def c_type_pip_then_pick_dave(vm):
    vm.type_character(1, "Pip")
    pick(vm, 1, "Dave")


def d_own_voice_then_pick_dave(vm):
    vm.choose_character(1, 0)
    pick(vm, 1, "Dave")


def e_card_zero_to_unnamed_type_zook_then_dave_again(vm):
    vm.choose(0, 0)
    vm.type_character(0, "Zook")
    pick(vm, 0, "Dave")


def f_card_zero_to_unnamed_then_dave_again(vm):
    vm.choose(0, 0)
    pick(vm, 0, "Dave")


def g_type_mira_then_pick_dave(vm):
    vm.type_character(1, "Mira")
    pick(vm, 1, "Dave")


@pytest.mark.parametrize("steps, label, row", [
    pytest.param(a_type_thorin_then_pick_dave, "SPEAKER_00", ("Dave", "Thorin", "person-thorin"),
                 id="a-a-character-typed-on-unnamed-is-matched-again-for-the-new-player"),
    pytest.param(b_pick_grimble_then_type_the_player_ann, "SPEAKER_00", ("Ann", "Grimble", "person-grimble"),
                 id="b-a-picked-unassigned-person-keeps-its-id-for-any-player"),
    pytest.param(c_type_pip_then_pick_dave, "SPEAKER_00", ("Dave", "Pip", ""),
                 id="c-an-unknown-typed-character-stays-without-an-id"),
    pytest.param(d_own_voice_then_pick_dave, "SPEAKER_00", ("Dave", "", ""),
                 id="d-own-voice-stays-own-voice"),
    pytest.param(e_card_zero_to_unnamed_type_zook_then_dave_again, "SPEAKER_01", ("Dave", "Zook", "person-zook"),
                 id="e-a-typed-character-beats-the-loaded-restore"),
    pytest.param(f_card_zero_to_unnamed_then_dave_again, "SPEAKER_01", ("Dave", "Grimble", "person-grimble"),
                 id="f-own-voice-on-unnamed-lets-the-loaded-restore-apply"),
    pytest.param(g_type_mira_then_pick_dave, "SPEAKER_00", ("Dave", "Mira", ""),
                 id="g-a-name-of-another-players-person-is-never-matched-across-players"),
])
def test_a_character_set_on_an_unnamed_card_survives_the_player_being_chosen_and_is_matched_for_that_player(
        tmp_path, steps, label, row):
    rig = cc_rig(tmp_path)
    vm = rig.vm()

    steps(vm)
    save(vm)

    assert tuple("" if v == ABSENT else v for v in written(rig, label)[:3]) == row


def test_a_character_without_a_player_is_refused_at_save_with_a_notice_and_counts_as_a_change(tmp_path):
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    vm.type_character(1, "Pip")
    before = rig.bytes()

    vm.request_save()

    state = vm.state()
    assert state.notice == message("naming_character_without_player", title="Speaker 2", character="Pip")
    assert state.modal is None
    assert rig.bytes() == before

    assert vm.request_close() is False
    assert vm.state().modal == "discard_confirm"
    assert vm.answer_discard(False) is False
    vm.choose_character(1, 0)
    vm.request_save()
    assert vm.state().modal == "save_confirm"


def rig_with_two_unassigned_zooks(tmp_path):
    rig = cc_rig(tmp_path)
    add_people(rig.campaign, ("person-zook-2", "Zook", "npc", "", ""))
    return rig


def second_zook(vm, i):
    return [k for k, text in enumerate(vm.state().cards[i].character_options) if text == "Zook"][1]


def test_accepting_the_shown_text_of_a_picked_second_person_with_the_same_name_keeps_that_person(tmp_path):
    rig = rig_with_two_unassigned_zooks(tmp_path)
    vm = rig.vm()
    vm.choose_character(2, second_zook(vm, 2))
    picked = vm.state().cards[2].character_selected
    assert vm.request_close() is False
    vm.answer_discard(False)

    vm.type_character(2, "Zook")

    assert vm.state().cards[2].character_selected == picked
    assert vm.request_close() is False
    vm.answer_discard(False)
    save(vm)
    assert written(rig, "SPEAKER_02") == ("Dave", "Zook", "person-zook-2", None)


def test_accepting_the_shown_text_of_a_loaded_character_without_an_id_gains_no_id_and_is_no_change(tmp_path):
    rig = rig_with_two_unassigned_zooks(tmp_path)
    data = rig.speakers()
    data["SPEAKER_02"]["character"] = "Zook"
    rig.speakers_path.write_text(json.dumps(data), encoding="utf-8")
    vm = rig.vm()
    selected = vm.state().cards[2].character_selected
    assert character_text(vm, 2) == "Zook"
    assert vm.request_close() is True

    vm.type_character(2, "Zook")

    assert vm.state().cards[2].character_selected == selected
    assert vm.request_close() is True
    assert vm.state().modal is None
    vm.request_save()
    vm.answer_save(True)
    name, character, character_id, _ = written(rig, "SPEAKER_02")
    assert (name, character) == ("Dave", "Zook")
    assert character_id in (ABSENT, "")
