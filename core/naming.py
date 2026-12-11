"""Voiceprint matching and speaker-table building."""
import numpy as np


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


def build_speakers(labels, centroids, turns, voiceprints, threshold):
    talk = {label: 0.0 for label in labels}
    for s, e, label in turns:
        talk[label] = talk.get(label, 0.0) + (e - s)
    matched = match_voiceprints(labels, centroids, voiceprints, threshold)
    speakers = {}
    for rank, label in enumerate(sorted(labels, key=lambda x: -talk[x]), start=1):
        name, sim = matched.get(label, ("", None))
        speakers[label] = {
            "name": name,
            "placeholder": f"Speaker {rank}",
            "talk_minutes": round(talk[label] / 60, 1),
            "sample_clip": f"speakers/{label}.flac",
            "matched_voiceprint": round(sim, 3) if sim is not None else None,
            "saved_voiceprint": False,
        }
    return speakers


def update_voiceprints(voiceprints, speakers, labels, centroids):
    """Fold each named speaker's centroid into voiceprints in place; returns the names saved."""
    saved = []
    for i, label in enumerate(labels):
        s = speakers.get(label)
        name = (s or {}).get("name", "").strip()
        if not name or name == "-" or s.get("saved_voiceprint") == name:
            continue
        c = unit_vector(centroids[i])
        if c is None:
            continue
        old = voiceprints.get(name)
        if old and len(old["embedding"]) == len(c):
            n = old["count"]
            emb = (np.asarray(old["embedding"]) * n + c) / (n + 1)
            voiceprints[name] = {"embedding": emb.tolist(), "count": n + 1}
        else:
            voiceprints[name] = {"embedding": c.tolist(), "count": 1}
        s["saved_voiceprint"] = name
        saved.append(name)
    return saved
