import json
import sys

import pytest
from process_job_fakes import (APP_PROMPT, GTX1060, GTX1660, TERMINAL, ZOE, Job, Segments,
                               full_run_events, terminal_events, without_voices)
from processing_fakes import MSG_NOTES, engine_calls, snapshot


@pytest.fixture
def job(tmp_path):
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def tree(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


def test_a_run_prints_only_ascii_protocol_lines_the_processor_events_in_order_the_skipped_file_and_done(job):
    j = job(gpu=GTX1060)
    assert j.run() == 0
    raw = j.out.getvalue().splitlines()
    assert all(line.isascii() for line in raw)
    assert any("\\u00eb" in line for line in raw)
    assert without_voices([json.loads(line) for line in raw]) == full_run_events(ZOE)


def test_a_run_uses_the_campaigns_party_notes_voiceprints_and_glossary_and_the_hardware_model(job):
    j = job(gpu=GTX1060)
    assert j.run() == 0
    rig = j.rig
    assert ("load_whisper", "large-v3-turbo", "cuda", "int8") in rig.log
    assert rig.engines.diarize_calls[0]["token"] == "hf_store"
    assert (rig.engines.diarize_calls[0]["min_speakers"], rig.engines.diarize_calls[0]["max_speakers"]) == (4, 5)
    for track in ("mic", "game"):
        kwargs = rig.engines.transcribe_kwargs[track]
        assert (kwargs["initial_prompt"], kwargs["hotwords"]) == (None, "Names: Zoë")
    handoff = rig.text("for_ai.md")
    assert handoff.startswith(APP_PROMPT.strip())
    section_one = handoff.split("# 1. Who plays whom")[1].split("# 2. ")[0]
    section_two = handoff.split("# 2. Campaign notes so far")[1].split("# 3. ")[0]
    assert [line for line in section_one.splitlines() if line] == ["- Zed: Z", "- Ann: Elf"]
    assert "CAMP NOTES" in section_two
    assert "DECOY NOTES" not in section_two
    speakers = rig.read_json("speakers.json")
    assert speakers["SPEAKER_00"]["name"] == "Bryn"
    assert speakers["SPEAKER_01"]["name"] == ""
    assert rig.read_json("transcript.json")[0]["speaker"] == "Zed"


def test_a_run_puts_the_memory_instructions_once_straight_after_the_prompt_in_for_ai_md(job):
    from core.memory_paste import MEMORY_INSTRUCTIONS
    j = job(gpu=GTX1060)
    assert j.run() == 0
    handoff = j.rig.text("for_ai.md")
    assert handoff.count(MEMORY_INSTRUCTIONS) == 1
    assert handoff.startswith(
        APP_PROMPT.strip() + "\n\n" + MEMORY_INSTRUCTIONS + "\n\n# 1. Who plays whom")


def test_a_run_puts_the_selected_memory_of_its_own_campaign_only_into_for_ai_md(job):
    from memory_select_fakes import HEADING, ent, lord_vael, write_store

    from core.handoff import MEMORY_SO_FAR_INTRO
    from core.memory_select import select_memory
    from core.memory_store import load_store
    j = job(gpu=GTX1060)
    write_store(j.campaign, [lord_vael()])
    write_store(j.tmp / "Data" / "Other", [ent("person-mira", "Mira")])
    notes = "Lord Vael and Mira."
    (j.session_dir / "session_notes.md").write_text(notes, encoding="utf-8")

    assert j.run() == 0

    handoff = j.rig.text("for_ai.md")
    body = select_memory(load_store(j.campaign), j.rig.text("transcript.md"), notes)
    assert "- **Lord Vael** (person, NPC)" in body.splitlines()
    part = HEADING + "\n\n" + MEMORY_SO_FAR_INTRO + "\n\n" + body + "\n\n# 3. Session notes"
    assert handoff.count(part) == 1
    assert "**Mira**" not in handoff


@pytest.mark.parametrize("gpu, tier, expected", [
    pytest.param(None, None, ("small", "cpu", "int8"), id="no-gpu-eight-cores"),
    pytest.param(GTX1660, None, ("large-v3-turbo", "cuda", "int8_float16"), id="gtx-1660"),
    pytest.param(GTX1060, "fastest", ("small", "cuda", "int8"), id="gtx-1060-with-the-fastest-tier-chosen"),
    pytest.param(RuntimeError("no nvidia-smi"), None, ("small", "cpu", "int8"), id="probe-raises"),
])
def test_the_whisper_model_device_and_compute_type_come_from_the_hardware_and_settings_not_the_config(
        job, gpu, tier, expected):
    from core.hardware import HardwareFacts, assess
    from core.model_download import WHISPER_REPOS, models_to_download
    from core.settings import load_settings, update_settings
    j = job(gpu=gpu)
    if tier:
        update_settings(j.settings_dir, final_tier=tier)
    assert j.run() == 0
    assert [e for e in j.rig.log if e[0] == "load_whisper"] == [("load_whisper", *expected)]
    facts = HardwareFacts(None if isinstance(gpu, BaseException) else gpu, 8, 0)
    wanted = [i.repo for i in models_to_download(load_settings(j.settings_dir), assess(facts))
              if i.cache == "hub"][0]
    assert next(name for name, repo in WHISPER_REPOS.items() if repo == wanted) == expected[0]


@pytest.mark.parametrize("token, config_token, environ, store_fail, expected", [
    pytest.param("hf_store", "cfg-tok", {}, (), "hf_store", id="keyring-first"),
    pytest.param(None, "cfg-tok", {}, (), "cfg-tok", id="then-the-config"),
    pytest.param(None, "", {"HF_TOKEN": "env-tok"}, (), "env-tok", id="then-the-environment"),
    pytest.param("hf_store", "cfg-tok", {}, ("get",), "cfg-tok", id="a-keyring-error-counts-as-no-token"),
])
def test_the_token_reaching_speaker_identification_is_the_keyring_then_the_config_then_the_environment(
        job, token, config_token, environ, store_fail, expected):
    j = job(token=token, config_token=config_token, environ=environ, store_fail=store_fail,
            gpu=GTX1060)
    assert j.run() == 0
    assert j.rig.engines.diarize_calls[0]["token"] == expected


def test_no_token_anywhere_stops_with_no_token_before_any_engine_call_and_writes_nothing(job, tmp_path):
    j = job(token=None, config_token="", environ={}, gpu=GTX1060)
    before = snapshot(tmp_path)
    assert j.run() == 1
    assert j.events() == [{"type": "error", "kind": "no_token"}]
    assert engine_calls(j.rig.log) == []
    assert snapshot(tmp_path) == before


def test_no_token_is_fine_when_the_speaker_work_is_already_cached(job):
    j = job(token=None, config_token="", environ={}, gpu=GTX1060)
    j.rig.seed()
    assert j.run() == 0
    assert j.events()[-1] == {"type": "done"}
    assert engine_calls(j.rig.log) == []
    assert (j.session_dir / "for_ai.md").is_file()


def bad_campaign_file(j):
    (j.campaign / "campaign.toml").write_text("[final", encoding="utf-8")


def unreadable_notes(j):
    j.rig.seed()
    (j.session_dir / "session_notes.md").mkdir()


def diarize_crash(j):
    j.rig.engines.diarize_error = RuntimeError("boom-detail")


def diarize_unavailable(j):
    from core.processing import ProcessingError
    j.rig.engines.diarize_error = ProcessingError("diarization_model_unavailable", "SECRET-TEXT")


def outside_sessions(j):
    loose = j.tmp / "loose" / "S1"
    loose.mkdir(parents=True)
    (loose / "manifest.json").write_bytes((j.session_dir / "manifest.json").read_bytes())
    return [str(loose), str(j.settings_dir)]


def no_manifest(j):
    empty = j.campaign / "sessions" / "empty"
    empty.mkdir()
    return [str(empty), str(j.settings_dir)]


def one_argument(j):
    return [str(j.session_dir)]


FAILED = [{"type": "error", "kind": "failed"}]
RENDER = {"type": "stage", "stage": "render", "status": "started"}
WRITE_STEP = {"type": "step", "step": "write_transcript"}


@pytest.mark.parametrize("tweak, tail, no_engines", [
    pytest.param(bad_campaign_file, [{"type": "error", "kind": "campaign_file_unusable"}], True,
                 id="unusable-campaign-file"),
    pytest.param(unreadable_notes, [RENDER, WRITE_STEP, {"type": "error", "kind": "session_notes_unreadable"}],
                 False, id="unreadable-session-notes"),
    pytest.param(diarize_crash, [{"type": "error", "kind": "failed"}], False, id="any-other-exception"),
    pytest.param(diarize_unavailable,
                 [{"type": "error", "kind": "diarization_model_unavailable"}], False,
                 id="a-processing-error-keeps-its-kind"),
    pytest.param(outside_sessions, FAILED, True, id="folder-not-under-sessions"),
    pytest.param(no_manifest, FAILED, True, id="folder-without-a-manifest"),
    pytest.param(one_argument, FAILED, True, id="one-argument"),
])
def test_every_failure_ends_with_exactly_one_error_line_without_message_text_and_exit_code_one(
        job, tweak, tail, no_engines):
    j = job(gpu=GTX1060)
    argv = tweak(j)
    before = tree(j.tmp)
    assert j.run(argv) == 1
    events = j.events()
    assert len(terminal_events(events)) == 1
    assert events[-len(tail):] == tail
    assert events[-1]["type"] in TERMINAL
    for text in ("boom-detail", "SECRET-TEXT", MSG_NOTES, "Couldn't"):
        assert text not in j.out.getvalue()
    if no_engines:
        assert engine_calls(j.rig.log) == []
        assert tree(j.tmp) == before


@pytest.mark.parametrize("action, outcome", [
    pytest.param("cancel\n", "cancelled", id="a-cancel-line"),
    pytest.param("eof", "cancelled", id="b-the-pipe-closes"),
    pytest.param("hello\n", "done", id="c-any-other-line-is-ignored"),
])
def test_a_cancel_line_or_stdin_closing_stops_the_run_and_any_other_line_does_not(job, action, outcome):
    j = job(gpu=GTX1060)

    def act():
        j.pipe.close_write() if action == "eof" else j.pipe.write(action)
    j.rig.engines.mic_segments = Segments(101, after_first=act)

    code = j.run()

    events = j.events()
    assert [e["type"] for e in terminal_events(events)] == [outcome]
    assert events[-1]["type"] == outcome
    if outcome == "cancelled":
        assert code == 1
        assert j.rig.engines.pulled["mic"] < 101
        assert not (j.session_dir / "for_ai.md").exists()
    else:
        assert code == 0
        assert j.rig.engines.pulled["mic"] == 101
        assert (j.session_dir / "for_ai.md").is_file()


def test_engine_output_goes_to_stderr_during_the_run_and_stdout_is_restored_afterwards(job, capsys):
    j = job(gpu=GTX1060)
    before = sys.stdout
    assert j.run() == 0
    assert j.rig.engines.stdout_was_stderr is True
    assert "noise" not in j.out.getvalue()
    assert sys.stdout is before
    assert "noise" in capsys.readouterr().err


def test_the_token_never_appears_in_output_or_files_and_only_the_sessions_own_results_change(
        job, capsys, tmp_path):
    secret = "hf_secretXYZ"
    j = job(token=secret, gpu=GTX1060)
    before = snapshot(tmp_path)
    assert j.run() == 0
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err + j.out.getvalue()
    after = snapshot(tmp_path)
    assert all(secret.encode() not in data for data in after.values())
    session = j.session_dir.relative_to(tmp_path).as_posix() + "/"
    results = {"speakers.json", "transcript.md", "transcript.json", "for_ai.md"}
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed
    assert "Data/processing_times.json" in changed
    for key in changed - {"Data/processing_times.json"}:
        assert key.startswith(session), key
        rest = key[len(session):]
        assert rest in results or rest.startswith(("work/", "speakers/")), key
