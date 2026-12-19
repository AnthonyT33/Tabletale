import json

import pytest
from process_job_fakes import GTX1060, TERMINAL, Job, terminal_events
from processing_fakes import SESSION_NAME, engine_calls, snapshot, speaker_row
from voice_fakes import break_store, voice_of, write_mv

RENDER_STARTED = {"type": "stage", "stage": "render", "status": "started"}
RENDER_DONE = {"type": "stage", "stage": "render", "status": "done"}
WRITE_STEP = {"type": "step", "step": "write_transcript"}


@pytest.fixture
def job(tmp_path):
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, gpu=GTX1060, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def processed(j, name="Zed"):
    j.rig.seed()
    rows = {"SPEAKER_00": speaker_row(name, "Speaker 1"), "SPEAKER_01": speaker_row("", "Speaker 2")}
    (j.session_dir / "speakers.json").write_text(json.dumps(rows), encoding="utf-8")


def count_calls(j):
    calls = {"make_engines": 0, "probe_gpu": 0}
    real_engines, real_probe = j.deps.make_engines, j.deps.probe_gpu

    def make_engines():
        calls["make_engines"] += 1
        return real_engines()

    def probe_gpu():
        calls["probe_gpu"] += 1
        return real_probe()
    j.deps.make_engines, j.deps.probe_gpu = make_engines, probe_gpu
    return calls


def relabel_argv(j):
    return [*j.argv(), "--relabel"]


def test_a_relabel_run_renders_the_saved_names_and_folds_voiceprints_without_engines_probes_or_token(job):
    j = job()
    processed(j)
    calls = count_calls(j)

    assert j.run(relabel_argv(j)) == 0

    assert j.events() == [RENDER_STARTED, WRITE_STEP, RENDER_DONE, {"type": "done"}]
    assert calls == {"make_engines": 0, "probe_gpu": 0}
    assert j.store.log == []
    assert engine_calls(j.rig.log) == []
    prints = json.loads(j.rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Zed"]["count"] == 1
    assert prints["Zed"]["sources"] == [f"{SESSION_NAME}/SPEAKER_00"]
    assert prints["Bryn"] == {"embedding": [3, 4, 0], "count": 1}
    assert "Zed" in j.rig.text("transcript.md")


def test_a_relabel_run_changes_only_the_sessions_results_and_the_campaign_voiceprints(job):
    j = job()
    processed(j)
    before = snapshot(j.tmp)

    assert j.run(relabel_argv(j)) == 0

    after = snapshot(j.tmp)
    session = j.session_dir.relative_to(j.tmp).as_posix()
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {f"{session}/{n}" for n in ("speakers.json", "transcript.md", "transcript.json",
                                                   "for_ai.md")} | {
        j.rig.voiceprints.relative_to(j.tmp).as_posix()}


def no_diarization(j):
    processed(j)
    (j.session_dir / "work" / "diarization.json").unlink()
    return relabel_argv(j)


def bad_campaign_file(j):
    processed(j)
    (j.campaign / "campaign.toml").write_text("[final", encoding="utf-8")
    return relabel_argv(j)


def unreadable_notes(j):
    processed(j)
    (j.session_dir / "session_notes.md").mkdir()
    return relabel_argv(j)


def redo_argument(j):
    processed(j)
    return [*j.argv(), "--redo"]


def four_arguments(j):
    processed(j)
    return [*relabel_argv(j), "--redo"]


@pytest.mark.parametrize("prepare, kind", [
    pytest.param(no_diarization, "nothing_to_relabel", id="no-diarization-file"),
    pytest.param(bad_campaign_file, "campaign_file_unusable", id="unusable-campaign-file"),
    pytest.param(unreadable_notes, "session_notes_unreadable", id="unreadable-session-notes"),
    pytest.param(redo_argument, "failed", id="a-third-argument-that-is-not-relabel"),
    pytest.param(four_arguments, "failed", id="four-arguments"),
])
def test_a_relabel_run_that_cannot_proceed_ends_with_one_error_line_exit_one_and_no_engine_call(
        job, prepare, kind):
    j = job()
    argv = prepare(j)
    calls = count_calls(j)
    before = snapshot(j.tmp)

    assert j.run(argv) == 1

    events = j.events()
    assert [e["type"] for e in terminal_events(events)] == ["error"]
    assert events[-1] == {"type": "error", "kind": kind}
    assert events[-1]["type"] in TERMINAL
    assert calls == {"make_engines": 0, "probe_gpu": 0}
    assert engine_calls(j.rig.log) == []
    assert snapshot(j.tmp) == before


def only_app_prompt_and_no_notes(j):
    j.rig.notes.unlink()


def campaign_prompt_and_notes(j):
    j.rig.prompt.write_text("CAMP\n", encoding="utf-8")


@pytest.mark.parametrize("prepare, camp_prompt", [
    pytest.param(only_app_prompt_and_no_notes, False, id="app-prompt-and-no-campaign-notes"),
    pytest.param(campaign_prompt_and_notes, True, id="campaign-prompt-and-notes"),
])
def test_the_copy_for_your_ai_text_equals_the_for_ai_file_a_relabel_run_renders(job, prepare, camp_prompt):
    from core.handoff_files import campaign_party, handoff_text
    j = job()
    processed(j)
    (j.session_dir / "session_notes.md").write_text("Zoë", encoding="utf-8")
    prepare(j)

    assert j.run(relabel_argv(j)) == 0

    text = handoff_text(j.session_dir, j.campaign, j.app_dir, campaign_party(j.app_dir, j.campaign))
    rendered = j.rig.text("for_ai.md")
    assert text == rendered
    assert rendered.startswith("CAMP" if camp_prompt else "APP PROMPT")
    assert "- Zed: Z" in rendered
    assert "Decoy" not in rendered
    assert "Zoë" in rendered


def test_a_relabel_run_renders_the_same_memory_part_the_copy_for_your_ai_text_carries(job):
    from memory_select_fakes import HEADING, lord_vael, write_store

    from core.handoff_files import campaign_party, handoff_text
    j = job()
    processed(j)
    write_store(j.campaign, [lord_vael()])
    (j.session_dir / "session_notes.md").write_text("Lord Vael waits.", encoding="utf-8")

    assert j.run(relabel_argv(j)) == 0

    rendered = j.rig.text("for_ai.md")
    assert handoff_text(j.session_dir, j.campaign, j.app_dir, campaign_party(j.app_dir, j.campaign)) == rendered
    assert HEADING in rendered
    assert "- **Lord Vael** (person, NPC)" in rendered.splitlines()


def character_voice_session(j):
    j.rig.seed()
    rows = {"SPEAKER_00": speaker_row("", "Speaker 1"),
            "SPEAKER_01": {**speaker_row("Dave", "Speaker 2"), "character": "Grimble",
                           "character_id": "person-grimble"}}
    (j.session_dir / "speakers.json").write_text(json.dumps(rows), encoding="utf-8")
    write_mv(j.campaign)


@pytest.mark.parametrize("broken", [
    pytest.param(False, id="a-the-child-links-the-person-in-its-own-campaign"),
    pytest.param(True, id="b-a-broken-memory-file-ends-in-one-error-line-and-exit-one"),
])
def test_the_relabel_child_links_a_character_voice_and_reports_a_link_failure(job, broken):
    j = job()
    character_voice_session(j)
    if broken:
        break_store(j.campaign)

    code = j.run(relabel_argv(j))

    events = j.events()
    if broken:
        assert code == 1
        assert events[-1] == {"type": "error", "kind": "voice_link_failed"}
    else:
        assert code == 0
        assert events[-1] == {"type": "done"}
        assert voice_of(j.campaign, "person-grimble") == "Dave as Grimble"
