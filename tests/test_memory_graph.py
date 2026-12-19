import pytest
from memory_map_fakes import GONE, lg, lnk, mstore
from memory_select_fakes import S1, S2, S3, align, ent, fct, hk

A, B, C = "person-a", "person-b", "person-c"


def N(other, relation, session, direction):
    from core.memory_graph import Neighbour
    return Neighbour(other, relation, session, direction)


def D(kind, source, target, relation, session):
    from core.memory_graph import Dangling
    return Dangling(kind, source, target, relation, session)


def graph(store, log=()):
    from core.memory_graph import LinkGraph
    return LinkGraph(store, log)


def trio(links_a=None, links_b=(lnk(A, "employs", S1),), hooks=()):
    if links_a is None:
        links_a = (lnk(C, "  hates  ", S1), lnk(B, "serves", S2))
    return mstore([ent(C, "Cara"), ent(B, "Bram", links=links_b), ent(A, "Zoë", links=links_a)], hooks)


def test_neighbours_list_both_directions_out_before_in_then_by_other_id_with_folded_relations():
    g = graph(trio())
    assert g.neighbours(A) == (N(B, "serves", S2, "out"), N(C, "hates", S1, "out"),
                               N(B, "employs", S1, "in"))
    assert g.neighbours(C) == (N(A, "hates", S1, "in"),)
    assert g.neighbours(B) == (N(A, "employs", S1, "out"), N(A, "serves", S2, "in"))


@pytest.mark.parametrize("links_a, expected, sessions_of_a", [
    pytest.param((lnk(C, "  hates  ", S1), lnk(B, "serves", S2), lnk(B, "   ", S3)),
                 lambda: ((N(B, "serves", S2, "out"), N(C, "hates", S1, "out")), (N(A, "serves", S2, "in"),)),
                 (S1, S2), id="blank-relation-link-is-ignored-entirely"),
    pytest.param((lnk(B, "serves", S2), lnk(B, "serves", S2)),
                 lambda: ((N(B, "serves", S2, "out"),), (N(A, "serves", S2, "in"),)), (S2,),
                 id="exact-duplicate-links-collapse"),
    pytest.param((lnk(B, "serves", S2), lnk(B, "  serves ", S2)),
                 lambda: ((N(B, "serves", S2, "out"),), (N(A, "serves", S2, "in"),)), (S2,),
                 id="links-equal-after-folding-collapse"),
    pytest.param((lnk(B, "serves", S2), lnk(B, "serves", S1)),
                 lambda: ((N(B, "serves", S1, "out"), N(B, "serves", S2, "out")),
                          (N(A, "serves", S1, "in"), N(A, "serves", S2, "in"))), (S1, S2),
                 id="links-differing-only-in-session-stay-separate-earliest-first"),
])
def test_edge_rules_for_blank_duplicate_and_same_target_links(links_a, expected, sessions_of_a):
    g = graph(trio(links_a=links_a, links_b=()))
    out_of_a, in_to_b = expected()
    assert g.neighbours(A) == out_of_a
    assert g.neighbours(B) == in_to_b
    assert g.sessions_of(A) == sessions_of_a
    assert g.dangling() == ()


def test_a_self_link_appears_once_as_outgoing():
    g = graph(mstore([ent(B, "Bram"), ent(A, "Zoë", links=(lnk(A, "doubts", S1),))]))
    assert g.neighbours(A) == (N(A, "doubts", S1, "out"),)


@pytest.mark.parametrize("query, arg", [
    pytest.param("neighbours", "person-zz", id="neighbours"),
    pytest.param("sessions_of", "person-zz", id="sessions-of"),
    pytest.param("hooks_about", "person-zz", id="hooks-about"),
    pytest.param("entities_in", "1999-01-01_0000", id="entities-in"),
])
def test_unknown_ids_and_sessions_give_nothing_and_do_not_raise(query, arg):
    g = graph(trio(hooks=[hk("hook-x", "Seed", about=(A,))]), (lg(S1, created=(A,)),))
    assert getattr(g, query)(arg) == ()


def test_references_that_do_not_resolve_are_dangling_never_edges_and_blank_ones_are_ignored():
    hooks = [hk("hook-mill", "The mill.", about=(GONE, "  ", A, GONE))]
    entities = [ent(A, "Zoë", links=(lnk(GONE, "fears", S2), lnk("hook-mill", "guards", S1)))]
    g = graph(mstore(entities, hooks))
    assert g.dangling() == (D("hook", "hook-mill", GONE, "", ""),
                            D("link", A, "hook-mill", "guards", S1),
                            D("link", A, GONE, "fears", S2))
    assert g.neighbours(A) == ()
    assert g.hooks_about(A) == ("hook-mill",)


def a_with(first_seen=S1, fact=S1, alignment=S1, link=S1):
    zoe = ent(A, "Zoë", first_seen=first_seen, facts=(fct("f1", "He hides a key.", fact),),
              alignment=align(("enemy", alignment)), links=(lnk(B, "serves", link),))
    return mstore([ent(B, "Bram"), zoe])


@pytest.mark.parametrize("store, log, who, expected", [
    pytest.param(a_with(first_seen=S2), (lg(S1, created=(A,)),), A, (S1, S2), id="first-seen"),
    pytest.param(a_with(fact=S2), (lg(S1, created=(A,)),), A, (S1, S2), id="a-fact"),
    pytest.param(a_with(alignment=S2), (lg(S1, created=(A,)),), A, (S1, S2), id="an-alignment-change"),
    pytest.param(a_with(link=S2), (lg(S1, created=(A,)),), A, (S1, S2), id="an-outgoing-link"),
    pytest.param(a_with(), (lg(S1, updated=(A,)), lg(S2, created=(A,))), A, (S1, S2),
                 id="a-log-entry-created"),
    pytest.param(a_with(), (lg(S1, created=(A,)), lg(S2, updated=(A,))), A, (S1, S2),
                 id="a-log-entry-updated"),
    pytest.param(mstore([ent(B, "Bram", first_seen=S1), ent(A, "Zoë", links=(lnk(B, "hates", S3),))]), (),
                 B, (S1,), id="the-target-of-a-link-is-not-credited-with-its-session"),
    pytest.param(mstore([ent(A, "Zoë", first_seen="  ")]), (), A, (), id="blank-first-seen-gives-none"),
    pytest.param(mstore([ent(A, "Zoë", first_seen="",
                             facts=(fct("f1", "a", S3), fct("f2", "b", S1), fct("f3", "c", S3)))]),
                 (), A, (S1, S3), id="distinct-and-ascending"),
])
def test_an_entity_gets_a_session_from_each_of_its_own_records(store, log, who, expected):
    assert graph(store, log).sessions_of(who) == expected


def test_sessions_and_entities_in_cover_saved_logged_and_referenced_sessions():
    entities = [ent(B, "Bram", first_seen=S2), ent(A, "Zoë", first_seen="", facts=(fct("f1", "a", S2),))]
    g = graph(mstore(entities, saved=(S3,)), (lg(S1, created=(B, GONE)),))
    assert g.sessions() == (S1, S2, S3)
    assert g.entities_in(S2) == (A, B)
    assert g.entities_in(S1) == (B,)
    assert g.entities_in(S3) == ()


def test_hooks_about_lists_hooks_of_every_status_ascending():
    hooks = [hk("hook-z", "Z", status="dropped", about=(A,)), hk("hook-m", "M", status="open", about=(A,)),
             hk("hook-q", "Q", about=(B,)), hk("hook-b", "B", status="paid_off", about=(A,))]
    assert graph(trio(hooks=hooks)).hooks_about(A) == ("hook-b", "hook-m", "hook-z")


def test_an_empty_store_answers_every_query_with_nothing():
    g = graph(mstore())
    assert (g.neighbours(A), g.sessions_of(A), g.entities_in(S1), g.sessions(), g.hooks_about(A),
            g.dangling()) == ((), (), (), (), (), ())
