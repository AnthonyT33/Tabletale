import json

import pytest
from naming_fakes import NamingRig, default_speakers, message, row
from voice_sample_fakes import message as sample_message

B = "SPEAKER_01"


def with_record(rig, record):
    path = rig.work / "diarization.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["voice_sample"] = record
    path.write_text(json.dumps(data), encoding="utf-8")


def record(**changes):
    return {"person": "Jordan", "outcome": "matched", "label": "SPEAKER_00", "similarity": 0.9, **changes}


@pytest.mark.parametrize("rec, key, fields, alert", [
    pytest.param(record(), "voice_sample_matched", {"person": "Jordan", "speaker": "Speaker 2"}, False,
                 id="a-matched-names-the-voice-by-its-placeholder-and-is-no-alert"),
    pytest.param(record(outcome="no_match", label=None, similarity=0.4), "voice_sample_no_match",
                 {"person": "Jordan"}, True, id="b-no-match"),
    pytest.param(record(outcome="no_speech", label=None, similarity=None), "voice_sample_no_speech",
                 {"person": "Jordan"}, True, id="c-no-speech"),
    pytest.param(record(person=None, outcome="unreadable", label=None, similarity=None),
                 "voice_sample_unreadable_run", {}, True, id="d-unreadable"),
    pytest.param(record(outcome="failed", label=None, similarity=None), "voice_sample_failed", {}, True,
                 id="e-failed"),
    pytest.param(None, None, {}, False, id="f-no-record-no-line"),
])
def test_the_sample_line_and_its_alert_follow_the_stored_outcome(tmp_path, rec, key, fields, alert):
    state = state_for(tmp_path, {"SPEAKER_00": "Jordan"}, rec)

    assert state.sample == ("" if key is None else sample_message(key, **fields))
    assert state.sample_alert is alert


def matched_to_b_as_jordan():
    return record(label=B)


def state_for(tmp_path, names, rec):
    """The naming state for rows named as `names` (label to name) and the given record."""
    rig = NamingRig(tmp_path)
    rows = default_speakers()
    for label, name in names.items():
        rows[label] = row(name, rows[label]["placeholder"], rows[label]["talk_minutes"], None,
                          f"speakers/{label}.flac")
    rig.speakers_path.write_text(json.dumps(rows), encoding="utf-8")
    (rig.campaign / "campaign.toml").write_text(
        '[party]\n"Quinn" = "DM"\n"Zed" = "Z"\n"Dave" = "D"\n"Jordan" = "J"\n', encoding="utf-8")
    if rec is not None:
        with_record(rig, rec)
    return rig.vm().state()


def captions(tmp_path, names, rec):
    return {card.title: card.match for card in state_for(tmp_path, names, rec).cards}


def sample_caption():
    return message("naming_matched_sample")


def not_matched():
    return message("naming_not_matched")


@pytest.mark.parametrize("name", ["Jordan", "jordan"], ids=["a-same-case", "b-different-case"])
def test_the_card_of_the_matched_voice_still_named_after_the_person_says_it_came_from_the_sample(tmp_path, name):
    shown = captions(tmp_path, {B: name}, matched_to_b_as_jordan())

    assert shown["Speaker 1"] == sample_caption()


def test_a_matched_voice_the_user_renamed_shows_the_usual_caption_again(tmp_path):
    control = captions(tmp_path / "control", {B: "Jordan"}, matched_to_b_as_jordan())
    assert control["Speaker 1"] == sample_caption()

    shown = captions(tmp_path / "renamed", {B: "Ann"}, matched_to_b_as_jordan())

    assert shown["Speaker 1"] == not_matched()


def test_another_voice_that_happens_to_carry_the_persons_name_does_not_get_the_sample_caption(tmp_path):
    control = captions(tmp_path / "control", {B: "Jordan"}, matched_to_b_as_jordan())
    assert control["Speaker 1"] == sample_caption()

    shown = captions(tmp_path / "other", {"SPEAKER_00": "Jordan", B: ""}, matched_to_b_as_jordan())

    assert shown["Speaker 2"] == not_matched()
    assert shown["Speaker 1"] == not_matched()


@pytest.mark.parametrize("name", ["Ann", "", "-"], ids=["a-renamed", "b-cleared", "c-dash"])
def test_a_voice_no_longer_named_after_the_person_gets_a_sample_line_that_does_not_claim_its_name(tmp_path, name):
    control = state_for(tmp_path / "control", {B: "Jordan"}, matched_to_b_as_jordan())
    assert control.sample == sample_message("voice_sample_matched", person="Jordan", speaker="Speaker 1")

    state = state_for(tmp_path / "moved", {B: name}, matched_to_b_as_jordan())

    assert state.sample == sample_message("voice_sample_matched_renamed", speaker="Speaker 1")
    assert state.sample != control.sample
    assert state.sample_alert is False


def test_a_voice_named_after_the_person_in_another_case_keeps_the_is_named_sample_line(tmp_path):
    state = state_for(tmp_path, {B: "jordan"}, matched_to_b_as_jordan())

    assert state.sample == sample_message("voice_sample_matched", person="Jordan", speaker="Speaker 1")


def test_without_a_record_a_voiceprint_match_keeps_its_percent_caption(tmp_path):
    rig = NamingRig(tmp_path)

    cards = rig.vm().state().cards

    assert cards[0].match == message("naming_matched", name="Dave", percent=81)
    assert [c.match for c in cards[1:]] == [not_matched()] * 3
