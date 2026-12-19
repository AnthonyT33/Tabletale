
import pytest
from naming_fakes import message, pick, same_as
from processing_fakes import PROMPT, FakeEngines, dump, make_cfg, snapshot
from voice_fakes import (ABSENT, add_people, break_store, cc_rig, char_row, vm_with_hints, voice_of,
                         written)

GRIMBLE = ("Dave", "Grimble", "person-grimble", 0.812)
UNTOUCHED_DAVE = ("Dave", ABSENT, ABSENT, 0.7)


def own():
    return message("naming_own_voice")


def dave_opts():
    return [own(), "bram", "Grimble", "Thorin", "Yorick", "Zook"]


def ann_opts():
    return [own(), "bram", "Grimble", "Mira", "Yorick", "Zook"]


def unassigned_opts():
    return [own(), "bram", "Grimble", "Yorick", "Zook"]


def character_box(vm, i):
    card = vm.state().cards[i]
    return card.character_enabled, card.character_options, card.character_selected


def pick_character(vm, i, text):
    vm.choose_character(i, vm.state().cards[i].character_options.index(text))


def save(vm):
    vm.request_save()
    text = vm.state().modal_text
    vm.answer_save(True)
    return text


def test_every_voice_card_that_can_have_a_player_offers_its_characters_and_the_rest_offer_none(tmp_path):
    vm = cc_rig(tmp_path).vm()

    assert character_box(vm, 0) == (True, dave_opts(), 2)
    assert character_box(vm, 2) == (True, dave_opts(), 0)
    assert character_box(vm, 1) == (True, unassigned_opts(), 0)
    assert character_box(vm, 3) == (True, unassigned_opts(), 0)
    assert [c.character_names for c in vm.state().cards] == [o[1:] for o in (
        dave_opts(), unassigned_opts(), dave_opts(), unassigned_opts())]
    assert vm.state().notice == ""

    pick(vm, 1, "Ann")
    assert character_box(vm, 1) == (True, ann_opts(), 0)
    pick(vm, 1, message("naming_music"))
    assert character_box(vm, 1) == (False, [], -1)
    assert vm.state().cards[1].character_names == []
    pick(vm, 3, same_as("Speaker 1"))
    assert character_box(vm, 3) == (False, [], -1)
    every_option = {o for c in vm.state().cards for o in c.character_options}
    assert "as a new character…" not in every_option
    assert not any(o.startswith("as ") for o in every_option)


def pick_thorin_on_a_plain_dave(vm):
    pick_character(vm, 2, "Thorin")


def pick_own_voice_on_the_character_card(vm):
    pick_character(vm, 0, own())


def pick_another_and_return_to_the_loaded_character(vm):
    pick_character(vm, 0, "Thorin")
    pick_character(vm, 0, "Grimble")


def follow_a_card_whose_character_changes(vm):
    pick(vm, 3, same_as("Speaker 1"))
    pick_character(vm, 0, "Zook")


ZOOK_ROW = ("Dave", "Zook", "person-zook", None)


@pytest.mark.parametrize("edit, clean, rows, confirm", [
    pytest.param(pick_thorin_on_a_plain_dave, False,
                 {"SPEAKER_02": ("Dave", "Thorin", "person-thorin", None), "SPEAKER_01": GRIMBLE},
                 lambda: message("naming_save_confirm_voices", names=message("naming_none_listed"),
                                 characters="Dave as Grimble, Dave as Thorin"),
                 id="a-a-picked-person-is-written-with-its-id"),
    pytest.param(pick_own_voice_on_the_character_card, False,
                 {"SPEAKER_01": ("Dave", "", "", None)}, None, id="b-own-voice-clears-the-character"),
    pytest.param(pick_another_and_return_to_the_loaded_character, True, {"SPEAKER_01": GRIMBLE}, None,
                 id="c-picking-the-loaded-character-again-is-no-edit"),
    pytest.param(follow_a_card_whose_character_changes, False,
                 {"SPEAKER_01": ZOOK_ROW, "SPEAKER_03": ZOOK_ROW}, None,
                 id="d-a-same-as-card-follows-a-later-pick"),
])
def test_a_picked_character_is_written_with_its_person_id_and_a_changed_pair_drops_the_match(
        tmp_path, edit, clean, rows, confirm):
    rig = cc_rig(tmp_path)
    vm = rig.vm()

    edit(vm)
    assert vm.request_close() is clean
    if not clean:
        vm.answer_discard(False)
    text = save(vm)

    for label, expected in rows.items():
        assert written(rig, label) == expected, label
    if confirm is not None:
        assert text == confirm()


def edit_to_ann(vm):
    pick(vm, 0, "Ann")


def edit_to_ann_and_back(vm):
    pick(vm, 0, "Ann")
    pick(vm, 0, "Dave")


def edit_to_the_name_already_chosen(vm):
    pick(vm, 0, "Dave")


def edit_to_a_typed_name_that_merges(vm):
    pick(vm, 0, message("naming_new"))
    vm.answer_new_name("dave")


def edit_to_a_new_name(vm):
    pick(vm, 0, message("naming_new"))
    vm.answer_new_name("Bob")


@pytest.mark.parametrize("edit, options, selected, row", [
    pytest.param(edit_to_ann, ann_opts, 0, ("Ann", "", "", None), id="a-another-name-resets-to-own-voice"),
    pytest.param(edit_to_ann_and_back, dave_opts, 2, GRIMBLE, id="b-the-loaded-name-restores-the-loaded-character"),
    pytest.param(edit_to_the_name_already_chosen, dave_opts, 3, ("Dave", "Thorin", "person-thorin", None),
                 id="c-choosing-the-same-name-keeps-the-character"),
    pytest.param(edit_to_a_typed_name_that_merges, dave_opts, 3, ("Dave", "Thorin", "person-thorin", None),
                 id="d-a-typed-name-that-merges-keeps-the-character"),
    pytest.param(edit_to_a_new_name,
                 lambda: [own(), "bram", "Grimble", "Yorick", "Zook"], 0,
                 ("Bob", "", "", None), id="e-a-new-name-resets-and-offers-its-own-list"),
])
def test_changing_the_name_resets_the_character_unless_the_name_stays_or_returns_to_the_loaded_one(
        tmp_path, edit, options, selected, row):
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    pick_character(vm, 0, "Thorin")

    edit(vm)

    assert character_box(vm, 0) == (True, options(), selected)
    save(vm)
    assert written(rig, "SPEAKER_01") == row


def loaded_row(name, character, character_id=None):
    return char_row(name, character, character_id, placeholder="Speaker 3", matched_voiceprint=0.7)


def no_extra_people(rig):
    pass


def a_second_zook(rig):
    add_people(rig.campaign, ("person-zook-2", "Zook", "npc", "", "Ann as Zook"))


def a_vex_of_another_player(rig):
    add_people(rig.campaign, ("person-vex", "Vex", "pc", "Ann", "Dave as Vex"))


def two_zooks():
    return [own(), "bram", "Grimble", "Mira", "Yorick", "Zook", "Zook", "Zook"]


@pytest.mark.parametrize("row, extra, selected, written_row", [
    pytest.param(loaded_row("Ann", "Zook"), no_extra_people, (5, ann_opts),
                 ("Ann", "Zook", "person-zook", 0.7), id="a-a-missing-id-is-resolved-from-the-voice"),
    pytest.param(loaded_row("Ann", "Zook", ""), no_extra_people, (5, ann_opts),
                 ("Ann", "Zook", "person-zook", 0.7), id="b-an-empty-id-is-resolved-too"),
    pytest.param(loaded_row("Ann", "Zook"), a_second_zook, (7, two_zooks), ("Ann", "Zook", "", 0.7),
                 id="c-two-people-with-the-voice-leave-the-id-empty"),
    pytest.param(loaded_row("Dave", "Zook", ""), no_extra_people, (None, None), ("Dave", "Zook", "", 0.7),
                 id="d-the-voice-key-must-match-the-player-and-character"),
    pytest.param(loaded_row("Dave", "Vex"), a_vex_of_another_player, (None, None), ("Dave", "Vex", "", 0.7),
                 id="e-a-person-of-another-player-is-not-resolved"),
    pytest.param(loaded_row("Ann", "Zook", "person-grimble"), no_extra_people, (None, None),
                 ("Ann", "Zook", "person-grimble", 0.7), id="f-a-loaded-id-is-never-replaced"),
])
def test_a_loaded_character_row_without_an_id_takes_the_one_person_whose_voice_it_is_and_that_is_no_edit(
        tmp_path, row, extra, selected, written_row):
    rig = cc_rig(tmp_path)
    extra(rig)
    data = rig.speakers()
    data["SPEAKER_02"] = row
    dump(rig.speakers_path, data)
    vm = rig.vm()

    index, options = selected
    if index is not None:
        _, shown, chosen = character_box(vm, 2)
        assert chosen == index
        if options is not None:
            assert shown == options()
    assert vm.request_close() is True
    save(vm)

    assert written(rig, "SPEAKER_02") == written_row


def test_an_unreadable_memory_folder_still_opens_the_screen_with_a_notice_and_no_people_to_offer(tmp_path):
    rig = cc_rig(tmp_path)
    bad = break_store(rig.campaign)

    vm = rig.vm()

    assert vm.state().notice == message("naming_memory_unreadable", path=bad)
    assert character_box(vm, 0) == (True, [own(), "Grimble"], 1)
    assert character_box(vm, 1) == (True, [own()], 0)
    assert character_box(vm, 2) == (True, [own()], 0)
    vm.choose(1, 0)
    assert vm.state().notice == ""
    save(vm)
    assert written(rig, "SPEAKER_01") == GRIMBLE


def test_picking_a_character_never_writes_the_campaign_memory(tmp_path):
    rig = cc_rig(tmp_path)
    before = snapshot(rig.campaign / "memory")
    vm = rig.vm()

    pick_character(vm, 2, "Thorin")
    save(vm)

    assert snapshot(rig.campaign / "memory") == before
    assert rig.saved == [rig.session]


def test_the_picked_person_id_reaches_the_relabel_run_that_links_the_voice_to_the_person(tmp_path):
    from core.processing import Processor
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    pick_character(vm, 2, "Thorin")
    save(vm)
    log = []
    prompt = tmp_path / "summary_prompt.md"
    prompt.write_text(PROMPT, encoding="utf-8")
    notes = tmp_path / "campaign_notes.md"
    notes.write_text("notes", encoding="utf-8")

    Processor(rig.session, make_cfg(), engines=FakeEngines(log), voiceprints_path=rig.voiceprints,
              prompt_path=prompt, notes_path=notes, environ={}, campaign_dir=rig.campaign,
              on_notice=lambda kind, detail: log.append(("notice", kind, detail))).run(relabel=True)

    assert [e for e in log if e[0] == "notice" and e[1] == "voiceprints_saved"] == [
        ("notice", "voiceprints_saved", ["Dave as Grimble", "Dave as Thorin"])]
    assert voice_of(rig.campaign, "person-thorin") == "Dave as Thorin"
    assert voice_of(rig.campaign, "person-grimble") == "Dave as Grimble"


def test_suggested_same_player_pairs_become_a_hint_on_each_card_of_a_pair_and_a_screen_without_pairs_shows_none(
        tmp_path):
    rig = cc_rig(tmp_path)
    pairs = [("SPEAKER_00", "SPEAKER_03"), ("SPEAKER_01", "SPEAKER_00"), ("SPEAKER_01", "SPEAKER_01"),
             ("SPEAKER_09", "SPEAKER_02"), ("SPEAKER_00", "SPEAKER_03")]

    hints = [c.hint for c in vm_with_hints(rig, pairs).state().cards]

    assert hints == [message("naming_same_player_hint", titles="Speaker 2"),
                     message("naming_same_player_hint", titles="Speaker 1, Speaker 4"),
                     "",
                     message("naming_same_player_hint", titles="Speaker 2")]
    assert [c.hint for c in rig.vm().state().cards] == ["", "", "", ""]


@pytest.mark.parametrize("i, k", [
    pytest.param(1, 0, id="a-card-whose-box-is-off-because-it-is-music"),
    pytest.param(0, 7, id="an-option-past-the-end"),
    pytest.param(4, 0, id="a-card-that-does-not-exist"),
    pytest.param(0, "1", id="an-option-that-is-not-an-integer"),
])
def test_choosing_a_character_that_is_not_there_is_refused_and_writes_nothing(tmp_path, i, k):
    rig = cc_rig(tmp_path)
    vm = rig.vm()
    pick(vm, 1, message("naming_music"))
    before = rig.bytes()

    with pytest.raises(ValueError):
        vm.choose_character(i, k)

    assert rig.bytes() == before
