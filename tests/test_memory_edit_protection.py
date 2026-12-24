"""What the owner changed by hand survives a later AI run, a repeated save and a merge."""
import pytest
from memory_edit_fakes import (A, B, C, MILL, NOW, PARTY, RANDY, entry, fact_of, fact_texts, fail_replacing,
                               fixture_h)
from memory_fakes import S2, ingest, read_log
from memory_merge_fakes import MOON, on_disk
from memory_merge_fakes import NOW as MERGE_NOW
from memory_select_fakes import S1, ent, fct
from test_memory_merge_write import fail_removing

from core.memory_store import load_log


def reasons(camp, session=S2):
    return [(r["section"], r["reason"]) for r in read_log(camp, session).get("rejected", [])]


def about_randy(*texts):
    return [{"about": "Randy", "text": text} for text in texts]


def test_a_later_session_cannot_bring_back_reworded_or_deleted_facts_or_write_the_new_keys(tmp_path):
    from core.memory_edit import add_fact, change_fact, delete_fact, save_background
    camp = fixture_h(tmp_path)
    a2, d, e = "Randy owes Vael twenty gold.", "Randy hates boats.", "Randy found a key."
    save_background(camp.dir, "Randy", "Nolan", "Grew up at sea.", "", NOW)
    change_fact(camp.dir, RANDY, fact_of(camp.dir, A), a2, "dm", NOW)
    delete_fact(camp.dir, RANDY, fact_of(camp.dir, C), NOW)
    add_fact(camp.dir, RANDY, d, "party", NOW)

    record = {"name": "Randy", "kind": "person", "status": "wounded", "background": "From the model.",
              "removed_facts": ["A line from the model."]}
    facts = about_randy("randy  OWES vael gold.", "RANDY keeps a red   cloak.", d)
    facts.append({"about": "Randy", "text": e, "by_hand": True})
    ingest(camp, camp.s2, {"entities": [record], "facts": facts}, party=PARTY)

    assert reasons(camp) == [("facts", "removed_by_hand"), ("facts", "removed_by_hand"),
                             ("facts", "duplicate_fact")]
    saved = entry(camp.dir)
    assert fact_texts(camp.dir) == [a2, B, d, e]
    assert fact_of(camp.dir, e).by_hand is False
    assert saved.status == "wounded"
    assert saved.background == "Grew up at sea."
    assert sorted(saved.removed_facts) == sorted([A, C])


def test_saving_a_cut_off_session_again_keeps_the_owners_corrections(tmp_path, monkeypatch):
    from core.memory_edit import change_fact, delete_fact
    camp = fixture_h(tmp_path)
    first, second = "Randy lost a boot.", "Randy stole a pie."
    block = {"facts": about_randy(first, second)}
    with monkeypatch.context() as patch:
        fail_replacing(patch, lambda path: path.parent.name == "log")
        with pytest.raises(OSError):
            ingest(camp, camp.s2, block, party=PARTY)
    change_fact(camp.dir, RANDY, fact_of(camp.dir, first), first, "party", NOW)
    delete_fact(camp.dir, RANDY, fact_of(camp.dir, second), NOW)

    ingest(camp, camp.s2, block, party=PARTY)

    assert reasons(camp) == [("facts", "kept_by_hand"), ("facts", "removed_by_hand")]
    assert fact_texts(camp.dir) == [A, B, C, first]
    kept = fact_of(camp.dir, first)
    assert (kept.known_by, kept.by_hand) == ("party", True)
    assert S2 in [log.session for log in load_log(camp.dir)]


def test_a_wording_deleted_from_one_entry_can_still_be_noted_on_another(tmp_path):
    from core.memory_edit import delete_fact
    camp = fixture_h(tmp_path)
    delete_fact(camp.dir, RANDY, fact_of(camp.dir, C), NOW)

    result = ingest(camp, camp.s2, {"facts": [{"about": "The Mill", "text": C}]}, party=PARTY)

    assert result.rejected == ()
    assert fact_texts(camp.dir, MILL) == [C]


BACKGROUNDS = [
    pytest.param("Sells lanterns.", "Grew up at sea.\n\nSells lanterns.", id="different"),
    pytest.param("up at sea", "Grew up at sea.", id="already-contained"),
    pytest.param("", "Grew up at sea.", id="none-on-the-other"),
]
K_FACT, D_FACT = "The lamp is cursed.", "The seller waved."


def kept_entry():
    return ent(RANDY, "Randy", role="pc", player="Nolan", background="Grew up at sea.",
               facts=(fct(f"{S1}-f1", K_FACT, S1),),
               removed_facts=("Randy sold the boat.", "Shared wording.", D_FACT))


@pytest.mark.parametrize("other_background, expected", BACKGROUNDS)
def test_a_merge_keeps_both_backgrounds_and_hand_marks_even_when_run_again_after_a_cut(
        tmp_path, monkeypatch, other_background, expected):
    from core.memory_merge import MergeError, merge_entries
    drop = ent(MOON, "Moonshade Man", background=other_background,
               facts=(fct("hand-1", D_FACT, "", by_hand=True),),
               removed_facts=("Shared wording.", "the  LAMP is cursed.", "Moonshade owned a dog."))
    whole = on_disk(tmp_path / "whole", [kept_entry(), drop], hook_rows=(), entries=())
    merge_entries(whole, RANDY, MOON, MERGE_NOW)

    merged = entry(whole)
    assert merged.background == expected
    assert [(f.text, f.by_hand) for f in merged.facts if f.text in (K_FACT, D_FACT)] == [
        (K_FACT, False), (D_FACT, True)]
    assert len(merged.facts) == 2
    assert merged.removed_facts == ("Randy sold the boat.", "Shared wording.", "Moonshade owned a dog.")

    cut = on_disk(tmp_path / "cut", [kept_entry(), drop], hook_rows=(), entries=())
    with monkeypatch.context() as patch:
        hits = fail_removing(patch, cut / "memory" / "entities" / f"{MOON}.toml")
        with pytest.raises(MergeError):
            merge_entries(cut, RANDY, MOON, MERGE_NOW)
    assert hits
    merge_entries(cut, RANDY, MOON, MERGE_NOW)

    assert entry(cut) == merged
