"""The Add an entry dialog's view-model, and how the Campaign tab offers it and shows what was added."""
import pytest
from encyclopedia_fakes import open_by_text
from memory_edit_fakes import (BUSY, NOT_SAVED_END, NOT_SAVED_START, NOW, PARTY, JobSwitch, app_dir,
                               fail_replacing, files_under, fixture_h, fixture_n, store_of, unreadable,
                               write_party)
from memory_select_fakes import break_memory, ent, write_store

from app.encyclopedia_vm import EncyclopediaViewModel

EXISTS = ('"{typed}" already belongs to {entry}. To write more about it, close this and open that entry. '
          "If you mean something else, use a name that tells them apart.")
PLAYER_CHARACTER = ('"{typed}" is a player character. To write about them, close this and press '
                    "Backgrounds…. If you mean something else, use a name that tells them apart.")
PLAYERS_NEEDED = ("Couldn't read who plays whom, so nothing was added. Copy your text if you need it and close "
                  'this. Then open Setup and choose "Add a campaign" with the same name to save the players '
                  "again.")


def too_long(field, count, limit):
    return f"{field}: {count} characters, and the limit is {limit}. Shorten it, then press Add again."


def open_vm(tmp_path, campaign_dir, job=None):
    from app.add_entry_vm import AddEntryViewModel
    return AddEntryViewModel(campaign_dir, app_dir=app_dir(tmp_path), busy=job or JobSwitch(), now=lambda: NOW)


def fill(vm, name, names="", summary="", kind="place"):
    vm.choose_kind(kind)
    vm.edit_name(name)
    vm.edit_names(names)
    vm.edit_summary(summary)


def typed(vm):
    state = vm.state()
    return state.kind, state.name, state.names, state.summary


def notice(vm):
    return vm.state().notice.replace("\u200b", "")


def test_add_an_entry_is_offered_for_any_readable_campaign_including_an_empty_one(tmp_path):
    asked, made = [], object()

    def make_add_entry(campaign_dir):
        asked.append(campaign_dir)
        return made

    vm = EncyclopediaViewModel(make_add_entry=make_add_entry)
    camp = fixture_h(tmp_path / "full")
    empty, broken = tmp_path / "Empty", tmp_path / "Broken"
    empty.mkdir()
    break_memory(broken)

    for unusable in (None, broken):
        vm.load(unusable)
        assert vm.state().add_entry_enabled is False
        assert vm.open_add_entry() is None
    assert asked == []

    for usable in (empty, camp.dir):
        vm.load(usable)
        assert vm.state().add_entry_enabled is True
        assert vm.open_add_entry() is made
    open_by_text(vm, next(text for text in vm.state().entries if text.startswith("Randy")))
    assert vm.state().add_entry_enabled is True
    assert asked == [empty, camp.dir]

    plain = EncyclopediaViewModel()
    for campaign_dir in (empty, camp.dir):
        plain.load(campaign_dir)
        assert (plain.state().add_entry_enabled, plain.open_add_entry()) == (False, None)


def test_the_added_page_opens_with_its_row_listed_though_search_and_category_hid_it(tmp_path):
    from core.memory_edit import add_entry
    camp = fixture_h(tmp_path)
    vm = EncyclopediaViewModel(make_add_entry=lambda campaign_dir: None)
    vm.load(camp.dir)
    open_by_text(vm, next(text for text in vm.state().entries if text.startswith("Randy")))
    vm.set_query("Randy")
    vm.set_tab(next(i for i, label in enumerate(vm.state().tabs) if label.startswith("Factions")))

    new_id = add_entry(camp.dir, "place", "Old Watch", [], "", PARTY, NOW)
    vm.load(camp.dir)
    vm.show_entry(new_id)

    state = vm.state()
    assert state.title == "Old Watch"
    assert state.selected >= 0
    assert state.entries[state.selected].startswith("Old Watch")

    vm.back()

    assert vm.state().title == "Randy"


def test_add_waits_for_a_kind_and_a_name_and_then_writes_the_entry(tmp_path):
    camp = fixture_h(tmp_path)
    vm = open_vm(tmp_path, camp.dir)
    state = vm.state()
    assert state.title == "Add an entry: Camp"
    assert not state.kind
    assert (state.add_enabled, state.dirty, state.message, state.notice, state.busy_note) == (
        False, False, "", "", "")
    assert (state.name_length, state.names_length, state.summary_length) == (
        "0 of 100 characters", "0 of 300 characters", "0 of 300 characters")

    vm.choose_kind("place")
    assert (vm.state().add_enabled, vm.state().dirty) == (False, False)
    vm.edit_name(" \n ")
    assert vm.state().add_enabled is False

    nameless = open_vm(tmp_path, camp.dir)
    nameless.edit_name("The Harpers")
    assert (nameless.state().add_enabled, nameless.state().dirty) == (False, True)

    fill(vm, "The Harpers", "Harpers, , Moon Circle", "Spies.", kind="faction")
    state = vm.state()
    assert (state.add_enabled, state.dirty, vm.added_id) == (True, True, None)
    assert (state.name_length, state.names_length, state.summary_length) == (
        "11 of 100 characters", "20 of 300 characters", "6 of 300 characters")

    vm.add()

    saved = store_of(camp.dir).entities[vm.added_id]
    assert (saved.kind, saved.name, saved.aliases, saved.summary) == (
        "faction", "The Harpers", ("Harpers", "Moon Circle"), "Spies.")
    assert vm.state().dirty is False


def test_a_job_that_started_after_typing_blocks_the_add_and_keeps_the_text(tmp_path):
    camp = fixture_h(tmp_path)
    job = JobSwitch()
    vm = open_vm(tmp_path, camp.dir, job)
    fill(vm, "Old Watch", "The Tower", "Burnt out.")
    job.running = True
    before = files_under(camp.dir)

    vm.add()

    assert files_under(camp.dir) == before
    assert (vm.state().busy_note, vm.state().add_enabled, vm.added_id) == (BUSY, False, None)
    assert typed(vm) == ("place", "Old Watch", "The Tower", "Burnt out.")

    job.running = False
    vm.tick()
    assert (vm.state().busy_note, vm.state().add_enabled) == ("", True)
    vm.add()

    assert store_of(camp.dir).entities[vm.added_id].name == "Old Watch"


# Each case returns what is typed, a check of the notice, and a correction of the cause.
def name_too_long(camp, patch):
    def check(text):
        assert text == too_long("Name", 101, 100)

    return ("n" * 101, "", ""), check, lambda vm: vm.edit_name("Old Watch")


def names_too_long(camp, patch):
    def check(text):
        assert text == too_long("Other names", 301, 300)

    return ("Old Watch", "a" * 150 + "," + "b" * 149, ""), check, lambda vm: vm.edit_names("")


def summary_too_long(camp, patch):
    def check(text):
        assert text == too_long("Summary", 301, 300)

    return ("Old Watch", "", "s" * 301), check, lambda vm: vm.edit_summary("")


def name_exists(camp, patch):
    def check(text):
        assert text == EXISTS.format(typed="The Mill", entry="The Mill (place)")

    return ("Old Watch", "The Mill", ""), check, lambda vm: vm.edit_names("")


def long_names_exist(camp, patch):
    write_store(camp.dir, [ent("place-long", "x" * 105)])

    def check(text):
        assert "x" * 59 in text and "x" * 61 not in text
        assert "…" in text and "(place)" in text

    return ("x" * 100, "x" * 105, ""), check, lambda vm: fill(vm, "Old Watch")


def player_character(camp, patch):
    def check(text):
        assert text == PLAYER_CHARACTER.format(typed="Ra")

    return ("Ra", "", "Burnt out."), check, lambda vm: vm.edit_name("Old Watch")


def players_unreadable(camp, patch):
    (camp.dir / "campaign.toml").write_text("[party", encoding="utf-8")

    def check(text):
        assert text == PLAYERS_NEEDED

    return ("Old Watch", "", ""), check, lambda vm: write_party(camp.dir, PARTY)


def not_saved(camp, patch):
    fail_replacing(patch, lambda path: path.parent.name == "entities")

    def check(text):
        assert text.startswith(NOT_SAVED_START) and text.endswith(NOT_SAVED_END)

    return ("Old Watch", "", ""), check, lambda vm: patch.undo()


def memory_unreadable(camp, patch):
    path = camp.dir / "memory" / "entities" / "x.toml"

    def check(text):
        assert text == unreadable(path)

    return ("Old Watch", "", ""), check, lambda vm: path.unlink()


@pytest.mark.parametrize("case", [name_too_long, names_too_long, summary_too_long, name_exists, long_names_exist,
                                  player_character, players_unreadable, not_saved, memory_unreadable])
def test_a_refused_add_says_why_keeps_everything_typed_and_works_once_corrected(tmp_path, monkeypatch, case):
    camp = fixture_n(tmp_path)
    vm = open_vm(tmp_path, camp.dir)
    with monkeypatch.context() as patch:
        (name, names, summary), check, correct = case(camp, patch)
        fill(vm, name, names, summary)
        if case is memory_unreadable:
            break_memory(camp.dir)
        before = files_under(camp.dir / "memory")
        assert vm.state().add_enabled is True

        vm.add()

        check(notice(vm))
        assert typed(vm) == ("place", name, names, summary)
        assert (vm.added_id, vm.state().dirty) == (None, True)
        after = files_under(camp.dir / "memory")
        assert {k: v for k, v in after.items() if not k.endswith(".tmp")} == before

        correct(vm)
    vm.add()

    assert store_of(camp.dir).entities[vm.added_id].name == "Old Watch"

    if case is memory_unreadable:
        path = break_memory(camp.dir)
        state = open_vm(tmp_path, camp.dir).state()
        assert state.message.replace("\u200b", "") == unreadable(path)
        assert state.add_enabled is False
