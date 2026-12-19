"""Character-voice fixtures: voiceprint entries, speakers rows, a campaign memory store and a naming rig."""
import json
from pathlib import Path

import numpy as np
from naming_fakes import NamingRig, default_speakers
from processing_fakes import dump

from core.memory_store import Entity, entity_toml

S = "2026-12-01_1900"
GRIMBLE_VOICE = "Dave as Grimble"


def vp(embedding, count, sources=None, player=None, character=None):
    entry = {"embedding": list(embedding), "count": count}
    if sources is not None:
        entry["sources"] = sources
    if player is not None:
        entry["player"] = player
    if character is not None:
        entry["character"] = character
    return entry


def char_row(name, character=None, character_id=None, **rest):
    """A speakers row with no character keys unless they are given."""
    out = {"name": name, "placeholder": "Speaker 1", "talk_minutes": 0.1,
           "sample_clip": "speakers/x.flac", "matched_voiceprint": None, "saved_voiceprint": False}
    if character is not None:
        out["character"] = character
    if character_id is not None:
        out["character_id"] = character_id
    out.update(rest)
    return out


def eye(n=4):
    return np.eye(n, dtype=np.float32)


PEOPLE = [
    ("person-grimble", "Grimble", "npc", "", ""),
    ("person-thorin", "Thorin", "pc", "Dave", ""),
    ("person-mira", "Mira", "pc", "Ann", ""),
    ("person-zook", "Zook", "npc", "", "Ann as Zook"),
]


def write_mv(campaign_dir):
    """A campaign memory store: four people and a place under `<campaign>/memory/entities`."""
    folder = Path(campaign_dir) / "memory" / "entities"
    folder.mkdir(parents=True, exist_ok=True)
    entities = [Entity(id=i, kind="person", name=n, role=r, player=p, voice=v, first_seen=S)
                for i, n, r, p, v in PEOPLE]
    entities.append(Entity(id="place-thornwick", kind="place", name="Thornwick", first_seen=S))
    for entity in entities:
        (folder / f"{entity.id}.toml").write_bytes(entity_toml(entity).encode("utf-8"))
    return Path(campaign_dir)


def add_people(campaign_dir, *people):
    """More person entities `(id, name, role, player, voice)` beside the ones `write_mv` writes."""
    folder = Path(campaign_dir) / "memory" / "entities"
    folder.mkdir(parents=True, exist_ok=True)
    for i, n, r, p, v in people:
        entity = Entity(id=i, kind="person", name=n, role=r, player=p, voice=v, first_seen=S)
        (folder / f"{entity.id}.toml").write_bytes(entity_toml(entity).encode("utf-8"))


def mv_camp(tmp_path):
    return write_mv(Path(tmp_path) / "data" / "Camp")


def break_store(campaign_dir):
    path = Path(campaign_dir) / "memory" / "entities" / "x.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"[")
    return path


def voice_of(campaign_dir, entity_id):
    from core.memory_store import load_store
    return load_store(campaign_dir).entities[entity_id].voice


def entity_bytes(campaign_dir, entity_id):
    return (Path(campaign_dir) / "memory" / "entities" / f"{entity_id}.toml").read_bytes()


def grimble_row(**rest):
    return char_row("Dave", "Grimble", "person-grimble", **rest)


def character_rig(root, **kwargs):
    """The naming rig plus a Dave-as-Grimble voiceprint and a row that carries a character."""
    speakers = default_speakers()
    speakers["SPEAKER_01"].update(character="Grimble", character_id="person-grimble")
    speakers["SPEAKER_02"]["name"] = "Dave"
    rig = NamingRig(root, speakers=speakers, **kwargs)
    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    prints[GRIMBLE_VOICE] = vp([0, 0, 1, 0], 1, None, "Dave", "Grimble")
    dump(rig.voiceprints, prints)
    return rig


ABSENT = "<absent>"


def cc_rig(root, **kwargs):
    """`character_rig` with the memory store and two more people whose names sort around the others."""
    rig = character_rig(root, **kwargs)
    write_mv(rig.campaign)
    add_people(rig.campaign, ("person-a-yorick", "Yorick", "npc", "", ""),
               ("person-bram", "bram", "npc", "", ""))
    return rig


def written(rig, label):
    data = rig.speakers()[label]
    return (data["name"], data.get("character", ABSENT), data.get("character_id", ABSENT),
            data["matched_voiceprint"])


def vm_with_hints(rig, pairs):
    from app.naming_vm import NamingViewModel
    return NamingViewModel(rig.session, rig.campaign, on_saved=rig.saved.append, player=rig.player,
                           same_player=pairs)
