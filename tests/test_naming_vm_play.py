import pytest
from naming_fakes import NamingRig, message, option

CLIP_0 = "SPEAKER_01.flac"


def play_texts(vm):
    return [card.play_text for card in vm.state().cards]


def playing_flags(vm):
    return [card.playing for card in vm.state().cards]


def test_play_toggles_to_stop_hands_the_clip_to_the_player_and_only_one_card_plays_at_a_time(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    assert play_texts(vm) == [message("naming_play")] * 4
    assert playing_flags(vm) == [False] * 4

    vm.play(0)

    assert play_texts(vm) == [message("naming_stop"), *[message("naming_play")] * 3]
    assert playing_flags(vm) == [True, False, False, False]
    assert [p.resolve() for p in rig.player.played] == [(rig.session / "speakers" / CLIP_0).resolve()]

    vm.play(0)

    assert rig.player.stops == 1
    assert play_texts(vm) == [message("naming_play")] * 4
    assert vm.state().notice == ""

    vm.play(0)
    vm.play(1)

    assert playing_flags(vm) == [False, True, False, False]
    assert play_texts(vm)[:2] == [message("naming_play"), message("naming_stop")]


@pytest.mark.parametrize("fail", [
    pytest.param(lambda player: setattr(player, "play_result", False), id="player-returns-false"),
    pytest.param(lambda player: setattr(player, "play_error", OSError("no sound")), id="player-raises-os-error"),
])
@pytest.mark.parametrize("first_playing", [False, True], ids=["nothing-before", "card-0-was-playing"])
def test_a_clip_that_cannot_play_shows_the_notice_and_leaves_no_card_playing(tmp_path, fail, first_playing):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    if first_playing:
        vm.play(0)
        assert vm.state().cards[0].playing is True
    fail(rig.player)

    vm.play(1)

    assert vm.state().notice == message("naming_clip_failed")
    assert playing_flags(vm) == [False] * 4
    assert play_texts(vm) == [message("naming_play")] * 4


def test_tick_reports_whether_the_playing_state_changed_and_returns_a_finished_card_to_play(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()

    assert vm.tick() is False
    assert playing_flags(vm) == [False] * 4

    vm.play(0)
    before = vm.state()
    assert vm.tick() is False
    assert vm.state() == before

    rig.player.finish()
    assert vm.tick() is True
    assert playing_flags(vm) == [False] * 4
    assert play_texts(vm) == [message("naming_play")] * 4
    assert vm.state().notice == ""
    assert vm.tick() is False


def test_close_stops_and_closes_the_player_is_safe_twice_and_still_works_after_the_screen_finished(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    vm.play(0)

    vm.close()

    assert rig.player.closes >= 1
    assert rig.player.playing() is False
    assert playing_flags(vm) == [False] * 4
    vm.close()

    other = NamingRig(tmp_path / "other")
    finished = other.vm()
    finished.play(0)
    finished.request_save()
    finished.answer_save(True)
    assert finished.state().finished is True
    closes = other.player.closes

    finished.close()

    assert other.player.closes > closes
    assert other.player.playing() is False


def open_save_confirm(vm):
    vm.request_save()


def open_discard_confirm(vm):
    vm.choose(1, option(vm, 1, "Zed"))
    assert vm.request_close() is False


def open_new_name(vm):
    vm.choose(1, option(vm, 1, message("naming_new")))


def finish(vm):
    vm.request_save()
    vm.answer_save(True)


@pytest.mark.parametrize("make_busy, modal", [
    pytest.param(open_save_confirm, "save_confirm", id="save-question-open"),
    pytest.param(open_discard_confirm, "discard_confirm", id="discard-question-open"),
    pytest.param(open_new_name, "new_name", id="new-name-question-open"),
    pytest.param(finish, None, id="screen-finished"),
])
def test_play_does_nothing_while_a_question_is_open_or_after_the_screen_finished(tmp_path, make_busy, modal):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    make_busy(vm)
    assert vm.state().modal == modal
    before = vm.state()

    vm.play(0)

    assert rig.player.played == []
    assert vm.state() == before


def test_a_card_without_a_clip_never_reaches_the_player_and_a_missing_card_is_refused(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    assert vm.state().cards[3].clip_available is False

    vm.play(3)

    assert rig.player.played == []
    assert playing_flags(vm) == [False] * 4
    with pytest.raises(ValueError):
        vm.play(4)
