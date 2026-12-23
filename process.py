"""Build the final, speaker-labelled transcript for a recorded session.

    python process.py <session folder>             transcribe + identify speakers
    python process.py <session folder> --relabel   re-render after you edit speakers.json (fast, no GPU)
    python process.py <session folder> --redo      throw away cached results and start over

Heavy steps are cached in <session>/work/, so if this is interrupted, running it again picks up where it left off.
"""
import argparse
import sys
from pathlib import Path

from common import ROOT, load_config
from core.campaign import CampaignFileError, overlay_campaign
from core.processing import ProcessingError, Processor
from core.speaker_count import Requested, SpeakerRun

VOICEPRINTS = ROOT / "voiceprints.json"
PROMPT = ROOT / "summary_prompt.md"
NOTES = ROOT / "campaign_notes.md"


def make_engines():
    from core.engines import Engines
    return Engines()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session")
    ap.add_argument("--relabel", action="store_true", help="re-render using names from speakers.json")
    ap.add_argument("--redo", action="store_true", help="ignore cached results")
    args = ap.parse_args()
    cfg = load_config()
    session_dir = Path(args.session).resolve()
    try:
        cfg = overlay_campaign(cfg, session_dir.parent.parent)
    except CampaignFileError as e:
        sys.exit(str(e))
    labels = {"mic": "your mic", "game": "game audio"}
    state = {"loading": False}

    def on_stage(stage, status):
        if status == "started" and stage in labels and not state["loading"]:
            state["loading"] = True
            print(f"Loading Whisper {cfg['final']['model']}...")
        if status == "started" and stage == "speakers":
            print("Identifying speakers in the game audio...")

    def on_progress(stage, done, total):
        pct = 100 * done / total if total else 100
        print(f"\r  {labels[stage]}: {pct:5.1f}%", end="", flush=True)
        if (done, total) == (1, 1):
            print()

    def on_notice(kind, detail):
        if kind == "chunk_skipped":
            print(f"  skipping unreadable {detail[0]}: {detail[1]}")
        elif kind == "voiceprints_saved":
            print(f"  voiceprints saved/updated: {', '.join(detail)}")
        elif kind == "voices":
            from app.voice_count import voices_text  # only a fresh speaker stage needs the wording
            run = SpeakerRun(detail["found"], Requested(detail["min"], detail["max"], detail["source"]),
                             tuple(detail["notes"]))
            print(voices_text(run)[0], *(f"  {note}" for note in detail["notes"]), sep="\n", file=sys.stderr)

    proc = Processor(session_dir, cfg, engines=make_engines(), voiceprints_path=VOICEPRINTS,
                     prompt_path=PROMPT, notes_path=NOTES, on_stage=on_stage, on_progress=on_progress,
                     on_notice=on_notice)
    try:
        result = proc.run(relabel=args.relabel, redo=args.redo)
    except ProcessingError as e:
        sys.exit(str(e))
    print(f"\nDone: {result.transcript} ({result.lines} lines)")
    print(f"For AI: {result.handoff}")
    if result.unnamed:
        print(f"{len(result.unnamed)} speaker(s) still unnamed. Listen to the clips in {session_dir / 'speakers'},")
        print(f"put names in speakers.json, then run:  python process.py \"{session_dir}\" --relabel")


if __name__ == "__main__":
    main()
