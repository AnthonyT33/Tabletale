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

from common import (MANIFEST, ROOT, TARGET_SR as SR, atomic_write_json, atomic_write_text,
                    load_config, load_whisper)
from core import naming, timeline
from core.handoff import MIC, build_for_claude, build_transcript
from core.naming import update_voiceprints
from core.safe_globals import load_with_allowlist
from core.transcript import assign_words, group_words

VOICEPRINTS = ROOT / "voiceprints.json"
DIAR_MODEL = "pyannote/speaker-diarization-3.1"


# ---------------------------------------------------------------- audio

def assemble_track(session_dir, manifest, track):
    """Lay the chunk files out on one timeline; gaps (e.g. after a power cut) become silence."""
    import soundfile as sf

    def read_chunk(entry):
        return sf.read(session_dir / entry["file"], dtype="float32")[0]

    def on_unreadable(entry, error):
        print(f"  skipping unreadable {entry['file']}: {error}")

    return timeline.assemble_track(manifest, track, read_chunk, on_unreadable)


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

def _load_pipeline(token):
    """Load pyannote while keeping PyTorch's safe-loading check on.

    PyTorch 2.6+ only unpickles allow-listed types. pyannote 3.3 checkpoints contain a few of
    their own helper types, so we allow exactly those (and only from torch/pyannote).
    """
    import importlib

    import torch
    from pyannote.audio import Pipeline
    from pyannote.audio.core.task import Problem, Resolution, Specifications
    from torch.torch_version import TorchVersion

    def allow(module, name):
        torch.serialization.add_safe_globals([getattr(importlib.import_module(module), name)])

    torch.serialization.add_safe_globals([TorchVersion, Specifications, Problem, Resolution])
    return load_with_allowlist(lambda: Pipeline.from_pretrained(DIAR_MODEL, use_auth_token=token), allow)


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


# ---------------------------------------------------------------- naming

def load_voiceprints():
    if VOICEPRINTS.exists():
        with open(VOICEPRINTS, encoding="utf-8") as f:
            return json.load(f)
    return {}


def build_speakers(labels, centroids, turns, cfg):
    return naming.build_speakers(labels, centroids, turns, load_voiceprints(),
                                 cfg["final"].get("match_threshold", 0.55))


def save_voiceprints(speakers, labels, centroids):
    vps = load_voiceprints()
    saved = update_voiceprints(vps, speakers, labels, centroids)
    if saved:
        atomic_write_json(VOICEPRINTS, vps)
        print(f"  voiceprints saved/updated: {', '.join(sorted(set(saved)))}")


def write_sample_clips(session_dir, audio, turns, labels, seconds=12):
    import soundfile as sf
    out = session_dir / "speakers"
    out.mkdir(exist_ok=True)
    for label in labels:
        mine = [t for t in turns if t[2] == label]
        if not mine:
            continue
        s, e, _ = max(mine, key=lambda t: t[1] - t[0])
        clip = audio[int(s * SR):int(min(e, s + seconds) * SR)]
        sf.write(out / f"{label}.flac", clip, SR, subtype="PCM_16")


# ---------------------------------------------------------------- output

def render(session_dir, mic_utts, table_utts, speakers, my_name):
    rows, text = build_transcript(session_dir.name, mic_utts, table_utts, speakers, my_name)
    atomic_write_text(session_dir / "transcript.md", text)
    atomic_write_json(session_dir / "transcript.json", rows)
    return len(rows)


def write_for_claude(session_dir, cfg):
    """One file to give Claude: instructions + who plays whom + campaign notes + transcript."""
    notes = ROOT / "campaign_notes.md"
    text = build_for_claude((ROOT / "claude_prompt.md").read_text(encoding="utf-8"), cfg.get("party", {}),
                            notes.read_text(encoding="utf-8") if notes.exists() else None,
                            (session_dir / "transcript.md").read_text(encoding="utf-8"))
    out = session_dir / "for_claude.md"
    atomic_write_text(out, text)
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
    unnamed = [label for label, s in speakers.items() if not s["name"].strip()]
    if unnamed:
        print(f"{len(unnamed)} speaker(s) still unnamed. Listen to the clips in {session_dir / 'speakers'},")
        print(f"put names in {f_speakers.name}, then run:  python process.py \"{session_dir}\" --relabel")


if __name__ == "__main__":
    main()
