import json
from pathlib import Path

import pytest
from memory_audit_helpers import (RANDY_PARTY, S1, S2, ZOE_PARTY, campaign, ids, randy_entities, zoe_and_grak)
from memory_map_fakes import lg
from memory_select_fakes import break_memory
from storage_fakes import snapshot, symlink_or_skip

COULDNT_READ = "The list of rejected suggestions couldn't be read, so none are hidden."
ZOE_MISMATCH = "The campaign settings say Bea plays Zoë, but the campaign memory says Ann does."
ZOE_LINK = "Zoë links to person-gone, which is not in the campaign memory."
GRAK_SINGLETON = ("Grak appears in one note from one session and nothing links to it, "
                  "so it may be a misheard name.")
I1 = ids("party_mismatch", "person-zoe")
I2 = ids("dangling_link", "person-zoe", "person-gone", "fears", S1)
I3 = ids("singleton", "person-grak")


def memory(folder):
    return Path(folder) / "memory"


def read(path):
    return path.read_text(encoding="utf-8")


def zoe_campaign(tmp_path):
    return campaign(tmp_path, zoe_and_grak())


def audit_files_only(before, after):
    return {k: v for k, v in after.items() if k not in before}


def test_writing_the_audit_adds_only_the_two_audit_files_and_gives_the_same_bytes_every_time(tmp_path):
    from core.memory_audit import audit_memory
    from core.memory_audit_files import audit_json, audit_markdown, write_audit
    from core.memory_store import load_log, load_store
    folder = campaign(tmp_path, randy_entities(),
                      log=[lg(S2, created=("person-moonshade-man",)), lg(S1, created=("person-randy",))])
    (memory(folder) / "map.md").write_bytes(b"OLD MAP\n")
    before = snapshot(tmp_path)

    written = write_audit(folder, RANDY_PARTY)

    audit = audit_memory(load_store(folder), load_log(folder), RANDY_PARTY)
    after = snapshot(tmp_path)
    assert tuple(Path(p).resolve() for p in written) == (
        (memory(folder) / "audit.json").resolve(), (memory(folder) / "audit.md").resolve())
    assert set(audit_files_only(before, after)) == {"camp/memory/audit.json", "camp/memory/audit.md"}
    assert {k: v for k, v in after.items() if k in before} == before
    assert len(json.loads(read(memory(folder) / "audit.json"))["proposals"]) == 4
    assert read(memory(folder) / "audit.json") == audit_json(audit, "none")
    assert read(memory(folder) / "audit.md") == audit_markdown(audit, "none")
    assert write_audit(folder, RANDY_PARTY) == written
    assert snapshot(tmp_path) == after


def test_the_audit_files_for_a_small_campaign_are_exactly_the_text_a_person_reads(tmp_path):
    from core.memory_audit_files import write_audit
    folder = zoe_campaign(tmp_path)

    write_audit(folder, ZOE_PARTY)

    expected_md = "\n".join([
        "# Campaign memory check",
        "",
        "Made by the app from the files in this folder. It changes nothing: each line is a suggestion to review.",
        "Suggestions: 3. Likely: 2. Possible: 0. Unsure: 1. Hidden because you rejected them: 0.",
        "",
        "## Likely",
        "",
        f"- {ZOE_MISMATCH} ({I1})",
        f"- {ZOE_LINK} ({S1}, {I2})",
        "",
        "## Possible",
        "",
        "- (none)",
        "",
        "## Unsure",
        "",
        f"- {GRAK_SINGLETON} ({S2}, {I3})",
    ]) + "\n"

    def proposal(pid, kind, confidence, entity, missing, session, reason):
        return {"id": pid, "kind": kind, "confidence": confidence, "entities": [entity], "facts": [],
                "hooks": [], "missing": missing, "session": session, "reason": reason}

    expected_json = json.dumps({
        "format": 1, "rejected_file": "none", "hidden": 0,
        "proposals": [proposal(I1, "party_mismatch", "high", "person-zoe", [], "", ZOE_MISMATCH),
                      proposal(I2, "dangling_link", "high", "person-zoe", ["person-gone"], S1, ZOE_LINK),
                      proposal(I3, "singleton", "low", "person-grak", [], S2, GRAK_SINGLETON)],
    }, ensure_ascii=False, indent=2) + "\n"
    assert read(memory(folder) / "audit.md") == expected_md
    assert read(memory(folder) / "audit.json") == expected_json


def test_a_campaign_with_no_memory_folder_gets_no_audit_and_nothing_is_created(tmp_path):
    from core.memory_audit_files import write_audit
    folder = tmp_path / "camp"
    folder.mkdir()
    before = snapshot(tmp_path)

    assert write_audit(folder, ZOE_PARTY) is None
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("broken", ["entity-file", "log-file"])
def test_an_unusable_store_stops_the_audit_before_any_file_is_written(tmp_path, broken):
    from core.memory_audit_files import write_audit
    from core.memory_store import CampaignMemoryError
    folder = zoe_campaign(tmp_path)
    if broken == "entity-file":
        break_memory(folder)
    else:
        (memory(folder) / "log").mkdir()
        (memory(folder) / "log" / f"{S1}.toml").write_text("[", encoding="utf-8")
    (memory(folder) / "audit.json").write_bytes(b"old\n")
    (memory(folder) / "audit.md").write_bytes(b"old\n")
    before = snapshot(tmp_path)

    with pytest.raises(CampaignMemoryError):
        write_audit(folder, ZOE_PARTY)

    assert snapshot(tmp_path) == before


def place_rejected(folder, form, tmp_path):
    target = memory(folder) / "audit_rejected.json"
    if form == "directory":
        target.mkdir()
    elif form == "link":
        outside = tmp_path / "outside.json"
        outside.write_text(json.dumps({"rejected": [I3]}), encoding="utf-8")
        symlink_or_skip(target, outside)
    elif isinstance(form, bytes):
        target.write_bytes(form)
    else:
        target.write_text(form, encoding="utf-8")


UNREADABLE = [
    pytest.param("[]", id="not-an-object"),
    pytest.param('{"rejected": "x"}', id="rejected-not-a-list"),
    pytest.param('{"rejected": [1]}', id="rejected-holds-a-number"),
    pytest.param('{"rejected": [], "rejected": []}', id="duplicate-key"),
    pytest.param(b"\xff", id="not-utf-8"),
    pytest.param("{", id="not-json"),
    pytest.param("directory", id="a-folder"),
    pytest.param("link", id="a-link-to-a-file-outside"),
]


@pytest.mark.parametrize("form", UNREADABLE)
def test_an_unusable_rejected_list_hides_nothing_says_so_and_is_left_alone(tmp_path, form):
    from core.memory_audit_files import write_audit
    folder = zoe_campaign(tmp_path)
    place_rejected(folder, form, tmp_path)
    before = snapshot(tmp_path)

    write_audit(folder, ZOE_PARTY)

    added = audit_files_only(before, snapshot(tmp_path))
    assert set(added) == {"camp/memory/audit.json", "camp/memory/audit.md"}
    assert {k: v for k, v in snapshot(tmp_path).items() if k in before} == before
    data = json.loads(read(memory(folder) / "audit.json"))
    assert (data["rejected_file"], data["hidden"], len(data["proposals"])) == ("unreadable", 0, 3)
    assert COULDNT_READ in read(memory(folder) / "audit.md").split("\n")


def test_no_rejected_list_hides_nothing_and_leaves_out_the_unreadable_line(tmp_path):
    from core.memory_audit_files import write_audit
    folder = zoe_campaign(tmp_path)

    write_audit(folder, ZOE_PARTY)

    data = json.loads(read(memory(folder) / "audit.json"))
    assert (data["rejected_file"], data["hidden"], len(data["proposals"])) == ("none", 0, 3)
    assert COULDNT_READ not in read(memory(folder) / "audit.md")


def test_a_rejected_id_is_hidden_and_unknown_ids_are_never_echoed(tmp_path):
    from core.memory_audit_files import write_audit
    folder = zoe_campaign(tmp_path)
    rejected = memory(folder) / "audit_rejected.json"
    rejected.write_text(json.dumps({"rejected": [I3, "zzz-SENTINEL"], "accepted": []}), encoding="utf-8")
    before = snapshot(tmp_path)

    write_audit(folder, ZOE_PARTY)

    data = json.loads(read(memory(folder) / "audit.json"))
    assert (data["rejected_file"], data["hidden"]) == ("ok", 1)
    assert [p["id"] for p in data["proposals"]] == [I1, I2]
    assert I3 not in read(memory(folder) / "audit.md")
    assert "Hidden because you rejected them: 1." in read(memory(folder) / "audit.md")
    assert COULDNT_READ not in read(memory(folder) / "audit.md")
    for name in ("audit.json", "audit.md"):
        assert "SENTINEL" not in read(memory(folder) / name)
    assert snapshot(tmp_path)["camp/memory/audit_rejected.json"] == before["camp/memory/audit_rejected.json"]


@pytest.mark.parametrize("name", ["audit.md", "audit.md.tmp"])
def test_a_link_at_an_output_path_stops_the_audit_before_audit_json_is_written(tmp_path, name):
    from core.memory_audit_files import write_audit
    from core.memory_paths import MemoryPathError
    folder = zoe_campaign(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"PRECIOUS")
    symlink_or_skip(memory(folder) / name, victim)
    before = snapshot(tmp_path)

    with pytest.raises(MemoryPathError):
        write_audit(folder, ZOE_PARTY)

    assert victim.read_bytes() == b"PRECIOUS"
    assert not (memory(folder) / "audit.json").exists()
    assert snapshot(tmp_path) == before
