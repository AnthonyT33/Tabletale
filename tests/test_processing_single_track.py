import pytest
from processing_fakes import Rig, dump, entry, make_cfg, seg, stages, word

ONE_SEGMENT = [seg(1.0, 2.0, " Hey you", [word(1.0, 1.4, " Hey"), word(1.5, 2.0, " you")])]
TABLE = [entry("table", 0, 0.0, 20.0), entry("table", 2, 30.0, 20.0)]


def imported_rig(tmp_path, *, source="import", cfg=None, **kwargs):
    rig = Rig(tmp_path, cfg=cfg, game_segments=ONE_SEGMENT, **kwargs)
    manifest = {"chunks": {"mic": [], "table": TABLE}, "ended": True}
    if source is not None:
        manifest["source"] = source
    dump(rig.session_dir / "manifest.json", manifest)
    return rig


def transcribe_calls(rig):
    return [e for e in rig.log if e[0] == "transcribe"]


@pytest.mark.parametrize("source", ["import", None], ids=["imported-manifest", "no-source-key"])
def test_a_session_with_no_mic_chunks_skips_the_mic_stage_and_transcribes_only_the_game_track(
        tmp_path, source):
    rig = imported_rig(tmp_path, source=source)

    rig.run()

    assert transcribe_calls(rig) == [("transcribe", "game")]
    assert rig.engines.transcribe_kwargs["game"]["word_timestamps"] is True
    assert "mic" not in rig.engines.transcribe_kwargs
    assert rig.read_json("work/mic_segments.json") == []
    assert stages(rig.log)[:3] == [("stage", "mic", "started"), ("stage", "mic", "done"),
                                   ("stage", "game", "started")]
    assert [e for e in rig.log if e[0] == "progress" and e[1] == "mic"] == []
    assert (rig.session_dir / "for_ai.md").is_file()


@pytest.mark.parametrize("source, count, expected", [
    ("import", 3, (4, 5)), ("import", 0, (0, 0)), ("import", None, (0, 0)),
    (None, 3, (3, 4)), ("Import", 3, (3, 4)), ("imported", 3, (3, 4)), (None, 0, (0, 0))])
def test_only_an_imported_session_gets_one_extra_voice_and_only_when_a_count_was_given(
        tmp_path, source, count, expected):
    rig = imported_rig(tmp_path, source=source, cfg=make_cfg(num_table_speakers=count))
    rig.seed(mic=True, words=True, diar=False)

    rig.run()

    assert [(c["min_speakers"], c["max_speakers"]) for c in rig.engines.diarize_calls] == [expected]


def test_the_header_lists_the_dungeon_master_once_even_when_a_table_voice_carries_their_name():
    from core.handoff import build_transcript
    speakers = {"SPEAKER_00": {"name": "Quinn", "placeholder": "Speaker 1"},
                "SPEAKER_01": {"name": "Ann", "placeholder": "Speaker 2"}}
    table = [{"start": 0, "end": 1.0, "speaker": "SPEAKER_00", "text": "hello"},
             {"start": 5, "end": 6.0, "speaker": "SPEAKER_01", "text": "hi"}]

    _, markdown = build_transcript("sess", [], table, speakers, "Quinn")

    assert markdown == ("# Session transcript: sess\n\n"
                        "Speakers: Quinn, Ann\n\n"
                        "[00:00:00] **Quinn:** hello\n"
                        "[00:00:05] **Ann:** hi\n")
