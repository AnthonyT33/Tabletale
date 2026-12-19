import json

import numpy as np
import pytest
from voice_sample_fakes import (FLAC_NAME, INFO_NAME, SR, put_info, ramp, read_audio, seconds, sha_of,
                                write_flac, write_sample)

pytest.importorskip("soundfile")


def status_and_load(campaign):
    from core.voice_sample import load_voice_sample, sample_status
    return sample_status(campaign), load_voice_sample(campaign, read_audio)


def sample_with_info(campaign, **info):
    write_sample(campaign, 12)
    put_info(campaign, {"person": "Jordan", "sha256": sha_of(campaign / FLAC_NAME), **info})


def no_files(campaign):
    campaign.mkdir()


def flac_alone(campaign):
    write_sample(campaign, 12)
    (campaign / INFO_NAME).unlink()


def json_alone(campaign):
    write_sample(campaign, 12)
    (campaign / FLAC_NAME).unlink()


def replaced_bytes(campaign):
    write_sample(campaign, 12)
    write_flac(campaign / FLAC_NAME, ramp(seconds(12), reverse=True))


def wrong_sha(campaign):
    sample_with_info(campaign, sha256="0" * 64)


def missing_sha(campaign):
    sample_with_info(campaign)
    info = json.loads((campaign / INFO_NAME).read_text(encoding="utf-8"))
    del info["sha256"]
    put_info(campaign, info)


def raw_info(text):
    def build(campaign):
        write_sample(campaign, 12)
        (campaign / INFO_NAME).write_text(text, encoding="utf-8")
    return build


def person_is(value):
    return lambda campaign: sample_with_info(campaign, person=value)


def person_missing(campaign):
    sample_with_info(campaign)
    info = json.loads((campaign / INFO_NAME).read_text(encoding="utf-8"))
    del info["person"]
    put_info(campaign, info)


@pytest.mark.parametrize("build, expected", [
    pytest.param(no_files, None, id="a-no-files"),
    pytest.param(flac_alone, None, id="b-the-audio-alone"),
    pytest.param(json_alone, "unreadable", id="c-the-json-alone"),
    pytest.param(replaced_bytes, "unreadable", id="d-the-audio-replaced-after-saving"),
    pytest.param(wrong_sha, "unreadable", id="e-a-wrong-sha"),
    pytest.param(missing_sha, "unreadable", id="f-no-sha"),
    pytest.param(person_is(""), "unreadable", id="g-an-empty-person"),
    pytest.param(person_is("  "), "unreadable", id="h-a-blank-person"),
    pytest.param(person_is("-"), "unreadable", id="i-a-dash-person"),
    pytest.param(person_is(5), "unreadable", id="j-a-number-as-person"),
    pytest.param(person_missing, "unreadable", id="k-no-person"),
    pytest.param(raw_info("[]"), "unreadable", id="l-a-json-list"),
    pytest.param(raw_info("not json at all"), "unreadable", id="m-text-that-is-not-json"),
])
def test_a_folder_that_does_not_hold_a_whole_matching_pair_reads_as_none_or_unreadable(tmp_path, build, expected):
    campaign = tmp_path / "Camp"
    build(campaign)

    status, loaded = status_and_load(campaign)

    assert status == expected
    assert loaded == expected


def test_a_valid_pair_reads_as_the_person_and_the_audio(tmp_path):
    campaign = tmp_path / "Camp"
    data = write_sample(campaign, 12, person="Jordan")

    status, loaded = status_and_load(campaign)

    assert status == "Jordan"
    person, samples = loaded
    assert person == "Jordan"
    assert samples.dtype == np.float32 and samples.ndim == 1
    assert np.array_equal(samples, data)


@pytest.mark.parametrize("length", [9, 61], ids=["a-nine-seconds", "b-sixty-one-seconds"])
def test_audio_outside_ten_to_sixty_seconds_is_unreadable_to_load_though_its_pair_matches(tmp_path, length):
    from core.voice_sample import load_voice_sample, sample_status
    campaign = tmp_path / "Camp"
    write_sample(campaign, length, person="Jordan")

    assert load_voice_sample(campaign, read_audio) == "unreadable"
    assert sample_status(campaign) == "Jordan"


def test_audio_of_exactly_ten_and_exactly_sixty_seconds_loads(tmp_path):
    from core.voice_sample import load_voice_sample
    for length in (10, 60):
        campaign = tmp_path / f"Camp{length}"
        write_sample(campaign, length, person="Jordan")

        person, samples = load_voice_sample(campaign, read_audio)

        assert (person, len(samples)) == ("Jordan", length * SR)


def unit(*values):
    return np.array(values, np.float32)


def pick(vector, labels, centroids, threshold=0.55):
    from core.voice_sample import pick_voice
    return pick_voice(np.asarray(vector, np.float32), labels, centroids, threshold)


def test_the_closest_voice_above_the_threshold_is_chosen_with_its_cosine_rounded_to_three_places():
    centroids = np.array([[0, 1], [0.8, 0.6]], np.float32)

    assert pick([1, 0], ["A", "B"], centroids) == ("B", 0.8)


def test_a_cosine_exactly_equal_to_the_threshold_is_a_match():
    centroids = np.array([[0.5, 0.5, 0.5, 0.5]], np.float32)

    assert pick([1, 0, 0, 0], ["A"], centroids, threshold=0.5) == ("A", 0.5)


def test_a_cosine_just_under_the_threshold_gives_no_label_but_still_reports_the_similarity():
    centroids = np.array([[0.549, 0.835823]], np.float32)

    assert pick([1, 0], ["A"], centroids) == (None, 0.549)


def test_a_tie_goes_to_the_first_label_in_the_given_order_not_the_sorted_or_last_one():
    row = [0.9, 0.43589]
    centroids = np.array([row, row, row], np.float32)

    label, similarity = pick([1, 0], ["SPEAKER_03", "SPEAKER_01", "SPEAKER_02"], centroids)

    assert (label, similarity) == ("SPEAKER_03", 0.9)


def test_zero_and_nan_centroids_are_skipped_not_chosen_and_do_not_poison_the_others():
    centroids = np.array([[0, 0], [np.nan, np.nan], [0.8, 0.6]], np.float32)

    assert pick([1, 0], ["ZERO", "NAN", "REAL"], centroids) == ("REAL", 0.8)


def test_a_centroid_of_another_length_is_skipped():
    centroids = [unit(1, 0, 0), unit(0.6, 0.8)]

    assert pick([1, 0], ["LONG", "FIT"], centroids) == ("FIT", 0.6)


@pytest.mark.parametrize("centroids, vector", [
    pytest.param(np.array([[0, 0], [np.nan, 1]], np.float32), [1, 0], id="a-only-zero-and-nan-centroids"),
    pytest.param(np.array([[1, 0], [0, 1]], np.float32), [1, 0, 0], id="b-the-vector-fits-no-centroid"),
])
def test_when_every_centroid_is_skipped_the_result_is_no_label_and_no_similarity(centroids, vector):
    assert pick(vector, ["A", "B"], centroids) == (None, None)


LABELS = ["SPEAKER_00", "SPEAKER_01"]


def record(**changes):
    base = {"person": "Jordan", "outcome": "matched", "label": "SPEAKER_01", "similarity": 0.812}
    return {**base, **changes}


def diarization(rec):
    data = {"turns": [], "labels": LABELS}
    if rec is not None:
        data["voice_sample"] = rec
    return data


def read_result(data):
    from core.voice_sample import read_sample_result
    return read_sample_result(data)


@pytest.mark.parametrize("rec", [
    pytest.param(None, id="a-no-key"),
    pytest.param(record(label="SPEAKER_09"), id="b-matched-with-a-label-the-file-does-not-have"),
    pytest.param(record(label=5), id="c-a-number-as-label"),
    pytest.param(record(outcome="typed"), id="d-an-unknown-outcome"),
    pytest.param(record(similarity=True), id="e-a-boolean-similarity"),
    pytest.param(record(similarity=float("nan")), id="f-a-nan-similarity"),
    pytest.param(record(similarity="x"), id="g-a-text-similarity"),
    pytest.param(record(person=None), id="h-matched-without-a-person"),
])
def test_a_record_that_is_missing_or_malformed_reads_as_no_result(rec):
    assert read_result(diarization(rec)) is None


@pytest.mark.parametrize("rec", [
    pytest.param(record(), id="a-matched"),
    pytest.param(record(outcome="no_match", label=None, similarity=0.4), id="b-no-match"),
    pytest.param(record(outcome="no_speech", label=None, similarity=None), id="c-no-speech"),
    pytest.param(record(person=None, outcome="unreadable", label=None, similarity=None),
                 id="d-unreadable-with-no-person"),
    pytest.param(record(outcome="failed", label=None, similarity=None), id="e-failed"),
])
def test_a_well_formed_record_reads_back_field_for_field(rec):
    result = read_result(diarization(rec))

    assert (result.person, result.outcome, result.label, result.similarity) == (
        rec["person"], rec["outcome"], rec["label"], rec["similarity"])


def test_a_session_folder_is_read_through_its_work_diarization_file_and_a_damaged_one_reads_as_no_result(tmp_path):
    session = tmp_path / "S"
    (session / "work").mkdir(parents=True)
    assert read_result(session) is None

    (session / "work" / "diarization.json").write_text(json.dumps(diarization(record())), encoding="utf-8")
    result = read_result(session)
    assert (result.person, result.outcome, result.label) == ("Jordan", "matched", "SPEAKER_01")

    (session / "work" / "diarization.json").write_text("{not json", encoding="utf-8")
    assert read_result(session) is None
