"""Record a Roll20 session: your mic and the game audio (WASAPI loopback) as two crash-safe tracks.

    python record.py                     start a new session
    python record.py --resume <folder>   continue a session after a crash or power cut
    python record.py --list-devices      show audio devices
    python record.py --no-live           record only, skip the live transcript

Stop with Ctrl+C.
"""
import argparse
import datetime
import os
import queue
import sys
import threading
import time
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from common import MANIFEST, ROOT, TARGET_SR, atomic_write_json, load_config

TRACKS = ("mic", "table")


class Manifest:
    """Session index: which chunk files exist and where they sit on the session timeline."""

    def __init__(self, session_dir, chunk_seconds):
        self.path = session_dir / MANIFEST
        self.lock = threading.Lock()
        if self.path.exists():
            import json
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        else:
            self.data = {
                "session_start_epoch": time.time(),
                "chunk_seconds": chunk_seconds,
                "sample_rate": TARGET_SR,
                "runs": [],
                "chunks": {t: [] for t in TRACKS},
            }
            self.save()

    def next_index(self):
        return max((c["index"] for t in TRACKS for c in self.data["chunks"][t]), default=-1) + 1

    def start_run(self, offset):
        with self.lock:
            self.data["runs"].append({"start_offset": round(offset, 3), "started": datetime.datetime.now().isoformat(timespec="seconds")})
            self.save()

    def add_chunk(self, track, entry):
        with self.lock:
            self.data["chunks"][track].append(entry)
            self.save()

    def save(self):
        atomic_write_json(self.path, self.data)


class TrackWriter:
    """Turns a stream of audio blocks into fixed-length 16 kHz FLAC chunks on disk.

    WASAPI loopback delivers nothing while the computer is silent, so gaps are filled with
    silence based on the wall clock. That keeps both tracks lined up with each other.
    """

    GAP_TOLERANCE = 0.25  # seconds of clock slack before padding with silence

    def __init__(self, name, rate, channels, session_dir, chunk_seconds, first_index, run_offset, on_chunk):
        self.name = name
        self.rate = rate
        self.channels = channels
        self.dir = session_dir / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.chunk_samples = int(chunk_seconds * rate)
        self.chunk_seconds = chunk_seconds
        self.index = first_index
        self._run_first = first_index
        self.run_offset = run_offset
        self.on_chunk = on_chunk
        self.run_start = None  # time.monotonic() when recording began
        self.total = 0  # samples placed on the timeline this run
        self.buf = []
        self.buf_len = 0
        g = gcd(rate, TARGET_SR)
        self.up, self.down = TARGET_SR // g, rate // g
        self.q = queue.Queue()
        self.thread = threading.Thread(target=self._loop, name=f"writer-{name}", daemon=True)

    # called from the audio callback thread: keep it tiny
    def push(self, t, data):
        self.q.put((t, data))

    def start(self, run_start):
        self.run_start = run_start
        self.thread.start()

    def stop(self):
        self.q.put(None)
        self.thread.join()

    def _loop(self):
        while True:
            try:
                item = self.q.get(timeout=0.2)
            except queue.Empty:
                self._pad_to(time.monotonic() - self.GAP_TOLERANCE)
                continue
            if item is None:
                self._flush(final=True)
                return
            t, data = item
            self.feed(t, data)

    def feed(self, t, data):
        block = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
        if self.channels > 1:
            block = block.reshape(-1, self.channels).mean(axis=1)
        block_start = t - len(block) / self.rate
        self._pad_to(block_start)
        self._append(block)

    def _pad_to(self, t):
        if self.run_start is None:
            return
        expected = int((t - self.run_start) * self.rate)
        missing = expected - self.total
        if missing > self.GAP_TOLERANCE * self.rate:
            self._append(np.zeros(missing, dtype=np.float32))

    def _append(self, samples):
        self.buf.append(samples)
        self.buf_len += len(samples)
        self.total += len(samples)
        while self.buf_len >= self.chunk_samples:
            self._flush()

    def _flush(self, final=False):
        if self.buf_len == 0:
            return
        allaudio = np.concatenate(self.buf)
        take = allaudio if final else allaudio[: self.chunk_samples]
        rest = allaudio[len(take):]
        self.buf = [rest] if len(rest) else []
        self.buf_len = len(rest)
        if final and len(take) < self.rate * 0.5:
            return  # don't bother saving a sliver
        self._write_chunk(take)

    def _write_chunk(self, samples):
        audio16k = resample_poly(samples, self.up, self.down).astype(np.float32)
        np.clip(audio16k, -1.0, 1.0, out=audio16k)
        name = f"chunk_{self.index:05d}.flac"
        final_path = self.dir / name
        tmp_path = self.dir / (name + ".part")
        with open(tmp_path, "wb") as f:
            sf.write(f, audio16k, TARGET_SR, format="FLAC", subtype="PCM_16")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, final_path)
        start = self.run_offset + (self.index - self._run_first) * self.chunk_seconds
        entry = {
            "index": self.index,
            "file": f"{self.name}/{name}",
            "start": round(start, 3),
            "duration": round(len(audio16k) / TARGET_SR, 3),
        }
        self.on_chunk(self.name, entry, final_path)
        self.index += 1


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
        w = TrackWriter(track, rate, channels, session_dir, chunk_seconds, first_index, run_offset, on_chunk)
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
