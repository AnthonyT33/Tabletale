import pytest
from naming_fakes import message, pick, selected_text
from split_fakes import C1_TALK, C7_TALK, EVEN_LOW_TALK, JORDAN, Splits, split_rig
from voice_fakes import add_people, write_mv


def pick_character(vm, i, text):
    vm.choose_character(i, vm.state().cards[i].character_options.index(text))


def offered_vm(tmp_path, **kwargs):
    rig = split_rig(tmp_path, C1_TALK, **kwargs)
    splits = Splits()
    return rig, rig.vm(on_split=splits), splits


def test_a_dominant_voice_is_offered_with_a_line_naming_it_and_its_share(tmp_path):
    _, vm, _ = offered_vm(tmp_path)

    state = vm.state()

    assert state.split_offered is True
    assert state.split == message("naming_split_line", speaker="Speaker 1", percent=82)


def test_the_line_names_the_dominant_voice_by_its_placeholder_not_its_label_or_position(tmp_path):
    rig = split_rig(tmp_path, (10.5, 75.5, 3.4, 2.4))
    vm = rig.vm(on_split=Splits())

    assert vm.state().split == message("naming_split_line", speaker="Speaker 2", percent=82)


@pytest.mark.parametrize("talk, with_seam", [
    pytest.param(C1_TALK, False, id="a-no-split-seam"),
    pytest.param((10.0, 10.0, 10.0, 10.0), True, id="b-an-even-session"),
])
def test_nothing_is_offered_without_a_seam_or_without_a_dominant_voice(tmp_path, talk, with_seam):
    rig = split_rig(tmp_path, talk)
    vm = rig.vm(on_split=Splits() if with_seam else None)

    state = vm.state()

    assert state.split == ""
    assert state.split_offered is False
    assert vm.open_split() is None


def test_open_split_gives_a_re_split_dialog_model_with_one_more_voice_than_looked_for(tmp_path):
    rig, vm, _ = offered_vm(tmp_path)

    opened = vm.open_split()

    state = opened.state()
    assert state.count == "5"
    assert state.help == message("resplit_help_split")
    assert state.title == message("resplit_title", session=rig.session.name)


def test_open_split_gives_nothing_while_the_save_question_is_open(tmp_path):
    _, vm, _ = offered_vm(tmp_path)
    pick(vm, 0, "Ann")
    vm.request_save()
    assert vm.state().modal == "save_confirm"

    assert vm.open_split() is None


def test_open_split_gives_nothing_once_the_names_are_saved(tmp_path):
    _, vm, _ = offered_vm(tmp_path)
    pick(vm, 0, "Ann")
    vm.request_save()
    vm.answer_save(True)
    assert vm.state().finished is True

    assert vm.open_split() is None


def test_confirming_the_split_starts_it_once_with_the_offered_count_and_ends_the_naming_screen(tmp_path):
    rig, vm, splits = offered_vm(tmp_path)
    pick(vm, 0, "Ann")
    opened = vm.open_split()

    opened.request_start()
    opened.answer_start(True)

    assert splits.calls == [(rig.session, 5)]
    assert vm.state().finished is True
    assert vm.request_close() is True
    assert vm.state().modal is None
    vm.request_save()
    assert vm.state().modal is None
    assert rig.saved == []


def test_the_count_the_user_typed_in_the_re_split_dialog_is_the_one_started(tmp_path):
    rig, vm, splits = offered_vm(tmp_path)
    opened = vm.open_split()

    opened.set_count("7")
    opened.request_start()
    opened.answer_start(True)

    assert splits.calls == [(rig.session, 7)]


def test_answering_no_starts_nothing_and_leaves_the_names_picked_so_far_and_the_screen_open(tmp_path):
    _, vm, splits = offered_vm(tmp_path)
    pick(vm, 0, "Ann")
    opened = vm.open_split()

    opened.request_start()
    opened.answer_start(False)

    assert splits.calls == []
    assert vm.state().finished is False
    assert selected_text(vm, 0) == "Ann"
    assert vm.request_close() is False
    assert vm.state().modal == "discard_confirm"


def test_two_voices_given_the_same_player_and_character_are_confirmed_and_saved_as_one_character_voice(tmp_path):
    rig = split_rig(tmp_path, C1_TALK)
    write_mv(rig.campaign)
    add_people(rig.campaign, ("person-moon", "Moon Shaman", "npc", "", ""))
    vm = rig.vm(on_split=Splits())
    for card in (0, 1):
        pick(vm, card, "Ann")
        pick_character(vm, card, "Moon Shaman")

    vm.request_save()
    confirm = vm.state().modal_text
    vm.answer_save(True)

    assert confirm.count("Ann as Moon Shaman") == 1
    written = rig.speakers()
    for label in ("SPEAKER_00", "SPEAKER_01"):
        assert (written[label]["name"], written[label]["character"]) == ("Ann", "Moon Shaman")
        assert written[label]["character_id"] == "person-moon"


def test_the_voices_line_leaves_out_the_process_tab_hint_while_a_split_is_offered_and_stays_an_alert(tmp_path):
    rig = split_rig(tmp_path, C7_TALK)
    state = rig.vm(on_split=Splits()).state()

    assert state.split_offered is True
    assert state.voices == (message("voices_below", found=2, low=4, high=5) + " "
                            + message("voices_from_campaign"))
    assert message("voices_naming_hint") not in state.voices
    assert state.voices_alert is True


@pytest.mark.parametrize("talk, with_seam", [
    pytest.param(C7_TALK, False, id="a-no-split-seam"),
    pytest.param(EVEN_LOW_TALK, True, id="b-a-seam-but-no-dominant-voice"),
])
def test_the_voices_line_keeps_its_hint_when_no_split_is_offered(tmp_path, talk, with_seam):
    rig = split_rig(tmp_path, talk)

    state = rig.vm(on_split=Splits() if with_seam else None).state()

    assert state.split_offered is False
    assert state.voices.endswith(message("voices_naming_hint"))


@pytest.mark.parametrize("talk, with_seam, outcome, key, alert", [
    pytest.param(C7_TALK, True, "no_match", "voice_sample_no_match_split", True,
                 id="a-no-match-while-offered-points-to-split-further"),
    pytest.param(C7_TALK, False, "no_match", "voice_sample_no_match", True, id="b-no-match-without-a-seam"),
    pytest.param(C7_TALK, True, "no_speech", "voice_sample_no_speech", True,
                 id="c-another-outcome-keeps-its-own-line-while-offered"),
    pytest.param(EVEN_LOW_TALK, True, "no_match", "voice_sample_no_match", True,
                 id="d-no-match-with-a-seam-but-no-offer"),
])
def test_the_sample_line_points_to_split_further_only_for_a_no_match_while_a_split_is_offered(
        tmp_path, talk, with_seam, outcome, key, alert):
    rig = split_rig(tmp_path, talk, sample=outcome)

    state = rig.vm(on_split=Splits() if with_seam else None).state()

    assert state.sample == message(key, person=JORDAN)
    assert state.sample_alert is alert
