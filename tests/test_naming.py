import copy
import json

import numpy as np
import pytest

from core.naming import build_speakers, match_voiceprints, unit_vector, update_voiceprints


def vp(embedding, count=1):
    return {"embedding": list(embedding), "count": count}


def speaker(name, saved=False, placeholder="Speaker 1"):
    return {"name": name, "placeholder": placeholder, "talk_minutes": 0.0,
            "sample_clip": "speakers/x.flac", "matched_voiceprint": None,
            "saved_voiceprint": saved}


@pytest.mark.parametrize("vector, expected", [
    ([3, 4], [0.6, 0.8]),
    ([0, 0, 0], None),
    ([float("inf"), 1], None),
    ([float("nan"), 1], None),
    ([], None),
])
def test_unit_vector_normalises_or_refuses_unusable_input(vector, expected):
    result = unit_vector(vector)
    if expected is None:
        assert result is None
    else:
        assert result.dtype == np.float32
        assert result.tolist() == pytest.approx(expected)


def test_matching_is_greedy_by_similarity_and_unique_per_label_and_name():
    centroids = np.array([[4, 3, 0], [2, 1, 2]], np.float32)
    voiceprints = {"A": vp([1, 0, 0]), "B": vp([0, 1, 0])}
    matched = match_voiceprints(["L0", "L1"], centroids, voiceprints, 0.3)
    assert set(matched) == {"L0", "L1"}
    assert matched["L0"][0] == "A"
    assert matched["L0"][1] == pytest.approx(0.8)
    assert matched["L1"][0] == "B"
    assert matched["L1"][1] == pytest.approx(1 / 3)


def test_two_labels_claiming_one_voiceprint_the_closer_label_wins():
    centroids = np.array([[4, 3], [3, 4]], np.float32)
    matched = match_voiceprints(["L0", "L1"], centroids, {"A": vp([1, 0])}, 0.5)
    assert list(matched) == ["L0"]
    assert matched["L0"][0] == "A"
    assert matched["L0"][1] == pytest.approx(0.8)


def test_similarity_exactly_at_the_threshold_matches_and_is_a_python_float():
    centroids = np.array([[1, 0, 0]], np.float32)
    matched = match_voiceprints(["L0"], centroids, {"A": vp([5, 0, 0])}, 1.0)
    name, sim = matched["L0"]
    assert name == "A"
    assert sim == 1.0
    assert type(sim) is float


def test_similarity_below_the_threshold_is_not_a_match():
    centroids = np.array([[1, 2, 2]], np.float32)
    assert match_voiceprints(["L0"], centroids, {"A": vp([1, 0, 0])}, 0.55) == {}


@pytest.mark.parametrize("centroid, voiceprints", [
    ([1, 0], {"A": vp([1, 0, 0])}),
    ([1, 0, 0], {"A": vp([0, 0, 0])}),
    ([0, 0, 0], {"A": vp([1, 0, 0])}),
    ([1, 0, 0], {}),
])
def test_unusable_candidates_never_match_and_never_raise(centroid, voiceprints):
    centroids = np.array([centroid], np.float32)
    assert match_voiceprints(["L0"], centroids, voiceprints, 0.1) == {}


def build_three_speaker_case():
    labels = ["S0", "S1", "S2"]
    centroids = np.array([[1, 1], [0, 1], [0, 2]], np.float32)
    turns = [[0, 60, "S1"], [100, 140, "S1"], [200, 230, "S0"], [300, 310, "SX"]]
    return labels, centroids, turns, {"Dave": vp([1, 0])}


def test_build_speakers_ranks_by_talk_time_and_names_matched_labels():
    labels, centroids, turns, voiceprints = build_three_speaker_case()
    speakers = build_speakers(labels, centroids, turns, voiceprints, 0.5)
    assert list(speakers) == ["S1", "S0", "S2"]
    assert speakers == {
        "S1": {"name": "", "placeholder": "Speaker 1", "talk_minutes": 1.7,
               "sample_clip": "speakers/S1.flac", "matched_voiceprint": None,
               "saved_voiceprint": False},
        "S0": {"name": "Dave", "placeholder": "Speaker 2", "talk_minutes": 0.5,
               "sample_clip": "speakers/S0.flac", "matched_voiceprint": 0.707,
               "saved_voiceprint": False},
        "S2": {"name": "", "placeholder": "Speaker 3", "talk_minutes": 0.0,
               "sample_clip": "speakers/S2.flac", "matched_voiceprint": None,
               "saved_voiceprint": False},
    }


def test_build_speakers_uses_the_threshold_it_is_given():
    labels, centroids, turns, voiceprints = build_three_speaker_case()
    speakers = build_speakers(labels, centroids, turns, voiceprints, 0.9)
    assert speakers["S0"]["name"] == ""
    assert speakers["S0"]["matched_voiceprint"] is None


def test_saving_a_new_name_stores_a_stripped_unit_voiceprint_as_plain_lists():
    voiceprints = {}
    speakers = {"S0": speaker(" Dave ")}
    saved = update_voiceprints(voiceprints, speakers, ["S0"], np.array([[3, 4, 0]], np.float32),
                               session="S")
    assert saved == ["Dave"]
    assert list(voiceprints) == ["Dave"]
    entry = voiceprints["Dave"]
    assert entry["count"] == 1 and type(entry["count"]) is int
    assert entry["sources"] == ["S/S0"]
    assert type(entry["embedding"]) is list
    assert entry["embedding"] == pytest.approx([0.6, 0.8, 0.0])
    assert speakers["S0"]["saved_voiceprint"] == "Dave"
    json.dumps(voiceprints)


def test_saving_an_existing_name_folds_into_the_running_mean():
    voiceprints = {"Dave": vp([1, 0, 0], 3)}
    speakers = {"S0": speaker("Dave")}
    update_voiceprints(voiceprints, speakers, ["S0"], np.array([[0, 2, 0]], np.float32), session="S")
    assert voiceprints["Dave"]["count"] == 4
    assert voiceprints["Dave"]["sources"] == ["S/S0"]
    assert voiceprints["Dave"]["embedding"] == pytest.approx([0.75, 0.25, 0.0])


def test_saving_over_a_voiceprint_of_another_dimension_replaces_it():
    voiceprints = {"Dave": vp([1, 0], 5)}
    speakers = {"S0": speaker("Dave")}
    update_voiceprints(voiceprints, speakers, ["S0"], np.array([[0, 2, 0]], np.float32), session="S")
    assert voiceprints["Dave"]["count"] == 1
    assert voiceprints["Dave"]["sources"] == ["S/S0"]
    assert voiceprints["Dave"]["embedding"] == pytest.approx([0.0, 1.0, 0.0])


def test_nothing_is_saved_for_unnamed_dropped_already_saved_unusable_or_unknown_speakers():
    labels = ["S0", "S1", "S2", "S3", "S4", "S5", "S6"]
    speakers = {
        "S0": speaker(""),
        "S1": speaker("   "),
        "S2": speaker("-"),
        "S3": speaker(" - "),
        "S4": speaker("Eve", saved="Eve"),
        "S5": speaker("Finn"),
    }
    centroids = np.array([[1, 0, 0]] * 5 + [[0, 0, 0], [0, 1, 0]], np.float32)
    voiceprints = {"Eve": vp([0, 1, 0], 2)}
    before = copy.deepcopy((voiceprints, speakers))
    assert update_voiceprints(voiceprints, speakers, labels, centroids, session="S") == []
    assert (voiceprints, speakers) == before


def test_a_renamed_speaker_is_saved_under_the_new_name_and_the_old_entry_stays():
    voiceprints = {"Dave": vp([1, 0, 0], 2)}
    speakers = {"S0": speaker("Bob", saved="Dave")}
    saved = update_voiceprints(voiceprints, speakers, ["S0"], np.array([[0, 3, 0]], np.float32),
                               session="S")
    assert saved == ["Bob"]
    assert voiceprints["Dave"] == vp([1, 0, 0], 2)
    assert voiceprints["Bob"]["count"] == 1
    assert voiceprints["Bob"]["sources"] == ["S/S0"]
    assert voiceprints["Bob"]["embedding"] == pytest.approx([0.0, 1.0, 0.0])
    assert speakers["S0"]["saved_voiceprint"] == "Bob"


def test_two_labels_for_one_person_both_count_toward_the_same_voiceprint():
    voiceprints = {}
    speakers = {"S0": speaker("Dave"), "S1": speaker("Dave")}
    centroids = np.array([[3, 4, 0], [0, 0, 5]], np.float32)
    saved = update_voiceprints(voiceprints, speakers, ["S0", "S1"], centroids, session="S")
    assert saved == ["Dave", "Dave"]
    assert voiceprints["Dave"]["count"] == 2
    assert voiceprints["Dave"]["sources"] == ["S/S0", "S/S1"]
    assert voiceprints["Dave"]["embedding"] == pytest.approx([0.3, 0.4, 0.5])


UNIT = [0.6, 0.8, 0.0]
CENTROID = np.array([[3, 4, 0]], np.float32)


def usable_row(name, saved=False):
    return {"L0": speaker(name, saved=saved)}


def assert_entry(entry, embedding, count, sources):
    assert set(entry) == {"embedding", "count", "sources"}
    assert entry["embedding"] == pytest.approx(embedding)
    assert entry["count"] == count
    assert entry["sources"] == sources


FOLD_CASES = [
    pytest.param({}, ([0.6, 0.8, 0.0], 1, ["S/L0"]), id="a-a-new-name-records-its-source"),
    pytest.param({"Dave": vp([1, 0, 0], 1)}, ([0.8, 0.4, 0.0], 2, ["S/L0"]),
                 id="b-an-entry-without-sources-gets-one"),
    pytest.param({"Dave": {**vp([1, 0, 0], 1), "sources": ["X/L9"]}},
                 ([0.8, 0.4, 0.0], 2, ["X/L9", "S/L0"]), id="c-existing-sources-are-appended-to"),
    pytest.param({"Dave": {**vp([1, 0], 5), "sources": ["X/L9"]}}, ([0.6, 0.8, 0.0], 1, ["S/L0"]),
                 id="d-another-dimension-starts-the-sources-over"),
]


@pytest.mark.parametrize("existing, expected", FOLD_CASES)
def test_a_folded_voiceprint_records_session_and_label_and_leaves_other_entries_untouched(
        existing, expected):
    other = {"embedding": [0, 0, 1], "count": 3}
    voiceprints = {**copy.deepcopy(existing), "Other": copy.deepcopy(other)}
    speakers = usable_row("Dave")
    assert update_voiceprints(voiceprints, speakers, ["L0"], CENTROID, session="S") == ["Dave"]
    assert_entry(voiceprints["Dave"], *expected)
    assert voiceprints["Other"] == other
    assert "sources" not in voiceprints["Other"]
    assert speakers["L0"]["saved_voiceprint"] == "Dave"


def dave(count=1, sources=None, embedding=(1, 0, 0)):
    entry = {"embedding": list(embedding), "count": count}
    if sources is not None:
        entry["sources"] = sources
    return entry


REPAIR_CASES = [
    pytest.param({"Dave": dave(sources=["S/L0"])}, "Dave", False, [],
                 {"Dave": dave(sources=["S/L0"])}, "Dave", id="a-a-recorded-source-is-repaired-not-recounted"),
    pytest.param({"Dave": dave()}, "Dave", "Dave", [], {"Dave": dave()}, "Dave",
                 id="b-legacy-saved-row-without-sources-is-skipped"),
    pytest.param({"Dave": dave(sources=["S/L0"])}, "Bob", "Dave", ["Bob"],
                 {"Dave": dave(sources=["S/L0"]), "Bob": dave(embedding=UNIT, sources=["S/L0"])},
                 "Bob", id="c-the-same-key-under-another-name-does-not-block-a-new-name"),
    pytest.param({"Dave": dave(sources="S/L0")}, "Dave", False, ["Dave"],
                 {"Dave": dave(count=2, embedding=[0.8, 0.4, 0.0], sources=["S/L0"])}, "Dave",
                 id="d-a-string-sources-is-not-a-substring-match"),
    pytest.param({"Dave": dave(sources=[1, "S/L0x"])}, "Dave", False, ["Dave"],
                 {"Dave": dave(count=2, embedding=[0.8, 0.4, 0.0], sources=[1, "S/L0x", "S/L0"])},
                 "Dave", id="e-non-string-items-are-kept-and-never-match"),
]


@pytest.mark.parametrize("existing, name, saved, returned, expected, saved_after", REPAIR_CASES)
def test_a_label_already_recorded_under_its_name_is_repaired_and_not_counted_twice(
        existing, name, saved, returned, expected, saved_after):
    voiceprints = copy.deepcopy(existing)
    speakers = usable_row(name, saved=saved)
    assert update_voiceprints(voiceprints, speakers, ["L0"], CENTROID, session="S") == returned
    assert list(voiceprints) == list(expected)
    for key, want in expected.items():
        assert voiceprints[key]["count"] == want["count"], key
        assert voiceprints[key]["embedding"] == pytest.approx(want["embedding"]), key
        assert voiceprints[key].get("sources") == want.get("sources"), key
    assert speakers["L0"]["saved_voiceprint"] == saved_after


def test_planned_voiceprints_lists_the_sorted_unique_names_a_fold_would_save_and_changes_nothing():
    from core.naming import planned_voiceprints
    labels = [f"L{i}" for i in range(8)]
    centroids = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, 0, 1], [0, 1, 1],
                          [0, 0, 0], [1, 1, 1]], np.float32)
    speakers = {
        "L0": speaker("Zed"), "L1": speaker("Bob"), "L2": speaker("Cy", saved="Cy"),
        "L3": speaker("Dee"), "L4": speaker("-"), "L5": speaker(""), "L6": speaker("Eve"),
        "L7": speaker("Zed"), "LX": speaker("Finn"),
    }
    voiceprints = {"Bob": vp([0, 1, 0]), "Cy": vp([0, 0, 1]),
                   "Dee": {**vp([1, 1, 0]), "sources": ["S/L3"]}}
    originals = copy.deepcopy((voiceprints, speakers, centroids))

    planned = planned_voiceprints(voiceprints, speakers, labels, centroids, session="S")

    assert planned == ["Bob", "Zed"]
    assert planned == sorted(set(update_voiceprints(
        copy.deepcopy(voiceprints), copy.deepcopy(speakers), labels, centroids, session="S")))
    assert (voiceprints, speakers) == originals[:2]
    assert np.array_equal(centroids, originals[2])
