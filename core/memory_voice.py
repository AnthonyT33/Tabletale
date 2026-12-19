"""Links a confirmed character voice to its person in the campaign memory."""
from dataclasses import replace
from pathlib import Path

from core.fileio import atomic_write_text
from core.memory_store import MEMORY_DIR, entity_toml, load_store
from core.voices import row_identity, voice_key


def link_character_voices(campaign_dir, speakers):
    """Set `voice` on each person a character row names; returns the sorted ids written."""
    keys = {}
    for row in speakers.values():
        ident = row_identity(row)
        entity_id = row.get("character_id") if ident else None
        if isinstance(entity_id, str) and entity_id:
            keys.setdefault(entity_id, {})[voice_key(*ident)] = ident[0]
    if not keys:
        return ()
    store = load_store(campaign_dir)
    written = []
    for entity_id in sorted(keys):
        entity = store.entities.get(entity_id)
        if entity is None or entity.kind != "person" or len(keys[entity_id]) != 1:
            continue
        (key, player), = keys[entity_id].items()
        if (entity.player and entity.player != player) or entity.voice == key:
            continue
        path = Path(campaign_dir) / MEMORY_DIR / "entities" / f"{entity_id}.toml"
        atomic_write_text(path, entity_toml(replace(entity, voice=key)))
        written.append(entity_id)
    return tuple(written)
