import json
import os
import threading
from collections import namedtuple

import numpy as np

from core import naming, timeline
from core.campaign import whisper_prompts
from core.fileio import atomic_write_json, atomic_write_text
from core.handoff import MIC, build_handoff, build_transcript
from core.memory_select import memory_for_handoff
from core.memory_store import CampaignMemoryError
from core.memory_voice import link_character_voices
from core.mic_person import mic_person
from core.session import MANIFEST, is_single_component, read_notes
from core.session_players import players_in_effect
from core.speaker_count import MAX_TYPED_VOICES, relevant_notes, table_headcount, voice_range
from core.transcript import table_utterances
from core.voice_clips import clip_name, pick_clips, remove_clips
from core.voice_sample import named_voice, sample_record

STAGES = ("mic", "game", "speakers", "render")
SPEAKER_STEPS = ("speakers_segmentation", "speakers_counting", "speakers_embeddings", "speakers_grouping",
                 "speakers_combining")
STEPS = ("load_speech_model", "read_mic_audio", "transcribe_mic", "read_game_audio", "transcribe_game",
         "find_speakers", *SPEAKER_STEPS, "write_transcript")
SR = 16000
MSG_NOTES = ("Couldn't read this session's notes (session_notes.md in the session folder). "
             "Fix or delete that file, then process the session again.")
MSG_VOICE_LINK = ("The names and voices were saved, but the campaign memory couldn't be told which "
                  "character each voice belongs to. Check the files in the campaign's memory folder, "
                  "then press Name the voices and Save again.")
MSG_AUDIO_REMOVED = ("This session's recording was deleted to save space, so it can't be processed again. "
                     "The transcript and names are kept.")
Result = namedtuple("Result", "transcript handoff lines unnamed")


class ProcessingError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


class ProcessingCancelled(Exception):
    pass


class Processor:
    def __init__(self, session_dir, cfg, *, engines, voiceprints_path, prompt_path, notes_path,
                 environ=os.environ, on_stage=None, on_progress=None, on_notice=None, on_step=None,
                 on_step_progress=None, memory_text=None, campaign_dir=None, with_memory=False):
        if with_memory and campaign_dir is None:
            raise ValueError("with_memory needs a campaign_dir")
        self.with_memory = with_memory
        self.session_dir, self.cfg, self.engines = session_dir, cfg, engines
        self.voiceprints_path, self.prompt_path, self.notes_path = voiceprints_path, prompt_path, notes_path
        self.environ, self.memory_text, self.campaign_dir = environ, memory_text, campaign_dir
        self._on = (on_stage, on_progress, on_notice, on_step, on_step_progress)
        self._speaker_step = None
        self._cancel = threading.Event()
        self.state = "new"

    def cancel(self):
        if self.state in ("new", "running"):
            self._cancel.set()

    def _emit(self, i, *args):
        fn = self._on[i]
        if fn is not None:
            try:
                fn(*args)
            except Exception:
                pass

    def _engine_progress(self, step_id, done, total):
        """The callback the speaker engine calls on every hook call; raises `ProcessingCancelled` from inside it."""
        self._checkpoint()
        if step_id is None:
            return
        if step_id != self._speaker_step:
            self._speaker_step = step_id
            self._emit(3, step_id)
        if done is not None and total is not None and total > 0:
            self._emit(4, done, total)

    def _checkpoint(self):
        if self._cancel.is_set():
            raise ProcessingCancelled()

    def run(self, relabel=False, redo=False, resplit=None):
        if self.state != "new":
            raise RuntimeError("already used")
        if resplit is not None and (relabel or redo or isinstance(resplit, bool)
                                    or not isinstance(resplit, int) or not 1 <= resplit <= MAX_TYPED_VOICES):
            raise ValueError("resplit is a count from 1 to 20 and cannot be combined with relabel or redo")
        self.state = "running"
        try:
            result = self._run(relabel, redo, resplit)
        except ProcessingCancelled:
            self.state = "cancelled"
            raise
        except BaseException:
            self.state = "failed"
            raise
        self.state = "done"
        return result

    def _run(self, relabel, redo, resplit):
        self._checkpoint()
        sd = self.session_dir
        manifest = json.loads((sd / MANIFEST).read_text(encoding="utf-8"))
        work = sd / "work"
        work.mkdir(exist_ok=True)
        self.f = {"mic": work / "mic_segments.json", "game": work / "table_words.json",
                  "diar": work / "diarization.json", "emb": work / "embeddings.npy",
                  "speakers": sd / "speakers.json"}
        f = self.f
        if relabel and not (f["diar"].exists() and f["speakers"].exists()):
            raise ProcessingError("nothing_to_relabel",
                                  "Nothing to relabel yet. Run process.py on the session first.")
        if not relabel:
            if manifest.get("raw_audio") == "deleted" and (
                    redo or resplit is not None or not all(f[k].exists() for k in ("mic", "game", "diar"))):
                raise ProcessingError("audio_removed", MSG_AUDIO_REMOVED)
            if redo:
                for k in ("mic", "game", "diar", "emb", "speakers"):
                    f[k].unlink(missing_ok=True)
            table = self._transcription(manifest)
            self._speakers(manifest, table, resplit)
            del table
        return self._render(relabel, cancellable=resplit is None)

    def _assemble(self, manifest, track):
        def read_chunk(entry):
            return self.engines.read_audio(self.session_dir / entry["file"])

        def on_unreadable(entry, error):
            self._emit(2, "chunk_skipped", (entry["file"], str(error)))
        return timeline.assemble_track(manifest, track, read_chunk, on_unreadable)

    def _transcription(self, manifest):
        model, table, loaded = None, None, False
        try:
            for stage, track, words in (("mic", "mic", False), ("game", "table", True)):
                self._checkpoint()
                if self.f[stage].exists():
                    self._emit(0, stage, "cached")
                    continue
                self._emit(0, stage, "started")
                if stage == "mic" and manifest["chunks"].get("mic") == []:
                    atomic_write_json(self.f[stage], [])
                    self._emit(0, stage, "done")
                    continue
                if model is None:
                    self._emit(3, "load_speech_model")
                    model = self.engines.load_whisper(self.cfg["final"]["model"], self.cfg["final"]["device"],
                                                      self.cfg["final"]["compute_type"])
                    loaded = True
                self._emit(3, f"read_{stage}_audio")
                audio = self._assemble(manifest, track)
                self._emit(3, f"transcribe_{stage}")
                out = self._transcribe(model, audio, stage, words)
                atomic_write_json(self.f[stage], out)
                if words:
                    table = audio
                del audio
                self._emit(0, stage, "done")
        finally:
            model = None
            if loaded:
                self.engines.release_memory()
        return table

    def _transcribe(self, model, audio, stage, words):
        fc = self.cfg["final"]
        segments, info = model.transcribe(
            audio, language=fc.get("language") or None, beam_size=fc.get("beam_size", 5),
            vad_filter=True, condition_on_previous_text=False, word_timestamps=words,
            **whisper_prompts(fc.get("initial_prompt")))
        out = []
        for s in segments:
            if words:
                out.extend({"start": w.start, "end": w.end, "word": w.word} for w in (s.words or []))
            elif s.text.strip():
                out.append({"start": s.start, "end": s.end, "speaker": MIC, "text": s.text.strip()})
            self._emit(1, stage, s.end, info.duration)
            self._checkpoint()
        self._emit(1, stage, 1, 1)
        return out

    def _speakers(self, manifest, table, resplit):
        f = self.f
        self._checkpoint()
        if resplit is None and f["diar"].exists():
            self._emit(0, "speakers", "cached")
            return
        self._emit(0, "speakers", "started")
        if table is None:
            self._emit(3, "read_game_audio")
            table = self._assemble(manifest, "table")
        fc = self.cfg["final"]
        token = fc.get("hf_token") or self.environ.get("HF_TOKEN")
        if not token:
            raise ProcessingError("no_token", "Speaker identification needs a Hugging Face token. See README, step 4.")
        self._emit(3, "find_speakers")
        players, source = players_in_effect(self.session_dir, fc)
        if resplit is None:
            low, high = voice_range(table_headcount({"num_table_speakers": players}, manifest))
        else:
            (low, high), source = voice_range(resplit), "resplit"
        turns, labels, centroids, notes = self.engines.diarize(
            table, token=token, device=fc["device"], min_speakers=low, max_speakers=high,
            on_progress=self._engine_progress)
        sample = self._voice_sample(manifest, token, fc, labels, centroids)
        extra = {} if sample is None else {"voice_sample": sample}
        if resplit is not None:
            self._checkpoint()
        notes = list(relevant_notes(notes))
        record = {"min": low, "max": high, "source": source, "players": players}
        self._save_speakers(table, turns, labels, centroids,
                            {"requested": record, "engine_notes": notes, **extra})
        self._emit(0, "speakers", "done")
        self._emit(2, "voices", {"found": len(labels), "notes": notes, **record})

    def _voice_sample(self, manifest, token, fc, labels, centroids):
        """The `voice_sample` record for an import in a campaign with a DM sample, or None when none applies."""
        if manifest.get("source") != "import" or self.campaign_dir is None:
            return None

        def embed(audio):
            return self.engines.voice_embedding(audio, token=token, device=fc["device"])
        return sample_record(self.campaign_dir, self.engines.read_audio, embed, labels, centroids,
                             fc.get("match_threshold", 0.55), (ProcessingError, ProcessingCancelled))

    def _save_speakers(self, table, turns, labels, centroids, extra):
        """Replace the speaker results; `diarization.json` goes last, so a crash leaves none and the stage reruns."""
        f = self.f
        try:
            old_labels = json.loads(f["diar"].read_text(encoding="utf-8")).get("labels", [])
        except (OSError, ValueError, AttributeError):
            old_labels = []
        if not isinstance(old_labels, list):
            old_labels = []
        f["diar"].unlink(missing_ok=True)
        f["speakers"].unlink(missing_ok=True)
        out = self.session_dir / "speakers"
        out.mkdir(exist_ok=True)
        np.save(f["emb"], centroids)
        for label in labels:
            windows = pick_clips(turns, label)
            remove_clips(out, label, len(windows))
            for k, (s, e) in enumerate(windows, 1):
                self.engines.write_clip(out / clip_name(label, k), table[int(s * SR):int(e * SR)])
        atomic_write_json(f["diar"], {"turns": turns, "labels": labels, **extra})
        for label in old_labels:
            if isinstance(label, str) and is_single_component(label) and ":" not in label and label not in labels:
                remove_clips(out, label, 0)

    def _render(self, relabel, cancellable=True):
        if cancellable:
            self._checkpoint()
        sd, f = self.session_dir, self.f
        self._emit(0, "render", "started")
        self._emit(3, "write_transcript")
        try:
            session_notes = read_notes(sd)
        except (OSError, ValueError) as e:
            raise ProcessingError("session_notes_unreadable", MSG_NOTES) from e

        def load(p):
            return json.loads(p.read_text(encoding="utf-8"))
        mic_utts, words, diar = load(f["mic"]), load(f["game"]), load(f["diar"])
        centroids = np.load(f["emb"])
        turns, labels = diar["turns"], diar["labels"]
        vps = load(self.voiceprints_path) if self.voiceprints_path.exists() else {}
        if f["speakers"].exists():
            speakers = load(f["speakers"])
        else:
            speakers = naming.build_speakers(labels, centroids, turns, vps,
                                             self.cfg["final"].get("match_threshold", 0.55), named_voice(diar))
        if relabel:
            saved = naming.update_voiceprints(vps, speakers, labels, centroids, session=sd.name)
            if saved:
                atomic_write_json(self.voiceprints_path, vps)
                self._emit(2, "voiceprints_saved", sorted(set(saved)))
        atomic_write_json(f["speakers"], speakers)
        table_utts = table_utterances(words, turns, speakers)
        rows, text = build_transcript(sd.name, mic_utts, table_utts, speakers, mic_person(sd, self.cfg))
        atomic_write_text(sd / "transcript.md", text)
        atomic_write_json(sd / "transcript.json", rows)
        notes = self.notes_path.read_text(encoding="utf-8") if self.notes_path.exists() else None
        atomic_write_text(sd / "for_ai.md", build_handoff(
            self.prompt_path.read_text(encoding="utf-8"), self.cfg.get("party", {}), notes, session_notes, text,
            memory_text=self.memory_text,
            memory_so_far=memory_for_handoff(self.campaign_dir, text, session_notes) if self.with_memory else None))
        if relabel and self.campaign_dir is not None:
            try:
                link_character_voices(self.campaign_dir, speakers)
            except (CampaignMemoryError, OSError) as e:
                raise ProcessingError("voice_link_failed", MSG_VOICE_LINK) from e
        self._emit(0, "render", "done")
        return Result(sd / "transcript.md", sd / "for_ai.md", len(rows),
                      [k for k, s in speakers.items() if not s["name"].strip()])
