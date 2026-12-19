from crosstalk_fakes import BASE_HEAD, BASE_TAIL, BASE_TURNS, SP, limits, mic, person, rows_of, seen, words_of

SWORD = (3.3, 3.8, "sword")


def base_words(middle=(SWORD,)):
    return words_of(*BASE_HEAD, *middle, *BASE_TAIL)


def test_a_short_line_between_two_lines_of_one_speaker_joins_that_speaker():
    rows = rows_of(base_words(), BASE_TURNS)

    assert seen(rows) == [("Jordan", "I draw my sword and swing")]
    assert (rows[0]["start"], rows[0]["end"]) == (0.5, 5.0)


def test_a_joined_character_voice_keeps_its_player_and_character():
    speakers = {**SP, "S0": person("Jordan", "Grimble")}

    rows = rows_of(base_words(), BASE_TURNS, speakers)

    assert rows == [{"start": 0.5, "end": 5.0, "speaker": "Grimble (Jordan)",
                     "text": "I draw my sword and swing", "player": "Jordan", "character": "Grimble"}]


def test_a_music_voice_around_the_lines_changes_nothing():
    rows = rows_of(base_words(), BASE_TURNS + [[0, 10, "S3"]])

    assert seen(rows) == [("Jordan", "I draw my sword and swing")]


def run_of(count):
    step = 0.66 / count
    return [(3.22 + k * step, 3.22 + k * step + 0.7 * step, f"w{k}") for k in range(count)]


def test_a_run_of_exactly_the_word_limit_is_joined():
    count = limits()[2]
    middle = run_of(count)

    rows = rows_of(base_words(middle), BASE_TURNS)

    assert seen(rows) == [("Jordan", "I draw my " + " ".join(m[2] for m in middle) + " and swing")]


def test_a_run_one_word_over_the_limit_stays_its_own_line():
    count = limits()[2] + 1
    middle = run_of(count)

    rows = rows_of(base_words(middle), BASE_TURNS)

    assert seen(rows) == [("Jordan", "I draw my"), ("Brittany", " ".join(m[2] for m in middle)),
                          ("Jordan", "and swing")]


def gap_case(start, stop, tail):
    turns = [[0, 3, "S0"], [3.9, 4.6, "S1"], [4.7, 8, "S0"]]
    words = words_of((0.5, 0.8, "we"), (1.5, 2.0, "go"), (start, stop, "x"), tail)
    return rows_of(words, turns)


def test_a_gap_of_exactly_two_seconds_on_each_side_still_joins():
    rows = gap_case(4.0, 4.5, (5.0, 5.4, "now"))

    assert seen(rows) == [("Jordan", "we go x now")]
    assert (rows[0]["start"], rows[0]["end"]) == (0.5, 5.4)


def test_a_gap_over_two_seconds_before_the_short_line_keeps_three_lines():
    rows = gap_case(4.1, 4.5, (5.0, 5.4, "now"))

    assert seen(rows) == [("Jordan", "we go"), ("Brittany", "x"), ("Jordan", "now")]


def test_a_gap_over_two_seconds_after_the_short_line_keeps_three_lines():
    rows = gap_case(4.0, 4.5, (6.6, 7.0, "now"))

    assert seen(rows) == [("Jordan", "we go"), ("Brittany", "x"), ("Jordan", "now")]


def test_neighbours_who_are_different_people_leave_the_short_line_alone():
    turns = [[0, 3, "S0"], [3.2, 3.9, "S1"], [4.0, 7.0, "S2"]]

    rows = rows_of(base_words(), turns)

    assert seen(rows) == [("Jordan", "I draw my"), ("Brittany", "sword"), ("Anthony", "and swing")]


def test_a_players_own_voice_between_their_character_voice_is_not_absorbed():
    speakers = {"S0": person("Dave", "Grimble"), "S1": person("Dave")}

    rows = rows_of(base_words(), BASE_TURNS, speakers)

    assert seen(rows) == [("Grimble (Dave)", "I draw my"), ("Dave", "sword"),
                          ("Grimble (Dave)", "and swing")]


def test_two_character_voices_of_one_player_are_not_absorbed_into_each_other():
    speakers = {"S0": person("Jordan", "Guard"), "S1": person("Jordan", "Thief")}

    rows = rows_of(base_words(), BASE_TURNS, speakers)

    assert seen(rows) == [("Guard (Jordan)", "I draw my"), ("Thief (Jordan)", "sword"),
                          ("Guard (Jordan)", "and swing")]


def test_a_mic_line_between_a_short_line_and_its_neighbour_breaks_the_sandwich():
    words = words_of((0.5, 0.8, "I"), (1.0, 1.4, "draw"), SWORD, (4.2, 4.5, "and"))

    rows = rows_of(words, BASE_TURNS, mic_utts=[mic(1.6, 2.4, "ok then")])

    assert seen(rows) == [("Jordan", "I draw"), ("Quinn", "ok then"), ("Brittany", "sword"),
                          ("Jordan", "and")]


def test_a_mic_line_between_two_lines_of_one_speaker_is_not_absorbed():
    turns = [[0, 2.5, "S0"], [4.0, 7.0, "S0"]]
    words = words_of((0.5, 0.8, "I"), (1.5, 2.0, "draw"), (4.1, 4.5, "and"))

    rows = rows_of(words, turns, mic_utts=[mic(3.0, 3.5, "ok")])

    assert seen(rows) == [("Jordan", "I draw"), ("Quinn", "ok"), ("Jordan", "and")]


def test_a_table_line_between_two_mic_lines_is_not_absorbed_into_the_mic_person():
    mics = [mic(0.5, 2.0, "we go"), mic(4.1, 4.5, "now")]

    rows = rows_of(words_of((3.1, 3.5, "yes")), [[3.0, 3.6, "S1"]], mic_utts=mics)

    assert seen(rows) == [("Quinn", "we go"), ("Brittany", "yes"), ("Quinn", "now")]


def test_a_merged_line_counts_as_the_previous_line_for_the_next_short_line():
    turns = [[0, 3, "S0"], [3.2, 3.9, "S1"], [4.0, 6.0, "S0"], [6.2, 6.9, "S2"], [7.0, 10, "S0"]]
    words = words_of((0.5, 0.8, "a"), (2.0, 2.5, "b"), (3.3, 3.8, "x"), (4.2, 4.5, "c"),
                     (5.0, 5.5, "d"), (6.3, 6.8, "y"), (7.2, 7.5, "e"))

    rows = rows_of(words, turns)

    assert seen(rows) == [("Jordan", "a b x c d y e")]
    assert (rows[0]["start"], rows[0]["end"]) == (0.5, 7.5)


def test_a_joined_line_that_is_itself_short_is_not_absorbed_into_its_neighbours_again():
    words_in_joined_row = 3
    assert limits()[2] >= words_in_joined_row
    turns = [[0, 1, "S1"], [1.2, 2, "S0"], [2.2, 3, "S2"], [3.2, 4, "S0"], [4.2, 5, "S1"]]
    words = words_of((0.2, 0.8, "yeah"), (1.3, 1.9, "no"), (2.3, 2.9, "uh"), (3.3, 3.9, "wait"),
                     (4.3, 4.9, "ok"))

    rows = rows_of(words, turns)

    assert seen(rows) == [("Brittany", "yeah"), ("Jordan", "no uh wait"), ("Brittany", "ok")]
    assert (rows[1]["start"], rows[1]["end"]) == (1.3, 3.9)


def test_turns_that_only_touch_are_not_an_overlap_so_the_short_line_still_joins():
    turns = [[0, 3.0, "S0"], [3.0, 3.9, "S1"], [3.9, 7.0, "S0"]]
    words = words_of((0.5, 0.8, "a"), (2.0, 2.5, "b"), (2.98, 3.06, "x"), (4.2, 4.5, "c"))

    rows = rows_of(words, turns)

    assert seen(rows) == [("Jordan", "a b x c")]


def test_unnamed_voices_are_absorbed_like_named_ones():
    speakers = {"S0": person("", placeholder="Speaker 1"), "S1": person("", placeholder="Speaker 2")}

    rows = rows_of(base_words(), BASE_TURNS, speakers)

    assert seen(rows) == [("Speaker 1", "I draw my sword and swing")]
