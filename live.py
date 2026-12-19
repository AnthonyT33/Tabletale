"""Rough transcript written while you play. Your mic is labelled with your name, everyone else as 'Table'.

The proper, speaker-identified transcript comes from process.py after the session.
"""
import queue
import threading

from common import append_lines, fmt_ts, load_whisper
from core.campaign import whisper_prompts


class LiveTranscriber(threading.Thread):
    def __init__(self, cfg, session_dir):
        super().__init__(name="live-transcriber", daemon=True)
        self.cfg = cfg["live"]
        self.labels = {"mic": cfg["session"]["my_name"], "table": cfg["session"]["table_label"]}
        self.prompts = whisper_prompts(cfg["final"].get("initial_prompt"))
        self.out = session_dir / "live_transcript.md"
        self.q = queue.Queue()
        self.model = None
        self.failed = False

    def submit(self, start, paths):
        if not self.failed:
            self.q.put((start, paths))

    def backlog(self):
        return self.q.qsize()

    def finish(self):
        left = self.q.qsize()
        if left and not self.failed:
            print(f"Finishing live transcript ({left} chunk(s) left, Ctrl+C to skip)...")
        self.q.put(None)
        try:
            self.join()
        except KeyboardInterrupt:
            print("Skipped. process.py will still transcribe everything.")

    def run(self):
        try:
            self.model = load_whisper(self.cfg["model"], self.cfg["device"], self.cfg["compute_type"])
        except Exception as e:  # never let the transcript break the recording
            self.failed = True
            print(f"[live] couldn't load Whisper ({e}). Recording continues without a live transcript.")
            return
        if not self.out.exists():
            append_lines(self.out, ["# Live transcript (rough)", ""])
        while True:
            item = self.q.get()
            if item is None:
                return
            start, paths = item
            try:
                lines = []
                for track in ("mic", "table"):
                    segments, _ = self.model.transcribe(
                        str(paths[track]), language=self.cfg.get("language") or None, beam_size=1,
                        vad_filter=True, condition_on_previous_text=False, **self.prompts)
                    for s in segments:
                        text = s.text.strip()
                        if text:
                            lines.append((start + s.start, self.labels[track], text))
                lines.sort(key=lambda x: x[0])
                append_lines(self.out, [f"[{fmt_ts(t)}] **{who}:** {text}" for t, who, text in lines])
            except Exception as e:
                print(f"[live] chunk at {fmt_ts(start)} failed: {e}")
