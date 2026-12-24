"""The Rename or delete dialog's view-model, and how the Campaign tab offers it and shows what it did."""
from dataclasses import replace

import pytest
from memory_edit_fakes import (BUSY, MILL, NOT_SAVED_END, NOT_SAVED_START, NOW, PARTY, RANDY, JobSwitch, app_dir,
                               fail_replacing, store_of, unreadable, write_party)
from memory_entry_fakes import (DEBT, VARR, choose_tab, delete, entry_file, fixture_v, memory_bytes, open_row,
                                rename, varr)
from memory_fakes import S
from memory_select_fakes import break_memory, ent, write_store

from app.encyclopedia_vm import EncyclopediaViewModel

KEEP_NOTE = 'So notes that say "{old}" still find this entry. Untick it only if that name means something else.'
OLD_ALWAYS = '"Randy" stays as another name, because it is the character\'s name in Setup.'
OLD_NEVER = '"Ra" won\'t stay as another name, because something else has that name.'
QUESTION = ('Delete "Varr"?\n\nFacts that go with it: {count}. The AI can\'t add it again under any of its names, '
            "and you can't undo this here.\n\nIf it is the same as another entry, keep it and merge the two "
            "instead: Review suggestions…, Merge two entries.")
EXISTS = ('"{typed}" already belongs to {entry}. If both are the same, give them the same kind, then close this '
          "and merge them: Review suggestions…, Merge two entries. If not, use a name that tells them apart.")
PLAYERS_NEEDED = ("Couldn't read who plays whom, so nothing was changed. Close this, then open Setup and choose "
                  '"Add a campaign" with the same name to save the players again.')


def open_vm(tmp_path, campaign_dir, entity_id=VARR, job=None):
    from app.entry_vm import EntryViewModel
    return EntryViewModel(campaign_dir, entity_id, app_dir=app_dir(tmp_path), busy=job or JobSwitch(),
                          now=lambda: NOW)


def plain(text):
    return text.replace("\u200b", "")


def confirm_delete(vm):
    vm.delete()
    if vm.state().question:
        vm.answer(True)


def old_name_part(vm):
    state = vm.state()
    return plain(state.keep_note), plain(state.old_note)


def test_rename_or_delete_is_offered_only_on_an_entry_page(tmp_path):
    asked, made = [], object()

    def make_rename(campaign_dir, entity_id):
        asked.append((campaign_dir, entity_id))
        return made

    vm = EncyclopediaViewModel(make_rename=make_rename)
    camp = fixture_v(tmp_path)
    empty, broken = tmp_path / "Empty", tmp_path / "Broken"
    empty.mkdir()
    break_memory(broken)

    def not_offered():
        assert (vm.state().rename_enabled, vm.open_rename()) == (False, None)

    for campaign_dir in (None, broken, empty, camp.dir):
        vm.load(campaign_dir)
        not_offered()
    for row in (DEBT, S):
        open_row(vm, row)
        not_offered()
    assert asked == []

    open_row(vm, "Varr")
    assert vm.state().rename_enabled is True
    assert vm.open_rename() is made
    assert asked == [(camp.dir, VARR)]

    unwired = EncyclopediaViewModel()
    unwired.load(camp.dir)
    open_row(unwired, "Varr")
    assert (unwired.state().rename_enabled, unwired.open_rename()) == (False, None)


def test_the_tab_shows_a_changed_entry_past_the_filters_and_never_goes_back_to_a_deleted_one(tmp_path):
    camp = fixture_v(tmp_path / "full")
    vm = EncyclopediaViewModel(make_rename=lambda *a: None)
    vm.load(camp.dir)
    open_row(vm, "Randy")
    open_row(vm, "Varr")
    vm.set_query("Varr")
    choose_tab(vm, "People")

    rename(camp.dir, VARR, kind="place")
    vm.load(camp.dir)
    vm.show_entry(VARR)

    state = vm.state()
    assert state.title == "Varr"
    assert state.selected >= 0 and state.entries[state.selected].startswith("Varr")
    vm.back()
    assert vm.state().title == "Randy"

    choose_tab(vm, "All")
    open_row(vm, "Varr")
    delete(camp.dir, VARR)
    vm.load(camp.dir)

    titles = [vm.state().title]
    while vm.state().back_enabled and len(titles) < 10:
        vm.back()
        titles.append(vm.state().title)
    assert titles[0] == "New since last session"
    assert "Varr" not in titles

    alone = write_store(tmp_path / "Alone", [varr(links=())])
    vm.load(alone)
    open_row(vm, "Varr")
    delete(alone, VARR)
    vm.load(alone)

    assert vm.state().message == ("This campaign's encyclopedia is empty so far. To fill it in, press AI notes on "
                                  "the Process tab, or save your AI's reply in the AI hand-off window.")


def test_the_dialog_shows_what_each_choice_will_do_and_saves_it(tmp_path):
    camp = fixture_v(tmp_path / "v", extra=[ent("faction-ra", "Ra", first_seen=S)])
    vm = open_vm(tmp_path, camp.dir)
    state = vm.state()
    assert (state.title, state.name, state.kind) == ("Rename or delete: Varr", "Varr", "person")
    assert (state.save_enabled, state.delete_enabled, state.dirty, state.message, state.notice, state.loses) == (
        False, True, False, "", "", "")
    assert state.name_length == "4 of 100 characters"
    assert old_name_part(vm) == ("", "")

    vm.edit_name("Vahr")
    assert (vm.state().save_enabled, vm.state().dirty, vm.state().keep_old) == (True, True, True)
    assert old_name_part(vm) == (KEEP_NOTE.format(old="Varr"), "")
    vm.edit_name("VARR")
    assert (vm.state().save_enabled, old_name_part(vm)) == (True, ("", ""))
    vm.edit_name("  ")
    assert vm.state().save_enabled is False
    vm.edit_name("n" * 101)
    assert (vm.state().save_enabled, vm.state().name_over) == (True, True)
    vm.edit_name("Varr")
    assert (vm.state().save_enabled, vm.state().dirty) == (False, False)

    vm.choose_kind("place")
    assert (vm.state().save_enabled, vm.state().dirty) == (True, True)
    assert vm.state().loses == "A change to Place also removes: ally or enemy history, link to a saved voice."
    vm.choose_kind("faction")
    assert vm.state().loses == "A change to Faction also removes: link to a saved voice."
    vm.choose_kind("person")
    assert (vm.state().loses, vm.state().save_enabled) == ("", False)

    for entity_id, typed, expected in ((RANDY, "Randal", ("", OLD_ALWAYS)),
                                       ("faction-ra", "Ra's Guard", ("", OLD_NEVER))):
        other = open_vm(tmp_path, camp.dir, entity_id)
        other.edit_name(typed)
        assert old_name_part(other) == expected

    vm.choose_kind("place")
    vm.edit_name("Vahr")
    vm.choose_keep_old(False)
    assert vm.state().keep_old is False
    vm.save()

    saved = store_of(camp.dir).entities[VARR]
    assert (saved.name, saved.kind, saved.aliases) == ("Vahr", "place", ("the Tinker",))
    assert (vm.added_id, vm.state().dirty, vm.state().notice) == (VARR, False, "")

    gone = open_vm(tmp_path, camp.dir, "person-nobody").state()
    assert gone.message == ("This entry is no longer in the campaign memory, so nothing was saved. Copy your text "
                            "if you need it, then close this window.")


@pytest.mark.parametrize("action", ["save", "delete"])
def test_a_job_that_started_after_typing_blocks_the_change_and_keeps_what_was_typed(tmp_path, action):
    camp = fixture_v(tmp_path)
    job = JobSwitch()
    vm = open_vm(tmp_path, camp.dir, job=job)
    vm.edit_name("Vahr")
    if action == "delete":
        vm.delete()
    job.running = True
    before = memory_bytes(camp.dir)

    if action == "save":
        vm.save()
    else:
        vm.answer(True)

    assert memory_bytes(camp.dir) == before
    state = vm.state()
    assert (state.busy_note, state.save_enabled, state.delete_enabled, state.name, vm.added_id) == (
        BUSY, False, False, "Vahr", None)

    job.running = False
    vm.tick()
    assert (vm.state().busy_note, vm.state().save_enabled, vm.state().delete_enabled) == ("", True, True)
    if action == "save":
        vm.save()
        assert store_of(camp.dir).entities[VARR].name == "Vahr"
    else:
        confirm_delete(vm)
        assert VARR not in store_of(camp.dir).entities


# Each case runs one refused action and returns the dialog, the text expected, the name and kind that must
# still be there, and how to remove the cause.
def typed(vm, name=None, kind=None):
    if kind:
        vm.choose_kind(kind)
    if name is not None:
        vm.edit_name(name)
    vm.save()


def name_too_long(open_for, camp, patch):
    vm = open_for(VARR)
    typed(vm, "n" * 101)
    text = "The name is 101 characters and the limit is 100. Shorten it, then press Save again."
    return vm, text, ("n" * 101, "person"), lambda: vm.edit_name("Vahr")


def name_exists(open_for, camp, patch):
    vm = open_for(VARR)
    typed(vm, "The Mill")
    text = EXISTS.format(typed="The Mill", entry="The Mill (place)")
    return vm, text, ("The Mill", "person"), lambda: vm.edit_name("Vahr")


def long_names_exist(open_for, camp, patch):
    write_store(camp.dir, [ent("place-long", "x" * 105, aliases=("x" * 100,))])
    vm = open_for(VARR)
    typed(vm, "x" * 100)
    cut = "x" * 59 + "…"
    text = EXISTS.format(typed=cut, entry=f"{cut} (place)")
    return vm, text, ("x" * 100, "person"), lambda: vm.edit_name("Vahr")


def name_is_player(open_for, camp, patch):
    vm = open_for(MILL)
    typed(vm, "Ra")
    text = '"Ra" is a player character, so only a person can have that name.'
    return vm, text, ("Ra", "place"), lambda: vm.edit_name("Watermill")


def player_kind(open_for, camp, patch):
    vm = open_for(RANDY)
    typed(vm, "Randal", "place")
    text = "This is a player character's entry, so it has to stay a person."
    return vm, text, ("Randal", "place"), lambda: vm.choose_kind("person")


def has_background(open_for, camp, patch):
    write_store(camp.dir, [varr(background="Born on a barge.")])
    vm = open_for(VARR)
    typed(vm, kind="faction")
    text = ("This entry has a background, which only a person can have. Close this and clear it in Backgrounds… "
            "first, then change the kind.")
    return vm, text, ("Varr", "faction"), lambda: write_store(camp.dir, [varr()])


def changed(open_for, camp, patch):
    vm = open_for(VARR)
    original = entry_file(camp.dir, VARR).read_bytes()
    write_store(camp.dir, [replace(varr(), name="Varro")])
    typed(vm, "Vahr")
    text = "This entry changed since you opened it, so nothing was saved. Close this window and open it again."
    return vm, text, ("Vahr", "person"), lambda: entry_file(camp.dir, VARR).write_bytes(original)


def players_unreadable(open_for, camp, patch):
    vm = open_for(VARR)
    (camp.dir / "campaign.toml").write_text("[party", encoding="utf-8")
    typed(vm, "Vahr")
    return vm, PLAYERS_NEEDED, ("Vahr", "person"), lambda: write_party(camp.dir, PARTY)


def not_saved(open_for, camp, patch):
    fail_replacing(patch, lambda path: path.parent.name == "entities")
    vm = open_for(VARR)
    typed(vm, "Vahr")
    text = f"{NOT_SAVED_START}{camp.dir}{NOT_SAVED_END}"
    return vm, text, ("Vahr", "person"), patch.undo


def memory_unreadable(open_for, camp, patch):
    vm = open_for(VARR)
    path = break_memory(camp.dir)
    typed(vm, "Vahr")
    return vm, unreadable(path), ("Vahr", "person"), path.unlink


def player_delete(open_for, camp, patch):
    vm = open_for(RANDY)
    confirm_delete(vm)
    text = ("This is a player character's entry, so it can't be deleted. If they have left the campaign, close "
            "this and change who plays whom in Setup first.")
    return vm, text, ("Randy", "person"), lambda: write_party(camp.dir, {"Anthony": "Ra"})


def changed_delete(open_for, camp, patch):
    from core.memory_edit import add_fact
    vm = open_for(VARR)
    vm.delete()
    add_fact(camp.dir, VARR, "He owns a mule.", "dm", NOW)
    vm.answer(True)
    text = ("This entry changed since you were asked, so it wasn't deleted. Close this window to see what "
            "changed, or press Delete… again.")
    return vm, text, ("Varr", "person"), lambda: None


def delete_with_players_unreadable(open_for, camp, patch):
    vm = open_for(VARR)
    (camp.dir / "campaign.toml").write_text("[party", encoding="utf-8")
    confirm_delete(vm)
    return vm, PLAYERS_NEEDED, ("Varr", "person"), lambda: write_party(camp.dir, PARTY)


SAVES = [name_too_long, name_exists, long_names_exist, name_is_player, player_kind, has_background, changed,
         players_unreadable, not_saved, memory_unreadable]
DELETES = [player_delete, changed_delete, delete_with_players_unreadable]


@pytest.mark.parametrize("case", SAVES + DELETES)
def test_a_refused_change_says_why_keeps_what_was_typed_and_works_once_corrected(tmp_path, monkeypatch, case):
    camp = fixture_v(tmp_path)
    opened = []

    def open_for(entity_id):
        opened.append(entity_id)
        return open_vm(tmp_path, camp.dir, entity_id)

    with monkeypatch.context() as patch:
        vm, text, kept, correct = case(open_for, camp, patch)
        entity_id = opened[0]
        state = vm.state()
        assert plain(state.notice) == text
        assert vm.added_id is None
        assert (state.name, state.kind) == kept
        if case in SAVES:
            assert state.dirty is True

        correct()
    if case in DELETES:
        confirm_delete(vm)
        assert entity_id not in store_of(camp.dir).entities
    else:
        vm.save()
        saved = store_of(camp.dir).entities[entity_id]
        assert (saved.name, saved.kind) == (vm.state().name, vm.state().kind)
        assert vm.added_id == entity_id


def test_delete_asks_with_the_current_number_of_facts_and_deletes_only_on_yes_to_what_it_asked(tmp_path):
    from core.memory_edit import add_fact
    camp = fixture_v(tmp_path)
    vm = open_vm(tmp_path, camp.dir)
    before = memory_bytes(camp.dir)
    assert vm.state().question == ""

    vm.delete()
    assert plain(vm.state().question) == QUESTION.format(count=2)
    vm.answer(False)
    assert (vm.state().question, memory_bytes(camp.dir)) == ("", before)

    vm.delete()
    add_fact(camp.dir, VARR, "He owns a mule.", "dm", NOW)
    added = memory_bytes(camp.dir)
    vm.answer(True)
    assert memory_bytes(camp.dir) == added
    assert VARR in store_of(camp.dir).entities

    vm.delete()
    assert plain(vm.state().question) == QUESTION.format(count=3)
    vm.answer(True)
    assert VARR not in store_of(camp.dir).entities
    assert vm.added_id is None
