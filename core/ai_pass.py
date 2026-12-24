"""The local AI pass: one model call per transcript part, one for the recap, kept results for resuming, one ingest."""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from core.ai_chunks import CHUNK_SECONDS, OVERLAP_SECONDS, WINDOW_SECONDS, check_rows, plan_chunks, render_lines
from core.ai_engine import EngineError
from core.ai_prompt import CHUNK_SCHEMA, chunk_prompt, reduce_result
from core.ai_recap import session_recap
from core.fileio import atomic_write_json
from core.memory_ingest import ingest_paste
from core.memory_names import name_list, plays_pairs
from core.memory_paste import BEGIN_MARKER, END_MARKER, parse_block
from core.memory_select import select_memory
from core.memory_store import CampaignMemoryError, load_store

AI_DIR = ("work", "ai")
PROGRESS_FILE = "progress.json"
PROMPT_VERSION = 2
MEMORY_FACT_LIMIT = 2
MEMORY_ENTITY_BUDGET = 3000
MEMORY_HOOK_BUDGET = 1000
MEMORY_BACKGROUND_BUDGET = 3000
MEMORY_HAND_FACT_BUDGET = 2000
NAMES_CAP = 60

_PASS_MESSAGE = "This session's transcript couldn't be read for the local AI. Process the session again, then retry."


class PassError(Exception):
    """The pass can't start; `kind` is transcript_unreadable and `str(e)` a plain sentence."""

    def __init__(self, kind):
        super().__init__(_PASS_MESSAGE)
        self.kind = kind


@dataclass(frozen=True)
class PassResult:
    outcome: str
    chunk_count: int
    ok: int
    rejected: int
    engine_error: str | None
    ingest: object


def _fold(text):
    return " ".join(text.split())


def merged_paste(chunk_results, recap=None):
    """The one paste for all kept parts, in order; deterministic so a rerun can tell it is unchanged."""
    summaries = [_fold(r.get("session_summary", "")) for r in chunk_results]
    dates = [r.get("in_world_date", "") for r in chunk_results]
    merged = {"session_summary": recap if recap is not None else " ".join(s for s in summaries if s),
              "in_world_date": next((d for d in dates if d.strip()), "")}
    for key in ("entities", "facts", "links", "hooks", "unclear"):
        merged[key] = [record for r in chunk_results for record in r.get(key, [])]
    return f"{BEGIN_MARKER}\n{json.dumps(merged, ensure_ascii=False, sort_keys=True)}\n{END_MARKER}\n"


def _read_rows(session_dir):
    path = session_dir / "transcript.json"
    try:
        raw = path.read_bytes()
        rows = json.loads(raw.decode("utf-8"))
        check_rows(rows)
    except (OSError, ValueError) as e:
        raise PassError("transcript_unreadable") from e
    return raw, rows


def _fingerprint(raw, settings, party, game_master):
    meta = [PROMPT_VERSION, list(settings), [list(pair) for pair in party.items()], game_master]
    digest = hashlib.sha256(json.dumps(meta, ensure_ascii=False).encode("utf-8"))
    digest.update(b"\n")
    digest.update(raw)
    return digest.hexdigest()


def _is_int(value, expected):
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


def _load_chunk(path, fingerprint, index):
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(data, dict) and _is_int(data.get("version"), 1) and data.get("fingerprint") == fingerprint
            and _is_int(data.get("index"), index)):
        return None
    if not (_is_number(data.get("seconds")) and _is_number(data.get("prompt_tokens"))
            and _is_number(data.get("completion_tokens")) and isinstance(data.get("reason"), str)
            and _is_number(data.get("dropped"))):
        return None
    if data.get("status") == "ok" and _is_valid_result(data.get("result")):
        return data
    return data if data.get("status") == "rejected" else None


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_valid_result(result):
    return (isinstance(result, dict)
            and all(isinstance(result.get(k, []), list) for k in ("entities", "facts", "links", "hooks", "unclear"))
            and all(isinstance(result.get(k, ""), str) for k in ("session_summary", "in_world_date")))


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _names_so_far(records, before, plays):
    """`(name, aliases)` pairs from earlier kept parts, first seen first, one per name, at most NAMES_CAP."""
    proposals = []
    for index in sorted(i for i in records if i < before):
        rec = records[index]
        if rec["status"] != "ok":
            continue
        for item in rec["result"].get("entities", []):
            name = item.get("name") if isinstance(item, dict) else None
            if not isinstance(name, str) or not name.strip():
                continue
            aliases = item.get("aliases")
            aliases = [a for a in aliases if isinstance(a, str)] if isinstance(aliases, list) else []
            proposals.append((name, aliases))
    return name_list(proposals, plays)[:NAMES_CAP]


def _previous_summary(records, before):
    for index in sorted((i for i in records if i < before), reverse=True):
        if records[index]["status"] == "ok":
            return records[index]["result"].get("session_summary", "")
    return None


def _evaluate(completion):
    """`(status, reason, reduced result or None, dropped)` for one model reply."""
    try:
        parsed = parse_block(completion.text)
        unclear = json.loads(completion.text).get("unclear", [])
    except (CampaignMemoryError, ValueError):
        return "rejected", "truncated" if completion.finish_reason == "length" else "unreadable", None, 0
    reduced, dropped = reduce_result({**parsed, "unclear": unclear if isinstance(unclear, list) else []})
    return "ok", "", reduced, dropped


def _entry(chunk, rec, added=None):
    result = rec["result"] if rec and rec["status"] == "ok" else {}
    proposed = len(result.get("facts", []))
    return {"index": chunk.index, "first_line": chunk.first_line, "last_line": chunk.last_line,
            "status": rec["status"] if rec else "pending", "reason": rec["reason"] if rec else "",
            "seconds": rec["seconds"] if rec else 0, "prompt_tokens": rec["prompt_tokens"] if rec else 0,
            "completion_tokens": rec["completion_tokens"] if rec else 0, "facts_proposed": proposed,
            "entities_proposed": len(result.get("entities", [])), "dropped": rec["dropped"] if rec else 0,
            "facts_added": added, "facts_rejected": None if added is None else proposed - added}


def _fact_positions(ingest):
    return [int(fact_id.rsplit("-f", 1)[1]) for fact_id in ingest.facts]


class _Progress:
    def __init__(self, ai_dir, fingerprint, chunks, records):
        self.ai_dir, self.fingerprint, self.chunks, self.records = ai_dir, fingerprint, chunks, records
        self.recap = None

    def write(self, outcome, ingest=None):
        added = {}
        if ingest is not None:
            positions, offset = _fact_positions(ingest), 0
            for chunk in self.chunks:
                rec = self.records.get(chunk.index)
                if rec and rec["status"] == "ok":
                    size = len(rec["result"].get("facts", []))
                    added[chunk.index] = sum(1 for p in positions if offset < p <= offset + size)
                    offset += size
        counts = None if ingest is None else {
            "created": len(ingest.created), "updated": len(ingest.updated), "facts": len(ingest.facts),
            "hooks": len(ingest.hooks), "rejected": len(ingest.rejected)}
        self.ai_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.ai_dir / PROGRESS_FILE, {
            "version": 1, "fingerprint": self.fingerprint, "chunk_count": len(self.chunks), "outcome": outcome,
            "chunks": [_entry(c, self.records.get(c.index), added.get(c.index)) for c in self.chunks],
            "ingest": counts, "recap": self.recap})

    def write_chunk(self, chunk, rec):
        self.ai_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.ai_dir / f"chunk-{chunk.index:03d}.json", rec)


def _result(outcome, chunks, records, engine_error=None, ingest=None):
    statuses = [r["status"] for r in records.values()]
    return PassResult(outcome, len(chunks), statuses.count("ok"), statuses.count("rejected"), engine_error, ingest)


def run_chunk_pass(campaign_dir, session_dir, *, party, game_master, complete, now, should_cancel=None,
                   on_progress=None, chunk_seconds=CHUNK_SECONDS, overlap_seconds=OVERLAP_SECONDS,
                   window_seconds=WINDOW_SECONDS, before_ingest=None, before_recap=None):
    """Run the model over each transcript part, keep each result, then apply them all through `ingest_paste`.

    `before_recap()` runs just before the recap is asked for. `before_ingest()` runs just before the apply, for a
    session not saved yet; if it raises, nothing is applied.
    """
    campaign_dir, session_dir = Path(campaign_dir), Path(session_dir)
    if session_dir.resolve().parent != campaign_dir.resolve() / "sessions":
        raise ValueError("the session folder isn't in this campaign's sessions folder")
    raw, rows = _read_rows(session_dir)
    store = load_store(campaign_dir)
    settings = (chunk_seconds, overlap_seconds, window_seconds)
    chunks = plan_chunks(rows, chunk_seconds=chunk_seconds, overlap_seconds=overlap_seconds,
                         window_seconds=window_seconds)
    if not chunks:
        return PassResult("empty", 0, 0, 0, None, None)
    fingerprint = _fingerprint(raw, settings, party, game_master)
    ai_dir = session_dir.joinpath(*AI_DIR)
    records = {}
    for chunk in chunks:
        rec = _load_chunk(ai_dir / f"chunk-{chunk.index:03d}.json", fingerprint, chunk.index)
        if rec:
            records[chunk.index] = rec
    if session_dir.name in store.saved_sessions and len(records) != len(chunks):
        raise CampaignMemoryError("memory_session_saved")
    progress = _Progress(ai_dir, fingerprint, chunks, records)
    should_cancel = should_cancel or (lambda: False)
    for chunk in chunks:
        if chunk.index in records:
            continue
        if should_cancel():
            progress.write("cancelled")
            return _result("cancelled", chunks, records)
        memory = select_memory(store, render_lines(rows, chunk.first_line, chunk.last_line), None,
                               fact_limit=MEMORY_FACT_LIMIT, entity_budget=MEMORY_ENTITY_BUDGET,
                               hook_budget=MEMORY_HOOK_BUDGET, background_budget=MEMORY_BACKGROUND_BUDGET,
                               hand_fact_budget=MEMORY_HAND_FACT_BUDGET)
        system, user = chunk_prompt(rows, chunk, len(chunks), party=party, game_master=game_master,
                                    memory_text=memory, names_so_far=_names_so_far(records, chunk.index, plays_pairs(store.entities.values(), party)),
                                    previous_summary=_previous_summary(records, chunk.index))
        try:
            completion = complete(system, user, CHUNK_SCHEMA, should_cancel)
        except EngineError as e:
            outcome = "cancelled" if e.kind == "cancelled" else "engine_failed"
            progress.write(outcome)
            return _result(outcome, chunks, records, None if e.kind == "cancelled" else e.kind)
        status, reason, result, dropped = _evaluate(completion)
        rec = {"version": 1, "fingerprint": fingerprint, "index": chunk.index, "first_line": chunk.first_line,
               "last_line": chunk.last_line, "context_first": chunk.context_first, "status": status,
               "reason": reason, "seconds": completion.seconds, "prompt_tokens": _count(completion.prompt_tokens),
               "completion_tokens": _count(completion.completion_tokens), "dropped": dropped, "result": result}
        progress.write_chunk(chunk, rec)
        records[chunk.index] = rec
        progress.write("running")
        if on_progress:
            on_progress(chunk.index, len(chunks), status)
    usable = [(c.index, records[c.index]["result"]) for c in chunks if records[c.index]["status"] == "ok"]
    kept = [result for _, result in usable]
    if not kept:
        progress.write("nothing_usable")
        return _result("nothing_usable", chunks, records)
    saved = session_dir.name in store.saved_sessions
    summaries = [(index, _fold(result.get("session_summary", ""))) for index, result in usable]
    summaries = [(index, summary) for index, summary in summaries if summary]
    recap = None
    if len(summaries) > 1:
        try:
            recap, progress.recap = session_recap(summaries, ai_dir, complete=None if saved else complete,
                                                  should_cancel=should_cancel, before_recap=before_recap)
        except EngineError:
            progress.write("cancelled")
            return _result("cancelled", chunks, records)
    if before_ingest is not None and not saved:
        before_ingest()
    ingest = ingest_paste(campaign_dir, session_dir, merged_paste(kept, recap), party, now)
    if not ingest.unchanged:
        progress.write("done", ingest)
    return _result("done", chunks, records, ingest=ingest)
