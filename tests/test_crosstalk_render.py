import time

import core.handoff as handoff
import core.transcript as transcript
from crosstalk_fakes import OWNER_TURNS, OWNER_WORDS, SP, bounds, limits, rows_of, render, seen, tag, w, words_of


def test_a_stretch_where_three_voices_overlap_is_one_line_naming_them_in_the_order_they_started():
    rows = rows_of(OWNER_WORDS, OWNER_TURNS)

    assert rows == [
        {"start": 30.2, "end": 31.1, "speaker": "Brittany", "text": "am I"},
        {"start": 31.2, "end": 36.6, "speaker": "[crosstalk: Brittany, Jordan, Anthony]",
         "text": "still oh face yeah down she's out of the frog right",
         "crosstalk": ["Brittany", "Jordan", "Anthony"]},
        {"start": 36.8, "end": 38.9, "speaker": "Anthony", "text": "hurl through hell"},
    ]
    assert list(rows[1]) == ["start", "end", "speaker", "text", "crosstalk"]


def test_an_overlap_shorter_than_the_minimum_keeps_the_word_by_word_assignment_and_no_note():
    minimum = limits()[0]
    length, at = 0.7 * minimum, 10.0
    turns = [[0, 40, "S0"], [at, at + length, "S1"]]
    words = words_of((at - 1.5, at - 1.1, "a"), (at + 0.1 * length, at + 0.6 * length, "yes"),
                     (at + length + 0.3, at + length + 0.7, "b"))

    rows, markdown = render(words, turns)

    assert seen(rows) == [("Jordan", "a"), ("Brittany", "yes"), ("Jordan", "b")]
    assert "crosstalk" not in markdown
    assert handoff.CROSSTALK_NOTE not in markdown


def test_an_overlap_of_exactly_the_minimum_is_crosstalk_named_by_unclipped_start_order():
    minimum = limits()[0]
    at = 10.0
    turns = [[0, 40, "S0"], [at, at + minimum, "S1"]]
    words = words_of((at - 1.5, at - 1.1, "a"), (at + 0.3 * minimum, at + 0.7 * minimum, "yes"),
                     (at + minimum + 0.5, at + minimum + 0.9, "b"))

    rows = rows_of(words, turns)

    assert seen(rows) == [("Jordan", "a"), (tag("Jordan", "Brittany"), "yes"), ("Jordan", "b")]
    assert rows[1]["crosstalk"] == ["Jordan", "Brittany"]


def stretches(gap, length):
    """Brittany talks over Jordan in two stretches `gap` apart; one word in each, one between."""
    start = 8.0
    second = start + length + gap
    turns = [[0, 60, "S0"], [start, start + length, "S1"], [second, second + length, "S1"]]
    words = [w(start + 0.1 * length, start + 0.3 * length, "x1"),
             w(start + length + 0.4 * gap, start + length + 0.6 * gap, "mid"),
             w(second + 0.1 * length, second + 0.3 * length, "x2")]
    return words, turns


def test_stretches_a_little_less_than_the_join_gap_apart_are_one_line():
    minimum, join, _ = limits()
    words, turns = stretches(join - 0.5, 2 * minimum)

    rows = rows_of(words, turns)

    assert seen(rows) == [(tag("Jordan", "Brittany"), "x1 mid x2")]
    assert (rows[0]["start"], rows[0]["end"]) == bounds(words[0], words[2])


def test_stretches_exactly_the_join_gap_apart_are_one_line():
    minimum, join, _ = limits()
    words, turns = stretches(join, 2 * minimum)

    rows = rows_of(words, turns)

    assert seen(rows) == [(tag("Jordan", "Brittany"), "x1 mid x2")]
    assert (rows[0]["start"], rows[0]["end"]) == bounds(words[0], words[2])


def test_stretches_a_little_more_than_the_join_gap_apart_stay_two_lines_with_the_between_words_single_voice():
    minimum, join, _ = limits()
    words, turns = stretches(join + 0.5, 2 * minimum)

    rows = rows_of(words, turns)

    assert seen(rows) == [(tag("Jordan", "Brittany"), "x1"), ("Jordan", "mid"),
                          (tag("Jordan", "Brittany"), "x2")]


def test_two_short_stretches_close_together_are_not_crosstalk_because_the_length_filter_comes_first():
    minimum, join, _ = limits()
    short = 0.6 * minimum
    start = 2.0
    second = start + short + min(0.5, join / 2)
    turns = [[0, 20, "S0"], [start, start + short, "S1"], [second, second + short, "S1"]]
    words = words_of((start + 0.1 * short, start + 0.8 * short, "x1"),
                     (second + 0.1 * short, second + 0.8 * short, "x2"))

    rows = rows_of(words, turns)

    assert seen(rows) == [("Brittany", "x1 x2")]


def a_long_turn_with_a_third_turn(label):
    words = words_of((2.0, 2.3, "a"), (4.0, 4.3, "b"), (6.2, 6.5, "c"))
    return rows_of(words, [[0, 10, "S0"], [3, 6, label]])


def test_a_music_or_noise_voice_never_counts_for_overlap_and_its_words_stay_dropped():
    rows = a_long_turn_with_a_third_turn("S3")

    assert seen(rows) == [("Jordan", "a"), ("Jordan", "c")]


def test_two_labels_showing_the_same_name_never_count_as_overlap():
    rows = a_long_turn_with_a_third_turn("S5")

    assert seen(rows) == [("Jordan", "a b c")]
    assert (rows[0]["start"], rows[0]["end"]) == (2.0, 6.5)


def test_a_label_missing_from_the_speakers_file_takes_part_as_unknown():
    rows = a_long_turn_with_a_third_turn("S9")

    assert seen(rows) == [("Jordan", "a"), (tag("Jordan", "Unknown"), "b"), ("Jordan", "c")]


def test_names_that_started_together_are_ordered_by_name_not_by_label_or_turn_order():
    words = words_of((1.0, 1.4, "w"))

    rows = rows_of(words, [[0, 5, "S1"], [0, 5, "S2"]])

    assert seen(rows) == [(tag("Anthony", "Brittany"), "w")]


def test_words_around_a_crosstalk_line_do_not_join_and_the_line_is_not_absorbed():
    minimum = limits()[0]
    length, at = 1.2 * minimum, 4.0
    turns = [[0, 10, "S0"], [at, at + length, "S1"]]
    a = w(3.5, 3.9, "a")
    x = w(at + 0.25 * length, at + 0.6 * length, "x")
    b = w(at + length + 0.1, at + length + 0.4, "b")

    rows = rows_of([a, x, b], turns)

    assert [(r["speaker"], r["text"], r["start"], r["end"]) for r in rows] == [
        ("Jordan", "a", *bounds(a)), (tag("Jordan", "Brittany"), "x", *bounds(x)),
        ("Jordan", "b", *bounds(b))]


def test_a_stretch_with_no_word_in_it_makes_no_line_and_no_note():
    words = words_of((1.0, 1.3, "a"), (8.0, 8.3, "c"))

    rows, markdown = render(words, [[0, 10, "S0"], [3, 6, "S1"]])

    assert seen(rows) == [("Jordan", "a"), ("Jordan", "c")]
    assert "crosstalk" not in markdown
    assert handoff.CROSSTALK_NOTE not in markdown


def test_without_turns_every_word_is_one_unknown_utterance():
    words = words_of((0.0, 0.4, "one"), (0.5, 0.9, "two"), (1.0, 1.4, "three"))

    utts = transcript.table_utterances(words, [], SP)

    assert [(u["start"], u["end"], u["speaker"], u["text"]) for u in utts] == [
        (0.0, 1.4, "UNKNOWN", "one two three")]


def test_without_words_there_are_no_utterances():
    assert transcript.table_utterances([], [[0, 10, "S0"], [3, 8, "S1"]], SP) == []


def test_a_zero_length_turn_inside_another_is_never_crosstalk_and_does_not_raise():
    words = words_of((4.0, 4.4, "a"), (5.2, 5.6, "b"))

    utts = transcript.table_utterances(words, [[0, 10, "S0"], [5, 5, "S1"]], SP)
    rows = rows_of(words, [[0, 10, "S0"], [5, 5, "S1"]])

    assert [(u["speaker"], u["text"]) for u in utts] == [("S0", "a b")]
    assert seen(rows) == [("Jordan", "a b")]


def test_a_four_hour_session_is_rendered_without_scanning_every_word_against_every_turn():
    turns = [[i * 1.4, i * 1.4 + 1.5, f"S{i % 3}"] for i in range(10000)]
    words = [w(i * 0.35, i * 0.35 + 0.3, "x") for i in range(40000)]

    started = time.perf_counter()
    utts = transcript.table_utterances(words, turns, SP)
    elapsed = time.perf_counter() - started

    assert utts
    assert elapsed < 20
