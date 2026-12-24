"""Saving a dismissed suggestion to the list the audit reads."""
import json

import pytest
from memory_audit_helpers import S1, ZOE_PARTY, campaign, ids, zoe_and_grak
from storage_fakes import snapshot, symlink_or_skip

DISMISSED = ids("singleton", "person-grak")


def rejected_path(folder):
    return folder / "memory" / "audit_rejected.json"


@pytest.mark.parametrize("earlier", [
    pytest.param(None, id="no-file-yet"),
    pytest.param({"rejected": ["zzz-earlier"], "accepted": ["keep-me"]}, id="earlier-answers-and-another-key"),
])
def test_a_dismissal_is_saved_once_keeps_the_rest_of_the_file_and_hides_the_suggestion(tmp_path, earlier):
    from core.memory_audit import audit_memory
    from core.memory_audit_files import read_rejected, reject
    from core.memory_store import load_log, load_store
    folder = campaign(tmp_path, zoe_and_grak())
    if earlier:
        rejected_path(folder).write_text(json.dumps(earlier), encoding="utf-8")

    reject(folder, DISMISSED)
    reject(folder, DISMISSED)

    saved = json.loads(rejected_path(folder).read_text(encoding="utf-8"))
    old = earlier or {"rejected": []}
    assert sorted(saved["rejected"]) == sorted([*old["rejected"], DISMISSED])
    assert all(saved[key] == value for key, value in old.items() if key != "rejected")
    hidden, status = read_rejected(folder)
    audit = audit_memory(load_store(folder), load_log(folder), ZOE_PARTY, rejected=hidden)
    assert (status, audit.hidden) == ("ok", 1)
    assert DISMISSED not in [p.id for p in audit.proposals]
    assert len(audit.proposals) == 2


@pytest.mark.parametrize("form", [
    pytest.param(b"[]", id="not-an-object"),
    pytest.param(b'{"rejected": "x"}', id="rejected-not-a-list"),
    pytest.param(b'{"rejected": [1], "accepted": ["keep-me"]}', id="rejected-holds-a-number"),
    pytest.param(b'{"rejected": ["a"], "rejected": []}', id="duplicate-key"),
    pytest.param(b"\xff", id="not-utf-8"),
    pytest.param(f'{{"rejected": ["{S1}"'.encode(), id="cut-off"),
    pytest.param("folder", id="a-folder"),
    pytest.param("link", id="a-link-to-a-file-outside"),
])
def test_an_unreadable_list_of_earlier_answers_is_reported_and_never_overwritten(tmp_path, form):
    from core.memory_audit_files import reject
    from core.memory_store import CampaignMemoryError
    folder = campaign(tmp_path, zoe_and_grak())
    target = rejected_path(folder)
    if form == "folder":
        target.mkdir()
    elif form == "link":
        outside = tmp_path / "outside.json"
        outside.write_bytes(b'{"rejected": []}')
        symlink_or_skip(target, outside)
    else:
        target.write_bytes(form)
    before = snapshot(tmp_path)

    with pytest.raises(CampaignMemoryError) as caught:
        reject(folder, DISMISSED)

    assert caught.value.kind == "memory_file_unusable"
    assert caught.value.path.parent.resolve() / caught.value.path.name == target.parent.resolve() / target.name
    assert snapshot(tmp_path) == before
