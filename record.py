"""Record a Roll20 session: your mic and the game audio (WASAPI loopback) as two crash-safe tracks.

    python record.py                     start a new session
    python record.py --resume <folder>   continue a session after a crash or power cut
    python record.py --list-devices      show audio devices
    python record.py --no-live           record only, skip the live transcript

Stop with Ctrl+C.
"""
import argparse
import datetime
import sys
import threading
import time
from pathlib import Path

from common import MANIFEST, ROOT, load_config
from core.recorder import FlacEncoder, TrackWriter
from core.session import TRACKS, Manifest


# ---------------------------------------------------------------- devices

def find_devices(p, pyaudio, cfg):
    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)

    def all_devices():
        return [p.get_device_info_by_index(i) for i in range(p.get_device_count())]

    devs = [d for d in all_devices() if d["hostApi"] == wasapi["index"]]

    want_mic = cfg["audio"].get("mic_device", "").lower()
    if want_mic:
        mics = [d for d in devs if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice") and want_mic in d["name"].lower()]
        if not mics:
            sys.exit(f"No microphone matching '{want_mic}'. Run with --list-devices.")
        mic = mics[0]
    else:
        mic = p.get_device_info_by_index(wasapi["defaultInputDevice"])

    want_spk = cfg["audio"].get("speaker_device", "").lower()
    if want_spk:
        outs = [d for d in devs if d["maxOutputChannels"] > 0 and want_spk in d["name"].lower()]
        if not outs:
            sys.exit(f"No output device matching '{want_spk}'. Run with --list-devices.")
        speaker = outs[0]
    else:
        speaker = p.get_device_info_by_index(wasapi["defaultOutputDevice"])

    loopback = None
    if speaker.get("isLoopbackDevice"):
        loopback = speaker
    else:
        for lb in p.get_loopback_device_info_generator():
            if speaker["name"] in lb["name"]:
                loopback = lb
                break
    if loopback is None:
        sys.exit(f"Couldn't find a loopback device for '{speaker['name']}'.")
    return mic, loopback


def list_devices():
    import pyaudiowpatch as pyaudio
    p = pyaudio.PyAudio()
    try:
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_in = wasapi["defaultInputDevice"]
        default_out = wasapi["defaultOutputDevice"]
        print("Microphones (WASAPI):")
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if d["hostApi"] == wasapi["index"] and d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
                print(f"  {'*' if i == default_in else ' '} {d['name']}")
        print("\nOutputs you can record from (WASAPI):")
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if d["hostApi"] == wasapi["index"] and d["maxOutputChannels"] > 0:
                print(f"  {'*' if i == default_out else ' '} {d['name']}")
        print("\n* = Windows default")
    finally:
        p.terminate()


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resume", metavar="SESSION_FOLDER", help="continue an existing session")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--no-live", action="store_true", help="don't run the live transcript")
    args = ap.parse_args()

    if args.list_devices:
        list_devices()
        return

    import pyaudiowpatch as pyaudio

    encoder = FlacEncoder()
    cfg = load_config()
    chunk_seconds = cfg["session"]["chunk_seconds"]

    if args.resume:
        session_dir = Path(args.resume).resolve()
        if not (session_dir / MANIFEST).exists():
            sys.exit(f"{session_dir} isn't a session folder (no {MANIFEST}).")
    else:
        out = Path(cfg["session"]["output_dir"])
        out = out if out.is_absolute() else ROOT / out
        session_dir = out / datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
        session_dir.mkdir(parents=True, exist_ok=True)

    manifest = Manifest(session_dir, chunk_seconds)
    chunk_seconds = manifest.data["chunk_seconds"]
    run_offset = time.time() - manifest.data["session_start_epoch"]
    first_index = manifest.next_index()

    live = None
    if cfg["live"]["enabled"] and not args.no_live:
        from live import LiveTranscriber
        live = LiveTranscriber(cfg, session_dir)
        live.start()

    pending = {}  # chunk index -> {track: (entry, path)}
    pending_lock = threading.Lock()

    def on_chunk(track, entry, path):
        manifest.add_chunk(track, entry)
        if live is None:
            return
        with pending_lock:
            slot = pending.setdefault(entry["index"], {})
            slot[track] = (entry, path)
            if len(slot) == len(TRACKS):
                del pending[entry["index"]]
                live.submit(entry["start"], {t: slot[t][1] for t in TRACKS})

    p = pyaudio.PyAudio()
    mic_info, loop_info = find_devices(p, pyaudio, cfg)

    writers, streams = {}, []
    for track, info in (("mic", mic_info), ("table", loop_info)):
        rate = int(info["defaultSampleRate"])
        channels = max(1, int(info["maxInputChannels"]))
        w = TrackWriter(track, rate, channels, session_dir, chunk_seconds, first_index, run_offset, on_chunk,
                        encoder=encoder)
        writers[track] = w

        def callback(in_data, frame_count, time_info, status, w=w):
            w.push(time.monotonic(), in_data)
            return (None, pyaudio.paContinue)

        streams.append(p.open(format=pyaudio.paInt16, channels=channels, rate=rate, input=True,
                              input_device_index=info["index"], frames_per_buffer=1024,
                              stream_callback=callback, start=False))

    manifest.start_run(run_offset)
    run_start = time.monotonic()
    for w in writers.values():
        w.start(run_start)
    for s in streams:
        s.start_stream()

    print(f"Recording to {session_dir}")
    print(f"  your mic : {mic_info['name']}")
    print(f"  game     : {loop_info['name']}")
    if live:
        print(f"  live transcript: {session_dir / 'live_transcript.md'}")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            time.sleep(30)
            mins = (time.monotonic() - run_start) / 60
            backlog = f", live transcript {live.backlog()} chunk(s) behind" if live else ""
            print(f"  {mins:5.1f} min recorded{backlog}")
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        for s in streams:
            s.stop_stream()
            s.close()
        p.terminate()
        for w in writers.values():
            w.stop()
        if live:
            live.finish()
        print(f"Saved. To build the full transcript:\n  python process.py \"{session_dir}\"")


if __name__ == "__main__":
    main()
