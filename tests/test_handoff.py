import pytest

import common
from core import handoff
from core.handoff import MIC, build_for_claude, build_transcript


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


def test_for_claude_stitches_prompt_party_notes_and_transcript_exactly():
    text = build_for_claude("Prompt – text\n\n", {"Me": "DM", "Dave": "Thorin"}, "  Notes\n",
                            "# T\nline\n")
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
        "# 3. Transcript\n"
        "\n"
        "# T\nline\n"
    )


@pytest.mark.parametrize("notes", [None, "  \n"], ids=["missing", "blank"])
def test_for_claude_falls_back_when_party_or_notes_are_empty(notes):
    text = build_for_claude("Prompt", {}, notes, "# T\n")
    assert "(not filled in; work it out from the transcript)" in text
    assert "(none yet: this is the first recorded session)" in text
