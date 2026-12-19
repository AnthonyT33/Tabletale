"""A small local history of how long each processing stage took per second of audio, to estimate the next run."""
import json
import math
import statistics

from core.fileio import atomic_write_json

HISTORY_FILE = "processing_times.json"
KEEP_RUNS = 5
KEEP_DEVICES = 8
STAGE_TRACKS = {"mic": "mic", "game": "table", "speakers": "table", "render": "table"}


def _number(value, minimum=0):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= minimum)


def device_key(facts, assessment, model):
    """One string for this PC's device and model; a CPU run ignores any GPU and a GPU run ignores the core count."""
    if assessment.device == "cuda" and facts.gpu is not None:
        return f"cuda | {facts.gpu.name} | {assessment.compute_type} | {model}"
    return f"cpu | {facts.cpu_cores} cores | {assessment.compute_type} | {model}"


def track_seconds(manifest, track):
    """The summed `duration` of the track's chunks; entries without a valid duration are skipped."""
    try:
        chunks = manifest["chunks"][track]
        return float(sum(c["duration"] for c in chunks if isinstance(c, dict) and _number(c.get("duration"))))
    except (KeyError, TypeError):
        return 0.0


def _ratios(values):
    return [v for v in values if _number(v)][-KEEP_RUNS:] if isinstance(values, list) else []


def _clean(raw):
    devices = raw.get("devices") if isinstance(raw, dict) else None
    if not isinstance(devices, dict):
        return {}
    cleaned = {}
    for key, stages in devices.items():
        if isinstance(stages, dict):
            kept = {stage: _ratios(values) for stage, values in stages.items() if stage in STAGE_TRACKS}
            cleaned[key] = {stage: values for stage, values in kept.items() if values}
    return cleaned


def load_history(path):
    """The device mapping from the file, cleaned; `{}` when it is missing, unreadable or the wrong shape."""
    try:
        with open(path, encoding="utf-8") as f:
            return _clean(json.load(f))
    except (OSError, ValueError):
        return {}


def expected_seconds(history, key, manifest):
    """Expected seconds per stage: the median ratio times the track, or 0.0 for an empty track; unknown stages are absent."""
    ratios = history.get(key, {})
    out = {}
    for stage, track in STAGE_TRACKS.items():
        seconds = track_seconds(manifest, track)
        if seconds == 0:
            out[stage] = 0.0
        elif ratios.get(stage):
            out[stage] = statistics.median(ratios[stage]) * seconds
    return out


def record_run(path, key, manifest, durations):
    """Add one ratio per timed stage to the history at `path`; writes nothing when no valid ratio was added."""
    history = load_history(path)
    entry = history.pop(key, {})
    added = False
    for stage, seconds in durations.items():
        track = track_seconds(manifest, STAGE_TRACKS[stage]) if stage in STAGE_TRACKS else 0.0
        if _number(seconds) and track > 0:
            entry[stage] = [*entry.get(stage, []), seconds / track][-KEEP_RUNS:]
            added = True
    if not added:
        return
    history[key] = entry
    atomic_write_json(path, {"devices": dict(list(history.items())[-KEEP_DEVICES:])})
