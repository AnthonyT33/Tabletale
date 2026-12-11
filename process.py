"""Build the final, speaker-labelled transcript for a recorded session.

    python process.py <session folder>             transcribe + identify speakers
    python process.py <session folder> --relabel   re-render after you edit speakers.json (fast, no GPU)
    python process.py <session folder> --redo      throw away cached results and start over

Heavy steps are cached in <session>/work/, so if this is interrupted, running it again picks up where it left off.
"""
import argparse
import gc
import json
import os
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

from common import (MANIFEST, ROOT, TARGET_SR as SR, atomic_write_json, atomic_write_text,
                    fmt_ts, load_config, load_whisper)

TRACKS = ("mic", "table")
MIC = "__mic__"
VOICEPRINTS = ROOT / "voiceprints.json"
DIAR_MODEL = "pyannote/speaker-diarization-3.1"


# ---------------------------------------------------------------- audio

def assemble_track(session_dir, manifest, track):
    """Lay the chunk files out on one timeline; gaps (e.g. after a power cut) become silence."""
    every = [c for t in TRACKS for c in manifest["chunks"][t]]
    if not every:
        return np.zeros(0, np.float32)
    end = max(c["start"] + c["duration"] for c in every)
    audio = np.zeros(int(end * SR) + 1, np.float32)
    for c in manifest["chunks"][track]:
        path = session_dir / c["file"]
        try:
            data, sr = sf.read(path, dtype="float32")
        except Exception as e:
            print(f"  skipping unreadable {c['file']}: {e}")
            continue
        if data.ndim > 1:
            data = data.mean(axis=1)
        i = int(round(c["start"] * SR))
        n = min(len(data), len(audio) - i)
        if n > 0:
            audio[i:i + n] = data[:n]
    return audio


# ---------------------------------------------------------------- transcription

def _progress(label, t, total):
    pct = 100 * t / total if total else 100
    print(f"\r  {label}: {pct:5.1f}%", end="", flush=True)


def transcribe(model, audio, fcfg, label, words):
    segments, info = model.transcribe(
        audio, language=fcfg.get("language") or None, beam_size=fcfg.get("beam_size", 5),
        vad_filter=True, condition_on_previous_text=False, word_timestamps=words,
        initial_prompt=fcfg.get("initial_prompt") or None)
    out = []
    for s in segments:
        _progress(label, s.end, info.duration)
        if words:
            out.extend({"start": w.start, "end": w.end, "word": w.word} for w in (s.words or []))
        elif s.text.strip():
            out.append({"start": s.start, "end": s.end, "speaker": MIC, "text": s.text.strip()})
    _progress(label, 1, 1)
    print()
    return out


# ---------------------------------------------------------------- diarization

TRUSTED_PREFIXES = ("torch.", "pyannote.")


def _load_pipeline(token):
    """Load pyannote while keeping PyTorch's safe-loading check on.

    PyTorch 2.6+ only unpickles allow-listed types. pyannote 3.3 checkpoints contain a few of
    their own helper types, so we allow exactly those (and only from torch/pyannote).
    """
    import importlib
    import pickle
    import re

    import torch
    from pyannote.audio import Pipeline
    from pyannote.audio.core.task import Problem, Resolution, Specifications
    from torch.torch_version import TorchVersion

    torch.serialization.add_safe_globals([TorchVersion, Specifications, Problem, Resolution])
    for _ in range(10):
        try:
            return Pipeline.from_pretrained(DIAR_MODEL, use_auth_token=token)
        except pickle.UnpicklingError as e:
            m = re.search(r"GLOBAL ([\w.]+)", str(e))
            if not m or not m.group(1).startswith(TRUSTED_PREFIXES):
                raise
            module, _, name = m.group(1).rpartition(".")
            torch.serialization.add_safe_globals([getattr(importlib.import_module(module), name)])
    raise RuntimeError("Couldn't load the speaker-ID model checkpoints.")


def diarize(audio, cfg):
    import torch
    from pyannote.audio.pipelines.utils.hook import ProgressHook

    token = cfg["final"].get("hf_token") or os.environ.get("HF_TOKEN")
    if not token:
        sys.exit("Speaker identification needs a Hugging Face token. See README, step 4.")
    pipe = _load_pipeline(token)
    if pipe is None:
        sys.exit(f"Couldn't download {DIAR_MODEL}. Check the token and that you accepted the model terms (README, step 4).")
    if cfg["final"]["device"] == "cuda" and torch.cuda.is_available():
        pipe.to(torch.device("cuda"))
    kwargs = {}
    n = int(cfg["final"].get("num_table_speakers", 0) or 0)
    if n > 0:
        kwargs["num_speakers"] = n
    with ProgressHook() as hook:
        diar, centroids = pipe({"waveform": torch.from_numpy(audio)[None], "sample_rate": SR},
                               hook=hook, return_embeddings=True, **kwargs)
    turns = [[round(seg.start, 3), round(seg.end, 3), label] for seg, _, label in diar.itertracks(yield_label=True)]
    labels = list(diar.labels())
    if centroids is None:
        centroids = np.zeros((len(labels), 1), np.float32)
    return turns, labels, np.asarray(centroids, dtype=np.float32)


def assign_words(words, turns, frame=0.05):
    """Give each word the speaker who was talking during it (shorter turns win where they overlap)."""
    if not turns:
        return [None] * len(words)
    labels = sorted({t[2] for t in turns})
    idx = {l: i for i, l in enumerate(labels)}
    grid = np.full(int(max(t[1] for t in turns) / frame) + 2, -1, np.int32)
    for s, e, l in sorted(turns, key=lambda t: t[1] - t[0], reverse=True):
        grid[int(s / frame):int(e / frame) + 1] = idx[l]
    labelled = np.flatnonzero(grid >= 0)
    out = []
    for w in words:
        a = int(w["start"] / frame)
        b = max(a + 1, int(w["end"] / frame) + 1)
        hit = grid[a:b]
        hit = hit[hit >= 0]
        if len(hit):
            out.append(labels[np.bincount(hit).argmax()])
            continue
        mid = (a + b) // 2
        j = np.searchsorted(labelled, mid)
        near = [labelled[k] for k in (j - 1, j) if 0 <= k < len(labelled)]
        best = min(near, key=lambda f: abs(f - mid)) if near else None
        out.append(labels[grid[best]] if best is not None and abs(best - mid) * frame <= 1.0 else None)
    prev = None
    for i, l in enumerate(out):  # words in a gap inherit the previous speaker
        if l is None:
            out[i] = prev
        else:
            prev = l
    return out


def group_words(words, speakers, gap=2.0):
    utts = []
    for w, s in zip(words, speakers):
        s = s or "UNKNOWN"
        if utts and utts[-1]["speaker"] == s and w["start"] - utts[-1]["end"] <= gap:
            utts[-1]["text"] += w["word"]
            utts[-1]["end"] = w["end"]
        else:
            utts.append({"start": w["start"], "end": w["end"], "speaker": s, "text": w["word"]})
    for u in utts:
        u["text"] = u["text"].strip()
    return [u for u in utts if u["text"]]


# ---------------------------------------------------------------- naming

def _unit(v):
    v = np.asarray(v, np.float32)
    n = np.linalg.norm(v)
    return v / n if n > 0 and np.all(np.isfinite(v)) else None


def load_voiceprints():
    if VOICEPRINTS.exists():
        with open(VOICEPRINTS, encoding="utf-8") as f:
            return json.load(f)
    return {}


def match_voiceprints(labels, centroids, voiceprints, threshold):
    pairs = []
    for i, label in enumerate(labels):
        c = _unit(centroids[i])
        if c is None:
            continue
        for name, vp in voiceprints.items():
            v = _unit(vp["embedding"])
            if v is not None and len(v) == len(c):
                pairs.append((float(c @ v), label, name))
    matched, used = {}, set()
    for sim, label, name in sorted(pairs, reverse=True):
        if sim >= threshold and label not in matched and name not in used:
            matched[label] = (name, sim)
            used.add(name)
    return matched


def build_speakers(labels, centroids, turns, cfg):
    talk = {l: 0.0 for l in labels}
    for s, e, l in turns:
        talk[l] = talk.get(l, 0.0) + (e - s)
    matched = match_voiceprints(labels, centroids, load_voiceprints(), cfg["final"].get("match_threshold", 0.55))
    speakers = {}
    for rank, l in enumerate(sorted(labels, key=lambda x: -talk[x]), start=1):
        name, sim = matched.get(l, ("", None))
        speakers[l] = {
            "name": name,
            "placeholder": f"Speaker {rank}",
            "talk_minutes": round(talk[l] / 60, 1),
            "sample_clip": f"speakers/{l}.flac",
            "matched_voiceprint": round(sim, 3) if sim is not None else None,
            "saved_voiceprint": False,
        }
    return speakers


def save_voiceprints(speakers, labels, centroids):
    vps = load_voiceprints()
    saved = []
    for i, l in enumerate(labels):
        s = speakers.get(l)
        name = (s or {}).get("name", "").strip()
        if not name or name == "-" or s.get("saved_voiceprint") == name:
            continue
        c = _unit(centroids[i])
        if c is None:
            continue
        old = vps.get(name)
        if old and len(old["embedding"]) == len(c):
            n = old["count"]
            emb = (np.asarray(old["embedding"]) * n + c) / (n + 1)
            vps[name] = {"embedding": emb.tolist(), "count": n + 1}
        else:
            vps[name] = {"embedding": c.tolist(), "count": 1}
        s["saved_voiceprint"] = name
        saved.append(name)
    if saved:
        atomic_write_json(VOICEPRINTS, vps)
        print(f"  voiceprints saved/updated: {', '.join(sorted(set(saved)))}")


def write_sample_clips(session_dir, audio, turns, labels, seconds=12):
    out = session_dir / "speakers"
    out.mkdir(exist_ok=True)
    for l in labels:
        mine = [t for t in turns if t[2] == l]
        if not mine:
            continue
        s, e, _ = max(mine, key=lambda t: t[1] - t[0])
        clip = audio[int(s * SR):int(min(e, s + seconds) * SR)]
        sf.write(out / f"{l}.flac", clip, SR, subtype="PCM_16")


# ---------------------------------------------------------------- output

def render(session_dir, mic_utts, table_utts, speakers, my_name):
    def who(u):
        if u["speaker"] == MIC:
            return my_name
        s = speakers.get(u["speaker"])
        if not s:
            return "Unknown"
        return s["name"].strip() or s["placeholder"]

    lines, rows = [], []
    for u in sorted(mic_utts + table_utts, key=lambda u: u["start"]):
        name = who(u)
        if name == "-":
            continue
        if rows and rows[-1]["speaker"] == name and u["start"] - rows[-1]["end"] <= 2.0:
            rows[-1]["text"] += " " + u["text"]
            rows[-1]["end"] = u["end"]
        else:
            rows.append({"start": round(u["start"], 2), "end": round(u["end"], 2), "speaker": name, "text": u["text"]})

    cast = [my_name] + sorted({(s["name"].strip() or s["placeholder"]) for s in speakers.values() if s["name"].strip() != "-"})
    lines = [f"# Session transcript: {session_dir.name}", "", f"Speakers: {', '.join(cast)}", ""]
    lines += [f"[{fmt_ts(r['start'])}] **{r['speaker']}:** {r['text']}" for r in rows]
    atomic_write_text(session_dir / "transcript.md", "\n".join(lines) + "\n")
    atomic_write_json(session_dir / "transcript.json", rows)
    return len(rows)


def write_for_claude(session_dir, cfg):
    """One file to give Claude: instructions + who plays whom + campaign notes + transcript."""
    parts = [(ROOT / "claude_prompt.md").read_text(encoding="utf-8").strip(), "", "# 1. Who plays whom", ""]
    party = cfg.get("party", {})
    parts += [f"- {player}: {pc}" for player, pc in party.items()] or ["(not filled in; work it out from the transcript)"]
    notes = ROOT / "campaign_notes.md"
    parts += ["", "# 2. Campaign notes so far", ""]
    parts.append(notes.read_text(encoding="utf-8").strip() if notes.exists() and notes.read_text(encoding="utf-8").strip()
                 else "(none yet: this is the first recorded session)")
    parts += ["", "# 3. Transcript", "", (session_dir / "transcript.md").read_text(encoding="utf-8")]
    out = session_dir / "for_claude.md"
    atomic_write_text(out, "\n".join(parts))
    return out


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session")
    ap.add_argument("--relabel", action="store_true", help="re-render using names from speakers.json")
    ap.add_argument("--redo", action="store_true", help="ignore cached results")
    args = ap.parse_args()

    cfg = load_config()
    session_dir = Path(args.session).resolve()
    with open(session_dir / MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)
    work = session_dir / "work"
    work.mkdir(exist_ok=True)
    f_mic, f_words = work / "mic_segments.json", work / "table_words.json"
    f_diar, f_emb = work / "diarization.json", work / "embeddings.npy"
    f_speakers = session_dir / "speakers.json"

    if args.relabel and not (f_diar.exists() and f_speakers.exists()):
        sys.exit("Nothing to relabel yet. Run process.py on the session first.")

    if not args.relabel:
        if args.redo:
            for f in (f_mic, f_words, f_diar, f_emb, f_speakers):
                f.unlink(missing_ok=True)
        fcfg = cfg["final"]
        table_audio = None
        if not (f_mic.exists() and f_words.exists()):
            print(f"Loading Whisper {fcfg['model']}...")
            model = load_whisper(fcfg["model"], fcfg["device"], fcfg["compute_type"])
            if not f_mic.exists():
                audio = assemble_track(session_dir, manifest, "mic")
                atomic_write_json(f_mic, transcribe(model, audio, fcfg, "your mic", words=False))
                del audio
            if not f_words.exists():
                table_audio = assemble_track(session_dir, manifest, "table")
                atomic_write_json(f_words, transcribe(model, table_audio, fcfg, "game audio", words=True))
            del model
            gc.collect()
            try:
                import torch
                torch.cuda.empty_cache()
            except Exception:
                pass
        if not f_diar.exists():
            print("Identifying speakers in the game audio...")
            if table_audio is None:
                table_audio = assemble_track(session_dir, manifest, "table")
            turns, labels, centroids = diarize(table_audio, cfg)
            np.save(f_emb, centroids)
            atomic_write_json(f_diar, {"turns": turns, "labels": labels})
            write_sample_clips(session_dir, table_audio, turns, labels)
            f_speakers.unlink(missing_ok=True)  # old names refer to old labels
        del table_audio

    with open(f_mic, encoding="utf-8") as f:
        mic_utts = json.load(f)
    with open(f_words, encoding="utf-8") as f:
        words = json.load(f)
    with open(f_diar, encoding="utf-8") as f:
        diar = json.load(f)
    centroids = np.load(f_emb)
    turns, labels = diar["turns"], diar["labels"]

    if f_speakers.exists():
        with open(f_speakers, encoding="utf-8") as f:
            speakers = json.load(f)
    else:
        speakers = build_speakers(labels, centroids, turns, cfg)

    if args.relabel:
        save_voiceprints(speakers, labels, centroids)
    atomic_write_json(f_speakers, speakers)

    table_utts = group_words(words, assign_words(words, turns))
    n = render(session_dir, mic_utts, table_utts, speakers, cfg["session"]["my_name"])

    handoff = write_for_claude(session_dir, cfg)

    print(f"\nDone: {session_dir / 'transcript.md'} ({n} lines)")
    print(f"For Claude: {handoff}")
    unnamed = [l for l, s in speakers.items() if not s["name"].strip()]
    if unnamed:
        print(f"{len(unnamed)} speaker(s) still unnamed. Listen to the clips in {session_dir / 'speakers'},")
        print(f"put names in {f_speakers.name}, then run:  python process.py \"{session_dir}\" --relabel")


if __name__ == "__main__":
    main()
