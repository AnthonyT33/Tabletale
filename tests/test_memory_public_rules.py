"""The two rules other code borrows: how names are compared and which of two entries survives a merge."""
import pytest
from memory_select_fakes import S1, S2, S3, ent, fct


@pytest.mark.parametrize("text, key", [
    pytest.param("  Moonshade \t\n MAN ", "moonshade man", id="spacing-and-case"),
    pytest.param("Stra\u00dfe", "strasse", id="casefolded"),
    pytest.param("Zoe\u0308", "zo\u00eb", id="composed"),
])
def test_names_are_compared_without_differences_of_spacing_case_or_form(text, key):
    from core.memory_store import name_key

    assert name_key(text) == key


def person(slug, facts=0, first_seen=S1, **fields):
    return ent(f"person-{slug}", slug, first_seen=first_seen,
               facts=tuple(fct(f"f{n}", f"Note {n}.") for n in range(facts)), **fields)


@pytest.mark.parametrize("source, target", [
    pytest.param(person("a", facts=5), person("b", facts=1, first_seen=S3, role="pc"),
                 id="a-player-character-survives"),
    pytest.param(person("a", facts=1, first_seen=S1), person("b", facts=3, first_seen=S2),
                 id="then-the-one-with-more-facts"),
    pytest.param(person("a", first_seen=S2), person("b", first_seen=S1), id="then-the-one-seen-first"),
    pytest.param(person("a", first_seen="  "), person("b", first_seen=S3), id="a-blank-first-seen-counts-as-last"),
    pytest.param(person("b"), person("a"), id="then-the-lower-id"),
])
def test_the_direction_of_a_merge_is_the_same_whichever_entry_is_given_first(source, target):
    from core.memory_audit import merge_direction

    for pair in ((source, target), (target, source)):
        assert [entity.id for entity in merge_direction(*pair)] == [source.id, target.id]
