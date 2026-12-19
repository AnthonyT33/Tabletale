"""The campaign's one voice sample of the person who runs the game, and how it is matched to a found voice. No Qt."""
import hashlib
import json
import math
import os
import sys
from collections import namedtuple
from pathlib import Path

import numpy as np

from core.fileio import atomic_write_json
from core.importer import DecodeError
from core.naming import unit_vector
from core.session import TARGET_SR

MIN_SECONDS = 10
MAX_SECONDS = 60
SAMPLE_AUDIO = "voice_sample.flac"
SAMPLE_INFO = "voice_sample.json"
OUTCOMES = ("matched", "no_match", "no_speech", "unreadable", "failed")
UNREADABLE = "unreadable"

SampleResult = namedtuple("SampleResult", "person outcome label similarity")


class VoiceSampleError(Exception):
    """`kind` is unreadable, no_audio, too_short, bad_person or save_failed."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def clean_person(person):
    """The person with whitespace folded, or None when it is not text, empty or a dash."""
    if not isinstance(person, str):
        return None
    person = " ".join(person.split())
    return None if person in ("", "-") else person


def _decode(path, decoder):
    limit, heard, blocks = MAX_SECONDS * TARGET_SR, 0, []
    try:
        for block in decoder.blocks(path):
            blocks.append(block)
            heard += len(block)
            if heard >= limit:
                break
    except DecodeError as e:
        raise VoiceSampleError("unreadable") from e
    if heard == 0:
        raise VoiceSampleError("no_audio")
    audio = np.concatenate(blocks)[:limit]
    if len(audio) < MIN_SECONDS * TARGET_SR:
        raise VoiceSampleError("too_short")
    return audio


def save_voice_sample(campaign_dir, path, person, *, decoder, encoder):
    """Keep the first minute of `path` as the campaign's sample of `person`; the old sample stays on any failure."""
    person = clean_person(person)
    if person is None:
        raise VoiceSampleError("bad_person")
    audio = _decode(path, decoder)
    campaign = Path(campaign_dir)
    target = campaign / SAMPLE_AUDIO
    part = campaign / (SAMPLE_AUDIO + ".part")
    try:
        with open(part, "wb") as f:
            encoder.write(f, np.clip(audio, -1.0, 1.0))
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, target)
        atomic_write_json(campaign / SAMPLE_INFO,
                          {"person": person, "sha256": hashlib.sha256(target.read_bytes()).hexdigest()})
    except (OSError, RuntimeError) as e:
        raise VoiceSampleError("save_failed") from e
    finally:
        part.unlink(missing_ok=True)


def sample_status(campaign_dir):
    """None with no sample, "unreadable" when the pair is damaged, else the person. Reads only the JSON and the hash."""
    campaign = Path(campaign_dir)
    info_path, audio_path = campaign / SAMPLE_INFO, campaign / SAMPLE_AUDIO
    if not info_path.exists():
        return None
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
        person = clean_person(info.get("person"))
        sha = info.get("sha256")
        if person is None or not isinstance(sha, str) or sha != hashlib.sha256(audio_path.read_bytes()).hexdigest():
            return UNREADABLE
    except (OSError, ValueError, AttributeError):
        return UNREADABLE
    return person


def load_voice_sample(campaign_dir, read_audio):
    """None with no sample, "unreadable", or `(person, samples)` of a pair that matches and is 10 to 60 s long."""
    status = sample_status(campaign_dir)
    if status in (None, UNREADABLE):
        return status
    try:
        samples = np.asarray(read_audio(Path(campaign_dir) / SAMPLE_AUDIO), np.float32)
    except Exception:
        return UNREADABLE
    if samples.ndim != 1 or not MIN_SECONDS * TARGET_SR <= len(samples) <= MAX_SECONDS * TARGET_SR:
        return UNREADABLE
    return status, samples


def pick_voice(vector, labels, centroids, threshold):
    """`(label, similarity)` of the found voice closest to `vector`; the label is None below `threshold`.

    The first label wins a tie; a zero, non-finite or differently sized centroid is skipped.
    """
    unit = unit_vector(vector)
    best_label, best = None, None
    for label, centroid in zip(labels, centroids, strict=False):
        other = unit_vector(centroid)
        if unit is None or other is None or len(other) != len(unit):
            continue
        similarity = float(np.dot(unit.astype(np.float64), other.astype(np.float64)))
        if best is None or similarity > best:
            best_label, best = label, similarity
    if best is None:
        return None, None
    return (best_label if best >= threshold else None), round(best, 3)


def _record(person, outcome, label=None, similarity=None):
    return {"person": person, "outcome": outcome, "label": label, "similarity": similarity}


def sample_record(campaign_dir, read_audio, embed, labels, centroids, threshold, passthrough):
    """The `voice_sample` record of `work/diarization.json`, or None when the campaign has no sample.

    `embed(samples)` returns the sample's vector or None; any exception from it except those in `passthrough`
    is recorded as a failed outcome, with only its type name on stderr.
    """
    loaded = load_voice_sample(campaign_dir, read_audio)
    if loaded is None:
        return None
    if loaded == UNREADABLE:
        return _record(None, UNREADABLE)
    person, audio = loaded
    try:
        vector = embed(audio)
    except passthrough:
        raise
    except Exception as e:
        print(f"The DM's voice sample could not be embedded ({type(e).__name__}).", file=sys.stderr)
        return _record(person, "failed")
    if vector is None:
        return _record(person, "no_speech")
    label, similarity = pick_voice(vector, labels, centroids, threshold)
    return _record(person, "no_match" if label is None else "matched", label, similarity)


def named_voice(diarization):
    """`(label, person)` of the voice a run named from the sample, or None; `diarization` is the parsed file."""
    result = read_sample_result(diarization)
    return (result.label, result.person) if result is not None and result.outcome == "matched" else None


def _valid_record(rec, labels):
    if not isinstance(rec, dict) or rec.get("outcome") not in OUTCOMES:
        return False
    person, label, similarity, outcome = rec.get("person"), rec.get("label"), rec.get("similarity"), rec["outcome"]
    if person is not None and clean_person(person) is None:
        return False
    if person is None and outcome != UNREADABLE:
        return False
    if outcome == "matched":
        if not isinstance(label, str) or label not in labels:
            return False
    elif label is not None:
        return False
    if similarity is None:
        return True
    return isinstance(similarity, (int, float)) and not isinstance(similarity, bool) and math.isfinite(similarity)


def read_sample_result(source):
    """The session's `SampleResult`, or None when there is none or the record is malformed.

    `source` is the parsed `work/diarization.json` or the session folder holding it.
    """
    data = source
    if not isinstance(source, dict):
        try:
            data = json.loads((Path(source) / "work" / "diarization.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    if not isinstance(data, dict):
        return None
    labels = data.get("labels")
    rec = data.get("voice_sample")
    if not isinstance(labels, list) or not _valid_record(rec, labels):
        return None
    return SampleResult(rec.get("person"), rec["outcome"], rec.get("label"), rec.get("similarity"))
