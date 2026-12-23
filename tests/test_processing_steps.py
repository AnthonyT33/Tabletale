from pathlib import Path

import pytest
from processing_fakes import BAD_ERROR, BAD_FILE, Rig, dump, entry, make_cfg, seg, snapshot, word
from resplit_fakes import processed_rig

ONE_SEGMENT = [seg(1.0, 2.0, " Hey you", [word(1.0, 1.4, " Hey"), word(1.5, 2.0, " you")])]
TABLE = [entry("table", 0, 0.0, 20.0), entry("table", 2, 30.0, 20.0)]

SPEAKER_SUB_STEPS = ("speakers_segmentation", "speakers_counting", "speakers_embeddings",
                     "speakers_grouping", "speakers_combining")
ALL_STEPS = ("load_speech_model", "read_mic_audio", "transcribe_mic", "read_game_audio",
             "transcribe_game", "find_speakers", *SPEAKER_SUB_STEPS, "write_transcript")
FRESH_RUN_STEPS = tuple(step for step in ALL_STEPS if step not in SPEAKER_SUB_STEPS)


def test_the_step_ids_are_a_closed_ordered_tuple_of_the_twelve_real_pieces_of_work():
    from core.processing import SPEAKER_STEPS, STEPS
    assert STEPS == ALL_STEPS
    assert SPEAKER_STEPS == SPEAKER_SUB_STEPS


def test_a_fresh_run_reports_each_step_immediately_before_the_work_it_names_and_loads_the_model_once(tmp_path):
    rig = Rig(tmp_path)
    rig.processor(on_step=rig.events.on_step).run()
    sd = rig.session_dir
    assert rig.log == [
        ("stage", "mic", "started"),
        ("step", "load_speech_model"),
        ("load_whisper", "m-test", "cpu", "int8"),
        ("step", "read_mic_audio"),
        ("read", sd / "mic/chunk_00000.flac"), ("read", sd / "mic/chunk_00001.flac"),
        ("step", "transcribe_mic"),
        ("transcribe", "mic"),
        ("progress", "mic", 2.0, 10.0), ("progress", "mic", 8.0, 10.0), ("progress", "mic", 1, 1),
        ("stage", "mic", "done"),
        ("stage", "game", "started"),
        ("step", "read_game_audio"),
        ("read", sd / "table/chunk_00000.flac"), ("read", sd / "table/chunk_00001.flac"),
        ("notice", "chunk_skipped", (BAD_FILE, BAD_ERROR)),
        ("read", sd / "table/chunk_00002.flac"),
        ("step", "transcribe_game"),
        ("transcribe", "game"),
        ("progress", "game", 2.0, 50.0), ("progress", "game", 22.0, 50.0),
        ("progress", "game", 30.0, 50.0), ("progress", "game", 1, 1),
        ("stage", "game", "done"),
        ("release_memory",),
        ("stage", "speakers", "started"),
        ("step", "find_speakers"),
        ("diarize",),
        ("write_clip", sd / "speakers/SPEAKER_00.flac"), ("write_clip", sd / "speakers/SPEAKER_01.flac"),
        ("stage", "speakers", "done"),
        ("notice", "voices", {"found": 2, "min": 3, "max": 4, "notes": [],
                             "players": 3, "source": "campaign"}),
        ("stage", "render", "started"),
        ("step", "write_transcript"),
        ("stage", "render", "done"),
    ]


def run_mic_cached(tmp_path):
    rig = Rig(tmp_path)
    rig.seed(words=False, diar=False)
    rig.processor(on_step=rig.events.on_step).run()
    return rig


def run_empty_mic_track(tmp_path):
    rig = Rig(tmp_path, game_segments=ONE_SEGMENT)
    dump(rig.session_dir / "manifest.json", {"chunks": {"mic": [], "table": TABLE}, "ended": True})
    rig.processor(on_step=rig.events.on_step).run()
    return rig


def run_diarization_missing(tmp_path):
    rig = Rig(tmp_path)
    rig.seed(diar=False)
    rig.processor(on_step=rig.events.on_step).run()
    return rig


def run_everything_cached(tmp_path):
    rig = Rig(tmp_path)
    rig.seed()
    rig.processor(on_step=rig.events.on_step).run()
    return rig


def run_without_a_token(tmp_path):
    from core.processing import ProcessingError
    rig = Rig(tmp_path, cfg=make_cfg(hf_token=""))
    rig.seed(diar=False)
    with pytest.raises(ProcessingError) as caught:
        rig.processor(on_step=rig.events.on_step).run()
    assert caught.value.kind == "no_token"
    return rig


def run_resplit(tmp_path):
    rig = processed_rig(tmp_path)
    rig.log.clear()
    rig.processor(on_step=rig.events.on_step).run(resplit=3)
    return rig


def run_relabel(tmp_path):
    rig = processed_rig(tmp_path)
    rig.log.clear()
    rig.processor(engines=None, on_step=rig.events.on_step).run(relabel=True)
    return rig


@pytest.mark.parametrize("scenario, expected", [
    pytest.param(run_mic_cached, ["load_speech_model", "read_game_audio", "transcribe_game",
                                  "find_speakers", "write_transcript"], id="mic-cached"),
    pytest.param(run_empty_mic_track, ["load_speech_model", "read_game_audio", "transcribe_game",
                                       "find_speakers", "write_transcript"], id="empty-mic-track"),
    pytest.param(run_diarization_missing, ["read_game_audio", "find_speakers", "write_transcript"],
                 id="only-diarization-missing"),
    pytest.param(run_everything_cached, ["write_transcript"], id="everything-cached"),
    pytest.param(run_without_a_token, ["read_game_audio"], id="no-token-stops-before-find-speakers"),
    pytest.param(run_resplit, ["read_game_audio", "find_speakers", "write_transcript"], id="resplit"),
    pytest.param(run_relabel, ["write_transcript"], id="relabel"),
])
def test_only_the_work_that_really_runs_gets_a_step(tmp_path, scenario, expected):
    rig = scenario(tmp_path)
    assert [e[1] for e in rig.log if e[0] == "step"] == expected


def portable(log, root):
    return [tuple(str(item.relative_to(root)) if isinstance(item, Path) else item for item in entry)
            for entry in log]


def test_a_callback_that_raises_on_every_step_changes_nothing_about_the_run(tmp_path):
    plain = Rig(tmp_path / "plain")
    expected = plain.run()
    calls = []

    def explode(step):
        calls.append(step)
        raise RuntimeError("boom")

    guarded = Rig(tmp_path / "guarded")
    result = guarded.processor(on_step=explode).run()

    assert calls == list(FRESH_RUN_STEPS)
    assert (result.lines, result.unnamed) == (expected.lines, expected.unnamed)
    assert portable(guarded.log, guarded.root) == portable(plain.log, plain.root)
    assert snapshot(guarded.root) == snapshot(plain.root)
