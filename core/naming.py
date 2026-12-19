"""Voiceprint matching and speaker-table building."""
import copy

import numpy as np

from core.voices import fold, row_identity, voice_identity, voice_key


def unit_vector(v):
    v = np.asarray(v, np.float32)
    n = np.linalg.norm(v)
    return v / n if n > 0 and np.all(np.isfinite(v)) else None


def match_voiceprints(labels, centroids, voiceprints, threshold):
    pairs = []
    for i, label in enumerate(labels):
        c = unit_vector(centroids[i])
        if c is None:
            continue
        for name, vp in voiceprints.items():
            v = unit_vector(vp["embedding"])
            if v is not None and len(v) == len(c):
                pairs.append((float(c @ v), label, name))
    matched, used = {}, set()
    for sim, label, name in sorted(pairs, reverse=True):
        if sim >= threshold and label not in matched and name not in used:
            matched[label] = (name, sim)
            used.add(name)
    return matched


def _match_besides_sample(labels, centroids, voiceprints, threshold, sample):
    """Voiceprint matches for every voice but the sample's, ignoring the person's own plain voiceprint."""
    sample_label, person = sample
    keep = [i for i, label in enumerate(labels) if label != sample_label]
    others = {name: vp for name, vp in voiceprints.items()
              if voice_identity(vp) is not None or fold(name).casefold() != fold(person).casefold()}
    return match_voiceprints([labels[i] for i in keep], [centroids[i] for i in keep], others, threshold)


def build_speakers(labels, centroids, turns, voiceprints, threshold, sample=None):
    """The speaker table; `sample` is `(label, person)` of a voice already named from the DM's voice sample."""
    talk = {label: 0.0 for label in labels}
    for s, e, label in turns:
        talk[label] = talk.get(label, 0.0) + (e - s)
    if sample is None:
        matched = match_voiceprints(labels, centroids, voiceprints, threshold)
    else:
        matched = _match_besides_sample(labels, centroids, voiceprints, threshold, sample)
        matched[sample[0]] = (sample[1], None)
    speakers = {}
    for rank, label in enumerate(sorted(labels, key=lambda x: -talk[x]), start=1):
        name, sim = matched.get(label, ("", None))
        from_voiceprint = bool(name) and (sample is None or label != sample[0])
        identity = voice_identity(voiceprints.get(name)) if from_voiceprint else None
        speakers[label] = {
            "name": identity[0] if identity else name,
            "placeholder": f"Speaker {rank}",
            "talk_minutes": round(talk[label] / 60, 1),
            "sample_clip": f"speakers/{label}.flac",
            "matched_voiceprint": round(sim, 3) if sim is not None else None,
            "saved_voiceprint": False,
        }
        if identity:
            speakers[label].update(character=identity[1], character_id="")
    return speakers


def _recorded_sources(entry):
    sources = entry.get("sources") if isinstance(entry, dict) else None
    return sources if isinstance(sources, list) else []


def _fold_voiceprints(voiceprints, speakers, labels, centroids, session):
    """Fold in place; returns `(key, identity)` per saved label, identity None for a plain voice."""
    saved = []
    for i, label in enumerate(labels):
        s = speakers.get(label)
        name = (s or {}).get("name", "").strip()
        if not name or name == "-":
            continue
        ident = row_identity(s)
        key = voice_key(*ident) if ident else name
        if s.get("saved_voiceprint") == key:
            continue
        old = voiceprints.get(key)
        if old is not None and voice_identity(old) != ident:
            continue
        source = f"{session}/{label}"
        if source in _recorded_sources(old):
            s["saved_voiceprint"] = key
            continue
        c = unit_vector(centroids[i])
        if c is None:
            continue
        if old and len(old["embedding"]) == len(c):
            n = old["count"]
            emb = (np.asarray(old["embedding"]) * n + c) / (n + 1)
            entry = {"embedding": emb.tolist(), "count": n + 1,
                     "sources": [*_recorded_sources(old), source]}
        else:
            entry = {"embedding": c.tolist(), "count": 1, "sources": [source]}
        if ident:
            entry.update(player=ident[0], character=ident[1])
        voiceprints[key] = entry
        s["saved_voiceprint"] = key
        saved.append((key, ident))
    return saved


def update_voiceprints(voiceprints, speakers, labels, centroids, *, session):
    """Fold each named speaker's centroid into voiceprints in place; returns the keys saved.

    A character row folds into its own entry, keyed "<player> as <character>", never into the
    player's. Each fold records `<session>/<label>` in the entry's `sources`, so a label already
    folded (a crash before speakers.json was written) is marked saved again instead of counted twice.
    An entry whose recorded identity differs from the row's is left alone.
    """
    return [key for key, _ in _fold_voiceprints(voiceprints, speakers, labels, centroids, session)]


def planned_voices(voiceprints, speakers, labels, centroids, *, session):
    """`(players, characters)` a relabel would fold, computed on copies: sorted player names and sorted (player, character) pairs."""
    saved = _fold_voiceprints(copy.deepcopy(voiceprints), copy.deepcopy(speakers), labels, centroids, session)
    return (sorted({key for key, ident in saved if ident is None}),
            sorted({ident for _, ident in saved if ident is not None}))


def planned_voiceprints(voiceprints, speakers, labels, centroids, *, session):
    """The sorted keys a relabel would fold, computed on copies."""
    players, characters = planned_voices(voiceprints, speakers, labels, centroids, session=session)
    return sorted({*players, *(voice_key(*c) for c in characters)})
