import pytest
from naming_fakes import (NAMES, NamingRig, card_options, default_speakers, message, option, pick, same_as,
                          selected_text)


def twin(tmp_path, **kwargs):
    typed_rig, prompt_rig = NamingRig(tmp_path / "typed", **kwargs), NamingRig(tmp_path / "prompt", **kwargs)
    return typed_rig, typed_rig.vm(), prompt_rig, prompt_rig.vm()


def prompt_name(vm, i, text):
    vm.choose(i, option(vm, i, message("naming_new")))
    vm.answer_new_name(text)


def lowercase_dave_speakers():
    speakers = default_speakers()
    speakers["SPEAKER_01"]["name"] = "dave"
    return speakers


def test_a_typed_unknown_name_becomes_a_new_player_in_every_list_and_writes_nothing(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    speakers_before, voiceprints_before = rig.bytes(), rig.voiceprints.read_bytes()

    assert vm.type_name(1, "  Bo \t Rin ") is None

    state = vm.state()
    assert state.modal is None
    assert state.notice == ""
    for card in state.cards:
        assert card.options[1:6] == [*NAMES, "Bo Rin"]
        assert card.options[6] == message("naming_new")
        assert card.options[7] == message("naming_music")
    assert selected_text(vm, 1) == "Bo Rin"
    assert state.cards[1].character_enabled is True
    assert state.cards[1].character_selected == 0
    assert rig.bytes() == speakers_before
    assert rig.voiceprints.read_bytes() == voiceprints_before
    assert rig.saved == []


@pytest.mark.parametrize("card, text", [
    pytest.param(1, "Bo Rin", id="plain-new-name"),
    pytest.param(1, "  Bo \t Rin ", id="new-name-with-stray-whitespace"),
    pytest.param(1, "zed", id="existing-name-lower-case"),
    pytest.param(1, "DAVE", id="existing-name-upper-case"),
    pytest.param(1, "Eve", id="another-new-name"),
    pytest.param(1, " - ", id="the-music-marker"),
    pytest.param(0, "Bo Rin", id="renaming-a-named-card"),
    pytest.param(0, "dave", id="own-name-in-lower-case"),
    pytest.param(3, "ann", id="existing-name-on-another-card"),
])
def test_the_typed_path_ends_in_the_same_screen_and_the_same_save_as_the_new_name_prompt(tmp_path, card, text):
    typed_rig, typed, prompt_rig, prompted = twin(tmp_path)

    typed.type_name(card, text)
    prompt_name(prompted, card, text)

    assert typed.state() == prompted.state()
    assert typed.state().modal is None

    typed.request_save()
    prompted.request_save()
    assert typed.state().modal == prompted.state().modal == "save_confirm"
    assert typed.state().modal_text == prompted.state().modal_text

    typed.answer_save(True)
    prompted.answer_save(True)
    assert typed_rig.bytes() == prompt_rig.bytes()
    assert len(typed_rig.saved) == len(prompt_rig.saved) == 1


@pytest.mark.parametrize("typed, expected", [
    pytest.param("zed", "Zed", id="lower-case"),
    pytest.param("  aNN ", "Ann", id="mixed-case-with-spaces"),
])
def test_a_typed_existing_name_in_any_case_picks_that_player_without_a_duplicate(tmp_path, typed, expected):
    vm = NamingRig(tmp_path).vm()
    options_before = [card.options for card in vm.state().cards]
    names_before = vm.state().names

    vm.type_name(1, typed)

    assert selected_text(vm, 1) == expected
    assert [card.options for card in vm.state().cards] == options_before
    assert vm.state().names == names_before == NAMES
    assert vm.state().notice == ""


def test_a_typed_name_matching_several_listed_names_picks_the_first_in_list_order(tmp_path):
    vm = NamingRig(tmp_path, speakers=lowercase_dave_speakers()).vm()
    options = card_options(vm, 1)
    assert options.index("Dave") < options.index("dave")
    names_before = vm.state().names

    vm.type_name(1, "DAVE")

    assert selected_text(vm, 1) == "Dave"
    assert card_options(vm, 1) == options
    assert vm.state().names == names_before
    assert vm.state().notice == ""


@pytest.mark.parametrize("blank", ["", "   ", "\t\n "])
def test_a_blank_entry_changes_nothing_and_clears_an_old_notice_without_setting_a_new_one(tmp_path, blank):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    pick(vm, 1, "Zed")
    rig.player.play_result = False
    vm.play(1)
    assert vm.state().notice == message("naming_clip_failed")
    cards_before, names_before = vm.state().cards, vm.state().names

    vm.type_name(1, blank)

    state = vm.state()
    assert state.cards == cards_before
    assert state.names == names_before
    assert state.modal is None
    assert state.notice == ""


@pytest.mark.parametrize("dash", ["-", "  - "])
def test_a_typed_dash_is_refused_with_the_bad_name_notice_and_nothing_changes(tmp_path, dash):
    vm = NamingRig(tmp_path).vm()
    pick(vm, 1, "Zed")
    cards_before, names_before = vm.state().cards, vm.state().names

    vm.type_name(1, dash)

    state = vm.state()
    assert state.notice == message("naming_bad_name")
    assert state.cards == cards_before
    assert state.names == names_before
    assert state.modal is None


def test_the_unnamed_text_in_any_case_picks_unnamed_exactly_like_choosing_it(tmp_path):
    _, typed, _, chosen = twin(tmp_path)
    pick(typed, 1, "Zed")
    pick(chosen, 1, "Zed")

    typed.type_name(1, f"  {message('naming_unnamed').upper()} ")
    chosen.choose(1, 0)

    assert selected_text(typed, 1) == message("naming_unnamed")
    assert typed.state() == chosen.state()


def test_the_music_text_in_any_case_picks_music_exactly_like_choosing_it(tmp_path):
    _, typed, _, chosen = twin(tmp_path)

    typed.type_name(1, message("naming_music").upper())
    pick(chosen, 1, message("naming_music"))

    assert selected_text(typed, 1) == message("naming_music")
    assert typed.state() == chosen.state()


def test_a_same_as_text_in_any_case_picks_it_and_repoints_the_cards_that_followed_this_one(tmp_path):
    _, typed, _, chosen = twin(tmp_path)
    for vm in (typed, chosen):
        pick(vm, 3, same_as("Speaker 2"))
        assert selected_text(vm, 3) == same_as("Speaker 2")

    typed.type_name(1, same_as("Speaker 1").lower())
    pick(chosen, 1, same_as("Speaker 1"))

    assert selected_text(typed, 1) == same_as("Speaker 1")
    assert selected_text(typed, 3) == same_as("Speaker 1")
    assert typed.state() == chosen.state()


def test_the_new_name_text_changes_nothing_and_opens_no_prompt_and_adds_no_player(tmp_path):
    vm = NamingRig(tmp_path).vm()
    pick(vm, 1, "Zed")
    before = vm.state()

    vm.type_name(1, message("naming_new").lower())

    assert vm.state() == before
    assert vm.state().modal is None
    assert vm.state().notice == ""
    assert vm.state().names == NAMES


def test_a_same_as_text_that_is_not_an_option_on_this_card_becomes_a_player_name(tmp_path):
    vm = NamingRig(tmp_path).vm()
    assert same_as("Speaker 2") not in card_options(vm, 1)

    vm.type_name(1, same_as("Speaker 2"))

    assert vm.state().names == [*NAMES, same_as("Speaker 2")]
    assert vm.state().cards[1].selected == 1 + len(NAMES)
    assert selected_text(vm, 1) == same_as("Speaker 2")


def test_accepting_the_shown_text_unchanged_keeps_every_choice_and_the_character(tmp_path):
    vm = NamingRig(tmp_path).vm()
    vm.type_character(0, "Elf")
    pick(vm, 3, same_as("Speaker 1"))
    character_before = vm.state().cards[0].character_options[vm.state().cards[0].character_selected]
    assert character_before == "Elf"

    for i in range(len(vm.state().cards)):
        before = vm.state()
        vm.type_name(i, selected_text(vm, i))
        assert vm.state() == before, f"card {i}"

    before = vm.state()
    vm.type_name(0, "dave")
    assert vm.state() == before
    card = vm.state().cards[0]
    assert card.character_options[card.character_selected] == character_before


def test_a_bad_card_or_a_non_text_entry_is_refused_before_anything_changes(tmp_path):
    vm = NamingRig(tmp_path).vm()
    before = vm.state()
    for card, text in ((4, "Bo"), (-1, "Bo"), (1, None), (1, 5)):
        with pytest.raises(ValueError):
            vm.type_name(card, text)
        assert vm.state() == before


def open_new_name(vm):
    vm.choose(3, option(vm, 3, message("naming_new")))


def open_save_confirm(vm):
    vm.request_save()


def open_discard_confirm(vm):
    pick(vm, 2, "Zed")
    assert vm.request_close() is False


@pytest.mark.parametrize("modal, open_it", [
    pytest.param("new_name", open_new_name),
    pytest.param("save_confirm", open_save_confirm),
    pytest.param("discard_confirm", open_discard_confirm),
])
def test_a_typed_name_is_ignored_while_any_question_is_open(tmp_path, modal, open_it):
    vm = NamingRig(tmp_path).vm()
    open_it(vm)
    before = vm.state()
    assert before.modal == modal

    vm.type_name(1, "Bo Rin")

    assert vm.state() == before
    assert vm.state().names == NAMES


def test_the_new_name_question_still_goes_to_its_own_card_after_a_typed_name_was_ignored(tmp_path):
    vm = NamingRig(tmp_path).vm()
    open_new_name(vm)
    vm.type_name(1, "Bo Rin")

    vm.answer_new_name("Eve")

    assert selected_text(vm, 3) == "Eve"
    assert selected_text(vm, 1) == message("naming_unnamed")


def test_a_bad_card_or_text_is_refused_even_while_a_question_is_open_or_after_saving(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    open_new_name(vm)
    for card, text in ((4, "Bo"), (-1, "Bo"), (1, None), (1, 5)):
        with pytest.raises(ValueError):
            vm.type_name(card, text)
    vm.answer_new_name(None)
    vm.request_save()
    vm.answer_save(True)
    assert vm.state().finished is True
    for card, text in ((4, "Bo"), (-1, "Bo"), (1, None), (1, 5)):
        with pytest.raises(ValueError):
            vm.type_name(card, text)


def test_a_typed_name_after_saving_changes_nothing_and_saves_nothing_more(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    vm.request_save()
    vm.answer_save(True)
    before, written = vm.state(), rig.bytes()
    assert before.finished is True and len(rig.saved) == 1

    vm.type_name(1, "Bo Rin")

    assert vm.state() == before
    assert rig.bytes() == written
    assert len(rig.saved) == 1


def test_a_typed_name_counts_as_a_change_and_is_saved_like_a_chosen_one(tmp_path):
    typed_rig, typed, prompt_rig, prompted = twin(tmp_path)

    typed.type_name(0, "Bo Rin")
    prompt_name(prompted, 0, "Bo Rin")

    assert typed.request_close() is False
    assert typed.state().modal == "discard_confirm"
    assert typed.answer_discard(False) is False
    typed.request_save()
    assert typed.state().modal == "save_confirm"
    assert "Bo Rin" in typed.state().modal_text
    prompted.request_save()
    assert typed.state().modal_text == prompted.state().modal_text

    typed.answer_save(True)
    prompted.answer_save(True)

    rows = typed_rig.speakers()
    assert rows["SPEAKER_01"] == {**default_speakers()["SPEAKER_01"], "name": "Bo Rin", "matched_voiceprint": None}
    assert rows == prompt_rig.speakers()
    assert len(typed_rig.saved) == 1


def test_the_suggestion_list_is_the_player_names_only_in_the_order_every_card_lists_them(tmp_path):
    vm = NamingRig(tmp_path).vm()
    fixed = {message("naming_unnamed"), message("naming_new"), message("naming_music"), same_as("Speaker 2")}

    def assert_names_lead_every_list(expected):
        state = vm.state()
        assert state.names == expected
        assert not fixed & set(state.names)
        for card in state.cards:
            assert card.options[1:1 + len(expected)] == expected

    assert_names_lead_every_list(NAMES)
    vm.type_name(1, "Bo Rin")
    assert_names_lead_every_list([*NAMES, "Bo Rin"])
    prompt_name(vm, 2, "Eve")
    assert_names_lead_every_list([*NAMES, "Bo Rin", "Eve"])


def test_a_typed_new_name_on_a_card_with_a_character_resets_it_to_its_own_voice(tmp_path):
    vm = NamingRig(tmp_path).vm()
    vm.type_character(0, "Elf")
    assert vm.state().cards[0].character_selected != 0

    vm.type_name(0, "Bo Rin")

    card = vm.state().cards[0]
    assert selected_text(vm, 0) == "Bo Rin"
    assert card.character_selected == 0


def test_the_suggestion_list_in_a_state_is_a_copy_nothing_outside_can_change(tmp_path):
    vm = NamingRig(tmp_path).vm()
    earlier = vm.state()

    earlier.names.append("Intruder")
    assert vm.state().names == NAMES

    vm.type_name(1, "Bo Rin")

    assert vm.state().names == [*NAMES, "Bo Rin"]
    assert earlier.names == [*NAMES, "Intruder"]
