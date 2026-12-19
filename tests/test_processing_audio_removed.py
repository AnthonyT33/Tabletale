import json
from pathlib import Path

import numpy as np
import pytest
from processing_fakes import SR, FakeEngines, Rig, engine_calls, snapshot

MSG_AUDIO_REMOVED = ("This session's recording was deleted to save space, so it can't be processed "
                     "again. The transcript and names are kept.")
DELETED = {"chunks": {"mic": [], "table": []}, "raw_audio": "deleted"}
MERGED = {"chunks": {"mic": [{"index": 1, "file": "mic.flac", "start": 0.0, "duration": 20.0}],
                     "table": [{"index": 2, "file": "table.flac", "start": 0.0, "duration": 50.0}]},
          "raw_audio": "merged"}
CACHES = ["work/mic_segments.json", "work/table_words.json", "work/diarization.json"]


def set_manifest(rig, manifest):
    (rig.session_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def seed_outputs(rig):
    rig.seed()
    for name, text in (("speakers.json", "{}"), ("transcript.md", "KEEP transcript"),
                       ("transcript.json", "[]"), ("for_ai.md", "KEEP hand-off")):
        (rig.session_dir / name).write_text(text, encoding="utf-8")


def refused(rig, **run_kwargs):
    from core.processing import ProcessingError
    proc = rig.processor()
    with pytest.raises(ProcessingError) as caught:
        proc.run(**run_kwargs)
    assert caught.value.kind == "audio_removed"
    assert str(caught.value) == MSG_AUDIO_REMOVED
    assert engine_calls(rig.log) == []
    assert proc.state == "failed"


def test_redoing_a_session_whose_audio_was_deleted_is_refused_before_any_cache_is_removed(tmp_path):
    rig = Rig(tmp_path)
    set_manifest(rig, DELETED)
    seed_outputs(rig)
    before = snapshot(tmp_path)
    refused(rig, redo=True)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("missing", CACHES)
def test_a_deleted_session_with_a_missing_transcription_cache_is_refused_instead_of_read_from_silence(
        tmp_path, missing):
    rig = Rig(tmp_path)
    set_manifest(rig, DELETED)
    seed_outputs(rig)
    (rig.session_dir / missing).unlink()
    before = snapshot(tmp_path)
    refused(rig)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("relabel", [False, True])
def test_a_deleted_session_with_every_cache_present_still_renders_without_reading_audio(tmp_path, relabel):
    rig = Rig(tmp_path)
    rig.seed()
    rig.run()
    set_manifest(rig, DELETED)
    rig.log.clear()
    (rig.session_dir / "transcript.md").unlink()
    rig.run(relabel=relabel)
    assert ("stage", "render", "done") in rig.log
    assert not [e for e in rig.log if e[0] == "read"]
    assert engine_calls(rig.log) == []
    assert rig.text("transcript.md").startswith("# Session transcript:")


class MergedFileEngines(FakeEngines):
    def read_audio(self, path):
        path = Path(path)
        self.log.append(("read", path))
        return np.zeros({"mic.flac": 20, "table.flac": 50}[path.name] * SR, np.float32)


def test_a_merged_session_is_processed_again_from_its_merged_files(tmp_path):
    rig = Rig(tmp_path)
    rig.engines = MergedFileEngines(rig.log)
    set_manifest(rig, MERGED)
    rig.seed()
    rig.run(redo=True)
    reads = sorted(e[1] for e in rig.log if e[0] == "read")
    assert reads == [rig.session_dir / "mic.flac", rig.session_dir / "table.flac"]
    assert ("stage", "render", "done") in rig.log
