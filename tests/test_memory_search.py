import pytest
from encyclopedia_fakes import ANNA, HOOK_A, THORN, VAEL, ZOE, ef_store
from memory_select_fakes import S1, S2, ent, fct, hk, store


def found(index, query):
    return [(hit.kind, hit.id, hit.fact.id if hit.fact else None) for hit in index.find(query)]


@pytest.mark.parametrize("query, expected", [
    pytest.param("vael", [("entity", VAEL, None)], id="name-word"),
    pytest.param("BARON", [("entity", VAEL, None)], id="alias-any-case"),
    pytest.param("thorn", [("entity", VAEL, None), ("entity", THORN, None)],
                 id="word-start-in-a-name-and-a-summary"),
    pytest.param("zoe", [("entity", ZOE, None), ("fact", VAEL, "f3")], id="accent-folded-name-and-fact"),
    pytest.param("the mill", [("fact", VAEL, "f4"), ("hook", HOOK_A, None)], id="every-word-in-one-item"),
    pytest.param("mill key", [], id="words-from-different-items-do-not-combine"),
    pytest.param("ill", [], id="middle-of-a-word"),
    pytest.param("visits", [("hook", HOOK_A, None)], id="hook-trigger"),
    pytest.param("key", [("fact", VAEL, "f1")], id="fact-text-only"),
    pytest.param("thornwicks", [], id="query-word-longer-than-the-item-word"),
    pytest.param("sells", [("fact", ANNA, "a1")], id="fact-of-another-entity"),
    pytest.param("", [], id="empty-query"),
    pytest.param("  ", [], id="blank-query"),
    pytest.param("!!!", [], id="punctuation-only-query"),
])
def test_find_matches_every_query_word_as_the_start_of_a_word_in_one_searchable_item(query, expected):
    from core.memory_search import SearchIndex
    assert found(SearchIndex(ef_store()), query) == expected


def test_find_returns_entities_then_facts_then_hooks_each_in_display_name_order():
    from core.memory_search import SearchIndex
    entities = [ent("place-z", "alpha", summary="x",
                    facts=(fct("z1", "x three", S1),)),
                ent("person-a", "Bravo", summary="x",
                    facts=(fct("p2", "x two", S2), fct("p1", "x one", S1))),
                ent("item-m", "alpha", summary="x")]
    hooks = [hk("hook-b", "x b"), hk("hook-a", "X b"), hk("hook-c", "x a")]
    assert found(SearchIndex(store(entities, hooks)), "x") == [
        ("entity", "item-m", None), ("entity", "place-z", None), ("entity", "person-a", None),
        ("fact", "place-z", "z1"), ("fact", "person-a", "p1"), ("fact", "person-a", "p2"),
        ("hook", "hook-c", None), ("hook", "hook-a", None), ("hook", "hook-b", None)]
