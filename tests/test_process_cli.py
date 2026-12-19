import sys

import pytest
from processing_fakes import BAD_ERROR, BAD_FILE, PROMPT, Rig, engine_calls, make_cfg, msg_campaign, snapshot
from test_cli_parity import make_app, make_session, run_process

NOTHING_TO_RELABEL = "Nothing to relabel yet. Run process.py on the session first."


def run_main(monkeypatch, rig, *extra_args):
    import process
    monkeypatch.setattr(process, "load_config", lambda: rig.cfg)
    monkeypatch.setattr(process, "make_engines", lambda: rig.engines)
    monkeypatch.setattr(process, "VOICEPRINTS", rig.voiceprints)
    monkeypatch.setattr(process, "PROMPT", rig.prompt)
    monkeypatch.setattr(process, "NOTES", rig.notes)
    monkeypatch.setattr(sys, "argv", ["process.py", str(rig.session_dir), *extra_args])
    process.main()


def fresh_stdout(sd):
    return (
        "Loading Whisper m-test...\n"
        "\r  your mic:  20.0%\r  your mic:  80.0%\r  your mic: 100.0%\n"
        f"  skipping unreadable {BAD_FILE}: {BAD_ERROR}\n"
        "\r  game audio:   4.0%\r  game audio:  44.0%\r  game audio:  60.0%\r  game audio: 100.0%\n"
        "Identifying speakers in the game audio...\n"
        f"\nDone: {sd / 'transcript.md'} (4 lines)\n"
        f"For AI: {sd / 'for_ai.md'}\n"
        f"2 speaker(s) still unnamed. Listen to the clips in {sd / 'speakers'},\n"
        f'put names in speakers.json, then run:  python process.py "{sd}" --relabel\n')


def test_a_fresh_run_prints_the_loading_line_skip_notice_progress_lines_and_summary_exactly(
        tmp_path, monkeypatch, capsys):
    rig = Rig(tmp_path)
    run_main(monkeypatch, rig)
    assert capsys.readouterr().out == fresh_stdout(rig.session_dir.resolve())


def test_a_fresh_speaker_stage_with_a_note_prints_the_voices_line_and_the_note_to_stderr_and_leaves_stdout_alone(
        tmp_path, monkeypatch, capsys):
    from app.messages import MESSAGES
    note = "Found only 2 clusters. The speaker count may be wrong."
    rig = Rig(tmp_path, notes=[note])
    run_main(monkeypatch, rig)
    captured = capsys.readouterr()

    assert captured.out == fresh_stdout(rig.session_dir.resolve())
    assert MESSAGES["voices_below"].format(found=2, low=3, high=4) in captured.err
    assert note in captured.err


def test_a_zero_length_progress_total_prints_one_hundred_percent_instead_of_dividing(
        tmp_path, monkeypatch, capsys):
    rig = Rig(tmp_path, mic_duration=0, game_duration=0)
    run_main(monkeypatch, rig)
    out = capsys.readouterr().out
    assert "\r  your mic: 100.0%\r  your mic: 100.0%\n" in out
    assert "\r  game audio: 100.0%\r  game audio: 100.0%\n" in out


def test_relabel_without_a_speakers_file_exits_with_status_one_and_the_plain_message(tmp_path):
    app = make_app(tmp_path / "app")
    session = make_session(app)
    result = run_process(app, str(session), "--relabel")
    assert result.returncode == 1
    assert result.stderr == NOTHING_TO_RELABEL + "\n"
    assert result.stdout == ""


@pytest.mark.parametrize("kind, message", [
    ("no_token", "Speaker identification needs a Hugging Face token. See README, step 4."),
    ("diarization_model_unavailable",
     "Couldn't download pyannote/speaker-diarization-3.1. Check the token and that you accepted "
     "the model terms (README, step 4)."),
])
def test_a_processing_error_ends_the_command_with_exactly_its_message(tmp_path, monkeypatch, kind, message):
    from core.processing import ProcessingError
    rig = Rig(tmp_path, cfg=make_cfg(), diarize_error=ProcessingError(kind, message))
    with pytest.raises(SystemExit) as caught:
        run_main(monkeypatch, rig)
    assert caught.value.code == message


CAMPAIGN_FILE = """\
[party]
"Zed" = "Z"

[final]
num_table_speakers = 4
initial_prompt = "Strahd, Zoë"
hf_token = "hf_campaign"
model = "m-campaign"
"""


def test_the_campaign_file_two_folders_above_the_session_sets_party_dm_speaker_count_and_glossary_only(
        tmp_path, monkeypatch):
    rig = Rig(tmp_path, cfg=make_cfg())
    campaign = rig.root / "campaign.toml"
    campaign.write_text(CAMPAIGN_FILE, encoding="utf-8")
    campaign_before = campaign.read_bytes()
    run_main(monkeypatch, rig)
    assert (rig.engines.diarize_calls[0]["min_speakers"], rig.engines.diarize_calls[0]["max_speakers"]) == (4, 5)
    assert rig.engines.diarize_calls[0]["token"] == "cfg-tok"
    for track in ("mic", "game"):
        kwargs = rig.engines.transcribe_kwargs[track]
        assert (kwargs["initial_prompt"], kwargs["hotwords"]) == (None, "Strahd, Zoë")
    assert [e[1] for e in rig.log if e[0] == "load_whisper"] == ["m-test"]
    handoff = rig.text("for_ai.md")
    section_one = handoff.split("# 1. Who plays whom")[1].split("# 2. ")[0]
    assert "- Zed: Z" in section_one
    assert "Quinn" not in section_one
    assert "Dave" not in section_one
    assert handoff.startswith(PROMPT.strip())
    rows = rig.read_json("transcript.json")
    assert rows[0]["speaker"] == "Zed"
    assert "Quinn" not in {r["speaker"] for r in rows}
    assert campaign.read_bytes() == campaign_before


@pytest.mark.parametrize("text", ["[final", '[final]\nnum_table_speakers = "4"\n', '[party]\n"Zed" = 5\n'],
                         ids=["syntax-error", "count-is-a-string", "party-character-is-not-text"])
def test_an_unusable_campaign_file_ends_the_command_with_its_message_before_any_engine_runs(
        tmp_path, monkeypatch, text):
    rig = Rig(tmp_path, cfg=make_cfg())
    (rig.root / "campaign.toml").write_text(text, encoding="utf-8")
    before = snapshot(rig.root)
    with pytest.raises(SystemExit) as caught:
        run_main(monkeypatch, rig)
    assert caught.value.code == msg_campaign(
        str(rig.session_dir.resolve().parent.parent / "campaign.toml"))
    assert engine_calls(rig.log) == []
    assert snapshot(rig.root) == before
