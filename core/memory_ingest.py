"""Applying one session's pasted memory block to the campaign's memory store."""
import json
from dataclasses import dataclass, replace
from pathlib import Path

from core.fileio import atomic_write_text
from core.handoff_files import unix_newlines
from core.memory_names import bare_name, borrowed_keys, plays_pairs, real_aliases
from core.memory_paste import parse_block, split_paste
from core.memory_store import (ALIGNED_KINDS, ALIGNMENTS, HOOK_STATUSES, KINDS, MEMORY_DIR, ROLES,
                               AlignmentChange, CampaignMemoryError, Entity, Fact, Hook, Link,
                               current_alignment, entity_toml, hooks_toml, load_store, log_toml, make_id,
                               name_key)


@dataclass(frozen=True)
class IngestResult:
    unchanged: bool
    created: tuple
    updated: tuple
    facts: tuple
    hooks: tuple
    rejected: tuple


_DEFAULTABLE = ("alignment", "role", "status")


class _Reject(Exception):
    """A record that can't be applied; `reason` goes into the log's rejected list."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _squash(text):
    return " ".join(text.split())


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


class _Applier:
    def __init__(self, store, session, party):
        self.session = session
        self.ents = dict(store.entities)
        self.hooks = list(store.hooks)
        self.party = {}
        for player, character in party.items():
            if name_key(character):
                self.party.setdefault(name_key(character), player)
        self.plays = plays_pairs(self.ents.values(), party)
        self.touched = {}
        self.created, self.facts, self.hook_ids, self.rejected = [], [], [], []
        self.position = 0

    def apply(self, block):
        handlers = (("entities", self._entity), ("facts", self._fact), ("links", self._link),
                    ("hooks", self._hook))
        for section, handle in handlers:
            for self.position, record in enumerate(block[section], 1):
                try:
                    if not isinstance(record, dict):
                        raise _Reject("invalid_record")
                    handle(record)
                except _Reject as e:
                    self.rejected.append((section, e.reason,
                                          json.dumps(record, ensure_ascii=False, sort_keys=True)))

    def _resolve(self, ref):
        if not isinstance(ref, str):
            return []
        found = [ref] if ref in self.ents else []
        key = name_key(bare_name(ref, self.plays))
        if key:
            found += [i for i, e in self.ents.items()
                      if i not in found and key in {name_key(n) for n in (e.name, *e.aliases)}]
        return found

    def _one(self, ref):
        found = self._resolve(ref)
        if len(found) > 1:
            raise _Reject("ambiguous_name")
        if not found:
            raise _Reject("unknown_entity")
        return found[0]

    def _put(self, entity):
        self.ents[entity.id] = entity
        self.touched[entity.id] = None

    def _entity(self, rec):
        rec = {k: v for k, v in rec.items() if k not in _DEFAULTABLE or not (v is None or v == "")}
        name, aliases = rec.get("name"), rec.get("aliases", [])
        record_id = rec["id"] if isinstance(rec.get("id"), str) else None
        if ("name" in rec and not isinstance(name, str)) or (record_id is None and not _is_text(name)):
            raise _Reject("invalid_record")
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise _Reject("invalid_record")
        for key, allowed in (("kind", KINDS), ("role", ROLES), ("alignment", ALIGNMENTS)):
            if key in rec and rec[key] not in allowed:
                raise _Reject("invalid_record")
        if any(key in rec and not isinstance(rec[key], str) for key in ("status", "summary")):
            raise _Reject("invalid_record")
        if record_id is not None:
            if record_id not in self.ents:
                raise _Reject("unknown_id")
            target = record_id
        raw_name = name or ""
        name = bare_name(raw_name, self.plays)
        if record_id is None:
            borrowed = borrowed_keys(name_key(name), aliases, self.plays)
        else:
            borrowed = borrowed_keys(name_key(self.ents[target].name), [raw_name, *aliases], self.plays)
        aliases = real_aliases(aliases, borrowed, self.plays)
        if record_id is None:
            found = {i for ref in (name, *aliases) for i in self._resolve(ref)}
            if len(found) > 1:
                raise _Reject("ambiguous_name")
            target = next(iter(found), None)
        old = self.ents.get(target)
        kind = rec.get("kind", old.kind if old else None)
        if old and kind != old.kind:
            raise _Reject("kind_mismatch")
        if kind is None:
            raise _Reject("missing_kind")
        if "alignment" in rec and kind not in ALIGNED_KINDS:
            raise _Reject("invalid_record")
        entity = old or Entity(make_id(kind, name, set(self.ents)), kind, _squash(name),
                               first_seen=self.session,
                               role=rec.get("role", "npc") if kind == "person" else "")
        offered = real_aliases([raw_name], borrowed, self.plays)
        entity = replace(entity, aliases=entity.aliases + self._new_aliases(entity, offered + aliases))
        for field in ("status", "summary"):
            if _squash(rec.get(field, "")):
                entity = replace(entity, **{field: _squash(rec[field])})
        if "alignment" in rec:
            entity = replace(entity, alignment=self._aligned(entity, rec["alignment"]))
        if kind == "person":
            for ref in (entity.name, *entity.aliases):
                if name_key(ref) in self.party:
                    entity = replace(entity, role="pc", player=self.party[name_key(ref)])
                    break
        if old is None:
            self.created.append(entity.id)
        self._put(entity)

    @staticmethod
    def _new_aliases(entity, names):
        seen = {name_key(entity.name), *(name_key(a) for a in entity.aliases)}
        added = []
        for alias in names:
            if name_key(alias) and name_key(alias) not in seen:
                seen.add(name_key(alias))
                added.append(_squash(alias))
        return tuple(added)

    def _aligned(self, entity, value):
        if current_alignment(entity, self.session) == value:
            return entity.alignment
        change = AlignmentChange(value, self.session)
        if any(a.session == self.session for a in entity.alignment):
            return tuple(change if a.session == self.session else a for a in entity.alignment)
        return entity.alignment + (change,)

    def _known_by(self, value):
        if isinstance(value, str) and value in ("dm", "party"):
            return value, ()
        if not isinstance(value, list) or not value:
            raise _Reject("invalid_record")
        characters = []
        for ref in value:
            try:
                found = self._one(ref)
            except _Reject as e:
                raise _Reject("unknown_character" if e.reason == "unknown_entity" else e.reason) from e
            if self.ents[found].kind != "person":
                raise _Reject("unknown_character")
            characters.append(found)
        return "characters", tuple(dict.fromkeys(characters))

    def _fact(self, rec):
        target = self._one(rec.get("about"))
        text, in_game, contradicts = rec.get("text"), rec.get("in_game", True), rec.get("contradicts", "")
        if not _is_text(text) or not isinstance(in_game, bool) or not isinstance(contradicts, str):
            raise _Reject("invalid_record")
        known_by, characters = self._known_by(rec.get("known_by", "dm"))
        fact_id = f"{self.session}-f{self.position}"
        entity = self.ents[target]
        if any(f.id != fact_id and name_key(f.text) == name_key(text) for f in entity.facts):
            raise _Reject("duplicate_fact")
        fact = Fact(fact_id, _squash(text), self.session, in_game, known_by, characters, contradicts)
        if any(f.id == fact_id for f in entity.facts):
            facts = tuple(fact if f.id == fact_id else f for f in entity.facts)
        else:
            facts = entity.facts + (fact,)
        self._put(replace(entity, facts=facts))
        self.facts.append(fact_id)

    def _link(self, rec):
        source, target = self._one(rec.get("from")), self._one(rec.get("to"))
        relation = rec.get("relation")
        if source == target or not _is_text(relation):
            raise _Reject("invalid_record")
        relation = _squash(relation)
        entity = self.ents[source]
        key = name_key(relation)
        if not any(link.to == target and name_key(link.relation) == key for link in entity.links):
            self._put(replace(entity, links=entity.links + (Link(target, relation, self.session),)))

    def _hook(self, rec):
        record_id, seed = rec.get("id"), rec.get("seed")
        if isinstance(record_id, str):
            index = next((i for i, h in enumerate(self.hooks) if h.id == record_id), None)
            if index is None:
                raise _Reject("unknown_id")
        else:
            if not _is_text(seed):
                raise _Reject("invalid_record")
            index = next((i for i, h in enumerate(self.hooks) if name_key(h.seed) == name_key(seed)), None)
        trigger, refs = rec.get("trigger", ""), rec.get("about", [])
        if ("status" in rec and rec["status"] not in HOOK_STATUSES) or not isinstance(trigger, str) \
                or not isinstance(refs, list):
            raise _Reject("invalid_record")
        about = tuple(dict.fromkeys(self._one(ref) for ref in refs))
        if index is None:
            hook = Hook(make_id("hook", seed, {h.id for h in self.hooks}), _squash(seed), trigger,
                        rec.get("status", "open"), about, self.session, self.session)
            self.hooks.append(hook)
        else:
            old = self.hooks[index]
            hook = replace(old, trigger=trigger or old.trigger, status=rec.get("status", old.status),
                           about=tuple(dict.fromkeys(old.about + about)), updated=self.session)
            self.hooks[index] = hook
        if hook.id not in self.hook_ids:
            self.hook_ids.append(hook.id)


def _put_file(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, text)


def ingest_paste(campaign_dir, session_dir, raw, party, now):
    """Apply one session's pasted memory block to the campaign's store; see `IngestResult`."""
    campaign_dir, session_dir = Path(campaign_dir), Path(session_dir)
    if session_dir.resolve().parent != campaign_dir.resolve() / "sessions":
        raise ValueError("the session folder isn't in this campaign's sessions folder")
    session = session_dir.name
    store = load_store(campaign_dir)
    text = unix_newlines(raw)
    memory = campaign_dir / MEMORY_DIR
    paste_path = memory / "pastes" / f"{session}.md"
    if session in store.saved_sessions:
        try:
            same = unix_newlines(paste_path.read_bytes().decode("utf-8")) == text
        except (OSError, ValueError):
            same = False
        if not same:
            raise CampaignMemoryError("memory_session_saved")
        return IngestResult(True, (), (), (), (), ())
    _notes, block_text = split_paste(text)
    if block_text is None:
        raise CampaignMemoryError("memory_block_missing")
    block = parse_block(block_text)
    work = _Applier(store, session, party)
    work.apply(block)
    created = tuple(work.created)
    updated = tuple(i for i in work.touched
                    if i not in created and entity_toml(work.ents[i]) != entity_toml(store.entities[i]))
    _put_file(paste_path, text)
    for entity_id in work.touched:
        if entity_id in created or entity_id in updated:
            _put_file(memory / "entities" / f"{entity_id}.toml", entity_toml(work.ents[entity_id]))
    if tuple(work.hooks) != store.hooks:
        _put_file(memory / "hooks.toml", hooks_toml(work.hooks))
    result = IngestResult(False, created, updated, tuple(work.facts), tuple(work.hook_ids),
                          tuple(work.rejected))
    _put_file(memory / "log" / f"{session}.toml",
              log_toml(session, now.isoformat(timespec="seconds"), block["in_world_date"],
                       block["session_summary"], result.created, result.updated, result.facts,
                       result.hooks, result.rejected))
    return result
