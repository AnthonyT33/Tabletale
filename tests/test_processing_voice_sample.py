import json
import sys

import numpy as np
import pytest
from processing_fakes import MANIFEST, SESSION_NAME, Rig, dump, snapshot
from resplit_fakes import prepare_resplit, processed_rig
from voice_sample_fakes import INFO_NAME, write_sample

pytest.importorskip("soundfile")

CLOSEST_TO_B = [6, 8, 1]
CLOSEST_TO_B_FRESH = [0, 1, 10]
FAR_FROM_EVERY_VOICE = [0, -0.916515, 0.4]
NAMES_FROM_VOICEPRINTS = ["", "Bryn", ""]
A, B, C = "SPEAKER_00", "SPEAKER_01", "SPEAKER_02"


def sample_rig(root, *, vector=CLOSEST_TO_B, source="import", person="Jordan", sha=None, **engine_kwargs):
    rig = processed_rig(root, source=source, voice_vector=vector, **engine_kwargs)
    audio = write_sample(rig.root, 12, person=person, sha=sha)
    return rig, audio


def resplit_proc(rig, campaign=True):
    prepare_resplit(rig)
    return rig.processor(campaign_dir=rig.root if campaign else None)


def recorded(rig):
    return rig.read_json("work/diarization.json").get("voice_sample", "absent")


def names(rig):
    rows = rig.read_json("speakers.json")
    return [rows[label]["name"] for label in (A, B, C)]


def control_uses_the_sample(root):
    rig, _ = sample_rig(root)
    resplit_proc(rig).run(resplit=4)
    assert recorded(rig)["outcome"] == "matched"
    assert len(rig.engines.voice_calls) == 1


def test_a_first_processing_of_an_import_records_the_match_and_names_that_voice_after_the_person(tmp_path):
    rig = Rig(tmp_path, voice_vector=CLOSEST_TO_B_FRESH)
    dump(rig.session_dir / "manifest.json", {**MANIFEST, "source": "import"})
    audio = write_sample(rig.root, 12, person="Jordan")

    result = rig.processor(campaign_dir=rig.root).run()

    assert result is not None
    assert recorded(rig) == {"person": "Jordan", "outcome": "matched", "label": B, "similarity": 0.995}
    row = rig.read_json("speakers.json")[B]
    assert row["name"] == "Jordan" and row["matched_voiceprint"] is None
    assert "character" not in row
    (call,) = rig.engines.voice_calls
    assert np.array_equal(call["audio"], audio)
    assert (call["token"], call["device"]) == ("cfg-tok", "cpu")
    assert (call["token"], call["device"]) == (rig.engines.diarize_calls[0]["token"],
                                               rig.engines.diarize_calls[0]["device"])


def test_a_resplit_of_an_import_names_the_matched_voice_and_never_touches_the_voiceprints(tmp_path):
    rig, audio = sample_rig(tmp_path)
    before = rig.voiceprints.read_bytes()

    resplit_proc(rig).run(resplit=4)

    assert recorded(rig) == {"person": "Jordan", "outcome": "matched", "label": B, "similarity": 0.995}
    rows = rig.read_json("speakers.json")
    assert rows[B]["name"] == "Jordan" and rows[B]["matched_voiceprint"] is None
    assert names(rig) == ["", "Jordan", ""]
    (call,) = rig.engines.voice_calls
    assert np.array_equal(call["audio"], audio)
    assert call["token"] == "cfg-tok" and call["device"] == "cpu"
    assert rig.voiceprints.read_bytes() == before


@pytest.mark.parametrize("case", ["live", "other-source-word", "no-campaign-folder", "no-sample-json"])
def test_a_run_that_is_not_an_import_in_a_campaign_with_a_sample_never_asks_the_engine_or_records_one(
        tmp_path, case):
    control_uses_the_sample(tmp_path / "control")
    source = {"live": None, "other-source-word": "imported"}.get(case, "import")
    rig, _ = sample_rig(tmp_path / "case", source=source)
    if case == "no-sample-json":
        (rig.root / INFO_NAME).unlink()

    resplit_proc(rig, campaign=case != "no-campaign-folder").run(resplit=4)

    assert rig.engines.voice_calls == []
    assert recorded(rig) == "absent"
    assert names(rig) == NAMES_FROM_VOICEPRINTS


def test_an_engine_that_finds_no_speech_in_the_sample_is_recorded_as_no_speech(tmp_path):
    rig, _ = sample_rig(tmp_path, vector=None)

    resplit_proc(rig).run(resplit=4)

    assert recorded(rig) == {"person": "Jordan", "outcome": "no_speech", "label": None, "similarity": None}
    assert names(rig) == NAMES_FROM_VOICEPRINTS


def test_a_sample_that_is_below_the_match_threshold_is_recorded_as_no_match_with_its_best_similarity(tmp_path):
    rig, _ = sample_rig(tmp_path, vector=FAR_FROM_EVERY_VOICE)

    resplit_proc(rig).run(resplit=4)

    assert recorded(rig) == {"person": "Jordan", "outcome": "no_match", "label": None, "similarity": 0.4}
    assert names(rig) == NAMES_FROM_VOICEPRINTS


def test_a_sample_whose_audio_no_longer_matches_its_hash_is_unreadable_and_the_engine_is_not_asked(tmp_path):
    rig, _ = sample_rig(tmp_path, sha="0" * 64)

    resplit_proc(rig).run(resplit=4)

    assert recorded(rig) == {"person": None, "outcome": "unreadable", "label": None, "similarity": None}
    assert rig.engines.voice_calls == []
    assert names(rig) == NAMES_FROM_VOICEPRINTS


def test_an_engine_that_breaks_on_the_sample_is_recorded_as_failed_and_the_run_still_finishes(tmp_path, capsys):
    rig, _ = sample_rig(tmp_path, voice_error=RuntimeError("secret-detail"))

    result = resplit_proc(rig).run(resplit=4)

    assert result is not None
    assert recorded(rig) == {"person": "Jordan", "outcome": "failed", "label": None, "similarity": None}
    assert names(rig) == NAMES_FROM_VOICEPRINTS
    err = capsys.readouterr().err
    assert "RuntimeError" in err
    assert "secret-detail" not in err


@pytest.mark.parametrize("how", ["model-unavailable", "cancel"])
def test_a_resplit_that_cannot_embed_the_sample_or_is_cancelled_meanwhile_leaves_the_session_untouched(
        tmp_path, how):
    from core.processing import ProcessingCancelled, ProcessingError
    rig, _ = sample_rig(tmp_path)
    proc = resplit_proc(rig)
    before = snapshot(rig.root)
    if how == "cancel":
        rig.engines.voice_hook = proc.cancel
        expected = ProcessingCancelled
    else:
        rig.engines.voice_error = ProcessingError("diarization_model_unavailable", "model unavailable")
        expected = ProcessingError

    with pytest.raises(expected) as caught:
        proc.run(resplit=4)

    if how == "model-unavailable":
        assert caught.value.kind == "diarization_model_unavailable"
    assert snapshot(rig.root) == before


def set_voiceprints(rig, prints):
    rig.voiceprints.write_text(json.dumps(prints), encoding="utf-8")


NEAR_A = [0.43589, 0, 0.9]


def test_the_sample_beats_voiceprints_and_a_plain_voiceprint_of_the_same_person_names_no_other_voice(tmp_path):
    rig, _ = sample_rig(tmp_path)
    set_voiceprints(rig, {"jordan": {"embedding": NEAR_A, "count": 1},
                          "Zed": {"embedding": [-3, 4, 0], "count": 1}})

    resplit_proc(rig).run(resplit=4)

    assert names(rig) == ["", "Jordan", "Zed"]


def test_a_character_voiceprint_of_the_same_player_still_names_its_own_voice(tmp_path):
    rig, _ = sample_rig(tmp_path)
    set_voiceprints(rig, {"Jordan as Strahd": {"embedding": NEAR_A, "count": 1, "player": "Jordan",
                                               "character": "Strahd"}})

    resplit_proc(rig).run(resplit=4)

    rows = rig.read_json("speakers.json")
    assert rows[A]["name"] == "Jordan" and rows[A]["character"] == "Strahd"
    assert rows[B]["name"] == "Jordan" and "character" not in rows[B]


def test_a_voice_renamed_after_the_sample_named_it_keeps_the_new_name_through_a_relabel(tmp_path):
    rig, _ = sample_rig(tmp_path)
    resplit_proc(rig).run(resplit=4)
    assert names(rig) == ["", "Jordan", ""]
    rows = rig.read_json("speakers.json")
    rows[B]["name"] = "Ann"
    dump(rig.session_dir / "speakers.json", rows)

    rig.processor(campaign_dir=rig.root).run(relabel=True)

    assert names(rig) == ["", "Ann", ""]
    assert len(rig.engines.voice_calls) == 1
    assert "Jordan" not in json.loads(rig.voiceprints.read_text(encoding="utf-8"))


def test_a_voice_kept_as_the_person_is_saved_as_that_persons_plain_voiceprint_by_a_relabel(tmp_path):
    rig, _ = sample_rig(tmp_path)
    resplit_proc(rig).run(resplit=4)

    rig.processor(campaign_dir=rig.root).run(relabel=True)

    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Jordan"]["sources"] == [f"{SESSION_NAME}/{B}"]
    assert "player" not in prints["Jordan"]


def run_main(monkeypatch, rig):
    import process
    monkeypatch.setattr(process, "load_config", lambda: rig.cfg)
    monkeypatch.setattr(process, "make_engines", lambda: rig.engines)
    monkeypatch.setattr(process, "VOICEPRINTS", rig.voiceprints)
    monkeypatch.setattr(process, "PROMPT", rig.prompt)
    monkeypatch.setattr(process, "NOTES", rig.notes)
    monkeypatch.setattr(sys, "argv", ["process.py", str(rig.session_dir)])
    process.main()


def test_the_command_line_run_of_an_import_prints_the_same_and_ignores_the_campaigns_sample(
        tmp_path, monkeypatch, capsys):
    control_uses_the_sample(tmp_path / "control")
    capsys.readouterr()
    outputs = []
    for name, with_sample in (("with", True), ("without", False)):
        rig = Rig(tmp_path / name, voice_vector=CLOSEST_TO_B_FRESH)
        dump(rig.session_dir / "manifest.json", {**MANIFEST, "source": "import"})
        if with_sample:
            write_sample(rig.root, 12)
        run_main(monkeypatch, rig)
        outputs.append(capsys.readouterr().out.replace(str(rig.session_dir.resolve()), "<S>"))
        assert rig.engines.voice_calls == []
        assert "voice_sample" not in rig.read_json("work/diarization.json")

    assert outputs[0] == outputs[1]
