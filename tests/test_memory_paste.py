import json
import sys

import pytest
from memory_fakes import BEGIN, END, NOW, S, assert_memory_error, ingest, make_camp, paste, read_entity

OBJ = {"session_summary": "x", "facts": []}
LINE = json.dumps(OBJ)
FENCED_LOWER = ("NOTES\n\n```\n  `begin campaign memory 1`  \n```json\n" + LINE + "\n```\n"
                "` end campaign memory `\n```\n")
PLAIN = "NOTES\n" + BEGIN + "\n" + LINE + "\n" + END + "\n"


@pytest.mark.parametrize("raw, expected", [
    pytest.param(paste(OBJ), ("NOTES", LINE), id="a-fenced-block"),
    pytest.param(PLAIN, ("NOTES", LINE), id="b-markers-without-a-fence"),
    pytest.param(FENCED_LOWER, ("NOTES", LINE), id="c-lower-case-backticked-markers-and-inner-fences"),
    pytest.param(paste(OBJ) + "AFTER\n", ("NOTES\n\nAFTER", LINE), id="d-text-after-the-closing-fence-stays"),
    pytest.param("  just notes \n", ("just notes", None), id="e-no-marker-means-no-block"),
])
def test_split_paste_separates_the_notes_from_the_memory_block(raw, expected):
    from core.memory_paste import split_paste
    assert tuple(split_paste(raw)) == expected


@pytest.mark.parametrize("raw", [
    pytest.param("NOTES\n" + BEGIN + "\n" + LINE + "\n", id="f-begin-without-end"),
    pytest.param(PLAIN + BEGIN + "\n" + LINE + "\n" + END + "\n", id="g-two-begin-lines"),
    pytest.param(PLAIN.replace("MEMORY 1", "MEMORY 2"), id="h-other-format-version"),
])
def test_split_paste_refuses_a_block_it_cannot_delimit(raw):
    from core.memory_paste import split_paste
    with pytest.raises(ValueError) as caught:
        split_paste(raw)
    assert_memory_error(caught, "memory_block_unreadable")


@pytest.mark.parametrize("raw, expected", [
    pytest.param("  just notes \n", "just notes", id="a-no-marker-is-the-stripped-paste"),
    pytest.param(paste(OBJ) + "AFTER\n", "NOTES\n\nAFTER", id="b-a-delimited-block-leaves-the-text-around-it"),
    pytest.param("N\n\n```\n" + BEGIN + "\n{", "N", id="c-begin-without-end-drops-the-fence-before-it"),
    pytest.param(PLAIN + BEGIN + "\n" + LINE + "\n" + END + "\n", "NOTES", id="d-two-begin-lines"),
    pytest.param(PLAIN.replace("MEMORY 1", "MEMORY 2"), "NOTES", id="e-other-format-version"),
    pytest.param("```\n" + BEGIN + "\n" + LINE + "\n" + END + "\n```\n", "", id="f-only-a-block"),
    pytest.param("N\n`begin campaign memory 1`\n{", "N", id="g-lower-case-backticked-begin-line"),
])
def test_notes_part_is_what_comes_before_any_memory_block_and_never_raises(raw, expected):
    from core.memory_paste import notes_part
    assert notes_part(raw) == expected


@pytest.mark.parametrize("block, chained", [
    pytest.param("not json", True, id="not-json"),
    pytest.param("[]", False, id="not-an-object"),
    pytest.param('{"facts": [], "facts": []}', True, id="duplicate-key"),
    pytest.param('{"facts": {}}', False, id="section-is-not-a-list"),
    pytest.param('{"session_summary": 3}', False, id="summary-is-not-text"),
    pytest.param("[" * (sys.getrecursionlimit() * 100), True, id="nesting-deeper-than-the-recursion-limit"),
])
def test_parse_block_refuses_text_that_is_not_a_well_formed_memory_object(block, chained):
    from core.memory_paste import parse_block
    with pytest.raises(ValueError) as caught:
        parse_block(block)
    assert_memory_error(caught, "memory_block_unreadable")
    if chained:
        assert caught.value.__cause__ is not None


@pytest.mark.parametrize("block", [
    pytest.param(r'{"entities":[{"name":"A\ud800","kind":"person"}]}', id="a-in-a-name"),
    pytest.param(r'{"entities":[{"name":"Ok","kind":"person"},{"name":"B\udfff"}]}', id="b-in-a-later-record"),
    pytest.param(r'{"facts":[{"about":"X","text":"t\udc00"}]}', id="c-in-a-fact"),
])
def test_parse_block_refuses_a_lone_surrogate_escape_chained_from_the_encoding_error(block):
    from core.memory_paste import parse_block
    with pytest.raises(ValueError) as caught:
        parse_block(block)
    assert_memory_error(caught, "memory_block_unreadable")
    assert isinstance(caught.value.__cause__, UnicodeEncodeError)


def test_parse_block_fills_missing_sections_and_keeps_given_ones():
    from core.memory_paste import parse_block
    empty = parse_block("{}")
    assert [empty[k] for k in ("entities", "facts", "links", "hooks")] == [[], [], [], []]
    assert (empty["session_summary"], empty["in_world_date"]) == ("", "")
    full = parse_block('{"session_summary": "s", "in_world_date": "d", "entities": [{"name": "A"}],'
                       ' "unknown": 5}')
    assert (full["session_summary"], full["in_world_date"], full["entities"]) == ("s", "d", [{"name": "A"}])


def test_the_instruction_text_names_both_markers_keeps_the_table_talk_rule_and_its_example_parses(tmp_path):
    from core.memory_paste import BEGIN_MARKER, END_MARKER, MEMORY_INSTRUCTIONS
    rule = ("Only include what is true and known in the game world. Leave out table talk: chit-chat, "
            "rules discussion, jokes and anything said out of character. If the table agreed something "
            "out of character that changes the campaign, such as a retcon or a house rule, include it "
            'as a fact with "in_game": false.')
    assert (BEGIN_MARKER, END_MARKER) == ("BEGIN CAMPAIGN MEMORY 1", "END CAMPAIGN MEMORY")
    lines = MEMORY_INSTRUCTIONS.splitlines()
    assert BEGIN_MARKER in lines and END_MARKER in lines
    assert rule in MEMORY_INSTRUCTIONS
    assert not any(name in MEMORY_INSTRUCTIONS.casefold() for name in ("claude", "chatgpt", "gemini"))
    camp = make_camp(tmp_path)
    result = ingest(camp, camp.s, MEMORY_INSTRUCTIONS, party={}, now=NOW)
    assert result.rejected == ()
    assert sorted(result.created) == ["person-lord-vael", "place-thornwick"]
    assert len(result.facts) == 1 and len(result.hooks) == 1
    links = read_entity(camp, "person-lord-vael")["link"]
    assert [(link["to"], link["relation"], link["session"]) for link in links] == [
        ("place-thornwick", "rules", S)]
