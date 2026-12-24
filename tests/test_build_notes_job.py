"""The notes child: its event lines, the model it starts, how each failure ends and what cancel keeps."""
import json

import pytest
from ai_pass_helpers import (chunk_obj, fact, session_rows, snapshot, table_lines, write_transcript)
from build_notes_fakes import EIGHT_GB, SESSION, NotesJob, write_party
from local_ai_fakes import LARGE, MODEL, engine_dir, model_path
from memory_fakes import FIRST_SESSION_BLOCK, paste
from memory_select_fakes import break_memory, ent, write_store

SECRET = "ZEBRA-SECRET C:\\Users\\Zelphira\\take.flac"
NOT_NAMED = "The game master is not named in the campaign settings."


def step(step_id):
    return {"type": "step", "step": step_id}


def progress(done, total):
    return {"type": "step_progress", "done": done, "total": total}


def store_of(job):
    from core.memory_store import load_store
    return load_store(job.campaign)


def memory_of(job):
    memory = job.campaign / "memory"
    return snapshot(memory) if memory.is_dir() else {}


def backups(job):
    folder = job.campaign / "memory_backups"
    return sorted(folder.iterdir()) if folder.is_dir() else []


def strings_in(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings_in(item)


def part_two_with_a_rejected_fact():
    two = chunk_obj(2)
    two["facts"] = [fact("Thornwick", "The gate of Thornwick is cursed.", 70, "dm"), *two["facts"]]
    return two


@pytest.mark.parametrize("rows, replies, parts, counts", [
    pytest.param(120, {2: part_two_with_a_rejected_fact()}, 2,
                 {"created": 3, "updated": 1, "facts": 4, "hooks": 2, "skipped": 1, "unusable": 0},
                 id="every-part-usable"),
    pytest.param(180, {2: "not json"}, 3,
                 {"created": 2, "updated": 1, "facts": 4, "hooks": 1, "skipped": 0, "unusable": 1},
                 id="one-part-unusable"),
])
def test_a_run_reports_each_step_and_part_then_counts_and_saves_after_one_copy(
        tmp_path, rows, replies, parts, counts):
    job = NotesJob(tmp_path, rows=session_rows()[:rows])
    write_store(job.campaign, (ent("person-randy", "Randy", role="pc"),))
    before = memory_of(job)
    job.transport.replies = replies
    copies_when_saving_was_announced = []
    job.hooks["save_notes"] = lambda: copies_when_saving_was_announced.extend(backups(job))

    events = job.run()

    assert events == [step("start_ai"), step("write_notes"), *(progress(n, parts) for n in range(1, parts + 1)),
                      step("write_recap"), step("save_notes"), {"type": "done", **counts}]
    assert job.engine.starts[0].events == [step("start_ai")]
    assert copies_when_saving_was_announced == []
    assert (job.campaign / "memory" / "log" / f"{SESSION}.toml").exists()
    assert len(store_of(job).hooks) == counts["hooks"]
    assert sum(len(entity.facts) for entity in store_of(job).entities.values()) == counts["facts"]
    (copy,) = backups(job)
    assert snapshot(copy) == before
    assert (job.engine.entered, job.engine.exited) == (1, 1)


def test_every_prompt_names_the_chosen_game_master_and_no_title_becomes_anyones_character(tmp_path):
    job = NotesJob(tmp_path, game_master="Jordan")

    job.run()

    assert len(job.transport.prompts) == 2
    for user in job.transport.prompts:
        table = table_lines(user)
        assert table[0] == "- The game master is Jordan."
        assert "- Anthony is at the table (character not given)." in table
        assert "- Nolan plays Randy." in table
        assert "Anthony plays Dungeon Master" not in user
    assert [e.name for e in store_of(job).entities.values() if e.name.casefold() == "dungeon master"] == []


@pytest.mark.parametrize("stored", [None, False, b"{damaged"], ids=["not-in-the-list", "no-file", "damaged-file"])
def test_a_saved_not_in_the_list_is_told_to_the_model_and_no_usable_file_never_starts_the_engine(
        tmp_path, stored):
    job = NotesJob(tmp_path, game_master=None if stored is None else False)
    if stored:
        (job.campaign / "game_master.json").write_bytes(stored)

    events = job.run()

    if stored is None:
        assert events[-1]["type"] == "done"
        assert [table_lines(user)[0] for user in job.transport.prompts] == [f"- {NOT_NAMED}"] * 2
    else:
        assert events[-1] == {"type": "error", "kind": "game_master_unknown"}
        assert job.engine.starts == [] and job.transport.prompts == []


@pytest.mark.parametrize("gpu, model, downloaded, device, file", [
    pytest.param(EIGHT_GB, "large", ("large_gpu", "small_gpu"), "cuda", LARGE, id="large-on-8gb"),
    pytest.param(EIGHT_GB, "small", ("large_gpu", "small_gpu"), "cuda", MODEL, id="small-on-8gb"),
    pytest.param(None, "small", ("large_gpu", "small_cpu"), "cpu", MODEL, id="small-without-a-card"),
    pytest.param(None, "large", ("large_gpu", "small_cpu"), None, None, id="large-without-a-card"),
    pytest.param(EIGHT_GB, "large", ("small_gpu",), None, None, id="files-missing"),
])
def test_the_engine_starts_with_the_asked_model_on_the_device_this_pc_has(
        tmp_path, gpu, model, downloaded, device, file):
    job = NotesJob(tmp_path, gpu=gpu, downloaded=downloaded)

    events = job.run(model=model)

    if device is None:
        assert events[-1] == {"type": "error", "kind": "no_usable_model"}
        assert job.engine.starts == []
    else:
        (start,) = job.engine.starts
        assert (start.option.device, start.option.model_class) == (device, model)
        assert start.binary.parent == engine_dir(job.ai_root, device).absolute()
        assert start.model == model_path(job.ai_root, file).absolute()


@pytest.mark.parametrize("gpu, downloaded, limit", [
    pytest.param(EIGHT_GB, ("small_gpu",), 600, id="graphics-card"),
    pytest.param(None, ("small_cpu",), 1800, id="processor"),
])
def test_the_engine_client_waits_longer_for_the_first_word_on_the_processor(tmp_path, gpu, downloaded, limit):
    job = NotesJob(tmp_path, gpu=gpu, downloaded=downloaded)

    job.run(model="small")

    assert job.transport.timeouts == [limit, limit]


def runner_error(kind):
    def arrange(job, monkeypatch):
        from core.ai_runner import RunnerError
        job.engine.error = RunnerError(kind, SECRET, 3)
    return arrange


def engine_error(kind):
    def arrange(job, monkeypatch):
        from core.ai_engine import EngineError
        job.transport.replies[1] = EngineError(kind)
    return arrange


def ingest_refuses(kind):
    def arrange(job, monkeypatch):
        from core import ai_pass
        from core.memory_store import CampaignMemoryError

        def refuse(*args, **kwargs):
            raise CampaignMemoryError(kind)

        monkeypatch.setattr(ai_pass, "ingest_paste", refuse)
    return arrange


def saved_from_a_paste(job, monkeypatch):
    from core.memory_ingest import ingest_paste
    from datetime import datetime
    ingest_paste(job.campaign, job.session, paste(FIRST_SESSION_BLOCK), {"Jordan": ""}, datetime(2026, 12, 19))


def built_already(job, monkeypatch):
    job.run()
    job.engine.entered = job.engine.exited = 0


def unexpected(job, monkeypatch):
    from core import ai_pass

    def boom(*args, **kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(ai_pass, "plan_chunks", boom)


def bad_campaign_file(job, monkeypatch):
    (job.campaign / "campaign.toml").write_text("[party", encoding="utf-8")


def no_transcript(job, monkeypatch):
    (job.session / "transcript.json").unlink()


def silent_transcript(job, monkeypatch):
    write_transcript(job.session, [])


def junk_replies(job, monkeypatch):
    job.transport.replies = {1: "not json", 2: "not json"}


def backup_blocked(job, monkeypatch):
    write_store(job.campaign, (ent("person-old", "Old Tom"),))
    (job.campaign / "memory_backups").write_bytes(b"not a folder")


def parts_folder_blocked(job, monkeypatch):
    (job.session / "work").mkdir()
    (job.session / "work" / "ai").write_bytes(b"not a folder")


def broken_memory(job, monkeypatch):
    break_memory(job.campaign)


@pytest.mark.parametrize("arrange, kind", [
    *(pytest.param(runner_error(k), k, id=k) for k in (
        "binary_missing", "model_missing", "start_failed", "exited", "not_ready", "key_not_enforced")),
    *(pytest.param(engine_error(k), k, id=k) for k in ("offline", "server", "stalled", "deadline")),
    pytest.param(no_transcript, "transcript_unreadable", id="transcript_unreadable"),
    pytest.param(broken_memory, "memory_file_unusable", id="memory_file_unusable"),
    pytest.param(ingest_refuses("memory_block_missing"), "memory_block_missing", id="memory_block_missing"),
    pytest.param(ingest_refuses("memory_block_unreadable"), "memory_block_unreadable",
                 id="memory_block_unreadable"),
    pytest.param(saved_from_a_paste, "memory_session_saved", id="memory_session_saved"),
    pytest.param(built_already, "memory_session_saved", id="unchanged-ingest"),
    pytest.param(bad_campaign_file, "campaign_file_unusable", id="campaign_file_unusable"),
    pytest.param(silent_transcript, "no_speech", id="no_speech"),
    pytest.param(junk_replies, "nothing_usable", id="nothing_usable"),
    pytest.param(backup_blocked, "backup_failed", id="backup_failed"),
    pytest.param(parts_folder_blocked, "disk_failed", id="disk_failed"),
    pytest.param(unexpected, "failed", id="failed"),
])
def test_each_failure_ends_with_one_error_of_its_kind_that_holds_no_text_and_stops_the_engine(
        tmp_path, monkeypatch, arrange, kind):
    job = NotesJob(tmp_path)
    arrange(job, monkeypatch)

    events = job.run()

    assert [e for e in events if e["type"] in ("done", "cancelled", "error")] == [{"type": "error", "kind": kind}]
    assert events[-1]["type"] == "error"
    said = [text for line in job.out.lines for text in strings_in(json.loads(line))]
    private = ("ZEBRA", "Zelphira", "take.flac", str(tmp_path), tmp_path.as_posix(), "Jordan", "Anthony",
               "Nolan", "Brittany")
    assert [(p, t) for p in private for t in said if p in t] == []
    assert job.engine.entered == job.engine.exited


def test_the_server_output_of_a_start_that_failed_goes_to_stderr_only(tmp_path, capsys):
    from core.ai_runner import RunnerError
    job = NotesJob(tmp_path)
    job.engine.error = RunnerError("exited", "loading ZEBRA model\nerror: ZEBRA out of memory", 3)

    job.run()

    captured = capsys.readouterr()
    assert "loading ZEBRA model" in captured.err and "error: ZEBRA out of memory" in captured.err
    assert "ZEBRA" not in captured.out
    assert "ZEBRA" not in "".join(job.out.lines)


@pytest.mark.parametrize("when, before_cancelled, asked_again", [
    pytest.param("starting", [step("start_ai")], [1, 2], id="while-the-engine-starts"),
    pytest.param("between-parts", [step("start_ai"), step("write_notes"), progress(1, 2)], [2],
                 id="between-parts"),
])
def test_a_cancel_ends_as_cancelled_leaves_memory_alone_and_the_next_run_asks_only_for_the_rest(
        tmp_path, when, before_cancelled, asked_again):
    from core.ai_runner import RunnerError
    job = NotesJob(tmp_path)
    write_store(job.campaign, (ent("person-old", "Old Tom"),))
    before = memory_of(job)
    if when == "starting":
        def cancel_during_start():
            job.cancel_now()
            job.engine.error = RunnerError("cancelled")

        job.engine.on_start = cancel_during_start
    else:
        job.hooks["step_progress"] = job.cancel_now

    events = job.run()

    assert events == [*before_cancelled, {"type": "cancelled"}]
    assert memory_of(job) == before and backups(job) == []
    assert job.engine.entered == job.engine.exited

    job.hooks.clear()
    job.engine.on_start = job.engine.error = None
    job.transport.parts.clear()
    assert job.run()[-1]["type"] == "done"
    assert job.transport.parts == asked_again


def test_a_session_outside_the_campaigns_sessions_folder_fails_and_writes_nothing(tmp_path):
    job = NotesJob(tmp_path)
    elsewhere = job.campaign / "other" / SESSION
    elsewhere.mkdir(parents=True)
    write_transcript(elsewhere, session_rows()[:120])
    write_party(job.campaign, {"Jordan": ""})
    before = snapshot(job.campaign)

    events = job.run(session=elsewhere)

    assert events[-1] == {"type": "error", "kind": "failed"}
    assert snapshot(job.campaign) == before


@pytest.mark.parametrize("recap, summary", [
    pytest.param({"recap": "The road led to Thornwick."}, "The road led to Thornwick.", id="good-recap"),
    pytest.param("stalled", "Part 1 summary. Part 2 summary.", id="recap-stalls"),
])
def test_the_recap_changes_neither_the_done_line_nor_what_the_events_say(tmp_path, recap, summary):
    from core.ai_engine import EngineError
    from core.memory_store import load_log
    job = NotesJob(tmp_path)
    write_store(job.campaign, (ent("person-randy", "Randy", role="pc"),))
    job.transport.recap = EngineError(recap) if recap == "stalled" else recap

    events = job.run()

    assert len(job.transport.recaps) == 1
    assert events[-1] == {"type": "done", "created": 3, "updated": 1, "facts": 4, "hooks": 2, "skipped": 0,
                          "unusable": 0}
    assert [entry.summary for entry in load_log(job.campaign)] == [summary]
    assert [text for line in job.out.lines for text in strings_in(json.loads(line)) if "Thornwick" in text] == []
    assert (job.engine.entered, job.engine.exited) == (1, 1)


def test_a_cancel_while_the_summary_is_written_saves_nothing_and_the_next_run_asks_for_no_part(tmp_path):
    job = NotesJob(tmp_path)
    write_store(job.campaign, (ent("person-old", "Old Tom"),))
    before = memory_of(job)
    job.hooks["write_recap"] = job.cancel_now

    events = job.run()

    assert events == [step("start_ai"), step("write_notes"), progress(1, 2), progress(2, 2), step("write_recap"),
                      {"type": "cancelled"}]
    assert memory_of(job) == before and backups(job) == []
    assert job.engine.entered == job.engine.exited

    job.hooks.clear()
    job.transport.parts.clear()
    job.transport.recaps.clear()
    assert job.run()[-1]["type"] == "done"
    assert job.transport.parts == [] and len(job.transport.recaps) == 1
