from pathlib import Path

import pytest
from processing_fakes import INTRO

import common
from core import handoff
from core.handoff import MIC, build_transcript

REPO_ROOT = Path(__file__).resolve().parent.parent


def utt(start, speaker, text, length=1.0, end=None):
    return {"start": start, "end": start + length if end is None else end,
            "speaker": speaker, "text": text}


def spk(name, placeholder="Speaker 1"):
    return {"name": name, "placeholder": placeholder}


@pytest.mark.parametrize("fmt_ts", [handoff.fmt_ts, common.fmt_ts], ids=["core", "common"])
@pytest.mark.parametrize("seconds, expected", [
    (0, "00:00:00"),
    (59.99, "00:00:59"),
    (3661.9, "01:01:01"),
    (-5, "00:00:00"),
    (360000, "100:00:00"),
])
def test_timestamps_truncate_clamp_and_do_not_wrap_hours(fmt_ts, seconds, expected):
    assert fmt_ts(seconds) == expected


def test_row_speakers_use_my_name_stripped_names_placeholders_and_unknown_and_drop_dashes():
    speakers = {"S0": spk(" Dave ", "Speaker 1"), "S1": spk("", "Speaker 2"),
                "S2": spk("-", "Speaker 3")}
    mic = [utt(0, MIC, "mic line")]
    table = [utt(10, "S0", "from s0"), utt(20, "S1", "from s1"), utt(30, "S2", "dropped"),
             utt(40, "S9", "who is this")]
    rows, _ = build_transcript("sess", mic, table, speakers, "Me")
    assert [(r["speaker"], r["text"]) for r in rows] == [
        ("Me", "mic line"), ("Dave", "from s0"), ("Speaker 2", "from s1"),
        ("Unknown", "who is this")]


def test_rows_merge_only_when_the_gap_is_at_most_two_seconds():
    speakers = {"S0": spk("Dave")}
    table = [utt(1.0, "S0", "a", end=3.0), utt(5.0, "S0", "b", end=6.456),
             utt(8.5, "S0", "c", end=9.0)]
    rows, _ = build_transcript("sess", [], table, speakers, "Me")
    assert rows == [
        {"start": 1.0, "end": 6.456, "speaker": "Dave", "text": "a b"},
        {"start": 8.5, "end": 9.0, "speaker": "Dave", "text": "c"},
    ]


def test_a_dropped_speaker_between_two_rows_of_the_same_person_does_not_split_them():
    speakers = {"S0": spk("Dave"), "S1": spk("-")}
    table = [utt(0, "S0", "one"), utt(1.5, "S1", "two", length=0.5), utt(2.5, "S0", "three",
                                                                           length=0.5)]
    rows, _ = build_transcript("sess", [], table, speakers, "Me")
    assert rows == [{"start": 0, "end": 3.0, "speaker": "Dave", "text": "one three"}]


def test_two_labels_with_the_same_display_name_merge_into_one_row():
    speakers = {"S0": spk("Dave"), "S1": spk("Dave", "Speaker 2")}
    table = [utt(0, "S0", "one"), utt(1.5, "S1", "two", length=0.5)]
    rows, _ = build_transcript("sess", [], table, speakers, "Me")
    assert rows == [{"start": 0, "end": 2.0, "speaker": "Dave", "text": "one two"}]


def test_mic_and_table_utterances_form_one_timeline_with_mic_first_on_equal_starts():
    speakers = {"S0": spk("Dave")}
    mic = [utt(0, MIC, "m0"), utt(10, MIC, "m10"), utt(20, MIC, "m20")]
    table = [utt(5, "S0", "t5"), utt(10, "S0", "t10"), utt(25, "S0", "t25")]
    rows, _ = build_transcript("sess", mic, table, speakers, "Me")
    assert [(r["speaker"], r["text"]) for r in rows] == [
        ("Me", "m0"), ("Dave", "t5"), ("Me", "m10"), ("Dave", "t10"), ("Me", "m20"),
        ("Dave", "t25")]


def test_cast_line_lists_me_then_sorted_unique_visible_names_without_dropped_speakers():
    speakers = {
        "S0": spk("Zed", "Speaker 1"), "S1": spk("", "Speaker 2"), "S2": spk("Amy", "Speaker 3"),
        "S3": spk("-", "Speaker 4"), "S4": spk(" - ", "Speaker 5"), "S5": spk("Dave", "Speaker 6"),
        "S6": spk("Dave", "Speaker 7"),
    }
    table = [utt(0, "S0", "z"), utt(10, "S5", "d")]
    _, markdown = build_transcript("sess", [], table, speakers, "Me")
    assert markdown.split("\n")[2] == "Speakers: Me, Amy, Dave, Speaker 2, Zed"


def test_markdown_is_exact_and_row_starts_are_rounded_to_two_places():
    speakers = {"S0": spk("Dave")}
    mic = [utt(12.3456, MIC, "Hi, Zoë's here", length=2.0)]
    table = [utt(3725.0, "S0", "hello there", length=2.0)]
    rows, markdown = build_transcript("2026-03-14_1900", mic, table, speakers, "Me")
    assert rows[0]["start"] == 12.35
    assert markdown == (
        "# Session transcript: 2026-03-14_1900\n"
        "\n"
        "Speakers: Me, Dave\n"
        "\n"
        "[00:00:12] **Me:** Hi, Zoë's here\n"
        "[01:02:05] **Dave:** hello there\n"
    )


def test_handoff_stitches_prompt_party_campaign_notes_session_notes_and_transcript_exactly():
    text = handoff.build_handoff(
        "Prompt – text\n\n", {"Me": "DM", "Dave": "Thorin"}, "  Notes\n",
        "\n  Zoë spelled with ë\nIreena  \n\n", "# T\nline\n")
    assert text == (
        "Prompt – text\n"
        "\n"
        "# 1. Who plays whom\n"
        "\n"
        "- Me: DM\n"
        "- Dave: Thorin\n"
        "\n"
        "# 2. Campaign notes so far\n"
        "\n"
        "Notes\n"
        "\n"
        "# 3. Session notes\n"
        "\n" + INTRO + "\n"
        "\n"
        "Zoë spelled with ë\nIreena\n"
        "\n"
        "# 4. Transcript\n"
        "\n"
        "# T\nline\n"
    )
    assert not hasattr(handoff, "build_for_claude")


def test_memory_text_is_its_own_stripped_block_between_the_prompt_and_the_first_section():
    text = handoff.build_handoff("P\n", {"Me": "DM"}, None, None, "# T\n",
                                 memory_text="## M\n\nBody\n")
    assert text == (
        "P\n\n## M\n\nBody\n\n# 1. Who plays whom\n\n- Me: DM\n\n# 2. Campaign notes so far\n\n"
        "(none yet: this is the first recorded session)\n\n# 3. Session notes\n\n"
        "(none for this session)\n\n# 4. Transcript\n\n# T\n")


def test_memory_so_far_is_its_own_part_at_the_end_of_the_campaign_notes_section_and_names_no_assistant():
    text = handoff.build_handoff("P\n", {"Me": "DM"}, "N\n", None, "# T\n", memory_text="## M\n",
                                 memory_so_far="BODY\n")
    assert text == (
        "P\n\n## M\n\n# 1. Who plays whom\n\n- Me: DM\n\n# 2. Campaign notes so far\n\nN\n\n"
        "## Campaign memory so far\n\n" + handoff.MEMORY_SO_FAR_INTRO + "\n\nBODY\n\n"
        "# 3. Session notes\n\n(none for this session)\n\n# 4. Transcript\n\n# T\n")
    for assistant in ("claude", "chatgpt", "gemini"):
        assert assistant not in handoff.MEMORY_SO_FAR_INTRO.casefold()


@pytest.mark.parametrize("memory_so_far", [
    pytest.param(None, id="none"),
    pytest.param("", id="empty"),
    pytest.param("  \n", id="whitespace-only"),
])
def test_a_missing_or_blank_memory_so_far_leaves_the_hand_off_unchanged(memory_so_far):
    args = ("P\n", {"Me": "DM"}, "N\n", "Typed\n", "# T\n")
    assert handoff.build_handoff(*args, memory_text="## M\n", memory_so_far=memory_so_far) == (
        handoff.build_handoff(*args, memory_text="## M\n"))


@pytest.mark.parametrize("session_notes, campaign_notes", [
    pytest.param(None, None, id="both-missing"),
    pytest.param("", "  \n", id="empty-session-notes-blank-campaign-notes"),
    pytest.param(" \n\t", None, id="whitespace-only-session-notes"),
])
def test_handoff_falls_back_to_placeholders_when_party_or_either_notes_are_empty(
        session_notes, campaign_notes):
    text = handoff.build_handoff("Prompt", {}, campaign_notes, session_notes, "# T\n")
    assert "(not filled in; work it out from the transcript)" in text
    assert "(none yet: this is the first recorded session)" in text
    assert text.endswith("# 3. Session notes\n\n(none for this session)\n\n# 4. Transcript\n\n# T\n")
    assert INTRO not in text


SENTENCE_ONE = (
    "You are the campaign scribe for our tabletop RPG group. Below are (1) who plays whom, "
    "(2) our campaign notes so far (may be empty for the first session), (3) notes typed during "
    "tonight's session, such as names and items copied from the game's text chat (may be empty), "
    "and (4) a machine transcript of tonight's session from Roll20 voice chat.")
SPELLING_SENTENCE = (
    "When a name is spelled several ways, use the spelling from the session notes if they have it, "
    "then the campaign notes; otherwise pick the most likely spelling. Use it consistently.")


def test_the_shipped_summary_prompt_replaces_the_old_file_and_names_the_session_notes_and_spelling_rule():
    new, old = REPO_ROOT / "summary_prompt.md", REPO_ROOT / "claude_prompt.md"
    assert new.is_file()
    assert not old.exists()
    text = new.read_text(encoding="utf-8")
    assert SENTENCE_ONE in text
    assert SPELLING_SENTENCE in text
    assert "and (3) a machine transcript" not in text
    assert "pick the most likely spelling and use it consistently" not in text


def _read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def _tree_files(folder):
    return [p for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]


def test_no_shipped_file_uses_the_old_claude_names_and_no_code_or_default_text_names_claude():
    old_names = ("for_claude.md", "claude_prompt.md", "For Claude:")
    named = [REPO_ROOT / "README.md", REPO_ROOT / "config.toml", REPO_ROOT / "summary_prompt.md",
             *REPO_ROOT.glob("*.py"), *REPO_ROOT.glob("*.bat"),
             *_tree_files(REPO_ROOT / "core"), *_tree_files(REPO_ROOT / "app")]
    old_name_hits = sorted(f"{p.relative_to(REPO_ROOT).as_posix()}: {n}"
                           for p in named for n in old_names if n in _read(p))
    assert old_name_hits == []

    agnostic = [REPO_ROOT / "config.toml", REPO_ROOT / "summary_prompt.md", *REPO_ROOT.glob("*.py"),
                *(p for d in ("core", "app") for p in _tree_files(REPO_ROOT / d) if p.suffix == ".py")]
    claude_hits = sorted(p.relative_to(REPO_ROOT).as_posix() for p in agnostic
                         if "claude" in _read(p).casefold())
    assert claude_hits == []
