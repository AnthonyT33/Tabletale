"""Which saved session is later than another, and what the later ones said about each entry."""
import json
import re
from datetime import datetime
from pathlib import Path

from core.handoff_files import unix_newlines
from core.memory_names import record_targets
from core.memory_paste import parse_block, split_paste
from core.memory_store import MEMORY_DIR, load_log_entry
from core.session import SESSIONS_DIR, start_epoch

_FIELDS = ("status", "summary", "alignment")
_DATED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _place(campaign_dir, session):
    """The key sessions sort by, earliest first: a dated name, else the manifest's start time, else last of all."""
    if _DATED.match(session):
        return 0, session, session
    epoch = start_epoch(campaign_dir / SESSIONS_DIR / session)
    if epoch is not None:
        try:
            return 0, f"{datetime.fromtimestamp(epoch):%Y-%m-%d_%H%M}", session
        except (OverflowError, OSError, ValueError):
            pass
    return 1, "", session


def later_sessions(campaign_dir, session, saved):
    """The sessions in `saved` that are later than `session`."""
    campaign_dir = Path(campaign_dir)
    own = _place(campaign_dir, session)
    return frozenset(s for s in saved if s != session and _place(campaign_dir, s) > own)


def _records(path):
    """The entity records of a saved session's own text, or None when it can't be read."""
    try:
        block = split_paste(unix_newlines(path.read_bytes().decode("utf-8")))[1]
        return None if block is None else parse_block(block)["entities"]
    except (OSError, ValueError):
        return None


def _belongs_to(record, entities, plays):
    """The ids of the entries a record is about, matched as a save matches it."""
    record_id = record.get("id")
    if isinstance(record_id, str) and record_id in entities:
        return {record_id}
    name, aliases = record.get("name"), record.get("aliases")
    aliases = [a for a in aliases if isinstance(a, str)] if isinstance(aliases, list) else []
    return record_targets(entities, name if isinstance(name, str) else "", aliases, plays)


def said_by(campaign_dir, sessions, entities, plays):
    """The `(entry id, field)` pairs the saved `sessions` gave a status, summary or alignment for.

    A session whose own text can't be read counts as having given all three for every entry its log lists.
    A damaged log raises CampaignMemoryError.
    """
    memory = Path(campaign_dir) / MEMORY_DIR
    said = set()
    for session in sorted(sessions):
        log = load_log_entry(memory / "log" / f"{session}.toml")
        records = _records(memory / "pastes" / f"{session}.md")
        if records is None:
            said.update((i, field) for i in log.created + log.updated for field in _FIELDS)
            continue
        rejected = {record for section, _, record in log.rejected if section == "entities"}
        for record in records:
            if not isinstance(record, dict) or json.dumps(record, ensure_ascii=False, sort_keys=True) in rejected:
                continue
            given = [f for f in _FIELDS if isinstance(record.get(f), str) and record[f].strip()]
            if given:
                said.update((i, field) for i in _belongs_to(record, entities, plays) for field in given)
    return said
