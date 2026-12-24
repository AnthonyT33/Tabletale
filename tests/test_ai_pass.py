"""Running the local AI pass over a session: prompts per part, kept results, resume, merge and ingest."""
import json

import pytest

from ai_pass_helpers import (FIRST_PART_LINE, HEAD_EARLIER, HEAD_MEMORY, INJECTION, NOW, PARTY, S, TABLE_LINES,
                             FakeComplete, StreamTransport, all_facts, block, changed_files, chunk_obj,
                             completion, entity, expected_paste, fact, make_env, memory_files, merged_obj,
                             paste_path, previous_line, read_json, read_lf, reply, run_pass, section,
                             session_rows, snapshot, table_lines, write_transcript)
from memory_fakes import FIRST_SESSION_BLOCK, paste
from memory_select_fakes import S1, break_memory, ent, hk, lord_vael, write_store

OBJS = [chunk_obj(n) for n in (1, 2, 3)]


def entry_of(env):
    from core.memory_store import load_log
    return next(e for e in load_log(env.campaign) if e.session == S)


def store_of(env):
    from core.memory_store import load_store
    return load_store(env.campaign)


def cancel_after_second_chunk(env):
    def should_cancel():
        return (env.ai_dir / "chunk-002.json").exists()
    return should_cancel


def test_three_parts_are_merged_in_order_and_ingested_once_under_continuous_fact_ids(tmp_path):
    env = make_env(tmp_path)
    result = run_pass(env, FakeComplete())
    assert (result.outcome, result.chunk_count, result.ok, result.rejected) == ("done", 3, 3, 0)
    assert result.engine_error is None and result.ingest.unchanged is False
    text = read_lf(paste_path(env))
    assert text == expected_paste(OBJS)
    assert len(text.splitlines()) == 3
    entry = entry_of(env)
    expected_facts = {f"{S}-f{i}": f["text"] for i, f in enumerate(merged_obj(OBJS)["facts"], 1)}
    assert len(expected_facts) == 6
    assert entry.saved_at == NOW.isoformat(timespec="seconds")
    assert entry.summary == "Part 1 summary. Part 2 summary. Part 3 summary."
    assert entry.facts == tuple(expected_facts)
    store = store_of(env)
    assert all_facts(store) == expected_facts
    assert (store.entities["person-ra"].role, store.entities["person-ra"].player) == ("pc", "Anthony")


def test_merged_paste_is_the_marker_lines_around_one_sorted_key_json_line():
    from core.ai_pass import merged_paste
    assert merged_paste(OBJS) == expected_paste(OBJS)


def test_every_part_prompt_carries_the_table_the_fixed_instructions_and_the_schema(tmp_path):
    from core.ai_prompt import CHUNK_SCHEMA, SYSTEM_PROMPT
    env = make_env(tmp_path)
    fake = FakeComplete()
    run_pass(env, fake)
    assert fake.indices == [1, 2, 3]
    for call in fake.calls:
        assert table_lines(call.user) == TABLE_LINES
        assert call.system == SYSTEM_PROMPT
        assert call.schema == CHUNK_SCHEMA
        assert call.count == 3


def test_memory_comes_from_the_parts_own_lines_and_the_carry_over_from_earlier_parts(tmp_path):
    env = make_env(tmp_path, session_rows({90: "Lord Vael waves from the tower."}))
    write_store(env.campaign, [lord_vael()])
    fake = FakeComplete()
    run_pass(env, fake)
    memory = {n: "\n".join(section(fake.user(n), HEAD_MEMORY)) for n in (1, 2, 3)}
    assert "**Lord Vael**" in memory[2]
    assert "**Lord Vael**" not in memory[1] and "**Lord Vael**" not in memory[3]
    earlier = {n: section(fake.user(n), HEAD_EARLIER) for n in (1, 2, 3)}
    assert FIRST_PART_LINE in earlier[1]
    assert previous_line("Part 1 summary.") in earlier[2]
    assert previous_line("Part 2 summary.") in earlier[3]
    assert previous_line("Part 1 summary.") not in earlier[3]
    assert not any(line.startswith("- Names used so far") for line in earlier[1])
    names = [line for line in earlier[3] if line.startswith('  - "')]
    randy = '  - "Randy"; other names: "Moonshae man"'
    assert [line for line in names if line.startswith('  - "Randy"')] == [randy]
    assert names.index(randy) < names.index('  - "Lord Vael"')
    assert '  - "Thornwick"' in names and '  - "Ra"' in names


LONE_SURROGATE = ('{"session_summary": "\\ud800", "in_world_date": "", "entities": [], "facts": [], '
                  '"links": [], "hooks": []}')


@pytest.mark.parametrize("text, finish, reason", [
    ("not json", "stop", "unreadable"),
    ('{"entities": [', "length", "truncated"),
    (None, "length", ""),
    (LONE_SURROGATE, "stop", "unreadable"),
], ids=["not_json", "cut_off_json_at_the_length_limit", "valid_json_at_the_length_limit", "lone_surrogate"])
def test_an_unreadable_part_is_set_aside_and_the_rest_still_merge(tmp_path, text, finish, reason):
    env = make_env(tmp_path)
    second = completion(json.dumps(OBJS[1]) if text is None else text, 2, finish)
    fake = FakeComplete({2: second})
    result = run_pass(env, fake)
    kept = OBJS if reason == "" else [OBJS[0], OBJS[2]]
    assert (result.outcome, result.ok, result.rejected) == ("done", len(kept), 3 - len(kept))
    assert read_lf(paste_path(env)) == expected_paste(kept)
    entry = read_json(env.progress)["chunks"][1]
    chunk_file = read_json(env.ai_dir / "chunk-002.json")
    assert (entry["status"], entry["reason"]) == (("rejected" if reason else "ok"), reason)
    assert (chunk_file["status"], chunk_file["reason"]) == (entry["status"], reason)
    assert (chunk_file["result"] is None) is bool(reason)
    previous = "Part 1 summary." if reason else "Part 2 summary."
    assert previous_line(previous) in section(fake.user(3), HEAD_EARLIER)


def test_caps_cut_a_parts_facts_and_entities_and_progress_counts_what_was_cut(tmp_path):
    env = make_env(tmp_path)
    entities = [entity(f"Entity {i:02d}", kind="item") for i in range(35)]
    facts = [fact("Entity 00", f"Fact number {i}", i + 1) for i in range(45)]
    big = block("Part 1 summary.", entities=entities, facts=facts)
    cut = block("Part 1 summary.", entities=entities[:30], facts=facts[:40])
    run_pass(env, FakeComplete({1: reply(big, 1)}))
    assert read_lf(paste_path(env)) == expected_paste([cut, OBJS[1], OBJS[2]])
    first = read_json(env.progress)["chunks"][0]
    assert (first["dropped"], first["facts_proposed"], first["entities_proposed"]) == (10, 40, 30)


def test_ids_chosen_by_the_model_never_reach_existing_entities_or_quests(tmp_path):
    env = make_env(tmp_path)
    write_store(env.campaign, [ent("person-zoe", "Zoe", summary="A bard.", first_seen=S1)],
                [hk("hook-heir", "The heir lives.")])
    spoofed = chunk_obj(1)
    spoofed["entities"].append({"id": "person-zoe", "name": "Mallory", "kind": "person", "summary": "evil"})
    spoofed["hooks"].append({"id": "hook-heir", "seed": "x", "trigger": "t", "status": "dropped", "about": []})
    run_pass(env, FakeComplete({1: reply(spoofed, 1)}))
    store = store_of(env)
    assert store.entities["person-zoe"].summary == "A bard."
    assert "person-mallory" in store.entities
    assert next(h for h in store.hooks if h.id == "hook-heir").status == "open"
    assert any(h.seed == "x" and h.id != "hook-heir" for h in store.hooks)


def test_injected_instructions_change_nothing_structural_and_writes_stay_in_the_two_folders(tmp_path):
    root_a, root_b = tmp_path / "a", tmp_path / "b"
    env_a = make_env(root_a)
    env_b = make_env(root_b, session_rows() + [{"start": 1808, "end": 1816, "speaker": "Ra", "text": INJECTION}])
    for sentinel in (root_b / "x", env_b.campaign / "x", env_b.campaign / "sessions" / "x"):
        sentinel.write_text("keep", encoding="utf-8")
    fake_a = FakeComplete()
    run_pass(env_a, fake_a)
    spiked = {n: reply({**chunk_obj(n), "delete": ["../../x"], "actions": [{"do": "rm"}]}, n) for n in (1, 2, 3)}
    fake_b = FakeComplete(spiked)
    before = snapshot(root_b)
    run_pass(env_b, fake_b)
    after = snapshot(root_b)
    assert len({call.system for call in fake_a.calls + fake_b.calls}) == 1
    assert sum(call.user.count(INJECTION) for call in fake_b.calls) == 1
    from core.ai_prompt import END_MARKER_LINE, START_MARKER
    call = next(call for call in fake_b.calls if INJECTION in call.user)
    lines = call.user.split("\n")
    assert any(INJECTION in line for line in lines[lines.index(START_MARKER):lines.index(END_MARKER_LINE)])
    for n in (1, 2, 3):
        assert table_lines(fake_b.user(n)) == table_lines(fake_a.user(n)) == TABLE_LINES
    allowed = ("C/memory", f"C/sessions/{S}/work/ai")
    changed = changed_files(before, after)
    assert f"C/memory/pastes/{S}.md" in changed
    assert all(any(p == a or p.startswith(a + "/") for a in allowed) for p in changed)
    created = set(after) - set(before) - {f"C/sessions/{S}/work"}
    assert all(any(p == a or p.startswith(a + "/") for a in allowed) for p in created)
    merged = json.loads(read_lf(paste_path(env_b)).splitlines()[1])
    assert set(merged) == set(merged_obj(OBJS))


def test_a_cancelled_pass_resumes_with_only_the_missing_part_and_ends_as_an_uninterrupted_run(tmp_path):
    env = make_env(tmp_path)
    before = store_of(env)
    result = run_pass(env, FakeComplete(), should_cancel=cancel_after_second_chunk(env))
    assert result.outcome == "cancelled"
    assert (env.ai_dir / "chunk-001.json").exists() and (env.ai_dir / "chunk-002.json").exists()
    assert not (env.ai_dir / "chunk-003.json").exists()
    assert not (env.memory / "log" / f"{S}.toml").exists()
    assert store_of(env) == before and memory_files(env) == {}
    progress = read_json(env.progress)
    assert progress["outcome"] == "cancelled" and progress["ingest"] is None
    assert [c["status"] for c in progress["chunks"]] == ["ok", "ok", "pending"]
    assert progress["chunks"][0]["facts_added"] is None
    resumed = FakeComplete()
    assert run_pass(env, resumed).outcome == "done"
    assert resumed.indices == [3]
    other = make_env(tmp_path, folder="D")
    run_pass(other, FakeComplete())
    assert snapshot(env.memory) == snapshot(other.memory)
    assert paste_path(env).read_bytes() == paste_path(other).read_bytes()


@pytest.mark.parametrize("kind", ["offline", "server", "stalled", "deadline"])
def test_an_engine_failure_stops_the_pass_without_ingesting_and_a_rerun_redoes_that_part_onward(tmp_path, kind):
    from core.ai_engine import EngineError
    env = make_env(tmp_path)
    fake = FakeComplete({2: EngineError(kind)})
    result = run_pass(env, fake)
    assert (result.outcome, result.engine_error) == ("engine_failed", kind)
    assert fake.indices == [1, 2]
    assert (env.ai_dir / "chunk-001.json").exists() and not (env.ai_dir / "chunk-002.json").exists()
    assert memory_files(env) == {}
    assert [c["status"] for c in read_json(env.progress)["chunks"]] == ["ok", "pending", "pending"]
    rerun = FakeComplete()
    assert run_pass(env, rerun).outcome == "done"
    assert rerun.indices == [2, 3]


def test_a_cancel_raised_inside_the_engine_call_ends_the_pass_as_cancelled(tmp_path):
    from core.ai_engine import EngineError
    env = make_env(tmp_path)
    result = run_pass(env, FakeComplete({2: EngineError("cancelled")}))
    assert result.outcome == "cancelled"
    assert not (env.ai_dir / "chunk-002.json").exists()
    assert memory_files(env) == {}


def change_a_late_transcript_word(env, over):
    rows = session_rows({170: "Row 170 of the short road."})
    write_transcript(env.session, rows)


def change_the_party(env, over):
    over["party"] = {**PARTY, "Nolan": "Randall"}


def change_the_game_master(env, over):
    over["game_master"] = "Brittany"


def change_chunk_seconds(env, over):
    over["chunk_seconds"] = 610


def edit_chunk_two(change):
    def edit(env, over):
        path = env.ai_dir / "chunk-002.json"
        data = read_json(path)
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")
    return edit


def copy_chunk_one_into_slot_two(env, over):
    (env.ai_dir / "chunk-002.json").write_bytes((env.ai_dir / "chunk-001.json").read_bytes())


def drop_seconds(data):
    del data["seconds"]


STALE_ALL = [change_a_late_transcript_word, change_the_party, change_the_game_master, change_chunk_seconds]
STALE_SECOND_ONLY = [
    copy_chunk_one_into_slot_two,
    edit_chunk_two(lambda data: data.update(version=2)),
    edit_chunk_two(drop_seconds),
    edit_chunk_two(lambda data: data["result"].update(entities="Ra")),
    edit_chunk_two(lambda data: data["result"].update(session_summary=7)),
]


@pytest.mark.parametrize("change", STALE_ALL, ids=["transcript_word", "party", "game_master", "chunk_seconds"])
def test_kept_results_of_other_inputs_are_not_reused(tmp_path, change):
    env = make_env(tmp_path)
    run_pass(env, FakeComplete(), should_cancel=cancel_after_second_chunk(env))
    over = {}
    change(env, over)
    rerun = FakeComplete()
    result = run_pass(env, rerun, **over)
    assert result.outcome == "done"
    assert rerun.indices == [1, 2, 3]


@pytest.mark.parametrize("damage", STALE_SECOND_ONLY, ids=[
    "copied_from_another_slot", "version_2", "missing_seconds", "entities_not_a_list", "summary_not_a_string"])
def test_a_kept_part_file_that_is_misplaced_old_or_malformed_is_redone_and_the_pass_still_finishes(tmp_path, damage):
    env = make_env(tmp_path)
    run_pass(env, FakeComplete(), should_cancel=cancel_after_second_chunk(env))
    damage(env, {})
    rerun = FakeComplete()
    result = run_pass(env, rerun)
    assert result.outcome == "done"
    assert rerun.indices == [2, 3]
    assert read_lf(paste_path(env)) == expected_paste(OBJS)


def test_a_stream_cut_short_by_the_real_engine_leaves_that_part_to_be_retried(tmp_path):
    from core.ai_engine import LocalEngine
    env = make_env(tmp_path)
    broken = StreamTransport(cut=[2])
    result = run_pass(env, LocalEngine(8123, "test-key-0123456789abcdef", transport=broken).complete)
    assert (result.outcome, result.engine_error) == ("engine_failed", "server")
    assert broken.opened == [1, 2]
    assert (env.ai_dir / "chunk-001.json").exists() and not (env.ai_dir / "chunk-002.json").exists()
    assert memory_files(env) == {}
    healthy = StreamTransport()
    result = run_pass(env, LocalEngine(8123, "test-key-0123456789abcdef", transport=healthy).complete)
    assert result.outcome == "done"
    assert healthy.opened == [2, 3]
    assert read_lf(paste_path(env)) == expected_paste(OBJS)


def test_a_session_already_saved_from_a_paste_is_refused_before_any_call_or_write(tmp_path):
    from core.memory_ingest import ingest_paste
    from core.memory_store import CampaignMemoryError
    env = make_env(tmp_path)
    ingest_paste(env.campaign, env.session, paste(FIRST_SESSION_BLOCK), PARTY, NOW)
    fake = FakeComplete()
    with pytest.raises(CampaignMemoryError) as caught:
        run_pass(env, fake)
    assert caught.value.kind == "memory_session_saved"
    assert fake.calls == []
    assert not (env.session / "work" / "ai").exists()


def test_a_rerun_after_a_finished_pass_makes_no_call_and_writes_nothing(tmp_path):
    env = make_env(tmp_path)
    run_pass(env, FakeComplete())
    before = snapshot(tmp_path)
    fake = FakeComplete()
    result = run_pass(env, fake)
    assert fake.calls == []
    assert (result.outcome, result.ingest.unchanged) == ("done", True)
    assert snapshot(tmp_path) == before


def test_a_session_folder_outside_the_campaign_is_refused_before_anything_is_read_or_written(tmp_path):
    env = make_env(tmp_path)
    elsewhere = tmp_path / "elsewhere" / S
    elsewhere.mkdir(parents=True)
    write_transcript(elsewhere, session_rows())
    before = snapshot(tmp_path)
    fake = FakeComplete()
    with pytest.raises(ValueError):
        run_pass(env, fake, session=elsewhere)
    assert fake.calls == [] and snapshot(tmp_path) == before


def remove_transcript(env):
    (env.session / "transcript.json").unlink()


def invalid_json(env):
    (env.session / "transcript.json").write_text("[", encoding="utf-8")


def bad_row(env):
    write_transcript(env.session, [{"start": "x", "end": 1, "speaker": "Jordan", "text": "Hi."}])


def broken_memory_file(env):
    break_memory(env.campaign)


@pytest.mark.parametrize("damage, expected_kind", [
    (remove_transcript, "transcript_unreadable"),
    (invalid_json, "transcript_unreadable"),
    (bad_row, "transcript_unreadable"),
    (broken_memory_file, "memory_file_unusable"),
], ids=["no_transcript", "invalid_json", "row_with_a_bad_time", "unreadable_memory_file"])
def test_unusable_input_is_refused_before_any_call_or_write(tmp_path, damage, expected_kind):
    from core.ai_pass import PassError
    from core.memory_store import CampaignMemoryError
    env = make_env(tmp_path)
    damage(env)
    before = snapshot(tmp_path)
    fake = FakeComplete()
    error = PassError if expected_kind == "transcript_unreadable" else CampaignMemoryError
    with pytest.raises(error) as caught:
        run_pass(env, fake)
    assert caught.value.kind == expected_kind
    assert fake.calls == [] and snapshot(tmp_path) == before


def test_an_empty_transcript_ends_as_empty_with_no_call_and_no_write(tmp_path):
    env = make_env(tmp_path, [])
    before = snapshot(tmp_path)
    fake = FakeComplete()
    result = run_pass(env, fake)
    assert (result.outcome, result.chunk_count) == ("empty", 0)
    assert fake.calls == [] and snapshot(tmp_path) == before


def test_when_every_part_is_unreadable_nothing_is_ingested_and_the_session_stays_open_for_a_paste(tmp_path):
    from core.memory_ingest import ingest_paste
    env = make_env(tmp_path)
    junk = {n: completion("not json", n) for n in (1, 2, 3)}
    result = run_pass(env, FakeComplete(junk))
    assert (result.outcome, result.ok, result.rejected, result.ingest) == ("nothing_usable", 0, 3, None)
    assert memory_files(env) == {}
    assert [c["status"] for c in read_json(env.progress)["chunks"]] == ["rejected"] * 3
    rerun = FakeComplete(junk)
    assert run_pass(env, rerun).outcome == "nothing_usable"
    assert rerun.calls == []
    saved = ingest_paste(env.campaign, env.session, paste(FIRST_SESSION_BLOCK), PARTY, NOW)
    assert saved.unchanged is False
    assert (env.memory / "log" / f"{S}.toml").exists()


def test_progress_counts_facts_added_and_rejected_per_part_with_the_engines_own_numbers(tmp_path):
    env = make_env(tmp_path)
    second = chunk_obj(2)
    second["facts"] = [fact("Thornwick", "The gate of Thornwick is cursed.", 70, "dm"), *second["facts"]]
    result = run_pass(env, FakeComplete({2: reply(second, 2)}))
    progress = read_json(env.progress)
    chunks = progress["chunks"]
    assert [c["facts_proposed"] for c in chunks] == [2, 3, 2]
    assert [c["facts_added"] for c in chunks] == [2, 2, 2]
    assert [c["facts_rejected"] for c in chunks] == [0, 1, 0]
    ingest = result.ingest
    assert len(ingest.rejected) == 1
    assert progress["ingest"] == {"created": len(ingest.created), "updated": len(ingest.updated),
                                  "facts": len(ingest.facts), "hooks": len(ingest.hooks),
                                  "rejected": len(ingest.rejected)}
    for n, entry in enumerate(chunks, 1):
        stored = read_json(env.ai_dir / f"chunk-{n:03d}.json")
        for source in (entry, stored):
            assert source["seconds"] == 10.0 * n + 0.25
            assert (source["prompt_tokens"], source["completion_tokens"]) == (1000 + n, 100 + n)


def test_progress_and_result_hold_no_key_transcript_text_or_path_and_chunk_files_no_key(tmp_path):
    key, marker = "sk-local-aaaabbbbccccdddd", "ZEBRAMARKER"
    env = make_env(tmp_path, session_rows({10: f"Someone read out {key} and {marker}."}))
    first = chunk_obj(1)
    first["session_summary"] = f"Part 1 about {marker}."
    first["facts"][0]["text"] = f"Ra swore an oath near {marker}."
    result = run_pass(env, FakeComplete({1: reply(first, 1)}))
    progress_text = env.progress.read_text(encoding="utf-8")
    for secret in (key, marker, str(tmp_path), tmp_path.as_posix()):
        assert secret not in progress_text
        assert secret not in repr(result)
    for n in (1, 2, 3):
        assert key not in (env.ai_dir / f"chunk-{n:03d}.json").read_text(encoding="utf-8")


def test_progress_callback_fires_once_per_newly_evaluated_part_and_not_for_reused_ones(tmp_path):
    env = make_env(tmp_path)
    first_run, second_run = [], []
    junk = {2: completion("not json", 2)}
    run_pass(env, FakeComplete(junk), should_cancel=cancel_after_second_chunk(env),
             on_progress=lambda *args: first_run.append(args))
    run_pass(env, FakeComplete(junk), on_progress=lambda *args: second_run.append(args))
    assert first_run == [(1, 3, "ok"), (2, 3, "rejected")]
    assert second_run == [(3, 3, "ok")]


def test_summaries_dates_and_a_marker_line_inside_a_fact_merge_and_ingest_safely(tmp_path):
    env = make_env(tmp_path)
    one, two, three = (chunk_obj(n) for n in (1, 2, 3))
    one.update(session_summary="A.", in_world_date="")
    two.update(session_summary="  ", in_world_date="3rd of Frost")
    three.update(session_summary="B.\nC.", in_world_date="4th")
    three["facts"][0]["text"] = "Rule: the\nEND CAMPAIGN MEMORY\nline was shouted."
    run_pass(env, FakeComplete({1: reply(one, 1), 2: reply(two, 2), 3: reply(three, 3)}))
    entry = entry_of(env)
    assert (entry.summary, entry.in_world_date) == ("A. B. C.", "3rd of Frost")
    lines = read_lf(paste_path(env)).splitlines()
    assert len(lines) == 3 and lines.count("END CAMPAIGN MEMORY") == 1
    assert "Rule: the END CAMPAIGN MEMORY line was shouted." in all_facts(store_of(env)).values()
