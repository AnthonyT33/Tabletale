import pytest
from naming_fakes import NamingRig, message, option
from processing_fakes import snapshot

CLIP_1, CLIP_2, CLIP_3 = "SPEAKER_01.flac", "SPEAKER_01.2.flac", "SPEAKER_01.3.flac"


def pos(number, count):
    return message("naming_clip_position", number=number, count=count)


def three_clip_rig(root):
    rig = NamingRig(root)
    for name in (CLIP_2, CLIP_3):
        (rig.session / "speakers" / name).write_bytes(b"clip")
    return rig


def played_names(rig):
    return [p.name for p in rig.player.played]


def clip_texts(vm):
    return [card.clip_text for card in vm.state().cards]


def test_only_a_card_with_two_or_more_clips_shows_the_clip_position_and_any_clip_makes_play_available(tmp_path):
    rig = three_clip_rig(tmp_path)
    (rig.session / "speakers" / "SPEAKER_02.2.flac").write_bytes(b"clip")

    cards = rig.vm().state().cards

    assert [card.clip_text for card in cards] == [pos(1, 3), "", "", ""]
    assert cards[2].clip_available is True
    assert cards[3].clip_available is False


def test_each_play_press_plays_the_next_clip_and_the_caption_follows_playing_idle_stop_and_wrap(tmp_path):
    rig = three_clip_rig(tmp_path)
    vm = rig.vm()

    vm.play(0)
    assert played_names(rig) == [CLIP_1]
    assert vm.state().cards[0].playing is True
    assert vm.state().cards[0].clip_text == pos(1, 3)

    rig.player.finish()
    assert vm.tick() is True
    card = vm.state().cards[0]
    assert (card.playing, card.play_text, card.clip_text) == (False, message("naming_play"), pos(2, 3))

    vm.play(0)
    assert played_names(rig) == [CLIP_1, CLIP_2]
    assert vm.state().cards[0].clip_text == pos(2, 3)

    vm.play(0)
    assert rig.player.stops == 1
    assert vm.state().cards[0].playing is False
    assert vm.state().cards[0].clip_text == pos(3, 3)

    vm.play(0)
    assert played_names(rig) == [CLIP_1, CLIP_2, CLIP_3]

    rig.player.finish()
    vm.tick()
    assert vm.state().cards[0].clip_text == pos(1, 3)
    vm.play(0)
    assert played_names(rig) == [CLIP_1, CLIP_2, CLIP_3, CLIP_1]


def test_every_card_keeps_its_own_clip_position_and_only_the_card_pressed_moves_on(tmp_path):
    rig = three_clip_rig(tmp_path)
    vm = rig.vm()

    vm.play(0)
    vm.play(1)

    assert vm.state().cards[0].clip_text == pos(2, 3)
    assert vm.state().cards[0].playing is False
    assert vm.state().cards[1].playing is True

    vm.play(0)

    assert played_names(rig) == [CLIP_1, "SPEAKER_00.flac", CLIP_2]


@pytest.mark.parametrize("fail", [
    pytest.param(lambda player: setattr(player, "play_result", False), id="a-player-returns-false"),
    pytest.param(lambda player: setattr(player, "play_error", OSError("no sound")), id="b-player-raises-os-error"),
])
def test_a_clip_that_fails_to_play_still_moves_the_position_on_so_the_next_clip_is_not_blocked(tmp_path, fail):
    rig = three_clip_rig(tmp_path)
    vm = rig.vm()
    fail(rig.player)

    vm.play(0)

    assert vm.state().notice == message("naming_clip_failed")
    assert [card.playing for card in vm.state().cards] == [False] * 4
    assert vm.state().cards[0].clip_text == pos(2, 3)
    rig.player.play_result, rig.player.play_error = True, None

    vm.play(0)

    assert played_names(rig) == [CLIP_1, CLIP_2]
    assert vm.state().cards[0].playing is True


def open_save_question(vm):
    vm.request_save()
    return lambda: vm.answer_save(False)


def open_discard_question(vm):
    vm.choose(1, option(vm, 1, "Zed"))
    assert vm.request_close() is False
    return lambda: vm.answer_discard(False)


def finish_the_screen(vm):
    vm.request_save()
    vm.answer_save(True)
    assert vm.state().finished is True
    return None


@pytest.mark.parametrize("make_busy", [
    pytest.param(open_save_question, id="a-save-question-open"),
    pytest.param(open_discard_question, id="b-discard-question-open"),
    pytest.param(finish_the_screen, id="c-screen-finished"),
])
def test_a_press_that_play_ignores_does_not_move_the_clip_position(tmp_path, make_busy):
    rig = three_clip_rig(tmp_path)
    vm = rig.vm()
    answer_no = make_busy(vm)

    vm.play(0)

    assert rig.player.played == []
    assert vm.state().cards[0].clip_text == pos(1, 3)
    if answer_no is not None:
        answer_no()
        vm.play(0)
        assert played_names(rig) == [CLIP_1]


def test_a_session_made_before_several_clips_plays_its_one_clip_every_time_shows_no_position_and_writes_nothing(
        tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    before = snapshot(rig.session)

    for _ in range(3):
        vm.play(0)
        assert clip_texts(vm) == [""] * 4
        rig.player.finish()
        vm.tick()
        assert clip_texts(vm) == [""] * 4

    assert played_names(rig) == [CLIP_1] * 3
    assert snapshot(rig.session) == before
