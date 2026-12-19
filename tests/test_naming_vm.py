import json

import numpy as np
import pytest
from naming_fakes import KEY, NAMES, EVIL, NamingRig, card_options, message, option, same_as, selected_text
from processing_fakes import snapshot


def test_loading_builds_one_card_per_voice_in_file_order_and_writes_nothing(tmp_path):
    rig = NamingRig(tmp_path)
    before = snapshot(tmp_path)
    vm = rig.vm()
    state = vm.state()
    cards = state.cards

    assert state.title == message("naming_title", session=KEY)
    assert state.intro == message("naming_intro")
    assert not state.modal and not state.notice and state.finished is False
    assert [c.title for c in cards] == ["Speaker 1", "Speaker 2", "Speaker 3", "Speaker 4"]
    assert [c.talk for c in cards] == [message("naming_talk", minutes=m) for m in ("12.5", "3.0", "0.4", "1.0")]
    assert cards[0].match == message("naming_matched", name="Dave", percent=81)
    assert [c.match for c in cards[1:]] == [message("naming_not_matched")] * 3
    assert [c.clip_available for c in cards] == [True, True, False, False]
    assert cards[0].options == [message("naming_unnamed"), *NAMES, message("naming_new"),
                                message("naming_music"), same_as("Speaker 2"), same_as("Speaker 3"),
                                same_as("Speaker 4")]
    assert [c.selected for c in cards] == [3, 0, 6, 0]
    assert snapshot(tmp_path) == before


def break_missing_speakers(rig):
    rig.speakers_path.unlink()


def break_top_level_list(rig):
    rig.speakers_path.write_text('[{"name": ""}]', encoding="utf-8")


def edit_row(field, value):
    def apply(rig):
        data = rig.speakers()
        if value is KeyError:
            del data["SPEAKER_01"][field]
        else:
            data["SPEAKER_01"][field] = value
        rig.speakers_path.write_text(json.dumps(data), encoding="utf-8")
    return apply


def break_missing_diarization(rig):
    (rig.work / "diarization.json").unlink()


def break_labels_string(rig):
    (rig.work / "diarization.json").write_text('{"turns": [], "labels": "x"}', encoding="utf-8")


def break_missing_embeddings(rig):
    (rig.work / "embeddings.npy").unlink()


def break_row_count(rig):
    np.save(rig.work / "embeddings.npy", np.eye(4, dtype=np.float32)[:3])


def break_pickled_array(rig):
    pickled = np.empty((4, 2), dtype=object)
    for i in range(4):
        pickled[i] = [{"a": i}, {"b": i}]
    np.save(rig.work / "embeddings.npy", pickled, allow_pickle=True)


def break_flat_array(rig):
    np.save(rig.work / "embeddings.npy", np.arange(4, dtype=np.float32))


def break_zip_archive(rig):
    with open(rig.work / "embeddings.npy", "wb") as f:
        np.savez(f, centroids=np.eye(4, dtype=np.float32))


def break_string_array(rig):
    np.save(rig.work / "embeddings.npy", np.array([["a", "b"]] * 4))


def empty_speakers(rig):
    rig.speakers_path.write_text("{}", encoding="utf-8")


def voiceprints_text(text):
    def apply(rig):
        rig.voiceprints.write_text(text, encoding="utf-8")
    return apply


UNREADABLE = [
    pytest.param(break_missing_speakers, "naming_unreadable", id="no-speakers-file"),
    pytest.param(break_top_level_list, "naming_unreadable", id="speakers-is-a-list"),
    pytest.param(edit_row("name", 5), "naming_unreadable", id="name-is-a-number"),
    pytest.param(edit_row("placeholder", KeyError), "naming_unreadable", id="placeholder-missing"),
    pytest.param(edit_row("talk_minutes", True), "naming_unreadable", id="talk-minutes-is-a-bool"),
    pytest.param(edit_row("matched_voiceprint", "0.8"), "naming_unreadable", id="match-is-a-string"),
    pytest.param(edit_row("matched_voiceprint", True), "naming_unreadable", id="match-is-a-bool"),
    pytest.param(break_missing_diarization, "naming_unreadable", id="no-diarization-file"),
    pytest.param(break_labels_string, "naming_unreadable", id="labels-is-a-string"),
    pytest.param(break_missing_embeddings, "naming_unreadable", id="no-embeddings-file"),
    pytest.param(break_row_count, "naming_unreadable", id="three-rows-for-four-labels"),
    pytest.param(break_pickled_array, "naming_unreadable", id="a-pickled-object-array"),
    pytest.param(break_flat_array, "naming_unreadable", id="a-one-dimensional-array"),
    pytest.param(break_zip_archive, "naming_unreadable", id="an-npz-archive-named-npy"),
    pytest.param(break_string_array, "naming_unreadable", id="a-two-dimensional-string-array"),
    pytest.param(empty_speakers, "naming_no_voices", id="no-voices"),
    pytest.param(voiceprints_text("{not json"), "naming_voiceprints_unreadable", id="voiceprints-bad-json"),
    pytest.param(voiceprints_text("[]"), "naming_voiceprints_unreadable", id="voiceprints-is-a-list"),
    pytest.param(voiceprints_text('{"Dave": {"embedding": [0, 1, 0, 0]}}'),
                 "naming_voiceprints_unreadable", id="voiceprint-without-a-count"),
    pytest.param(voiceprints_text('{"Dave": {"embedding": [0, 1, 0, 0], "count": true}}'),
                 "naming_voiceprints_unreadable", id="voiceprint-count-is-a-bool"),
    pytest.param(voiceprints_text('{"Dave": {"embedding": [0, 1, 0, 0], "count": 0}}'),
                 "naming_voiceprints_unreadable", id="voiceprint-count-is-zero"),
    pytest.param(voiceprints_text('{"Dave": {"embedding": "x", "count": 1}}'),
                 "naming_voiceprints_unreadable", id="voiceprint-embedding-is-not-a-list"),
]


@pytest.mark.parametrize("break_it, kind", UNREADABLE)
def test_a_session_that_cannot_be_read_is_refused_with_its_reason_and_nothing_is_written(
        tmp_path, break_it, kind):
    from app.naming_vm import NamingUnavailable
    rig = NamingRig(tmp_path)
    break_it(rig)
    before = snapshot(tmp_path)
    with pytest.raises(NamingUnavailable) as caught:
        rig.vm()
    assert caught.value.kind == kind
    assert snapshot(tmp_path) == before


def test_an_unusable_campaign_file_only_means_no_party_names_and_the_screen_still_opens(tmp_path):
    rig = NamingRig(tmp_path)
    (rig.campaign / "campaign.toml").write_text("[party", encoding="utf-8")
    vm = rig.vm()
    assert card_options(vm, 0)[:5] == [message("naming_unnamed"), "Ann", "Dave", message("naming_new"),
                                        message("naming_music")]
    assert vm.state().cards[0].selected == 2


def test_choosing_an_option_selects_it_and_bad_indexes_are_refused(tmp_path):
    vm = NamingRig(tmp_path).vm()
    vm.choose(1, option(vm, 1, "Zed"))
    assert vm.state().cards[1].selected == 2
    vm.choose(1, option(vm, 1, message("naming_music")))
    assert vm.state().cards[1].selected == 6
    vm.choose(1, 0)
    assert vm.state().cards[1].selected == 0
    for card, index in ((4, 0), (-1, 0), (1, 99)):
        with pytest.raises(ValueError):
            vm.choose(card, index)

    vm.choose(1, option(vm, 1, message("naming_new")))
    state = vm.state()
    assert state.modal == "new_name"
    assert state.cards[1].selected == 0
    vm.choose(1, option(vm, 1, "Zed"))
    assert vm.state().cards[1].selected == 0


def test_a_typed_name_is_folded_added_to_every_list_and_matched_without_case(tmp_path):
    vm = NamingRig(tmp_path).vm()
    vm.choose(1, option(vm, 1, message("naming_new")))
    vm.answer_new_name("  Bo \t Rin ")

    state = vm.state()
    assert not state.modal
    for i in range(4):
        options = state.cards[i].options
        assert options[1:6] == [*NAMES, "Bo Rin"]
        assert options[6] == message("naming_new")
    assert selected_text(vm, 1) == "Bo Rin"
    count = len(state.cards[1].options)

    vm.choose(1, option(vm, 1, message("naming_new")))
    vm.answer_new_name("zed")
    assert selected_text(vm, 1) == "Zed"
    assert len(card_options(vm, 1)) == count

    for blank in ("  ", " - "):
        vm.choose(1, 0)
        vm.choose(1, option(vm, 1, message("naming_new")))
        vm.answer_new_name(blank)
        state = vm.state()
        assert state.notice == message("naming_bad_name")
        assert not state.modal
        assert state.cards[1].selected == 0
        assert len(state.cards[1].options) == count

    vm.choose(1, option(vm, 1, message("naming_new")))
    vm.answer_new_name(None)
    state = vm.state()
    assert not state.modal and not state.notice
    assert state.cards[1].selected == 0

    vm.answer_new_name("Eve")
    state = vm.state()
    assert "Eve" not in state.cards[1].options
    assert state.cards[1].selected == 0


def test_a_clip_is_available_only_for_the_label_clip_inside_the_speakers_folder(tmp_path):
    from naming_fakes import default_speakers
    speakers = default_speakers()
    speakers["SPEAKER_01"]["sample_clip"] = EVIL
    rig = NamingRig(tmp_path, speakers=speakers)
    for place in (rig.session / EVIL, rig.session / "speakers" / EVIL):
        place.resolve().parent.mkdir(parents=True, exist_ok=True)
        place.resolve().write_bytes(b"@echo off")
    vm = rig.vm()
    assert vm.state().cards[3].clip_available is False

    vm.play(0)
    assert [p.resolve() for p in rig.player.played] == [(rig.session / "speakers" / "SPEAKER_01.flac").resolve()]

    rig.player.play_result = False
    vm.play(1)
    assert vm.state().notice == message("naming_clip_failed")

    rig.player.play_result, rig.player.play_error = True, OSError("no player")
    vm.play(0)
    assert vm.state().notice == message("naming_clip_failed")

    rig.player.play_error = None
    calls = len(rig.player.played)
    vm.play(3)
    vm.play(2)
    assert len(rig.player.played) == calls
    with pytest.raises(ValueError):
        vm.play(4)


def test_a_label_that_climbs_out_of_the_speakers_folder_never_has_a_playable_clip(tmp_path):
    from naming_fakes import default_speakers, row
    speakers = default_speakers()
    speakers["../SPEAKER_01"] = row("", "Speaker 5", 0.2, None, "speakers/x.flac")
    rig = NamingRig(tmp_path, speakers=speakers)
    (rig.session / "SPEAKER_01.flac").write_bytes(b"clip")
    vm = rig.vm()
    assert vm.state().cards[4].clip_available is False
    vm.play(4)
    assert rig.player.played == []


def test_a_typed_name_matching_several_existing_names_without_case_uses_the_first_in_list_order(tmp_path):
    from naming_fakes import default_speakers
    speakers = default_speakers()
    speakers["SPEAKER_01"]["name"] = "dave"
    vm = NamingRig(tmp_path, speakers=speakers).vm()
    options = card_options(vm, 1)
    assert options.index("Dave") < options.index("dave")

    vm.choose(1, option(vm, 1, message("naming_new")))
    vm.answer_new_name("DAVE")
    assert selected_text(vm, 1) == "Dave"
    assert card_options(vm, 1) == options
