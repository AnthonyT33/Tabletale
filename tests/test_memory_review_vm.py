"""The review dialog's view-model: what it lists, what a dismissal or a merge does, and what it says when it can't."""
import os
import re
from pathlib import Path

import pytest
from memory_audit_helpers import pc
from memory_review_fakes import (BACKUP_NAME, BUSY, CLOAK_ID, DANGLING_ROW, DUPLICATE_ROW, ENTRY_GONE, KEY_ROW,
                                 MOONSHADE_LABEL, NOT_SAVED_START, NOT_STARTED_START, PLAYERS_UNREADABLE,
                                 RANDY_LABEL, ROWS_EMPTY, TABLE_TALK_NOTE, TABLE_TALK_ROW, UNFINISHED_START,
                                 ReviewRig, index_of, notes, pick_two, preview, snapshot, write_campaign, write_n,
                                 write_review)
from memory_select_fakes import S2, break_memory, ent, fct, write_store

from core.memory_store import load_store

MAN = "Moonshade Man (person, NPC; facts: 2)"
MEN = "Moonshade Men (person, NPC; facts: 3)"


@pytest.fixture
def rig(tmp_path):
    return ReviewRig(tmp_path)


def sentences(state):
    return [row.text.removeprefix(f"{row.confidence}: ") for row in state.rows]


def duplicate_row(vm):
    (row,) = [i for i, r in enumerate(vm.state().rows) if r.mergeable]
    return row


def add_table_talk(campaign):
    write_store(campaign, [ent("item-dice-bag", "Dice Bag",
                               facts=(fct(f"{S2}-d1", "Someone lost a d20.", S2),
                                      fct(f"{S2}-d2", "The bag is green.", S2)))])


def fail_replace(monkeypatch, name, before_raising=lambda: None):
    """The disk refuses to put one file in place."""
    real = os.replace

    def replace(source, target, *args, **kwargs):
        if Path(target).name == name:
            before_raising()
            raise OSError("the disk is full")
        return real(source, target, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)


def break_memory_during_the_merge_only(monkeypatch, campaign):
    """A memory file is unreadable while the real merge runs and readable again straight after."""
    import app.memory_review_vm as review
    import core.memory_merge as merging

    real = merging.merge_entries
    broken = []

    def merge(*args, **kwargs):
        broken.append(break_memory(campaign))
        try:
            return real(*args, **kwargs)
        finally:
            broken[-1].unlink()

    for module in (merging, review):
        if hasattr(module, "merge_entries"):
            monkeypatch.setattr(module, "merge_entries", merge)
    return broken


def test_the_suggestions_follow_the_audit_with_their_word_their_details_and_only_duplicates_mergeable(rig):
    write_review(rig.campaign, rejected=[CLOAK_ID])

    state = rig.open().state()

    assert sentences(state) == [DANGLING_ROW, DUPLICATE_ROW, TABLE_TALK_ROW, KEY_ROW]
    assert [row.confidence for row in state.rows] == ["Likely", "Possible", "Possible", "Unsure"]
    assert [row.mergeable for row in state.rows] == [False, True, False, False]
    assert MAN in state.rows[1].details and MEN in state.rows[1].details
    assert f'"{TABLE_TALK_NOTE}" ({S2})' in state.rows[2].details
    assert state.hidden == 1
    assert (state.message, state.notice, state.busy_note, state.question) == ("", "", "", None)
    assert not list((rig.campaign / "memory").glob("audit.*"))


def test_a_campaign_with_nothing_to_suggest_says_so(rig):
    write_n(rig.campaign)

    state = rig.open().state()

    assert tuple(state.rows) == ()
    assert state.rows_empty == ROWS_EMPTY


def test_a_dismissed_suggestion_of_any_sort_stays_gone_and_no_memory_file_changes(rig):
    write_review(rig.campaign)
    before = snapshot(rig.campaign, answers=False)
    vm = rig.open()
    assert len(vm.state().rows) == 5

    for left in (4, 3, 2, 1, 0):
        dismissed = vm.state().rows[0].text
        vm.dismiss(0)
        texts = [row.text for row in vm.state().rows]
        assert len(texts) == left and dismissed not in texts

    again = rig.open().state()
    assert tuple(again.rows) == () and again.hidden == 5
    assert again.rows_empty == ROWS_EMPTY
    assert snapshot(rig.campaign, answers=False) == before


def test_merging_a_suggested_pair_preselects_the_audits_target_and_keeps_the_name_that_was_chosen(rig):
    write_review(rig.campaign)
    before = snapshot(rig.campaign)
    vm = rig.open()

    vm.ask_merge(duplicate_row(vm))
    question = vm.state().question
    assert question.names[question.keep] == MEN
    assert sorted(question.names) == [MAN, MEN]
    assert question.preview == preview(MAN, MEN, "Moonshade Man")
    assert question.warning == ""
    vm.keep(1 - question.keep)
    assert vm.state().question.preview == preview(MEN, MAN, "Moonshade Men")

    vm.cancel()
    assert vm.state().question is None
    assert snapshot(rig.campaign) == before and rig.backups() == []

    vm.ask_merge(duplicate_row(vm))
    vm.keep(1 - vm.state().question.keep)
    vm.confirm()

    entities = load_store(rig.campaign).entities
    assert "person-moonshade-men" not in entities
    assert entities["person-moonshade-man"].name == "Moonshade Man"
    assert "Moonshade Men" in entities["person-moonshade-man"].aliases
    state = vm.state()
    assert state.question is None
    assert not any(row.mergeable for row in state.rows)
    assert re.match(r'Merged: "Moonshade Men[^"]*" is now part of "Moonshade Man[^"]*"\. A copy from before is in ',
                    state.notice)
    assert BACKUP_NAME in state.notice
    assert rig.backups() == [BACKUP_NAME]


def test_any_two_entries_of_one_kind_can_be_picked_and_merged_by_hand(rig):
    write_n(rig.campaign)
    vm = rig.open()
    state = vm.state()
    names = [label.split(" (")[0] for label in state.first]
    assert names == ["amber lamp", "Moonshade Man", "Mother Vell", "Randy", "Wren", "Wren"]
    assert {RANDY_LABEL, MOONSHADE_LABEL} <= set(state.first)
    assert len(set(state.first)) == 6
    assert (tuple(state.second), state.first_selected, state.second_selected, state.manual_enabled) == (
        (), -1, -1, False)

    vm.pick_first(index_of(state.first, "Moonshade Man ("))
    state = vm.state()
    assert [label.split(" (")[0] for label in state.second] == ["Mother Vell", "Randy", "Wren"]
    assert state.manual_enabled is False
    vm.pick_second(index_of(state.second, "Randy ("))
    assert vm.state().second[vm.state().second_selected] == RANDY_LABEL
    assert vm.state().manual_enabled is True

    vm.pick_first(index_of(vm.state().first, "Wren (place"))
    state = vm.state()
    assert (tuple(state.second), state.second_selected, state.manual_enabled) == ((), -1, False)

    pick_two(vm, "Moonshade Man (", "Randy (")
    question = vm.state().question
    assert question.names[question.keep] == RANDY_LABEL
    assert question.preview == preview(MOONSHADE_LABEL, RANDY_LABEL, "Moonshade Man")
    vm.confirm()

    entities = load_store(rig.campaign).entities
    assert "person-moonshade-man" not in entities
    assert entities["person-randy"].aliases == ("Moonshade Man",)
    assert len(entities["person-randy"].facts) == 19
    assert not any(label.startswith("Moonshade Man") for label in vm.state().first)


@pytest.mark.parametrize("role, player, warned", [
    ("pc", "Jordan", True), ("pc", "", False), ("npc", "", False), ("pc", "Nolan", False)],
    ids=["two_players", "one_has_no_player", "one_is_not_a_character", "same_player"])
def test_two_different_players_are_warned_about_with_the_one_that_will_stay(rig, role, player, warned):
    other = pc("grak", "Grak", player, facts=notes("Grak", 1, S2))
    write_campaign(rig.campaign, [pc("randy", "Randy", "Nolan", facts=notes("Randy", 3, S2)),
                                  other if role == "pc" else ent("person-grak", "Grak", facts=other.facts)])
    vm = rig.open()
    pick_two(vm, "Grak (", "Randy (")
    question = vm.state().question
    assert question.names[question.keep].startswith("Randy (")

    expected = "Nolan"
    if warned:
        assert question.warning in {
            f"One is marked as played by {first} and the other by {second}. The merged entry will say Nolan."
            for first, second in (("Nolan", "Jordan"), ("Jordan", "Nolan"))}
        vm.keep(1 - question.keep)
        assert vm.state().question.warning.endswith("The merged entry will say Jordan.")
        expected = "Jordan"
    else:
        assert question.warning == ""
    vm.confirm()

    (survivor,) = load_store(rig.campaign).entities.values()
    assert (survivor.name, survivor.role, survivor.player) == ("Grak" if warned else "Randy", "pc", expected)


def test_nothing_changes_while_a_job_runs_and_what_it_saved_is_listed_when_it_ends(rig):
    write_review(rig.campaign)
    before = snapshot(rig.campaign)

    merging = rig.open()
    merging.ask_merge(duplicate_row(merging))
    dismissing = rig.open()
    assert dismissing.state().busy_note == ""
    rig.running = True
    merging.confirm()
    dismissing.dismiss(0)

    assert snapshot(rig.campaign) == before and rig.backups() == []
    assert merging.state().busy_note == BUSY
    assert dismissing.state().busy_note == BUSY
    assert len(dismissing.state().rows) == 5

    dismissing.tick()
    add_table_talk(rig.campaign)
    rig.running = False
    dismissing.tick()

    state = dismissing.state()
    assert state.busy_note == ""
    (saved,) = [i for i, text in enumerate(sentences(state)) if text.startswith("This note about Dice Bag")]
    assert len(state.rows) == 6
    dismissing.dismiss(saved)
    assert len(dismissing.state().rows) == 5
    assert (rig.campaign / "memory" / "audit_rejected.json").is_file()


def test_a_safety_copy_that_cannot_be_made_stops_the_merge_and_the_dialog_stays_usable(rig):
    write_n(rig.campaign)
    before = snapshot(rig.campaign)
    blocker = rig.campaign / "memory_backups"
    blocker.write_text("x", encoding="utf-8")
    vm = rig.open()
    pick_two(vm, "Moonshade Man (", "Randy (")

    vm.confirm()

    notice = vm.state().notice
    assert notice.startswith(NOT_STARTED_START + "Free some disk space, check that you can save files in ")
    assert str(rig.campaign) in notice and notice.endswith(", then try again.")
    assert snapshot(rig.campaign) == before

    blocker.unlink()
    vm.cancel()
    pick_two(vm, "Moonshade Man (", "Randy (")
    vm.confirm()
    assert "person-moonshade-man" not in load_store(rig.campaign).entities


def test_a_merge_cut_off_partway_says_so_reads_the_list_again_and_can_be_finished(rig, monkeypatch):
    write_n(rig.campaign)
    vm = rig.open()
    pick_two(vm, "Moonshade Man (", "Randy (")

    with monkeypatch.context() as patch:
        fail_replace(patch, "hooks.toml", before_raising=lambda: add_table_talk(rig.campaign))
        vm.confirm()

    state = vm.state()
    assert state.notice.startswith(UNFINISHED_START) and BACKUP_NAME in state.notice
    assert any(text.startswith("This note about Dice Bag") for text in sentences(state))
    assert "person-moonshade-man" in load_store(rig.campaign).entities

    vm.cancel()
    pick_two(vm, "Moonshade Man (", "Randy (")
    vm.confirm()
    entities = load_store(rig.campaign).entities
    assert "person-moonshade-man" not in entities
    assert len(entities["person-randy"].facts) == 19


def test_an_entry_that_vanished_before_the_merge_is_reported_and_leaves_the_list(rig):
    write_n(rig.campaign)
    vm = rig.open()
    pick_two(vm, "Moonshade Man (", "Randy (")
    (rig.campaign / "memory" / "entities" / "person-moonshade-man.toml").unlink()
    before = snapshot(rig.campaign)

    vm.confirm()

    state = vm.state()
    assert state.notice == ENTRY_GONE
    assert not any(label.startswith("Moonshade Man") for label in state.first)
    assert any(label.startswith("Randy (") for label in state.first)
    assert snapshot(rig.campaign) == before and rig.backups() == []


def test_an_entry_removed_by_a_job_that_ended_before_confirming_is_reported(rig):
    write_n(rig.campaign)
    vm = rig.open()
    pick_two(vm, "Moonshade Man (", "Randy (")
    rig.running = True
    vm.tick()
    (rig.campaign / "memory" / "entities" / "person-moonshade-man.toml").unlink()
    before = snapshot(rig.campaign)
    rig.running = False

    vm.confirm()

    state = vm.state()
    assert state.notice == ENTRY_GONE
    assert state.question is None
    assert not any(label.startswith("Moonshade Man") for label in state.first)
    assert snapshot(rig.campaign) == before and rig.backups() == []


def test_a_dismissal_that_cannot_be_saved_keeps_the_suggestion_and_can_be_tried_again(rig, monkeypatch):
    write_review(rig.campaign)
    vm = rig.open()
    rows = [row.text for row in vm.state().rows]

    with monkeypatch.context() as patch:
        fail_replace(patch, "audit_rejected.json")
        vm.dismiss(0)

    notice = vm.state().notice
    assert notice.startswith(NOT_SAVED_START) and notice.endswith(", then try again.")
    assert str(rig.campaign) in notice
    assert [row.text for row in vm.state().rows] == rows

    vm.dismiss(0)
    assert [row.text for row in vm.state().rows] == rows[1:]


def test_unreadable_earlier_answers_are_pointed_out_and_never_written_over(rig):
    write_review(rig.campaign)
    answers = rig.campaign / "memory" / "audit_rejected.json"
    answers.write_bytes(b"{")
    vm = rig.open()

    state = vm.state()
    assert len(state.rows) == 5 and state.hidden == 0
    assert state.notice.startswith("Couldn't read your earlier answers in ")
    assert state.notice.endswith(", so dismissed suggestions show again and new answers can't be saved. "
                                 "Fix or move that file, then open this again.")
    assert "audit_rejected.json" in state.notice

    vm.dismiss(0)

    assert answers.read_bytes() == b"{"
    assert len(vm.state().rows) == 5


@pytest.mark.parametrize("when", ["at_opening", "before_confirming"])
def test_an_unreadable_memory_file_is_named_and_nothing_is_merged(rig, when):
    write_n(rig.campaign)
    if when == "at_opening":
        break_memory(rig.campaign)
    vm = rig.open()
    if when == "before_confirming":
        pick_two(vm, "Moonshade Man (", "Randy (")
        break_memory(rig.campaign)
    before = snapshot(rig.campaign)

    if when == "before_confirming":
        vm.confirm()
    vm.tick()

    state = vm.state()
    said = state.message if when == "at_opening" else state.message or state.notice
    assert said.startswith("Couldn't read the campaign memory file ")
    assert said.endswith(". Fix or move that file, then open this again.")
    assert "x.toml" in said
    assert snapshot(rig.campaign) == before and rig.backups() == []


def test_a_memory_file_unreadable_only_for_the_merge_is_named_and_nothing_changes(rig, monkeypatch):
    write_n(rig.campaign)
    before = snapshot(rig.campaign)
    vm = rig.open()
    pick_two(vm, "Moonshade Man (", "Randy (")
    broken = break_memory_during_the_merge_only(monkeypatch, rig.campaign)

    vm.confirm()

    (path,) = broken
    state = vm.state()
    expected = f"Couldn't read the campaign memory file {path}. Fix or move that file, then open this again."
    assert expected in (state.message, state.notice)
    assert snapshot(rig.campaign) == before and rig.backups() == []


def test_unreadable_campaign_settings_drop_only_the_suggestions_about_players(rig):
    write_review(rig.campaign)
    settings = rig.campaign / "campaign.toml"
    settings.write_text('[party]\n"Nolan" = "Thorn"\n', encoding="utf-8")
    mismatch = "The campaign settings say Nolan plays Thorn, but the campaign memory has no player for them."
    state = rig.open().state()
    assert mismatch in sentences(state)
    assert state.notice == ""

    settings.write_text("[", encoding="utf-8")
    state = rig.open().state()

    assert state.notice == PLAYERS_UNREADABLE
    assert mismatch not in sentences(state)
    assert {DUPLICATE_ROW, DANGLING_ROW, TABLE_TALK_ROW} <= set(sentences(state))
    assert state.message == ""
