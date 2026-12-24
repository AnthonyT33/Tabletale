"""The Backgrounds dialog's view-model: who is listed, drafts and saving."""
import pytest
from memory_edit_fakes import (BUSY, NOT_SAVED_END, NOT_SAVED_START, NOW, RANDY, JobSwitch, app_dir, entry,
                               fail_replacing, files_under, fixture_h, randy, too_long_background, write_party)
from memory_select_fakes import ent, write_store

NO_CHARACTERS = ('No player characters yet. Open Setup, choose "Add a campaign" with the same name, and fill '
                 "in who plays whom.")
PLAYERS_UNREADABLE = ("Couldn't read who plays whom, so only characters already in the notes are listed. Open "
                      'Setup and choose "Add a campaign" with the same name to save them again.')
CHANGED = ("This background changed since you opened it, so nothing was saved. Yours is above and the saved "
           "one is below it. Press Save to keep yours.")
UNSAVED = " — not saved yet"


def open_vm(tmp_path, campaign, busy=None):
    from app.backgrounds_vm import BackgroundsViewModel
    return BackgroundsViewModel(campaign, app_dir=app_dir(tmp_path), busy=busy or JobSwitch(),
                                now=lambda: NOW)


def others():
    return [ent("person-tobin", "Old Tobin", role="pc", player="Kim"),
            ent("person-vell", "Mother Vell", background="Came by boat."),
            ent("person-grak", "Grak"),
            ent("person-dm", "Dungeon Master", role="pc", player="Quinn")]


def usual_list(tmp_path):
    camp = fixture_h(tmp_path, extra=others(), party={"Nolan": "Randy", "Zed": "", "Anthony": "Ra",
                                                      "Quinn": "Dungeon Master"})
    state = open_vm(tmp_path, camp.dir).state()
    assert state.rows[:2] == ("Randy (Nolan)", "Ra (Anthony)")
    assert sorted(state.rows[2:]) == ["Mother Vell", "Old Tobin (Kim)"]
    assert state.selected == 0
    assert (state.players_note, state.empty, state.message) == ("", "", "")


def unreadable_settings(tmp_path):
    camp = fixture_h(tmp_path, extra=others(), party=None)
    (camp.dir / "campaign.toml").write_text("[party", encoding="utf-8")
    state = open_vm(tmp_path, camp.dir).state()
    assert state.players_note == PLAYERS_UNREADABLE
    assert sorted(state.rows) == ["Mother Vell", "Old Tobin (Kim)", "Randy (Nolan)"]


def nobody_at_all(tmp_path):
    campaign = tmp_path / "data" / "Empty"
    campaign.mkdir(parents=True)
    state = open_vm(tmp_path, campaign).state()
    assert state.rows == ()
    assert state.empty == NO_CHARACTERS


def matched(tmp_path, entities):
    campaign = write_store(tmp_path / "data" / "Camp", entities)
    write_party(campaign, {"Anthony": "Ra"})
    vm = open_vm(tmp_path, campaign)
    return vm.state()


def a_pc_beats_an_npc_of_that_very_name(tmp_path):
    state = matched(tmp_path, [ent("person-ra", "Ra"),
                               ent("person-zed", "Ratharion", role="pc", aliases=("Ra",),
                                   background="The pc's.")])
    assert state.rows == ("Ra (Anthony)",)
    assert state.text == "The pc's."


def the_name_itself_beats_an_alias(tmp_path):
    state = matched(tmp_path, [ent("person-aaa", "Ratharion", aliases=("Ra",)), ent("person-ra", "Ra")])
    assert state.rows == ("Ra (Anthony)",)
    assert state.text == ""


def one_person_answering_two_characters_is_listed_once(tmp_path):
    campaign = write_store(tmp_path / "data" / "Camp",
                           [ent("person-ra", "Ratharion", role="pc", aliases=("Ra",))])
    write_party(campaign, {"Anthony": "Ra", "Nolan": "Ratharion"})
    assert open_vm(tmp_path, campaign).state().rows == ("Ra (Anthony)",)


def two_of_one_name_are_saved_apart(tmp_path):
    campaign = write_store(tmp_path / "data" / "Camp", [ent("person-tobin", "Tobin", role="pc"),
                                                        ent("person-tobin-2", "Tobin", role="pc")])
    vm = open_vm(tmp_path, campaign)
    assert vm.state().rows == ("Tobin", "Tobin")
    first = campaign / "memory" / "entities" / "person-tobin.toml"
    before = first.read_bytes()

    vm.select(1)
    vm.edit("The second one.")
    vm.save()

    assert first.read_bytes() == before
    assert entry(campaign, "person-tobin-2").background == "The second one."


def a_stored_game_master_title_is_listed_only_with_a_background(tmp_path):
    for background, rows in (("", ("Ra (Anthony)",)), ("Once a bard.", ("Ra (Anthony)", "Dungeon Master"))):
        campaign = write_store(tmp_path / f"data{len(rows)}" / "Camp",
                               [ent("person-dm", "Dungeon Master", role="pc", background=background)])
        write_party(campaign, {"Anthony": "Ra"})
        vm = open_vm(tmp_path, campaign)
        assert vm.state().rows == rows

    vm.select(1)
    assert vm.state().text == "Once a bard."
    vm.edit("")
    vm.save()
    assert entry(campaign, "person-dm").background == ""


@pytest.mark.parametrize("case", [usual_list, unreadable_settings, nobody_at_all,
                                  a_pc_beats_an_npc_of_that_very_name, the_name_itself_beats_an_alias,
                                  one_person_answering_two_characters_is_listed_once,
                                  two_of_one_name_are_saved_apart,
                                  a_stored_game_master_title_is_listed_only_with_a_background])
def test_the_list_is_the_player_characters_then_stored_ones_and_never_the_game_master(tmp_path, case):
    case(tmp_path)


def write_fails(camp, vm, patch):
    fail_replacing(patch, lambda path: path.name == "person-ra.toml")


def text_too_long(camp, vm, patch):
    vm.select(1)
    vm.edit("m" * 2001)


def changed_meanwhile(camp, vm, patch):
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony", background="Saved elsewhere.")])


def not_saved(state, camp):
    notice = state.notice.replace("\u200b", "")
    assert notice.startswith(NOT_SAVED_START) and notice.endswith(NOT_SAVED_END)


def too_long(state, camp):
    assert state.notice == too_long_background(2001)
    assert state.length == "2001 of 2000 characters: 1 too many"


def changed(state, camp):
    assert state.notice == CHANGED
    assert state.saved_version == "Saved elsewhere."


@pytest.mark.parametrize("plant, check", [
    pytest.param(write_fails, not_saved, id="not-saved"),
    pytest.param(text_too_long, too_long, id="too-long"),
    pytest.param(changed_meanwhile, changed, id="changed-on-disk"),
])
def test_drafts_survive_picking_and_a_failed_save_keeps_only_the_failed_one(tmp_path, monkeypatch, plant,
                                                                            check):
    camp = fixture_h(tmp_path)
    vm = open_vm(tmp_path, camp.dir)
    assert vm.state().save_enabled is False
    vm.edit("Grew up at sea.")
    vm.select(1)
    vm.edit("Mines.")
    assert vm.state().length == "6 of 2000 characters"
    vm.select(0)
    assert vm.state().text == "Grew up at sea."
    vm.select(1)
    assert vm.state().text == "Mines."
    assert vm.state().rows == ("Randy (Nolan)" + UNSAVED, "Ra (Anthony)" + UNSAVED)

    with monkeypatch.context() as patch:
        plant(camp, vm, patch)
        draft = vm.state().text
        vm.select(0)
        vm.save()

    state = vm.state()
    assert entry(camp.dir, RANDY).background == "Grew up at sea."
    assert state.rows == ("Randy (Nolan)", "Ra (Anthony)" + UNSAVED)
    assert (state.selected, state.text) == (1, draft)
    check(state, camp)

    if plant is text_too_long:
        vm.edit("Mines.")
    vm.save()

    assert entry(camp.dir, "person-ra").background == "Mines."
    assert vm.state().notice == "Saved."
    assert vm.state().rows == ("Randy (Nolan)", "Ra (Anthony)")
    assert vm.state().save_enabled is False


def test_nothing_is_saved_while_a_job_runs_and_the_draft_is_saved_after_it(tmp_path):
    camp = fixture_h(tmp_path, randy_entry=randy())
    job = JobSwitch()
    vm = open_vm(tmp_path, camp.dir, job)
    vm.select(1)
    vm.edit("Mines.")
    vm.select(0)
    assert (vm.state().dirty, vm.state().unsaved) == (True, False)
    vm.select(1)
    job.running = True
    write_store(camp.dir, [ent("person-ra-the-bold", "Ra the Bold", aliases=("Ra",))])
    before = files_under(camp.dir / "memory")

    vm.save()

    assert files_under(camp.dir / "memory") == before
    assert vm.state().busy_note == BUSY
    assert vm.state().text == "Mines."
    assert vm.state().rows[1] == "Ra (Anthony)" + UNSAVED

    job.running = False
    vm.tick()
    assert vm.state().busy_note == ""
    vm.save()

    assert entry(camp.dir, "person-ra-the-bold").background == "Mines."
    assert not (camp.dir / "memory" / "entities" / "person-ra.toml").exists()
    assert vm.state().rows[1] == "Ra (Anthony)"
