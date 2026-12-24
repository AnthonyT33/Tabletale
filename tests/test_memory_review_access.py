"""When the Campaign tab offers the review, and where it lands after an entry was merged away."""
from dataclasses import replace

from memory_review_fakes import n_entities, write_n
from memory_select_fakes import break_memory

from app.encyclopedia_vm import EncyclopediaViewModel
from core.memory_store import entity_toml

LANDING = "New since last session"


def open_named(vm, name):
    state = vm.state()
    (index,) = [i for i, (text, link) in enumerate(zip(state.entries, state.entry_links))
                if link and text.startswith(name)]
    vm.open_entry(index)
    assert vm.state().title == name


def test_the_review_is_offered_only_with_a_memory_on_show_and_a_merged_away_page_is_never_returned_to(tmp_path):
    asked, review = [], object()

    def make_review(campaign_dir):
        asked.append(campaign_dir)
        return review

    campaign = write_n(tmp_path / "data" / "Camp")
    empty = tmp_path / "data" / "Empty"
    empty.mkdir()
    broken = tmp_path / "data" / "Broken"
    break_memory(broken)
    vm = EncyclopediaViewModel(make_review=make_review)

    for shown in (None, empty, broken):
        vm.load(shown)
        assert (vm.state().review_enabled, vm.open_review()) == (False, None)
    assert asked == []

    vm.load(campaign)
    assert vm.state().review_enabled is True
    assert vm.open_review() is review
    assert asked == [campaign]

    plain = EncyclopediaViewModel()
    plain.load(campaign)
    assert (plain.state().review_enabled, plain.open_review()) == (False, None)

    for name in ("Moonshade Man", "Randy", "Moonshade Man"):
        open_named(vm, name)
    (randy,) = [e for e in n_entities() if e.id == "person-randy"]
    entities = campaign / "memory" / "entities"
    (entities / "person-randy.toml").write_bytes(
        entity_toml(replace(randy, aliases=("Moonshade Man",))).encode("utf-8"))
    (entities / "person-moonshade-man.toml").unlink()
    vm.load(campaign)

    assert vm.state().title == LANDING
    visited = []
    while vm.state().back_enabled:
        vm.back()
        visited.append(vm.state().title)
    assert "Randy" in visited
    assert "Moonshade Man" not in visited
