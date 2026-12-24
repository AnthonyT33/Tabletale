"""The owner's status and summary: the file key, saving them, what later saves leave alone, and merging."""
from dataclasses import replace
from datetime import datetime

import pytest
from memory_edit_fakes import (NOW, PARTY, RANDY, entry, fail_replacing, files_under, fixture_h, randy)
from memory_fakes import assert_memory_error, ingest, read_log
from memory_merge_fakes import MOON, on_disk
from memory_select_fakes import S3, ent, break_memory, write_store
from storage_fakes import snapshot, symlink_or_skip
from test_memory_merge_write import fail_removing

HURT, SMUGGLER = "Hurt.", "A smuggler."
MISSING = "Missing since the fire."


def save(campaign, shown, new, now=NOW, entity_id=RANDY):
    from core.memory_edit import save_details
    save_details(campaign, entity_id, *shown, *new, now)


def texts_and_marks(campaign, entity_id=RANDY):
    found = entry(campaign, entity_id)
    return found.status, found.summary, found.by_hand


def with_randy(root, **fields):
    return fixture_h(root, randy_entry=randy(**{"status": HURT, "summary": SMUGGLER, **fields}))


def test_the_hand_mark_is_written_only_when_used_straight_after_the_summary(tmp_path):
    from core.memory_store import entity_toml, load_store
    both = ent("person-y", "Y", status="s", summary="m", by_hand=("status", "summary"), background="b")
    place = ent("place-z", "Z", summary="m", by_hand=("summary",))

    lines = entity_toml(both).splitlines()

    at = next(i for i, line in enumerate(lines) if line.startswith("summary = "))
    assert lines[at + 1] == 'by_hand = ["status", "summary"]'
    assert lines[at + 2].startswith("background = ")
    assert "by_hand" not in entity_toml(replace(both, by_hand=()))
    campaign = write_store(tmp_path / "Camp", [both, place])
    assert load_store(campaign).entities == {both.id: both, place.id: place}
    for bad in ('"status"', '["name"]', "true"):
        path = campaign / "memory" / "entities" / "place-z.toml"
        path.write_bytes(f'id = "place-z"\nkind = "place"\nname = "Z"\nby_hand = {bad}\n'.encode("utf-8"))
        with pytest.raises(ValueError) as caught:
            load_store(campaign)
        assert_memory_error(caught, "memory_file_unusable", path)


def test_only_the_text_the_owner_changed_is_marked_and_later_saves_leave_it(tmp_path):
    camp = with_randy(tmp_path)
    memory = camp.dir / "memory"
    before = files_under(memory)

    save(camp.dir, (HURT, SMUGGLER), ("Missing since\r\nthe \ud800fire.", SMUGGLER))

    mine = "Missing since the \ufffdfire."
    changed = f"entities/{RANDY}.toml"
    after = files_under(memory)
    assert {k: v for k, v in after.items() if k != changed} == {k: v for k, v in before.items() if k != changed}
    assert texts_and_marks(camp.dir) == (mine, SMUGGLER, ("status",))
    lines = [line for line in after[changed].splitlines(True) if not line.startswith(b"by_hand")]
    assert b"".join(lines) == before[changed].replace(
        f'"{HURT}"'.encode(), f'"{mine}"'.encode("utf-8"))

    result = ingest(camp, camp.s2, {"entities": [
        {"name": "Randy", "kind": "person", "status": "Fine.", "summary": "A captain.",
         "by_hand": ["summary"]}]}, party=PARTY)

    assert texts_and_marks(camp.dir) == (mine, "A captain.", ("status",))
    assert result.rejected == () and "rejected" not in read_log(camp, camp.s2.name)


def test_a_cleared_text_goes_back_to_the_ai_but_not_to_an_older_session(tmp_path):
    camp = with_randy(tmp_path, status="")
    sessions = camp.dir / "sessions"
    older, latest = sessions / "2026-12-05_1900", sessions / "2026-12-15_1900"
    older.mkdir()
    latest.mkdir()

    def record(status):
        return {"entities": [{"name": "Randy", "kind": "person", "status": status}]}

    ingest(camp, camp.s2, record("Hurt at the mill."), party=PARTY)
    save(camp.dir, ("Hurt at the mill.", SMUGGLER), (MISSING, SMUGGLER))
    save(camp.dir, (MISSING, SMUGGLER), ("  ", SMUGGLER))

    assert texts_and_marks(camp.dir) == ("", SMUGGLER, ())
    assert b"by_hand" not in (camp.dir / "memory" / "entities" / f"{RANDY}.toml").read_bytes()

    ingest(camp, older, record("At sea."), party=PARTY)

    assert entry(camp.dir).status == ""

    ingest(camp, latest, record("Home again."), party=PARTY)

    assert texts_and_marks(camp.dir) == ("Home again.", SMUGGLER, ())


def too_long_status(camp, tmp_path, monkeypatch):
    return lambda: save(camp.dir, (HURT, SMUGGLER), ("s" * 301, SMUGGLER))


def too_long_summary(camp, tmp_path, monkeypatch):
    return lambda: save(camp.dir, (HURT, SMUGGLER), (HURT, "m" * 301))


def entry_gone(camp, tmp_path, monkeypatch):
    (camp.dir / "memory" / "entities" / f"{RANDY}.toml").unlink()
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER))


def status_changed_on_disk(camp, tmp_path, monkeypatch):
    write_store(camp.dir, [randy(status="Seen in Harrowgate.", summary=SMUGGLER)])
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER))


def summary_changed_on_disk(camp, tmp_path, monkeypatch):
    write_store(camp.dir, [randy(status=HURT, summary="A captain.")])
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, "A thief."))


def damaged_store(camp, tmp_path, monkeypatch):
    break_memory(camp.dir)
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER))


def linked_entry_file(camp, tmp_path, monkeypatch):
    path = camp.dir / "memory" / "entities" / f"{RANDY}.toml"
    path.rename(tmp_path / "outside" / "randy.toml")
    symlink_or_skip(path, tmp_path / "outside" / "randy.toml")
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER))


def failed_copy(camp, tmp_path, monkeypatch):
    (camp.dir / "memory_backups").write_bytes(b"a file where the copies go")
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER))


def failed_write(camp, tmp_path, monkeypatch):
    fail_replacing(monkeypatch, lambda path: path.name == f"{RANDY}.toml")
    return lambda: save(camp.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER))


REFUSALS = [
    pytest.param(too_long_status, "too_long", id="301-character-status"),
    pytest.param(too_long_summary, "too_long", id="301-character-summary"),
    pytest.param(entry_gone, "changed", id="entry-gone"),
    pytest.param(status_changed_on_disk, "changed", id="status-changed-on-disk"),
    pytest.param(summary_changed_on_disk, "changed", id="one-of-two-changed-on-disk"),
    pytest.param(damaged_store, "memory_file_unusable", id="damaged-store"),
    pytest.param(linked_entry_file, "not_saved", id="a-link-at-the-path"),
    pytest.param(failed_copy, "not_saved", id="failed-copy"),
    pytest.param(failed_write, "not_saved", id="failed-write"),
]


@pytest.mark.parametrize("prepare, kind", REFUSALS)
def test_a_refused_status_or_summary_says_why_and_changes_nothing(tmp_path, monkeypatch, prepare, kind):
    from core.memory_edit import EditError
    from core.memory_store import CampaignMemoryError
    camp = with_randy(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    act = prepare(camp, tmp_path, monkeypatch)
    before, outside_before = snapshot(camp.dir / "memory"), snapshot(outside)

    with pytest.raises(CampaignMemoryError if kind == "memory_file_unusable" else EditError) as caught:
        act()

    assert caught.value.kind == kind
    after = snapshot(camp.dir / "memory")
    if prepare is failed_write:
        # The shared atomic writer leaves its temporary file behind when the swap fails.
        after = {name: data for name, data in after.items() if not name.endswith(".tmp")}
    assert after == before
    assert snapshot(outside) == outside_before


def test_a_text_left_alone_is_neither_measured_nor_compared_and_one_daily_copy_serves(tmp_path):
    from core.memory_edit import add_fact
    long, newer = "x" * 400, "y" * 400
    camp = with_randy(tmp_path / "long", summary=long)
    write_store(camp.dir, [randy(status=HURT, summary=newer)])

    save(camp.dir, (HURT, long), (MISSING, long))

    assert texts_and_marks(camp.dir) == (MISSING, newer, ("status",))

    save(camp.dir, (MISSING, newer), (MISSING, "z" * 300))

    assert texts_and_marks(camp.dir) == (MISSING, "z" * 300, ("status", "summary"))

    other = with_randy(tmp_path / "copies")
    first_state = files_under(other.dir / "memory")
    save(other.dir, (HURT, SMUGGLER), (MISSING, SMUGGLER), now=datetime(2026, 12, 23, 10, 0, 0))
    add_fact(other.dir, RANDY, "Randy sings.", "dm", datetime(2026, 12, 23, 18, 0, 0))
    (copy,) = [p for p in (other.dir / "memory_backups").iterdir() if p.name.endswith("-edit")]
    assert files_under(copy) == first_state


BOTH = ("status", "summary")
MERGES = [
    pytest.param(dict(status="alive"), dict(status="dead", by_hand=("status",)),
                 ("dead", "", ("status",)), id="only-the-others-status-by-hand"),
    pytest.param(dict(status="alive", by_hand=("status",)), dict(status="dead", by_hand=("status",)),
                 ("alive", "", ("status",)), id="both-statuses-by-hand"),
    pytest.param(dict(status="alive", by_hand=("status",)), dict(status="dead"),
                 ("alive", "", ("status",)), id="only-the-kept-status-by-hand"),
    pytest.param(dict(summary="Rules the north."), dict(summary="Sells lanterns.", by_hand=("summary",)),
                 ("", "Rules the north. Sells lanterns.", ("summary",)), id="the-others-summary-by-hand"),
    pytest.param(dict(status="alive", summary="Rules the north.", by_hand=("summary",)),
                 dict(status="dead", by_hand=("status",)),
                 ("dead", "Rules the north.", BOTH), id="one-hand-text-from-each"),
]


@pytest.mark.parametrize("kept, other, expected", MERGES)
def test_a_merge_keeps_the_owners_texts_marked_even_when_run_again_after_a_cut(
        tmp_path, monkeypatch, kept, other, expected):
    from core.memory_merge import MergeError, merge_entries
    pair = [ent(RANDY, "Randy", first_seen=S3, **kept), ent(MOON, "Moonshade Man", first_seen=S3, **other)]
    whole = on_disk(tmp_path / "whole", pair, hook_rows=(), entries=())

    merge_entries(whole, RANDY, MOON, NOW)

    assert texts_and_marks(whole) == expected

    cut = on_disk(tmp_path / "cut", pair, hook_rows=(), entries=())
    with monkeypatch.context() as patch:
        hits = fail_removing(patch, cut / "memory" / "entities" / f"{MOON}.toml")
        with pytest.raises(MergeError):
            merge_entries(cut, RANDY, MOON, NOW)
    assert hits
    merge_entries(cut, RANDY, MOON, NOW)

    assert entry(cut) == entry(whole)
