import pytest


def run(found, low, high=None):
    from core.speaker_count import Requested, SpeakerRun
    requested = None if low is None else Requested(low, high, "campaign")
    return SpeakerRun(found, requested, ())


def talk(*pairs):
    return dict(pairs)


def many(first, others, count):
    labels = ["A"] + [f"B{i}" for i in range(count - 1)]
    return dict(zip(labels, [first] + [others] * (count - 1), strict=True))


@pytest.mark.parametrize("speaker_run, minutes, expected", [
    pytest.param(run(4, 4, 5), talk(("S0", 75.5), ("S1", 10.5), ("S2", 3.4), ("S3", 2.4)), ("S0", 82, 5),
                 id="c1-the-owners-import"),
    pytest.param(run(3, 3, 4), talk(("A", 6.0), ("B", 2.0), ("C", 2.0)), ("A", 60, 4),
                 id="c2-exactly-sixty-percent-is-offered"),
    pytest.param(run(3, 3, 4), talk(("A", 5.9), ("B", 2.0), ("C", 2.1)), None,
                 id="c3-just-under-sixty-percent-is-not"),
    pytest.param(run(2, 2, 3), talk(("A", 9.0), ("B", 1.0)), None, id="c4-two-people-never-get-an-offer"),
    pytest.param(run(3, None), talk(("A", 8), ("B", 1), ("C", 1)), ("A", 80, 4),
                 id="c5-no-recorded-range-uses-the-found-count"),
    pytest.param(run(3, 0, 0), talk(("A", 8), ("B", 1), ("C", 1)), ("A", 80, 4),
                 id="c6-no-count-set-uses-the-found-count"),
    pytest.param(run(2, 4, 5), talk(("A", 86.0), ("B", 5.7)), ("A", 94, 5),
                 id="c7-fewer-found-than-looked-for-counts-the-looked-for-people"),
    pytest.param(run(5, 3, 4), talk(("A", 7), ("B", 1), ("C", 1), ("D", 0.5), ("E", 0.5)), ("A", 70, 6),
                 id="c8-more-found-than-looked-for-steps-up-from-found"),
    pytest.param(run(19, 19, 20), many(33, 1.0, 19), ("A", 65, 20), id="c9-count-twenty-is-still-offered"),
    pytest.param(run(20, 20, 21), many(40, 1.0, 20), None, id="c10-count-twenty-one-is-not"),
    pytest.param(run(3, 3, 4), talk(("A", 0.0), ("B", 0.0), ("C", 0.0)), None, id="c11-no-talk-at-all"),
    pytest.param(run(3, 3, 4), talk(("A", 3.0), ("B", 3.0), ("C", -2.0)), None,
                 id="c12-a-negative-value-counts-as-zero"),
    pytest.param(run(None, None), {}, None, id="c13-no-found-count"),
    pytest.param(run(3, 3, 4), talk(("A", 1.0), ("B", 8.0), ("C", 1.0)), ("B", 80, 4),
                 id="c14-the-largest-voice-not-the-first"),
])
def test_split_offer_names_the_dominant_voice_its_rounded_percent_and_the_count_to_split_to(
        speaker_run, minutes, expected):
    from core.speaker_count import split_offer

    offer = split_offer(speaker_run, minutes)

    if expected is None:
        assert offer is None
    else:
        assert (offer.label, offer.percent, offer.count) == expected


def test_the_offer_is_a_named_tuple_of_label_percent_and_count():
    from core.speaker_count import SplitOffer
    assert SplitOffer._fields == ("label", "percent", "count")
