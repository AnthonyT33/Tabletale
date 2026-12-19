import pytest
from memory_select_fakes import UNREADABLE, break_memory, ent, lord_vael, store, write_store
from processing_fakes import snapshot

VAEL, ZOE, ZOE_ASH, THORNWICK = "person-lord-vael", "person-zoe", "person-zoe-ash", "place-thornwick"


def named_store():
    return store([
        ent(VAEL, "Lord Vael", aliases=("the Baron", "!!!")),
        ent(ZOE, "Zoë"),
        ent(ZOE_ASH, "Zoe Ash"),
        ent(THORNWICK, "Thornwick"),
    ])


@pytest.mark.parametrize("text, expected", [
    pytest.param("LORD   vael met", {VAEL: 1}, id="case-and-spacing-are-ignored"),
    pytest.param("the baron's men", {VAEL: 1}, id="an-alias-matches-before-an-apostrophe"),
    pytest.param("Lord Vaelith of Thornwicks", {}, id="a-longer-word-is-not-a-match"),
    pytest.param("lord-vael", {VAEL: 1}, id="punctuation-separates-tokens"),
    pytest.param("ZOE", {ZOE: 1}, id="an-accented-name-matches-its-plain-spelling"),
    pytest.param("zoë ash", {ZOE: 1, ZOE_ASH: 1}, id="a-text-accent-matches-and-a-longer-name-needs-both-words"),
    pytest.param("Lord\nVael", {VAEL: 1}, id="a-line-break-is-a-space"),
    pytest.param("a b c", {}, id="a-name-with-no-words-matches-nothing"),
])
def test_find_mentions_matches_whole_words_of_names_and_aliases_ignoring_case_accents_and_spacing(
        text, expected):
    from core.memory_select import find_mentions
    assert find_mentions(named_store(), text) == expected


@pytest.mark.parametrize("entities, texts, expected", [
    pytest.param([ent("person-vael", "Vael", aliases=("Vael the Bold",))],
                 ("Vael the Bold met Vael",), {"person-vael": 2}, id="two-start-positions-not-three-names"),
    pytest.param([ent("person-vael", "Vael")], ("Vael", "Vael"), {"person-vael": 2},
                 id="counts-add-up-across-texts"),
    pytest.param([ent("person-vael", "Lord Vael")], ("Lord", "Vael"), {},
                 id="a-name-never-spans-two-texts"),
    pytest.param([ent("person-vael", "Vael")], (None, ""), {}, id="missing-and-empty-texts-are-skipped"),
])
def test_find_mentions_counts_start_positions_per_entity_and_sums_over_the_texts(
        entities, texts, expected):
    from core.memory_select import find_mentions
    assert find_mentions(store(entities), *texts) == expected


TRANSCRIPT, NOTES = "[00:00:01] **Ann:** Lord Vael waits.", "Nothing."


def no_memory_folder(campaign):
    return ""


def a_written_store(campaign):
    from core.memory_select import select_memory
    from core.memory_store import load_store
    write_store(campaign, [lord_vael()])
    return select_memory(load_store(campaign), TRANSCRIPT, NOTES)


def an_unusable_file(campaign):
    break_memory(campaign)
    return UNREADABLE


@pytest.mark.parametrize("prepare, folder_made", [
    pytest.param(no_memory_folder, False, id="no-memory-folder-gives-nothing-and-makes-none"),
    pytest.param(a_written_store, True, id="a-written-store-is-selected-from"),
    pytest.param(an_unusable_file, True, id="an-unusable-file-gives-the-fixed-line-without-raising"),
])
def test_memory_for_handoff_loads_the_campaign_store_and_never_raises_or_writes(
        tmp_path, prepare, folder_made):
    from core.memory_select import MEMORY_UNREADABLE, memory_for_handoff
    campaign = tmp_path / "Camp"
    campaign.mkdir()
    expected = prepare(campaign)
    before = snapshot(tmp_path)

    result = memory_for_handoff(campaign, TRANSCRIPT, NOTES)

    assert result == expected
    if prepare is a_written_store:
        assert "- **Lord Vael** (person, NPC)" in result.splitlines()
    assert MEMORY_UNREADABLE == UNREADABLE
    assert snapshot(tmp_path) == before
    assert (campaign / "memory").exists() is folder_made
