import numpy as np
import pytest
from mic_fakes import CLIP_1, CLIP_2, MIC_VALUE, TWO_CLIPS, MicRig, pos, samples_in
from naming_fakes import message


def played_names(rig):
    return [p.name for p in rig.player.played]


def part_files(rig):
    return [p.name for p in rig.session.rglob("*.part.wav")]


def end_clip(rig, vm):
    rig.player.finish()
    assert vm.tick() is True


def test_each_press_cuts_the_next_clip_from_the_mic_track_alone_and_plays_it(tmp_path):
    rig = MicRig(tmp_path, spans=TWO_CLIPS)
    vm = rig.vm()

    assert vm.state().mic.clip_text == pos(1, 2)
    assert vm.state().mic.clip_available is True
    assert rig.reads == [] and rig.writes == []

    vm.play_mic()

    assert rig.player.played == [rig.clips / CLIP_1]
    assert np.array_equal(samples_in(rig.clips / CLIP_1), np.full(48000, MIC_VALUE, np.float32))
    assert {p.parent.name for p in rig.reads} == {"mic"}
    assert part_files(rig) == []

    end_clip(rig, vm)
    vm.play_mic()

    assert played_names(rig) == [CLIP_1, CLIP_2]
    assert np.array_equal(samples_in(rig.clips / CLIP_2), np.full(96000, MIC_VALUE, np.float32))
    assert vm.state().mic.clip_text == pos(2, 2)


def test_a_clip_cut_before_is_played_again_without_reading_or_writing(tmp_path):
    rig = MicRig(tmp_path, spans=TWO_CLIPS)
    rig.vm().play_mic()
    rig.reads.clear()
    rig.writes.clear()
    rig.player.played.clear()

    rig.vm().play_mic()

    assert rig.reads == [] and rig.writes == []
    assert rig.player.played == [rig.clips / CLIP_1]


def test_only_the_last_pressed_play_shows_as_playing_and_pressing_it_again_stops(tmp_path):
    rig = MicRig(tmp_path, spans=TWO_CLIPS)
    vm = rig.vm()
    stop, play = message("naming_stop"), message("naming_play")

    def showing():
        state = vm.state()
        return state.cards[0].playing, state.cards[0].play_text, state.mic.playing, state.mic.play_text

    vm.play(0)
    assert showing() == (True, stop, False, play)
    vm.play_mic()
    assert showing() == (False, play, True, stop)
    vm.play(0)
    assert showing() == (True, stop, False, play)

    vm.play_mic()
    stops = rig.player.stops
    vm.play_mic()
    assert rig.player.stops == stops + 1
    assert showing() == (False, play, False, play)


def read_fails(rig):
    rig.read_error = OSError("cannot decode")


def write_fails(rig):
    rig.write_error = OSError("disk full")


def library_fails(rig):
    rig.write_error = RuntimeError("soundfile: bad format")


def player_refuses(rig):
    rig.player.play_result = False


@pytest.mark.parametrize("fail, notice, reaches_player", [
    pytest.param(read_fails, "naming_mic_clip_failed", False, id="read-raises"),
    pytest.param(write_fails, "naming_mic_clip_failed", False, id="write-raises-os-error"),
    pytest.param(library_fails, "naming_mic_clip_failed", False, id="write-raises-the-library-error"),
    pytest.param(player_refuses, "naming_clip_failed", True, id="player-cannot-play"),
])
def test_a_clip_that_fails_says_so_leaves_no_partial_file_and_the_next_press_moves_on(
        tmp_path, fail, notice, reaches_player):
    rig = MicRig(tmp_path, spans=TWO_CLIPS)
    vm = rig.vm()
    fail(rig)

    vm.play_mic()

    state = vm.state()
    assert state.notice == message(notice)
    assert state.mic.playing is False
    assert state.mic.clip_text == pos(2, 2)
    assert played_names(rig) == ([CLIP_1] if reaches_player else [])
    assert part_files(rig) == []

    rig.read_error = rig.write_error = None
    rig.player.play_result = True
    vm.play_mic()

    assert played_names(rig)[-1] == CLIP_2
    assert vm.state().mic.playing is True


def recording_deleted(rig):
    rig.manifest(raw_audio="deleted")


def manifest_damaged(rig):
    (rig.session / "manifest.json").write_text("{not json", encoding="utf-8")


@pytest.mark.parametrize("arrange", [recording_deleted, manifest_damaged])
def test_with_no_recording_to_cut_from_and_no_clip_the_card_is_shown_with_play_unavailable(tmp_path, arrange):
    rig = MicRig(tmp_path, spans=TWO_CLIPS)
    arrange(rig)

    mic = rig.vm().state().mic

    assert mic.title == message("naming_mic_title")
    assert mic.clip_available is False


@pytest.mark.parametrize("kept", [CLIP_1, CLIP_2], ids=["the-first-clip", "only-a-later-clip"])
def test_a_clip_cut_before_the_recording_was_deleted_can_still_be_played(tmp_path, kept):
    rig = MicRig(tmp_path, spans=TWO_CLIPS)
    vm = rig.vm()
    vm.play_mic()
    end_clip(rig, vm)
    vm.play_mic()
    (rig.clips / (CLIP_2 if kept == CLIP_1 else CLIP_1)).unlink()
    recording_deleted(rig)
    rig.reads.clear()
    rig.writes.clear()
    rig.player.played.clear()

    vm = rig.vm()
    assert vm.state().mic.clip_available is True
    vm.play_mic()

    assert rig.player.played == [rig.clips / kept]
    assert rig.reads == [] and rig.writes == []
