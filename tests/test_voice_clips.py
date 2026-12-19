import pytest

A = "A"
TEN_ENDS = [2.0, 12.5, 29, 38, 47, 52.2, 63, 72.1, 82.4, 92.3]


def triples(label, spans):
    return [[start, end, label] for start, end in spans]


UNSORTED_WITH_ANOTHER_VOICE = [[30, 33, A], [0, 1, A], [10, 20, A], [50, 52, A], [40, 45, "B"]]
TEN_TURNS = [[10 * i, end, A] for i, end in enumerate(TEN_ENDS)]
FIVE_EQUAL_TURNS = triples(A, [(0, 3), (10, 13), (20, 23), (30, 33), (40, 43)])
NONE_USABLE = triples(A, [(0, 1.5), (10, 11.75), (20, 21.75)])


@pytest.mark.parametrize("turns, label, expected", [
    pytest.param(UNSORTED_WITH_ANOTHER_VOICE, A, [(10, 16), (30, 33), (50, 52)],
                 id="a-unsorted-turns-of-two-voices-keep-this-voices-usable-ones-in-start-order-capped-at-six-seconds"),
    pytest.param(TEN_TURNS, A, [(10, 12.5), (20, 26), (60, 63), (80, 82.4)],
                 id="b-ten-turns-fall-into-four-consecutive-groups-and-the-longest-of-each-is-taken"),
    pytest.param(FIVE_EQUAL_TURNS, A, [(0, 3), (10, 13), (20, 23), (30, 33)],
                 id="c-five-equal-turns-give-four-clips-and-the-earlier-turn-wins-the-tie"),
    pytest.param(NONE_USABLE, A, [(10, 11.75)],
                 id="d-a-voice-with-only-short-turns-gets-its-longest-one-earliest-on-a-tie"),
    pytest.param(UNSORTED_WITH_ANOTHER_VOICE, "Z", [],
                 id="e-a-label-with-no-turns-gets-no-clip"),
    pytest.param(triples(A, [(5, 5)]), A, [],
                 id="f-a-voice-whose-only-turn-has-zero-length-gets-no-clip"),
])
def test_pick_clips_chooses_the_windows_to_cut_for_one_voice(turns, label, expected):
    from core.voice_clips import pick_clips

    assert pick_clips(turns, label) == expected


@pytest.mark.parametrize("k, name", [(1, "SPEAKER_03.flac"), (2, "SPEAKER_03.2.flac"), (4, "SPEAKER_03.4.flac")])
def test_the_first_clip_keeps_its_old_file_name_and_later_clips_add_their_number(k, name):
    from core.voice_clips import clip_name

    assert clip_name("SPEAKER_03", k) == name
