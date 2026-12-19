import json

from processing_fakes import BAD_ERROR, BAD_FILE, MANIFEST, FakeEngines, Rig, entry


class RecordingEngines(FakeEngines):
    def __init__(self, log, **kwargs):
        super().__init__(log, **kwargs)
        self.read_paths = []

    def read_audio(self, path):
        self.read_paths.append(path)
        return super().read_audio(path)


def test_processing_a_closed_crash_shaped_folder_reads_only_listed_chunks_and_skips_the_unreadable_last_one(
        tmp_path):
    from core.session import mark_ended
    rig = Rig(tmp_path)
    rig.engines = RecordingEngines(rig.log)
    crash_manifest = {"chunks": {"mic": MANIFEST["chunks"]["mic"],
                                 "table": [entry("table", 0, 0.0, 20.0), entry("table", 1, 20.0, 10.0)]}}
    (rig.session_dir / "manifest.json").write_text(json.dumps(crash_manifest), encoding="utf-8")
    mark_ended(rig.session_dir)
    (rig.session_dir / "table").mkdir(exist_ok=True)
    (rig.session_dir / "mic").mkdir(exist_ok=True)
    (rig.session_dir / "table" / "chunk_00002.flac.part").write_bytes(b"half")
    (rig.session_dir / "mic" / "chunk_00002.flac").write_bytes(b"unlisted")
    listed = {rig.session_dir / "mic/chunk_00000.flac", rig.session_dir / "mic/chunk_00001.flac",
              rig.session_dir / "table/chunk_00000.flac", rig.session_dir / BAD_FILE}

    rig.run()

    assert (rig.session_dir / "for_ai.md").is_file()
    assert set(rig.engines.read_paths) == listed
    skipped = [e for e in rig.log if e[0] == "notice" and e[1] == "chunk_skipped"]
    assert skipped == [("notice", "chunk_skipped", (BAD_FILE, BAD_ERROR))]
