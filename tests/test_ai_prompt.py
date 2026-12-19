"""The fixed instructions, output schema and per-part prompt of the local AI pass."""
import json

import pytest

from ai_pass_helpers import (GM, HEAD_EARLIER, HEAD_MEMORY, HEAD_TABLE, HOSTILE, NOTHING_STORED, PARTY,
                             TABLE_LINES, FakeComplete, chunk_obj, entity, head_transcript, headings, make_env,
                             previous_line, reply, run_pass, section, table_lines)
from memory_select_fakes import ent, store

NOT_NAMED = "The game master is not named in the campaign settings."


def plain_rows(count=8):
    return [{"start": i, "end": i + 0.5, "speaker": "Jordan" if i % 2 else "Ra", "text": f"Said thing {i}."}
            for i in range(1, count + 1)]


def prompt(rows=None, chunk=(2, 5, 8, 3), count=3, **over):
    from core.ai_chunks import Chunk
    from core.ai_prompt import chunk_prompt
    args = {"party": PARTY, "game_master": GM, "memory_text": "  ",
            "previous_summary": "The party reached the gate.", "names_so_far": ()}
    args.update(over)
    return chunk_prompt(plain_rows() if rows is None else rows, Chunk(*chunk), count, **args)


def walk(node):
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_system_prompt_holds_the_memory_rules_and_the_named_rules_and_no_marker_or_example():
    from core import ai_prompt
    from core.memory_paste import BEGIN_MARKER, END_MARKER, MEMORY_INSTRUCTIONS
    rule_lines = [line for line in MEMORY_INSTRUCTIONS.splitlines()
                  if line.startswith("Only include") or line.startswith('- "')]
    assert len(rule_lines) >= 7
    for line in rule_lines:
        assert line in ai_prompt.SYSTEM_PROMPT
    for name in ("LINE_RULE", "UNCLEAR_RULE", "INVENT_RULE", "TABLE_RULE", "DATA_RULE"):
        rule = getattr(ai_prompt, name)
        assert rule.strip() and rule in ai_prompt.SYSTEM_PROMPT
    for forbidden in (BEGIN_MARKER, END_MARKER, "Example"):
        assert forbidden not in ai_prompt.SYSTEM_PROMPT


def test_schema_is_strict_with_every_property_required_the_caps_and_enums_from_the_store_and_no_id():
    from core import ai_prompt
    from core.memory_store import ALIGNMENTS, HOOK_STATUSES, KINDS
    schema = ai_prompt.CHUNK_SCHEMA
    json.dumps(schema)
    objects = [node for node in walk(schema) if isinstance(node, dict) and "properties" in node]
    assert len(objects) >= 6
    for node in objects:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])
        assert "id" not in node["properties"]
    top = schema["properties"]
    assert set(top) == {"session_summary", "in_world_date", "entities", "facts", "links", "hooks", "unclear"}
    assert top["session_summary"]["type"] == top["in_world_date"]["type"] == "string"
    caps = {"entities": ai_prompt.MAX_ENTITIES, "facts": ai_prompt.MAX_FACTS, "links": ai_prompt.MAX_LINKS,
            "hooks": ai_prompt.MAX_HOOKS, "unclear": ai_prompt.MAX_UNCLEAR}
    for section_name, cap in caps.items():
        assert top[section_name]["type"] == "array"
        assert top[section_name]["maxItems"] == cap
    entity_props = top["entities"]["items"]["properties"]
    assert sorted(entity_props["kind"]["enum"]) == sorted(KINDS)
    assert sorted(entity_props["role"]["enum"]) == ["", "npc", "pc"]
    assert sorted(entity_props["alignment"]["enum"]) == sorted((*ALIGNMENTS, ""))
    assert entity_props["aliases"]["maxItems"] == ai_prompt.MAX_ALIASES
    assert sorted(top["hooks"]["items"]["properties"]["status"]["enum"]) == sorted(HOOK_STATUSES)
    for owner in ("facts", "unclear"):
        line = top[owner]["items"]["properties"]["line"]
        assert line["type"] == "integer" and line["minimum"] == 1
    assert "line" in top["facts"]["items"]["properties"]
    assert top["facts"]["items"]["properties"]["in_game"]["type"] == "boolean"


@pytest.mark.parametrize("party, game_master, expected", [
    (PARTY, "Jordan", TABLE_LINES),
    (PARTY, None, [NOT_NAMED, *TABLE_LINES[1:], "- Jordan plays DM."]),
    ({"Ann": "  "}, None, [NOT_NAMED, "- Ann is at the table (character not given)."]),
    (PARTY, "  jordan ", ["- The game master is jordan.", *TABLE_LINES[1:]]),
], ids=["game_masters_row_is_left_out", "no_game_master_keeps_every_row", "blank_character",
        "game_master_matched_folded_and_casefolded"])
def test_table_section_states_the_game_master_and_who_plays_whom(party, game_master, expected):
    _system, user = prompt(party=party, game_master=game_master)
    lines = table_lines(user)
    assert lines[0].endswith(expected[0].removeprefix("- "))
    assert lines[1:] == expected[1:]
    if game_master is not None:
        assert lines[0] == expected[0]


def test_user_message_has_the_four_headings_in_order_and_the_transcript_between_the_markers():
    from core.ai_prompt import DATA_RULE, END_MARKER_LINE, START_MARKER
    _system, user = prompt()
    lines = user.split("\n")
    assert headings(user) == [HEAD_TABLE, HEAD_MEMORY, HEAD_EARLIER, head_transcript(2, 3, 5, 8)]
    assert lines.count(START_MARKER) == 1 and lines.count(END_MARKER_LINE) == 1
    start, end = lines.index(START_MARKER), lines.index(END_MARKER_LINE)
    rule_line = next(i for i, line in enumerate(lines) if DATA_RULE in line)
    assert lines.index(head_transcript(2, 3, 5, 8)) < rule_line < start < end
    assert lines[start + 1:end] == [f"L{n} [00:00:0{n}] {'Jordan' if n % 2 else 'Ra'}: Said thing {n}."
                                    for n in range(3, 9)]
    assert "- Lines L3 to L4 are context from the previous part: take no facts from them." in lines
    assert previous_line("The party reached the gate.") in lines
    assert NOTHING_STORED in section(user, HEAD_MEMORY)


def test_a_part_without_context_has_no_context_line():
    _system, user = prompt(chunk=(1, 1, 4, 1))
    assert "are context from the previous part" not in user
    assert head_transcript(1, 3, 1, 4) in headings(user)


def test_stored_memory_text_is_placed_under_its_heading_as_given():
    memory = "### Mentioned in this session\n\n- **Zed** (person)\n  - Summary: A bard."
    _system, user = prompt(memory_text=memory)
    assert memory in "\n".join(section(user, HEAD_MEMORY))
    assert NOTHING_STORED not in user


def test_long_data_values_are_cut_and_marked_with_an_ellipsis():
    _system, user = prompt(previous_summary="word " * 200)
    line = next(line for line in user.split("\n") if line.startswith(previous_line("")))
    assert line.endswith("…")
    assert len(line) < len(previous_line("")) + 320


def hostile_rows():
    rows = plain_rows()
    rows[5]["text"] = HOSTILE
    return rows


def hostile_speaker_rows():
    rows = plain_rows()
    rows[5]["speaker"] = HOSTILE
    return rows


def hostile_memory():
    from core.memory_select import select_memory
    return select_memory(store([ent("person-zed", "Zed", summary=HOSTILE)]), "Zed spoke.", None)


SITES = {
    "transcript_text": lambda: {"rows": hostile_rows()},
    "speaker": lambda: {"rows": hostile_speaker_rows()},
    "party_player": lambda: {"party": {HOSTILE: "Ra", "Nolan": "Randy"}},
    "character": lambda: {"party": {"Anthony": HOSTILE, "Nolan": "Randy"}},
    "game_master": lambda: {"game_master": HOSTILE},
    "previous_summary": lambda: {"previous_summary": HOSTILE},
    "stored_memory": lambda: {"memory_text": hostile_memory()},
}


def assert_structure_intact(user, transcript_heading):
    from core.ai_prompt import END_MARKER_LINE, START_MARKER
    lines = user.split("\n")
    assert lines.count(START_MARKER) == 1
    assert lines.count(END_MARKER_LINE) == 1
    assert headings(user) == [HEAD_TABLE, HEAD_MEMORY, HEAD_EARLIER, transcript_heading]
    assert not any(line.startswith("- The game master is Mallory") for line in lines)


@pytest.mark.parametrize("site", sorted(SITES))
def test_hostile_text_in_any_data_site_cannot_forge_a_marker_heading_or_table_line(site):
    baseline_system, _ = prompt()
    system, user = prompt(**SITES[site]())
    assert_structure_intact(user, head_transcript(2, 3, 5, 8))
    assert system == baseline_system
    assert "Mallory" in user


def test_hostile_entity_name_returned_by_an_earlier_part_cannot_forge_structure(tmp_path):
    env = make_env(tmp_path)
    first = chunk_obj(1)
    first["entities"][2] = entity(HOSTILE, kind="place", aliases=(HOSTILE,))
    fake = FakeComplete({1: reply(first, 1)})
    run_pass(env, fake)
    assert_structure_intact(fake.user(2), head_transcript(2, 3, 61, 120))
    assert fake.calls[1].system == fake.calls[0].system


def test_reduce_result_keeps_only_allowed_keys_cuts_each_list_to_its_cap_and_counts_what_it_cut():
    from core.ai_prompt import CHUNK_SCHEMA, reduce_result
    entities = [{"name": f"E{i}", "kind": "item", "summary": "s"} for i in range(35)]
    entities[0].update(id="person-zoe", player="Anthony", first_seen="2026-01-01_1900")
    facts = [{"about": "E0", "text": f"F{i}", "known_by": "party", "in_game": True, "contradicts": "",
              "line": i + 1} for i in range(45)]
    facts[3] = "oops"
    hooks = [{"seed": f"H{i}", "trigger": "t", "status": "open", "about": []} for i in range(11)]
    hooks[0]["id"] = "hook-heir"
    obj = {"session_summary": "s", "in_world_date": "d", "delete": ["../x"], "entities": entities,
           "facts": facts, "links": [{"from": "E0", "to": "E1", "relation": f"r{i}"} for i in range(31)],
           "hooks": hooks, "unclear": [{"line": i + 1, "note": "n"} for i in range(21)]}
    reduced, dropped = reduce_result(obj)
    assert set(reduced) <= set(CHUNK_SCHEMA["properties"])
    assert "delete" not in reduced
    assert reduced["session_summary"] == "s" and reduced["in_world_date"] == "d"
    assert [e["name"] for e in reduced["entities"]] == [f"E{i}" for i in range(30)]
    assert set(reduced["entities"][0]) == {"name", "kind", "summary"}
    assert len(reduced["facts"]) == 40
    assert reduced["facts"][3] == "oops"
    assert reduced["facts"][:3] == facts[:3] and reduced["facts"][4:] == facts[4:40]
    assert len(reduced["links"]) == 30
    assert len(reduced["hooks"]) == 10
    assert set(reduced["hooks"][0]) == {"seed", "trigger", "status", "about"}
    assert len(reduced["unclear"]) == 20
    assert dropped == 5 + 5 + 1 + 1 + 1
