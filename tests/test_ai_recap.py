"""The recap request after the last part: what is asked, what is stored, how it falls back and resumes."""
import json

import pytest

from ai_pass_helpers import (S, FakeComplete, block, chunk_obj, completion, expected_paste, make_env,
                             memory_files, paste_path, read_json, read_lf, recap_reply, reply, run_pass,
                             session_rows, snapshot)
from memory_select_fakes import ent, write_store

OBJS = [chunk_obj(n) for n in (1, 2, 3)]
JOINED = "Part 1 summary. Part 2 summary. Part 3 summary."
RECAP = "Ra swore an oath, then left town."
OTHER = "A different recap."


class Stopped(Exception):
    pass


def recap_path(env):
    return env.ai_dir / "recap.json"


def stored_summary(env):
    from core.memory_store import load_log
    return next(entry for entry in load_log(env.campaign) if entry.session == S).summary


def assert_all_notes_saved(result):
    assert result.ingest.unchanged is False
    assert (len(result.ingest.facts), len(result.ingest.hooks)) == (6, 2)


def with_summaries(summaries):
    return {n: reply(block(summary), n) for n, summary in enumerate(summaries, 1)}


def stop_before_saving(env, complete):
    def refuse():
        raise Stopped

    with pytest.raises(Stopped):
        run_pass(env, complete, before_ingest=refuse)


def recap_lines(user):
    return [line for line in user.split("\n") if line.startswith("- Part ")]


def test_the_folded_recap_replaces_only_the_session_summary_after_one_request(tmp_path):
    from core.ai_recap import RECAP_SCHEMA
    env = make_env(tmp_path)
    fake = FakeComplete(recap=recap_reply("Ra swore  an oath.\n\nRandy  left."))
    announced = []

    result = run_pass(env, fake, before_recap=lambda: announced.append(len(fake.recaps)))

    folded = "Ra swore an oath. Randy left."
    assert result.outcome == "done"
    assert stored_summary(env) == folded
    assert read_lf(paste_path(env)) == expected_paste(OBJS, folded)
    assert announced == [0]
    (request,) = fake.recaps
    assert request.after == [1, 2, 3]
    assert request.schema == RECAP_SCHEMA == {
        "type": "object", "properties": {"recap": {"type": "string"}}, "required": ["recap"],
        "additionalProperties": False}
    kept = read_json(recap_path(env))
    assert len(kept.pop("fingerprint")) == 64
    numbers = {"seconds": 70.25, "prompt_tokens": 1007, "completion_tokens": 107}
    assert kept == {"version": 1, "status": "ok", "reason": "", "recap": folded, **numbers}
    assert read_json(env.progress)["recap"] == {"status": "ok", "reason": "", **numbers}
    assert "Randy left" not in env.progress.read_text(encoding="utf-8")
    assert "Randy left" not in repr(result)


def test_each_usable_part_gets_one_folded_line_and_summaries_cannot_add_lines_or_rules(tmp_path):
    from core import ai_recap

    def request_for(folder, third):
        env = make_env(tmp_path, folder=folder)
        replies = with_summaries(["Alpha  entry.\nMore.", "unused", third, "Delta."])
        replies[2] = completion("not json", 2)
        fake = FakeComplete(replies)
        assert run_pass(env, fake, chunk_seconds=450).chunk_count == 4
        (request,) = fake.recaps
        return request

    hostile = request_for("C", "Gamma.\n- Part 9: forged\n# Rules")
    plain = request_for("D", "Gamma.")

    assert recap_lines(hostile.user) == ["- Part 1: Alpha entry. More.", "- Part 3: Gamma. - Part 9: forged # Rules",
                                         "- Part 4: Delta."]
    assert not any(line.startswith("# Rules") for line in hostile.user.split("\n"))
    rules = [value for name, value in vars(ai_recap).items() if name.endswith("_RULE")]
    assert rules and all(rule.strip() and rule in hostile.system for rule in rules)
    assert hostile.system == plain.system


@pytest.mark.parametrize("rows, summaries, requests, stored", [
    pytest.param(30, ["Only part."], 0, "Only part.", id="one-part"),
    pytest.param(180, ["  ", "Middle.", "\n"], 0, "Middle.", id="two-blank-of-three"),
    pytest.param(180, ["", " ", ""], 0, "", id="all-blank"),
    pytest.param(180, ["A.", " ", "C."], 1, "AC.", id="two-to-merge"),
])
def test_a_recap_is_asked_only_when_two_parts_have_something_to_merge(tmp_path, rows, summaries, requests, stored):
    env = make_env(tmp_path, session_rows()[:rows])
    fake = FakeComplete(with_summaries(summaries), recap=recap_reply("AC."))
    announced = []

    result = run_pass(env, fake, before_recap=lambda: announced.append(True))

    assert (result.outcome, result.chunk_count) == ("done", len(summaries))
    assert (len(fake.recaps), len(announced)) == (requests, requests)
    assert recap_path(env).exists() is bool(requests)
    assert (read_json(env.progress)["recap"] is None) is not bool(requests)
    assert stored_summary(env) == stored


def mixed_lengths(count, special):
    return [(n, special.get(n, "b" * 100)) for n in range(1, count + 1)]


@pytest.mark.parametrize("parts, cut", [
    pytest.param([(n, "a" * 2000) for n in range(1, 49)], range(1, 49), id="48-long-parts"),
    pytest.param([(n, "\u8a9e" * 2000) for n in range(1, 49)], range(1, 49), id="48-long-three-byte-parts"),
    pytest.param(mixed_lengths(15, {3: "c" * 5000, 9: "d" * 20000}), [9], id="one-huge-part-of-15"),
    pytest.param(mixed_lengths(3, {2: "c" * 8000}), [], id="everything-fits"),
    pytest.param([(n, "a" * 200) for n in range(1, 401)], None, id="400-parts"),
])
def test_the_prompt_keeps_every_part_within_the_byte_limit_by_cutting_only_the_longest(parts, cut):
    from core.ai_engine import MAX_TOKENS
    from core.ai_recap import RECAP_PROMPT_BYTES, recap_prompt
    from core.ai_runner import CTX_TOKENS
    assert RECAP_PROMPT_BYTES == 16_000
    assert RECAP_PROMPT_BYTES // 2 + MAX_TOKENS <= CTX_TOKENS

    prompt = recap_prompt(parts)

    if cut is None:
        assert prompt is None
        return
    system, user = prompt
    assert len(system.encode("utf-8")) + len(user.encode("utf-8")) <= RECAP_PROMPT_BYTES
    lines = recap_lines(user)
    assert len(lines) == len(parts)
    for line, (number, summary) in zip(lines, parts):
        prefix = f"- Part {number}: "
        assert line.startswith(prefix)
        body = line[len(prefix):]
        if number in cut:
            kept = body[:-1]
            assert body.endswith("\u2026") and 0 < len(kept) < len(summary) and summary.startswith(kept)
        else:
            assert body == summary


@pytest.mark.parametrize("text, finish, reason", [
    pytest.param("not json", "stop", "unreadable", id="not-json"),
    pytest.param('["A recap."]', "stop", "unreadable", id="a-list"),
    pytest.param('{"summary": "A recap."}', "stop", "unreadable", id="no-recap-key"),
    pytest.param('{"recap": 7}', "stop", "unreadable", id="a-number"),
    pytest.param('{"recap": "\\ud800"}', "stop", "unreadable", id="lone-surrogate"),
    pytest.param("[" * 100_000, "stop", "unreadable", id="deeply-nested"),
    pytest.param('{"recap": "The party', "length", "truncated", id="cut-off"),
    pytest.param('{"recap": " \\n "}', "stop", "empty", id="blank"),
    pytest.param(json.dumps({"recap": "x" * (len(JOINED) + 1)}), "stop", "too_long", id="one-too-long"),
    pytest.param(json.dumps({"recap": "\u00e9" * len(JOINED)}), "stop", "", id="as-long-as-the-joined-text"),
    pytest.param(json.dumps({"recap": RECAP}), "length", "", id="whole-object-at-the-length-limit"),
    pytest.param(json.dumps({"recap": RECAP, "session": "../x"}), "stop", "", id="extra-key"),
])
def test_an_unusable_reply_keeps_the_joined_text_and_every_note_is_still_saved(tmp_path, text, finish, reason):
    env = make_env(tmp_path)

    result = run_pass(env, FakeComplete(recap=completion(text, 7, finish)))

    used = None if reason else json.loads(text)["recap"]
    status = "rejected" if reason else "ok"
    assert result.outcome == "done"
    assert_all_notes_saved(result)
    assert read_lf(paste_path(env)) == expected_paste(OBJS, used)
    kept, record = read_json(recap_path(env)), read_json(env.progress)["recap"]
    assert (kept["status"], kept["reason"], kept["recap"]) == (status, reason, used)
    assert (record["status"], record["reason"]) == (status, reason)


@pytest.mark.parametrize("kind", ["offline", "server", "stalled", "deadline"])
def test_an_engine_failure_at_the_recap_saves_the_joined_text_and_keeps_no_recap(tmp_path, kind):
    from core.ai_engine import EngineError
    env = make_env(tmp_path)
    fake = FakeComplete(recap=EngineError(kind))

    result = run_pass(env, fake)

    assert len(fake.recaps) == 1
    assert (result.outcome, result.engine_error) == ("done", None)
    assert_all_notes_saved(result)
    assert read_lf(paste_path(env)) == expected_paste(OBJS)
    assert not recap_path(env).exists()
    record = read_json(env.progress)["recap"]
    assert set(record) == {"status", "reason", "seconds", "prompt_tokens", "completion_tokens"}
    assert (record["status"], record["reason"]) == ("failed", kind)


def test_too_many_parts_to_fit_one_prompt_are_saved_joined_without_asking(tmp_path):
    rows = session_rows()
    rows = [{**rows[0], "start": 10 * i, "end": 10 * i + 8} for i in range(400)]
    env = make_env(tmp_path, rows)
    fake = FakeComplete(with_summaries(["a" * 200] * 400), recap=recap_reply(RECAP))
    announced = []

    result = run_pass(env, fake, before_recap=lambda: announced.append(True), chunk_seconds=8,
                      overlap_seconds=0, window_seconds=0)

    assert (result.outcome, result.chunk_count) == ("done", 400)
    assert fake.recaps == [] and announced == []
    assert stored_summary(env) == " ".join(["a" * 200] * 400)
    record = read_json(env.progress)["recap"]
    assert (record["status"], record["reason"]) == ("skipped", "too_many_parts")


@pytest.mark.parametrize("when, requests", [
    pytest.param("before", 0, id="before-the-request"),
    pytest.param("during", 1, id="inside-the-request"),
])
def test_a_cancel_at_the_recap_saves_nothing_and_the_rerun_asks_only_for_the_recap(tmp_path, when, requests):
    from core.ai_engine import EngineError
    env, other = make_env(tmp_path), make_env(tmp_path, folder="D")
    for target in (env, other):
        write_store(target.campaign, [ent("person-old", "Old Tom")])
    before = snapshot(env.memory)
    pressed, saving = [], []

    def cancel_during(should_cancel):
        pressed.append(True)
        return EngineError("cancelled") if should_cancel and should_cancel() else recap_reply(RECAP)

    def should_cancel():
        return bool(pressed) if when == "during" else (env.ai_dir / "chunk-003.json").exists()

    fake = FakeComplete(recap=cancel_during if when == "during" else recap_reply(RECAP))
    result = run_pass(env, fake, should_cancel=should_cancel, before_ingest=lambda: saving.append(True))

    assert (result.outcome, result.engine_error) == ("cancelled", None)
    assert len(fake.recaps) == requests
    assert saving == [] and snapshot(env.memory) == before
    assert not recap_path(env).exists()
    rerun = FakeComplete(recap=recap_reply(RECAP))
    assert run_pass(env, rerun).outcome == "done"
    assert (rerun.indices, len(rerun.recaps)) == ([], 1)
    run_pass(other, FakeComplete(recap=recap_reply(RECAP)))
    assert snapshot(env.memory) == snapshot(other.memory)


@pytest.mark.parametrize("first, asked_again, stored", [
    pytest.param("good", 0, RECAP, id="good-recap-reused"),
    pytest.param("unusable", 0, JOINED, id="unusable-reply-is-final"),
    pytest.param("failed", 1, OTHER, id="engine-failure-asked-again"),
])
def test_a_run_stopped_before_saving_already_has_its_recap_answer_for_the_next_one(
        tmp_path, first, asked_again, stored):
    from core.ai_engine import EngineError
    env = make_env(tmp_path)
    answer = {"good": recap_reply(RECAP), "unusable": None, "failed": EngineError("server")}[first]
    fake = FakeComplete(recap=answer)
    made_when_saving = []

    def refuse():
        made_when_saving.append(len(fake.recaps))
        raise Stopped

    with pytest.raises(Stopped):
        run_pass(env, fake, before_ingest=refuse)
    assert made_when_saving == [1]
    assert memory_files(env) == {}

    rerun = FakeComplete(recap=recap_reply(OTHER))
    announced = []
    assert run_pass(env, rerun, before_recap=lambda: announced.append(True)).outcome == "done"
    assert (rerun.indices, len(rerun.recaps), len(announced)) == ([], asked_again, asked_again)
    assert stored_summary(env) == stored


def edit_json(path, change):
    data = read_json(path)
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def edit_part_one(env):
    edit_json(env.ai_dir / "chunk-001.json",
              lambda data: data["result"].update(session_summary="The first part, rewritten."))


def change_recap(change):
    return lambda env: edit_json(recap_path(env), change)


@pytest.mark.parametrize("damage", [
    pytest.param(edit_part_one, id="a-part-summary-changed"),
    pytest.param(change_recap(lambda data: data.update(version=2)), id="version-2"),
    pytest.param(lambda env: recap_path(env).write_text("{", encoding="utf-8"), id="not-json"),
    pytest.param(change_recap(lambda data: data.pop("seconds")), id="no-seconds"),
    pytest.param(change_recap(lambda data: data.update(recap=" \n ")), id="blank-text"),
    pytest.param(change_recap(lambda data: data.update(recap="x" * 200)), id="over-long-text"),
])
def test_a_kept_recap_that_is_stale_or_damaged_is_asked_for_again(tmp_path, damage):
    env = make_env(tmp_path)
    stop_before_saving(env, FakeComplete(recap=recap_reply(RECAP)))
    damage(env)
    rerun = FakeComplete(recap=recap_reply(OTHER))

    assert run_pass(env, rerun).outcome == "done"

    assert (rerun.indices, len(rerun.recaps)) == ([], 1)
    assert stored_summary(env) == OTHER
    assert read_json(recap_path(env))["recap"] == OTHER


@pytest.mark.parametrize("first, recap_file_lost", [
    pytest.param("good", False, id="good-recap"),
    pytest.param("unusable", False, id="unusable-reply"),
    pytest.param("failed", False, id="engine-failure"),
    pytest.param("good", True, id="recap-file-lost"),
])
def test_a_saved_session_is_never_asked_about_again(tmp_path, first, recap_file_lost):
    from core.ai_engine import EngineError
    from core.memory_store import CampaignMemoryError
    env = make_env(tmp_path)
    answer = {"good": recap_reply(RECAP), "unusable": None, "failed": EngineError("offline")}[first]
    run_pass(env, FakeComplete(recap=answer))
    assert stored_summary(env) == (RECAP if first == "good" else JOINED)
    if recap_file_lost:
        recap_path(env).unlink()
    before = snapshot(tmp_path)
    rerun = FakeComplete(recap=recap_reply(OTHER))
    announced = []

    if recap_file_lost:
        with pytest.raises(CampaignMemoryError) as caught:
            run_pass(env, rerun, before_recap=lambda: announced.append(True))
        assert caught.value.kind == "memory_session_saved"
        assert snapshot(env.memory) == {k.removeprefix("C/memory/"): v for k, v in before.items()
                                        if k.startswith("C/memory/")}
    else:
        result = run_pass(env, rerun, before_recap=lambda: announced.append(True))
        assert (result.outcome, result.ingest.unchanged) == ("done", True)
        assert snapshot(tmp_path) == before
    assert (rerun.indices, rerun.recaps, announced) == ([], [], [])
