"""The audit's files: `audit.json` and `audit.md` written from the store, and the rejected-suggestions list."""
import json
from pathlib import Path

from core.memory_audit import CONFIDENCES, audit_memory, fold
from core.memory_paths import MemoryPathError, memory_path, write_memory_text
from core.memory_store import MEMORY_DIR, CampaignMemoryError, load_log, load_store

AUDIT_JSON = "audit.json"
AUDIT_MD = "audit.md"
REJECTED_FILE = "audit_rejected.json"
FORMAT = 1
_TITLES = ("Likely", "Possible", "Unsure")
_INTRO = "Made by the app from the files in this folder. It changes nothing: each line is a suggestion to review."
_UNREADABLE = "The list of rejected suggestions couldn't be read, so none are hidden."


def _no_duplicate_keys(pairs):
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def _read_answers(campaign_dir):
    """`(data, status)` from `audit_rejected.json`; `data` is the whole object, with a "rejected" list."""
    unreadable = None, "unreadable"
    try:
        path = memory_path(campaign_dir, REJECTED_FILE)
    except MemoryPathError:
        return unreadable
    if not path.exists():
        return {"rejected": []}, "none"
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"), object_pairs_hook=_no_duplicate_keys)
    except (OSError, ValueError, RecursionError):
        return unreadable
    rejected = data.get("rejected") if isinstance(data, dict) else None
    if not isinstance(rejected, list) or not all(isinstance(i, str) for i in rejected):
        return unreadable
    return data, "ok"


def read_rejected(campaign_dir):
    """`(ids, status)` from `audit_rejected.json`; status is "none", "ok" or "unreadable". Never writes or raises."""
    data, status = _read_answers(campaign_dir)
    return frozenset(data["rejected"] if data else ()), status


def reject(campaign_dir, proposal_id):
    """Add one id to `audit_rejected.json`, keeping everything else in it.

    An unreadable file raises CampaignMemoryError and is left alone, so earlier answers are never wiped.
    """
    data, status = _read_answers(campaign_dir)
    if status == "unreadable":
        raise CampaignMemoryError("memory_file_unusable", Path(campaign_dir) / MEMORY_DIR / REJECTED_FILE)
    if proposal_id in data["rejected"]:
        return
    data["rejected"].append(proposal_id)
    write_memory_text(campaign_dir, REJECTED_FILE, json.dumps(data, indent=2) + "\n")


def audit_json(audit, rejected_status):
    proposals = [{"id": p.id, "kind": p.kind, "confidence": p.confidence, "entities": list(p.entities),
                  "facts": [list(pair) for pair in p.facts], "hooks": list(p.hooks), "missing": list(p.missing),
                  "session": p.session, "reason": p.reason} for p in audit.proposals]
    data = {"format": FORMAT, "rejected_file": rejected_status, "hidden": audit.hidden, "proposals": proposals}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _line(proposal):
    session = fold(proposal.session)
    return f"- {proposal.reason} ({session + ', ' if session else ''}{proposal.id})"


def audit_markdown(audit, rejected_status):
    counts = [sum(p.confidence == c for p in audit.proposals) for c in CONFIDENCES]
    lines = ["# Campaign memory check", "", _INTRO,
             f"Suggestions: {len(audit.proposals)}. Likely: {counts[0]}. Possible: {counts[1]}. "
             f"Unsure: {counts[2]}. Hidden because you rejected them: {audit.hidden}."]
    if rejected_status == "unreadable":
        lines.append(_UNREADABLE)
    for confidence, title in zip(CONFIDENCES, _TITLES):
        rows = [_line(p) for p in audit.proposals if p.confidence == confidence]
        lines += ["", f"## {title}", "", *(rows or ["- (none)"])]
    return "\n".join(lines) + "\n"


def write_audit(campaign_dir, party):
    """Write `audit.json` then `audit.md` into the campaign's `memory/`; None when it has no `memory/` folder."""
    if not (Path(campaign_dir) / MEMORY_DIR).exists():
        return None
    store, log = load_store(campaign_dir), load_log(campaign_dir)
    rejected, status = read_rejected(campaign_dir)
    audit = audit_memory(store, log, party, rejected=rejected)
    for name in (AUDIT_JSON, AUDIT_MD):
        memory_path(campaign_dir, name)
        memory_path(campaign_dir, name + ".tmp")
    return (write_memory_text(campaign_dir, AUDIT_JSON, audit_json(audit, status)),
            write_memory_text(campaign_dir, AUDIT_MD, audit_markdown(audit, status)))
