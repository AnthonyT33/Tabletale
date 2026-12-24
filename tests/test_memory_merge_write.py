"""Writing a merge: the safety copy, the refusals, an interrupted write and a later session."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from encyclopedia_fakes import log_path, write_log
from memory_fakes import ingest
from memory_map_fakes import lg
from memory_merge_fakes import (GRAK, LATER, MILL, MOON, NOW, RANDY, colliding_entities, files_under, on_disk,
                                references)
from memory_select_fakes import S1, S2, S3, S4, ent
from storage_fakes import directory_link_or_skip, hook_removals, snapshot, symlink_or_skip

SPACED = "Session 4 - the mill"
AFTER = "2026-12-29_1900"
HAND = b"# kept by hand\n"


def reload(campaign):
    from core.memory_store import load_log, load_store
    return load_store(campaign), load_log(campaign)


def expected(campaign, keep=RANDY, drop=MOON):
    from core.memory_merge import merged_store
    merged, entries = merged_store(*reload(campaign), keep, drop)
    return merged, tuple(entries)


def merge_entries(campaign, keep=RANDY, drop=MOON, now=NOW):
    from core.memory_merge import merge_entries
    return merge_entries(campaign, keep, drop, now)


def test_a_merge_writes_what_it_promised_removes_the_other_file_and_keeps_a_full_copy(tmp_path):
    campaign = on_disk(tmp_path)
    memory = campaign / "memory"
    harbour = ent("place-harbour", "Harbour")
    write_log(campaign, lg(SPACED, "Spaces.", updated=(MOON,)))
    write_log(campaign, lg(AFTER, "Quiet.", created=(harbour.id,)))
    log_path(campaign, AFTER).write_bytes(HAND + log_path(campaign, AFTER).read_bytes())
    from core.memory_store import entity_toml
    (memory / "entities" / f"{harbour.id}.toml").write_bytes(HAND + entity_toml(harbour).encode("utf-8"))
    (memory / "pastes").mkdir()
    (memory / "pastes" / f"{SPACED}.md").write_bytes(b"Moonshade Man said hello.\r\n")
    (memory / "map.md").write_bytes(b"person-moonshade-man\n")
    want_store, want_log = expected(campaign)
    old = files_under(memory)

    backup = merge_entries(campaign)

    assert reload(campaign) == (want_store, want_log)
    new = files_under(memory)
    assert sorted(new) == sorted(set(old) - {f"entities/{MOON}.toml"})
    for name in (f"entities/{harbour.id}.toml", f"log/{AFTER}.toml", f"pastes/{SPACED}.md", "map.md"):
        assert new[name] == old[name]
    assert MOON not in references(*reload(campaign))
    assert Path(backup).resolve() == (campaign / "memory_backups" / "2026-12-23_210000-merge").resolve()
    assert files_under(backup) == old


def plant_nothing(campaign, outside):
    pass


def unreadable_log(campaign, outside):
    log_path(campaign, S3).write_bytes(b"[")


def linked_log_temp(campaign, outside):
    directory_link_or_skip(campaign / "memory" / "log" / f"{S3}.toml.tmp", outside)


def linked_hooks_temp(campaign, outside):
    directory_link_or_skip(campaign / "memory" / "hooks.toml.tmp", outside)


def linked_log_folder(campaign, outside):
    (campaign / "memory" / "log").rename(outside / "log")
    directory_link_or_skip(campaign / "memory" / "log", outside / "log")


def linked_entry_file(campaign, outside):
    path = campaign / "memory" / "entities" / f"{GRAK}.toml"
    path.rename(outside / "grak.toml")
    symlink_or_skip(path, outside / "grak.toml")


def no_room_for_a_copy(campaign, outside):
    (campaign / "memory_backups").write_bytes(b"a file where the copies go")


REFUSALS = [
    pytest.param(plant_nothing, RANDY, RANDY, "same_entry", id="the-same-entry-twice"),
    pytest.param(plant_nothing, RANDY, "person-nobody", "entry_missing", id="unknown-entry-to-merge"),
    pytest.param(plant_nothing, "person-nobody", MOON, "entry_missing", id="unknown-entry-to-keep"),
    pytest.param(plant_nothing, RANDY, MILL, "different_kinds", id="a-person-and-a-place"),
    pytest.param(unreadable_log, RANDY, MOON, "memory_file_unusable", id="unreadable-log"),
    pytest.param(linked_log_temp, RANDY, MOON, "not_started", id="link-where-a-late-file-is-written"),
    pytest.param(linked_hooks_temp, RANDY, MOON, "not_started", id="link-where-the-quests-are-written"),
    pytest.param(linked_log_folder, RANDY, MOON, "not_started", id="linked-log-folder"),
    pytest.param(linked_entry_file, RANDY, MOON, "not_started", id="an-entry-file-that-is-a-link"),
    pytest.param(no_room_for_a_copy, RANDY, MOON, "not_started", id="the-copy-fails"),
]


@pytest.mark.parametrize("plant, keep, drop, kind", REFUSALS)
def test_a_refused_merge_changes_nothing_in_the_memory_folder(tmp_path, plant, keep, drop, kind):
    from core.memory_merge import MergeError
    from core.memory_store import CampaignMemoryError
    campaign = on_disk(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    plant(campaign, outside)
    before, outside_before = snapshot(campaign / "memory"), snapshot(outside)

    error = CampaignMemoryError if kind == "memory_file_unusable" else MergeError
    with pytest.raises(error) as caught:
        merge_entries(campaign, keep, drop)

    assert caught.value.kind == kind
    assert snapshot(campaign / "memory") == before
    assert snapshot(outside) == outside_before
    assert not (campaign / "memory_backups").is_dir()


def fail_replacing(patch, target):
    real = os.replace
    hits = []

    def replacing(src, dst, *args, **kwargs):
        if os.path.normcase(str(Path(dst).resolve())) == os.path.normcase(str(target.resolve())):
            hits.append(dst)
            raise OSError(28, "No space left on device")
        return real(src, dst, *args, **kwargs)

    patch.setattr(os, "replace", replacing)
    return hits


def fail_removing(patch, target):
    hits = []

    def removing(path):
        if path.name == target.name and path.parent.resolve() == target.parent.resolve():
            hits.append(path)
            raise OSError(13, "Access is denied")

    hook_removals(patch, removing)
    return hits


INTERRUPTIONS = [
    pytest.param(fail_replacing, f"entities/{RANDY}.toml", id="writing-the-kept-entry"),
    pytest.param(fail_replacing, f"entities/{GRAK}.toml", id="writing-another-person"),
    pytest.param(fail_replacing, f"entities/{MILL}.toml", id="writing-a-place"),
    pytest.param(fail_replacing, "hooks.toml", id="writing-the-quests"),
    pytest.param(fail_replacing, f"log/{S1}.toml", id="writing-the-first-log"),
    pytest.param(fail_replacing, f"log/{S2}.toml", id="writing-the-second-log"),
    pytest.param(fail_replacing, f"log/{S3}.toml", id="writing-the-third-log"),
    pytest.param(fail_removing, f"entities/{MOON}.toml", id="removing-the-other-entry"),
]


@pytest.mark.parametrize("fail, name", INTERRUPTIONS)
def test_an_interrupted_merge_loses_nothing_and_merging_again_finishes_it(tmp_path, monkeypatch, fail, name):
    from core.memory_merge import MergeError
    whole = on_disk(tmp_path / "whole", colliding_entities())
    merge_entries(whole)
    uninterrupted = reload(whole)
    assert len(uninterrupted[0].entities[RANDY].facts) == 21
    assert uninterrupted[0].entities[RANDY].summary == "A thief from the north. Sells lanterns."
    campaign = on_disk(tmp_path / "cut", colliding_entities())
    old = files_under(campaign / "memory")
    texts = {f.text for e in colliding_entities() for f in e.facts}

    with monkeypatch.context() as patch:
        hits = fail(patch, campaign / "memory" / name)
        with pytest.raises(MergeError) as caught:
            merge_entries(campaign)

    assert hits
    assert caught.value.kind == "unfinished"
    assert files_under(caught.value.backup) == old
    assert (campaign / "memory" / "entities" / f"{MOON}.toml").read_bytes() == old[f"entities/{MOON}.toml"]
    partway, _ = reload(campaign)
    assert {f.text for e in partway.entities.values() for f in e.facts} >= texts
    assert set(references(partway)) <= set(partway.entities)

    merge_entries(campaign, now=LATER)

    assert reload(campaign) == uninterrupted


def test_a_later_session_that_uses_the_old_name_adds_to_the_kept_entry(tmp_path):
    campaign = on_disk(tmp_path)
    merge_entries(campaign)
    session = campaign / "sessions" / S4
    session.mkdir(parents=True)
    before = sorted(p.name for p in (campaign / "memory" / "entities").iterdir())

    result = ingest(SimpleNamespace(dir=campaign), session, {
        "session_summary": "He returned.",
        "entities": [{"name": "Moonshade Man", "kind": "person", "status": "missing"}],
        "facts": [{"about": "moonshade man", "text": "He left town."}],
        "links": [{"from": "  Moonshade   MAN ", "to": "Grak", "relation": "trusts"}],
        "hooks": [{"seed": "Where did he go?", "about": ["Moonshade Man"]}],
    }, party={"Quinn": "Dungeon Master", "Nolan": "Randy"})

    assert result.rejected == ()
    assert result.created == ()
    assert sorted(p.name for p in (campaign / "memory" / "entities").iterdir()) == before
    merged, _ = reload(campaign)
    kept = merged.entities[RANDY]
    assert kept.status == "missing"
    assert kept.facts[-1].text == "He left town."
    assert [(link.to, link.relation) for link in kept.links if link.relation == "trusts"] == [(GRAK, "trusts")]
    assert [h.about for h in merged.hooks if h.seed == "Where did he go?"] == [(RANDY,)]
    assert sorted(merged.entities) == sorted([RANDY, GRAK, MILL])
