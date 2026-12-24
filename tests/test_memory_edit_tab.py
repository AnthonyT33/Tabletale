"""The Campaign tab's view of backgrounds and hand-written facts, and when it offers the two dialogs."""
from encyclopedia_fakes import follow_by_text, open_by_text
from memory_edit_fakes import RANDY, fixture_h
from memory_fakes import S
from memory_select_fakes import break_memory, ent, fct, write_store

from app.encyclopedia_vm import EncyclopediaViewModel


def open_named(vm, name):
    state = vm.state()
    (index,) = [i for i, (text, link) in enumerate(zip(state.entries, state.entry_links))
                if link and text.startswith(name)]
    vm.open_entry(index)
    assert vm.state().title == name


def test_a_page_shows_the_background_and_marks_hand_written_facts_and_search_reads_the_background(tmp_path):
    ra = ent("person-ra", "Ra", role="pc", player="Anthony", summary="A quiet paladin.",
             background="Grew up in the saltmines.\n\nLeft at twelve.",
             facts=(fct("hand-1", "Ra hates rope.", "", by_hand=True),))
    campaign = write_store(tmp_path / "Camp", [ra, ent("person-bo", "Bo")])
    vm = EncyclopediaViewModel()
    vm.load(campaign)

    open_named(vm, "Ra")

    lines = list(vm.state().lines)
    heading = lines.index("Background")
    assert lines[heading - 1] == "Summary: A quiet paladin."
    assert lines[heading + 1:heading + 3] == ["Grew up in the saltmines.", "Left at twelve."]
    assert "" not in lines
    (fact_line,) = [line for line in lines if line.startswith("Ra hates rope.")]
    assert fact_line.endswith("written by hand)")

    vm.set_query("saltmines")

    found = [text for text, link in zip(vm.state().entries, vm.state().entry_links) if link]
    assert len(found) == 1 and found[0].startswith("Ra")


def test_backgrounds_is_offered_for_any_readable_campaign_and_edit_facts_only_on_an_entry_page(tmp_path):
    asked = []
    backgrounds, facts = object(), object()

    def make_backgrounds(campaign_dir):
        asked.append(("backgrounds", campaign_dir))
        return backgrounds

    def make_facts(campaign_dir, entity_id):
        asked.append(("facts", campaign_dir, entity_id))
        return facts

    vm = EncyclopediaViewModel(make_backgrounds=make_backgrounds, make_facts=make_facts)
    camp = fixture_h(tmp_path / "full")
    empty = tmp_path / "Empty"
    empty.mkdir()
    broken = tmp_path / "Broken"
    break_memory(broken)

    def offered():
        return vm.state().backgrounds_enabled, vm.state().facts_enabled

    for unusable in (None, broken):
        vm.load(unusable)
        assert offered() == (False, False)
        assert (vm.open_backgrounds(), vm.open_facts()) == (None, None)
    assert asked == []

    vm.load(empty)
    assert offered() == (True, False)
    assert (vm.open_backgrounds(), vm.open_facts()) == (backgrounds, None)

    vm.load(camp.dir)
    assert offered() == (True, False)
    open_by_text(vm, next(text for text in vm.state().entries if text.startswith("Randy")))
    assert offered() == (True, True)
    assert vm.open_facts() is facts
    assert asked == [("backgrounds", empty), ("facts", camp.dir, RANDY)]

    follow_by_text(vm, next(line for line in vm.state().lines if line.startswith(f"{S}: ")))
    assert offered() == (True, False)
    assert vm.open_facts() is None

    plain = EncyclopediaViewModel()
    plain.load(camp.dir)
    open_by_text(plain, next(text for text in plain.state().entries if text.startswith("Randy")))
    assert (plain.state().backgrounds_enabled, plain.state().facts_enabled) == (False, False)
    assert (plain.open_backgrounds(), plain.open_facts()) == (None, None)
