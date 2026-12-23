import json

import pytest
from processing_fakes import DIARIZATION, make_cfg, speaker_row
from resplit_fakes import prepare_resplit, processed_rig

STORED = b'{"person":"Ann"}'
MIC_TEXTS = {"Welcome to Zo\u00eb's bridge", "Roll for initiative."}


def as_folder(path):
    path.mkdir()


def holding(text):
    def apply(path):
        path.write_text(text, encoding="utf-8")
    return apply


@pytest.mark.parametrize("arrange, expected", [
    pytest.param(lambda path: None, None, id="missing"),
    pytest.param(as_folder, None, id="a-folder"),
    pytest.param(holding("{not json"), None, id="not-json"),
    pytest.param(holding('["Zed"]'), None, id="a-list"),
    pytest.param(holding('{"person": 5}'), None, id="a-number"),
    pytest.param(holding('{"person": ""}'), None, id="empty"),
    pytest.param(holding('{"person": "  "}'), None, id="blank"),
    pytest.param(holding('{"person": "-"}'), None, id="the-noise-mark"),
    pytest.param(holding('{"person": " Zo\u00eb "}'), "Zo\u00eb", id="a-name-with-spaces-round-it"),
])
def test_the_stored_mic_name_is_read_only_when_the_file_holds_a_usable_one(tmp_path, arrange, expected):
    from core.mic_person import read_mic_person
    arrange(tmp_path / "mic_person.json")

    assert read_mic_person(tmp_path) == expected


def test_saving_an_unusable_mic_name_is_refused_and_keeps_the_stored_one(tmp_path):
    from core.mic_person import save_mic_person
    save_mic_person(tmp_path, "Zo\u00eb")

    for refused in ("", "  ", "-", 5, None):
        with pytest.raises(ValueError):
            save_mic_person(tmp_path, refused)

    assert json.loads((tmp_path / "mic_person.json").read_text(encoding="utf-8")) == {"person": "Zo\u00eb"}


def session_without_a_table_ann(tmp_path):
    """No table voice is called Ann, so any "Ann" in the output comes from the microphone."""
    rig = processed_rig(tmp_path)
    (rig.session_dir / "speakers.json").write_text(
        json.dumps({label: speaker_row(name, label) for label, name in zip(DIARIZATION[1], ("Zed", "Cy"),
                                                                             strict=True)}), encoding="utf-8")
    return rig


def mic_speakers(rig):
    return [r["speaker"] for r in rig.read_json("transcript.json") if r["text"] in MIC_TEXTS]


@pytest.mark.parametrize("options", [
    pytest.param({}, id="plain"),
    pytest.param({"relabel": True}, id="relabel"),
    pytest.param({"redo": True}, id="redo"),
    pytest.param({"resplit": 2}, id="resplit"),
])
def test_every_kind_of_run_names_the_mic_lines_with_the_stored_person(tmp_path, options):
    rig = session_without_a_table_ann(tmp_path)
    path = rig.session_dir / "mic_person.json"
    path.write_bytes(STORED)
    proc = prepare_resplit(rig, DIARIZATION) if "resplit" in options else rig.processor()

    proc.run(**options)

    assert mic_speakers(rig) == ["Ann", "Ann"]
    assert "Quinn" not in [r["speaker"] for r in rig.read_json("transcript.json")]
    speakers_line = next(line for line in rig.text("transcript.md").splitlines() if line.startswith("Speakers:"))
    assert speakers_line.startswith("Speakers: Ann,")
    assert "**Ann:** Roll for initiative." in rig.text("for_ai.md")
    assert path.read_bytes() == STORED


@pytest.mark.parametrize("content", [
    pytest.param(None, id="no-file"),
    pytest.param(b'{"person": "-"', id="damaged"),
])
def test_without_a_readable_stored_name_the_mic_lines_keep_the_configured_one(tmp_path, content):
    from core.mic_person import mic_person
    rig = session_without_a_table_ann(tmp_path)
    if content is not None:
        (rig.session_dir / "mic_person.json").write_bytes(content)

    rig.run()

    assert mic_speakers(rig) == ["Quinn", "Quinn"]
    assert mic_person(rig.session_dir, make_cfg()) == "Quinn"
