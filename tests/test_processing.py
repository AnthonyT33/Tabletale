import json

import numpy as np
import pytest
from processing_fakes import (BAD_ERROR, BAD_FILE, INTRO, MANIFEST, MIC, MSG_NOTES, NOTES, PROMPT, SESSION_NAME,
                              SN, SR, Rig, engine_calls, expected_track, make_cfg, seg, snapshot, speaker_row,
                              stages, word)

NO_TOKEN = "Speaker identification needs a Hugging Face token. See README, step 4."
FRESH_TRANSCRIPT = (
    "# Session transcript: 2026-10-16_1900\n\n"
    "Speakers: Quinn, Speaker 1, Speaker 2\n\n"
    "[00:00:00] **Quinn:** Welcome to Zoë's bridge\n"
    "[00:00:01] **Speaker 1:** Hey you\n"
    "[00:00:05] **Quinn:** Roll for initiative.\n"
    "[00:00:21] **Speaker 2:** Fine thanks\n")


def test_fresh_run_emits_the_exact_event_and_engine_call_sequence(tmp_path):
    rig = Rig(tmp_path)
    rig.run()
    sd = rig.session_dir
    assert rig.log == [
        ("stage", "mic", "started"),
        ("load_whisper", "m-test", "cpu", "int8"),
        ("read", sd / "mic/chunk_00000.flac"), ("read", sd / "mic/chunk_00001.flac"),
        ("transcribe", "mic"),
        ("progress", "mic", 2.0, 10.0), ("progress", "mic", 8.0, 10.0), ("progress", "mic", 1, 1),
        ("stage", "mic", "done"),
        ("stage", "game", "started"),
        ("read", sd / "table/chunk_00000.flac"), ("read", sd / "table/chunk_00001.flac"),
        ("notice", "chunk_skipped", (BAD_FILE, BAD_ERROR)),
        ("read", sd / "table/chunk_00002.flac"),
        ("transcribe", "game"),
        ("progress", "game", 2.0, 50.0), ("progress", "game", 22.0, 50.0),
        ("progress", "game", 30.0, 50.0), ("progress", "game", 1, 1),
        ("stage", "game", "done"),
        ("release_memory",),
        ("stage", "speakers", "started"),
        ("diarize",),
        ("write_clip", sd / "speakers/SPEAKER_00.flac"), ("write_clip", sd / "speakers/SPEAKER_01.flac"),
        ("stage", "speakers", "done"),
        ("notice", "voices", {"found": 2, "min": 3, "max": 4, "notes": [],
                             "players": 3, "source": "campaign"}),
        ("stage", "render", "started"), ("stage", "render", "done"),
    ]


def test_fresh_run_loads_the_model_once_reuses_the_game_array_for_diarization_and_returns_the_result(tmp_path):
    rig = Rig(tmp_path)
    result = rig.run()
    sd = rig.session_dir
    assert len([e for e in rig.log if e[0] == "load_whisper"]) == 1
    reads = [e[1] for e in rig.log if e[0] == "read"]
    assert sorted(reads) == sorted(sd / c["file"] for track in ("mic", "table")
                                   for c in MANIFEST["chunks"][track])
    assert rig.engines.audio_ok == {"mic": True, "game": True}
    assert rig.engines.diarize_got_game_array is True
    assert result.transcript == sd / "transcript.md"
    assert result.handoff == sd / "for_ai.md"
    assert (sd / "for_ai.md").is_file()
    assert not (sd / "for_claude.md").exists()
    assert result.lines == 4
    assert result.unnamed == ["SPEAKER_00", "SPEAKER_01"]
    assert rig.text("transcript.md") == FRESH_TRANSCRIPT
    assert len(rig.read_json("transcript.json")) == 4


MIXED_SEGMENTS = [seg(0.5, 1.0, "  É hello  "), seg(1.0, 2.0, "   "), seg(2.0, 3.0, "\n")]
MIXED_GAME = [seg(1.0, 2.0, " x", [word(1.0, 1.5, " Zaï"), word(1.5, 2.0, " ra")]),
              seg(2.0, 3.0, " y", None), seg(3.0, 4.0, " z", []), seg(4.0, 5.0, " w", [word(4.0, 4.5, " ok")])]


def test_transcribe_gets_the_configured_options_for_each_track(tmp_path):
    rig = Rig(tmp_path, cfg=make_cfg(language="de", beam_size=7, initial_prompt="Names: Zoë"))
    rig.run()
    base = {"language": "de", "beam_size": 7, "vad_filter": True, "condition_on_previous_text": False,
            "initial_prompt": None, "hotwords": "Names: Zoë"}
    assert rig.engines.transcribe_kwargs == {"mic": {**base, "word_timestamps": False},
                                             "game": {**base, "word_timestamps": True}}


@pytest.mark.parametrize("drop, blank", [
    (("language", "initial_prompt", "beam_size"), {}),
    ((), {"language": "", "initial_prompt": ""}),
], ids=["keys-missing", "empty-strings"])
def test_blank_or_missing_language_and_prompt_become_none_and_beam_defaults_to_five(tmp_path, drop, blank):
    cfg = make_cfg(drop=drop, **blank)
    if blank:
        del cfg["final"]["beam_size"]
    rig = Rig(tmp_path, cfg=cfg)
    rig.run()
    for track, flag in (("mic", False), ("game", True)):
        assert rig.engines.transcribe_kwargs[track] == {
            "language": None, "beam_size": 5, "vad_filter": True, "condition_on_previous_text": False,
            "word_timestamps": flag, "initial_prompt": None, "hotwords": None}


def test_cache_files_hold_stripped_mic_text_and_flat_game_words_and_keep_non_ascii_readable(tmp_path):
    rig = Rig(tmp_path, mic_segments=MIXED_SEGMENTS, game_segments=MIXED_GAME)
    rig.run()
    assert rig.read_json("work/mic_segments.json") == [
        {"start": 0.5, "end": 1.0, "speaker": MIC, "text": "É hello"}]
    assert rig.read_json("work/table_words.json") == [
        {"start": 1.0, "end": 1.5, "word": " Zaï"}, {"start": 1.5, "end": 2.0, "word": " ra"},
        {"start": 4.0, "end": 4.5, "word": " ok"}]
    assert "É hello" in rig.text("work/mic_segments.json")
    assert " Zaï" in rig.text("work/table_words.json")


def test_progress_reports_each_segment_end_over_the_duration_then_one_completion_event(tmp_path):
    rig = Rig(tmp_path, mic_segments=[seg(0.0, 3.0, "a"), seg(3.0, 9.0, "b")],
              game_segments=[seg(1.0, 12.0, " c", [word(1.0, 12.0, " c")])])
    rig.run()
    progress = [e for e in rig.log if e[0] == "progress"]
    assert progress == [("progress", "mic", 3.0, 10.0), ("progress", "mic", 9.0, 10.0),
                        ("progress", "mic", 1, 1),
                        ("progress", "game", 12.0, 50.0), ("progress", "game", 1, 1)]


def test_a_track_with_no_segments_reports_only_the_completion_event(tmp_path):
    rig = Rig(tmp_path, mic_segments=[], game_segments=[])
    rig.run()
    assert [e for e in rig.log if e[0] == "progress"] == [("progress", "mic", 1, 1),
                                                          ("progress", "game", 1, 1)]


CACHE_CASES = [
    pytest.param(
        dict(mic=True, words=False, diar=False),
        [("stage", "mic", "cached"), ("stage", "game", "started"), ("load_whisper", "m-test", "cpu", "int8"),
         ("transcribe", "game"), ("stage", "game", "done"), ("release_memory",),
         ("stage", "speakers", "started"), ("diarize",), ("stage", "speakers", "done"),
         ("stage", "render", "started"), ("stage", "render", "done")],
        {"mic": 0, "table": 3}, id="mic-cached"),
    pytest.param(
        dict(mic=True, words=True, diar=False),
        [("stage", "mic", "cached"), ("stage", "game", "cached"), ("stage", "speakers", "started"),
         ("diarize",), ("stage", "speakers", "done"), ("stage", "render", "started"),
         ("stage", "render", "done")],
        {"mic": 0, "table": 3}, id="mic-and-words-cached"),
    pytest.param(
        dict(mic=False, words=True, diar=False),
        [("stage", "mic", "started"), ("load_whisper", "m-test", "cpu", "int8"), ("transcribe", "mic"),
         ("stage", "mic", "done"), ("stage", "game", "cached"), ("release_memory",),
         ("stage", "speakers", "started"), ("diarize",), ("stage", "speakers", "done"),
         ("stage", "render", "started"), ("stage", "render", "done")],
        {"mic": 2, "table": 3}, id="words-cached-mic-missing"),
    pytest.param(
        dict(mic=True, words=True, diar=True),
        [("stage", "mic", "cached"), ("stage", "game", "cached"), ("stage", "speakers", "cached"),
         ("stage", "render", "started"), ("stage", "render", "done")],
        {"mic": 0, "table": 0}, id="all-cached"),
]


@pytest.mark.parametrize("seeded, expected, reads", CACHE_CASES)
def test_only_the_missing_stages_run_and_cached_files_are_never_rewritten(tmp_path, seeded, expected, reads):
    rig = Rig(tmp_path)
    before = rig.seed(**seeded)
    rig.run()
    key = [e for e in rig.log if e[0] in {"stage", "load_whisper", "transcribe", "release_memory", "diarize"}]
    assert key == expected
    read_paths = [e[1] for e in rig.log if e[0] == "read"]
    assert len([p for p in read_paths if p.parent.name == "mic"]) == reads["mic"]
    assert len([p for p in read_paths if p.parent.name == "table"]) == reads["table"]
    after = snapshot(rig.work)
    assert {name: after[name] for name in before} == before


P5_TURNS = [[0.0, 2.0, "A"], [5.0, 25.0, "A"], [30.0, 31.0, "B"], [40.0, 41.0, "B"]]
P5_CENTROIDS = np.array([[1, 0], [0, 1], [0.6, 0.8]], np.float32)


def test_speakers_stage_saves_embeddings_diarization_and_the_clips_each_speaker_with_turns_gets(tmp_path):
    rig = Rig(tmp_path, diarization=(P5_TURNS, ["A", "B", "C"], P5_CENTROIDS))
    rig.seed(diar=False)
    stale = {"OLD": speaker_row("Old Name", "Speaker 1")}
    (rig.session_dir / "speakers.json").write_text(json.dumps(stale), encoding="utf-8")
    rig.run()
    saved = np.load(rig.work / "embeddings.npy")
    assert saved.dtype == np.float32
    assert np.array_equal(saved, P5_CENTROIDS)
    assert rig.read_json("work/diarization.json") == {
        "turns": P5_TURNS, "labels": ["A", "B", "C"],
        "requested": {"min": 3, "max": 4, "source": "campaign", "players": 3},
        "engine_notes": []}
    audio = expected_track("table")
    sd = rig.session_dir
    assert [e for e in rig.log if e[0] == "write_clip"] == [
        ("write_clip", sd / "speakers/A.flac"), ("write_clip", sd / "speakers/A.2.flac"),
        ("write_clip", sd / "speakers/B.flac")]
    clips = rig.engines.clips
    assert np.array_equal(clips[sd / "speakers/A.flac"], audio[0:32000])
    assert np.array_equal(clips[sd / "speakers/A.2.flac"], audio[80000:176000])
    assert np.array_equal(clips[sd / "speakers/B.flac"], audio[30 * SR:31 * SR])
    assert not [p for p in (sd / "speakers").iterdir() if p.name.startswith("C")]
    speakers = rig.read_json("speakers.json")
    assert list(speakers) == ["A", "B", "C"]
    assert speakers["A"]["sample_clip"] == "speakers/A.flac"
    assert speakers["B"]["placeholder"] == "Speaker 2"


def test_failed_embeddings_save_leaves_no_diarization_marker_so_the_next_run_diarizes_again(tmp_path, monkeypatch):
    rig = Rig(tmp_path)
    rig.seed(diar=False)
    boom = OSError("disk full")
    real_save = np.save

    def failing_save(*args, **kwargs):
        raise boom

    monkeypatch.setattr(np, "save", failing_save)
    proc = rig.processor()
    with pytest.raises(OSError) as caught:
        proc.run()
    assert caught.value is boom
    assert proc.state == "failed"
    assert not (rig.work / "diarization.json").exists()
    monkeypatch.setattr(np, "save", real_save)
    rig.run()
    assert len(rig.engines.diarize_calls) == 2
    assert (rig.work / "diarization.json").exists()


@pytest.mark.parametrize("drop, final, bounds", [(("num_table_speakers",), {}, (0, 0)),
                                                 ((), {"num_table_speakers": 4}, (4, 5)),
                                                 ((), {"num_table_speakers": None}, (0, 0))],
                         ids=["missing", "four", "none"])
def test_diarize_receives_the_device_the_token_and_the_speaker_count_range(tmp_path, drop, final, bounds):
    rig = Rig(tmp_path, cfg=make_cfg(drop=drop, device="cuda", **final))
    rig.seed(diar=False)
    rig.run()
    assert rig.engines.diarize_calls == [{"token": "cfg-tok", "device": "cuda",
                                          "min_speakers": bounds[0], "max_speakers": bounds[1]}]
    assert rig.engines.diarize_got_game_array is False
    assert rig.engines.diarize_audio_ok is True


@pytest.mark.parametrize("cfg_token, expected", [("cfg-tok", "cfg-tok"), ("", "env-tok")])
def test_config_token_wins_and_the_environment_token_fills_in_when_the_config_has_none(
        tmp_path, cfg_token, expected):
    rig = Rig(tmp_path, cfg=make_cfg(hf_token=cfg_token), environ={"HF_TOKEN": "env-tok"})
    rig.seed(diar=False)
    rig.run()
    assert [c["token"] for c in rig.engines.diarize_calls] == [expected]


def test_no_token_anywhere_fails_after_the_table_is_assembled_without_diarizing(tmp_path):
    from core.processing import ProcessingError
    rig = Rig(tmp_path, cfg=make_cfg(hf_token=""))
    rig.seed(diar=False)
    proc = rig.processor()
    with pytest.raises(ProcessingError) as caught:
        proc.run()
    assert caught.value.kind == "no_token"
    assert str(caught.value) == NO_TOKEN
    assert rig.engines.diarize_calls == []
    assert [e for e in rig.log if e[0] == "stage"][-1] == ("stage", "speakers", "started")
    assert len([e for e in rig.log if e[0] == "read"]) == 3
    assert (rig.work / "mic_segments.json").exists() and (rig.work / "table_words.json").exists()
    assert proc.state == "failed"


HAND_OFF_SPEAKERS = {"SPEAKER_00": speaker_row("Zed", "Speaker 1"),
                     "SPEAKER_01": speaker_row("-", "Speaker 2")}
STORED_TRANSCRIPT = (
    "# Session transcript: 2026-10-16_1900\n\n"
    "Speakers: Quinn, Zed\n\n"
    "[00:00:00] **Quinn:** Welcome to Zoë's bridge\n"
    "[00:00:01] **Zed:** Hey you\n"
    "[00:00:05] **Quinn:** Roll for initiative.\n")


def test_a_stored_speakers_file_is_used_as_is_and_the_hand_off_is_built_from_the_session_inputs(tmp_path):
    from core.handoff import build_handoff
    rig = Rig(tmp_path)
    rig.seed()
    (rig.session_dir / "session_notes.md").write_bytes(SN.encode("utf-8"))
    (rig.session_dir / "for_claude.md").write_bytes(b"OLD")
    rig.voiceprints.write_text(json.dumps({"Dave": {"embedding": [1, 0, 0], "count": 1}}), encoding="utf-8")
    prints_before = rig.voiceprints.read_bytes()
    (rig.session_dir / "speakers.json").write_text(json.dumps(HAND_OFF_SPEAKERS), encoding="utf-8")
    result = rig.run()
    assert rig.read_json("speakers.json") == HAND_OFF_SPEAKERS
    assert rig.text("transcript.md") == STORED_TRANSCRIPT
    assert [r["speaker"] for r in rig.read_json("transcript.json")] == ["Quinn", "Zed", "Quinn"]
    assert rig.text("for_ai.md") == build_handoff(
        PROMPT, make_cfg()["party"], NOTES, SN, STORED_TRANSCRIPT)
    assert "# 2. Campaign notes so far\n\nThe party reached Zoë's bridge.\n\n# 3. Session notes\n\n" + INTRO \
        + "\n\nSpell it Zoë.\n\n# 4. Transcript\n\n" in rig.text("for_ai.md")
    assert (rig.session_dir / "for_claude.md").read_bytes() == b"OLD"
    assert (rig.session_dir / "session_notes.md").read_bytes() == SN.encode("utf-8")
    assert result.lines == 3
    assert result.unnamed == []
    assert rig.voiceprints.read_bytes() == prints_before
    assert not [e for e in rig.log if e[0] == "notice"]


@pytest.mark.parametrize("drop, final, name, similarity", [((), {"match_threshold": 0.7}, "", None),
                                                           (("match_threshold",), {}, "Dave", 0.6)],
                         ids=["threshold-from-config", "default-threshold"])
def test_missing_speakers_file_is_built_with_the_configured_threshold_or_zero_point_five_five(
        tmp_path, drop, final, name, similarity):
    from core.handoff import build_handoff
    rig = Rig(tmp_path, cfg=make_cfg(drop=drop, **final))
    rig.seed()
    rig.notes.unlink()
    rig.voiceprints.write_text(json.dumps({"Dave": {"embedding": [1, 0, 0], "count": 1}}), encoding="utf-8")
    result = rig.run()
    speakers = rig.read_json("speakers.json")
    assert speakers["SPEAKER_00"]["name"] == name
    assert speakers["SPEAKER_00"]["matched_voiceprint"] == similarity
    assert speakers["SPEAKER_01"]["name"] == ""
    assert speakers["SPEAKER_00"]["placeholder"] == "Speaker 1"
    assert result.unnamed == ([] if name else ["SPEAKER_00"]) + ["SPEAKER_01"]
    assert rig.text("for_ai.md") == build_handoff(
        PROMPT, make_cfg()["party"], None, None, rig.text("transcript.md"))
    assert "(none yet: this is the first recorded session)" in rig.text("for_ai.md")
    assert "# 3. Session notes\n\n(none for this session)\n\n# 4. Transcript" in rig.text("for_ai.md")
    assert not (rig.session_dir / "for_claude.md").exists()
    assert result.handoff == rig.session_dir / "for_ai.md"


def make_notes_bad_bytes(path):
    path.write_bytes(b"\xff\xfe bad")


def make_notes_a_directory(path):
    path.mkdir()


@pytest.mark.parametrize("break_notes", [make_notes_bad_bytes, make_notes_a_directory],
                         ids=["not-utf8", "is-a-directory"])
def test_unreadable_session_notes_stop_the_relabel_before_it_writes_anything(tmp_path, break_notes):
    from core.processing import ProcessingError
    rig = Rig(tmp_path)
    rig.seed()
    named = {"SPEAKER_00": speaker_row("Dave", "Speaker 1", saved=False),
             "SPEAKER_01": speaker_row("-", "Speaker 2")}
    (rig.session_dir / "speakers.json").write_text(json.dumps(named), encoding="utf-8")
    break_notes(rig.session_dir / "session_notes.md")
    prints_before = rig.voiceprints.read_bytes()
    before = snapshot(rig.session_dir)
    proc = rig.processor()
    with pytest.raises(ProcessingError) as caught:
        proc.run(relabel=True)
    assert caught.value.kind == "session_notes_unreadable"
    assert str(caught.value) == MSG_NOTES
    assert rig.voiceprints.read_bytes() == prints_before == b"{}"
    assert snapshot(rig.session_dir) == before
    assert stages(rig.log)[-1] == ("stage", "render", "started")
    assert ("stage", "render", "done") not in rig.log
    assert proc.state == "failed"


@pytest.mark.parametrize("missing", ["work/diarization.json", "speakers.json"])
def test_relabel_without_a_diarization_or_speakers_file_refuses_and_changes_nothing(tmp_path, missing):
    from core.processing import ProcessingError
    rig = Rig(tmp_path)
    rig.seed()
    (rig.session_dir / "speakers.json").write_text(json.dumps(HAND_OFF_SPEAKERS), encoding="utf-8")
    (rig.session_dir / missing).unlink()
    before = snapshot(tmp_path)
    proc = rig.processor()
    with pytest.raises(ProcessingError) as caught:
        proc.run(relabel=True)
    assert caught.value.kind == "nothing_to_relabel"
    assert str(caught.value) == "Nothing to relabel yet. Run process.py on the session first."
    assert snapshot(tmp_path) == before
    assert engine_calls(rig.log) == []


def test_relabel_with_redo_only_renders_and_deletes_nothing(tmp_path):
    rig = Rig(tmp_path)
    rig.seed()
    unnamed = {"SPEAKER_00": speaker_row("", "Speaker 1"), "SPEAKER_01": speaker_row("-", "Speaker 2")}
    (rig.session_dir / "speakers.json").write_text(json.dumps(unnamed), encoding="utf-8")
    work_before = snapshot(rig.work)
    rig.run(relabel=True, redo=True)
    assert rig.log == [("stage", "render", "started"), ("stage", "render", "done")]
    assert snapshot(rig.work) == work_before
    assert (rig.session_dir / "speakers.json").exists()


def test_relabel_saves_each_named_speaker_once_and_reports_the_sorted_unique_names(tmp_path):
    labels = ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02"]
    turns = [[0.0, 3.0, "SPEAKER_00"], [4.0, 6.0, "SPEAKER_01"], [7.0, 9.0, "SPEAKER_02"]]
    centroids = np.eye(3, dtype=np.float32)
    rig = Rig(tmp_path)
    rig.seed(diarization=(turns, labels, centroids))
    old = {"Old": {"embedding": [0, 0, 1], "count": 3}}
    rig.voiceprints.write_text(json.dumps(old), encoding="utf-8")
    speakers = {"SPEAKER_00": speaker_row("Zed", "Speaker 1"), "SPEAKER_01": speaker_row("Dave", "Speaker 2"),
                "SPEAKER_02": speaker_row("Dave", "Speaker 3")}
    (rig.session_dir / "speakers.json").write_text(json.dumps(speakers), encoding="utf-8")
    rig.run(relabel=True)
    assert [e for e in rig.log if e[0] == "notice"] == [("notice", "voiceprints_saved", ["Dave", "Zed"])]
    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Old"] == old["Old"]
    assert prints["Dave"]["count"] == 2
    assert prints["Dave"]["embedding"] == pytest.approx([0, 0.5, 0.5])
    assert prints["Dave"]["sources"] == [f"{SESSION_NAME}/SPEAKER_01", f"{SESSION_NAME}/SPEAKER_02"]
    assert prints["Zed"] == {"embedding": [1.0, 0.0, 0.0], "count": 1,
                             "sources": [f"{SESSION_NAME}/SPEAKER_00"]}
    assert {k: v["saved_voiceprint"] for k, v in rig.read_json("speakers.json").items()} == {
        "SPEAKER_00": "Zed", "SPEAKER_01": "Dave", "SPEAKER_02": "Dave"}
    settled = rig.voiceprints.read_bytes()
    rig.log.clear()
    rig.run(relabel=True)
    assert rig.voiceprints.read_bytes() == settled
    assert [e for e in rig.log if e[0] == "notice"] == []


def test_a_session_with_no_game_speech_renders_only_the_mic_rows(tmp_path):
    rig = Rig(tmp_path, game_segments=[], diarization=([], [], np.zeros((0, 1), np.float32)))
    result = rig.run()
    assert rig.read_json("speakers.json") == {}
    assert [e for e in rig.log if e[0] == "write_clip"] == []
    assert [r["speaker"] for r in rig.read_json("transcript.json")] == ["Quinn", "Quinn"]
    assert result.lines == 2
    assert result.unnamed == []


def test_a_fully_cached_run_reads_no_config_key_it_does_not_need(tmp_path):
    rig = Rig(tmp_path, cfg={"session": {"my_name": "Quinn"}, "final": {}})
    rig.seed()
    result = rig.run()
    assert engine_calls(rig.log) == []
    assert result.lines == 4
    assert rig.text("transcript.md") == FRESH_TRANSCRIPT
