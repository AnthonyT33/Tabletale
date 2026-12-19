import json

import numpy as np
import pytest
from processing_fakes import snapshot
from viewer_fakes import CLIP_1, CLIP_1_PART, KEY, ViewerRig, message, tf_manifest

MISSING = "viewer_audio_missing"


def test_playing_a_line_writes_one_mixed_clip_atomically_and_opens_it_leaving_everything_else_alone(tmp_path):
    rig = ViewerRig(tmp_path)
    vm = rig.vm()
    vm.set_query("door")
    before_state = vm.state()
    before = snapshot(tmp_path)

    vm.play(1)

    assert [(p, len(s)) for p, s in rig.writes] == [(rig.clips / CLIP_1_PART, 320000)]
    assert np.array_equal(rig.writes[0][1], np.full(320000, 0.75, np.float32))
    assert (rig.clips / CLIP_1).is_file()
    assert not (rig.clips / CLIP_1_PART).exists()
    assert rig.played == [rig.clips / CLIP_1]
    assert sorted(rig.reads) == [rig.session / "mic/chunk_00002.flac", rig.session / "table/chunk_00002.flac"]
    after_state = vm.state()
    assert after_state.notice == ""
    assert (after_state.current_line, after_state.matches) == (before_state.current_line, before_state.matches)
    after = snapshot(tmp_path)
    prefix = f"Camp/sessions/{KEY}/clips/"
    new = [k for k in after if k not in before]
    assert new and all(k.startswith(prefix) for k in new)
    assert all(after[k] == v for k, v in before.items())


@pytest.mark.parametrize("line, name, length, parts", [
    pytest.param(0, "line_000000000_20000.wav", 320000, [(320000, 0.375)], id="first-line-clamps-the-lead-in-at-zero"),
    pytest.param(3, "line_003774000_20000.wav", 96001, [(96000, 0.75), (1, 0.0)],
                 id="line-near-the-end-is-truncated-with-the-final-silent-sample"),
])
def test_a_clip_starts_one_second_before_the_line_and_stops_where_the_recording_does(
        tmp_path, line, name, length, parts):
    rig = ViewerRig(tmp_path)
    rig.vm().play(line)
    expected = np.concatenate([np.full(n, v, np.float32) for n, v in parts])
    assert [p.name for p, _ in rig.writes] == [name.replace(".wav", ".part.wav")]
    assert len(rig.writes[0][1]) == length
    assert np.array_equal(rig.writes[0][1], expected)
    assert rig.played == [rig.clips / name]


def test_a_line_past_the_recorded_audio_gets_the_audio_missing_notice_and_no_clip_or_folder(tmp_path):
    rig = ViewerRig(tmp_path)
    vm = rig.vm()
    vm.play(4)
    assert vm.state().notice == message(MISSING)
    assert rig.writes == [] and rig.played == []
    assert not rig.clips.exists()


def test_playing_the_same_line_again_reuses_the_clip_without_reading_or_writing(tmp_path):
    rig = ViewerRig(tmp_path)
    vm = rig.vm()
    vm.play(1)
    reads = len(rig.reads)
    vm.play(1)
    assert len(rig.writes) == 1
    assert len(rig.reads) == reads
    assert rig.played == [rig.clips / CLIP_1] * 2


def test_a_symlink_at_the_clip_path_is_replaced_by_a_fresh_file_and_never_played_through(tmp_path):
    rig = ViewerRig(tmp_path)
    decoy = tmp_path / "evil.bat"
    decoy.write_bytes(b"@echo off")
    rig.clips.mkdir()
    try:
        (rig.clips / CLIP_1).symlink_to(decoy)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks cannot be made here")

    rig.vm().play(1)

    final = rig.clips / CLIP_1
    assert len(rig.writes) == 1
    assert final.is_file() and not final.is_symlink()
    assert rig.played == [final]
    assert decoy.read_bytes() == b"@echo off"


def test_a_symlink_at_the_part_path_is_never_written_through_and_never_becomes_the_clip(tmp_path):
    rig = ViewerRig(tmp_path)
    decoy = tmp_path / "evil.bat"
    decoy.write_bytes(b"@echo off")
    rig.clips.mkdir()
    try:
        (rig.clips / CLIP_1_PART).symlink_to(decoy)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks cannot be made here")

    rig.vm().play(1)

    final = rig.clips / CLIP_1
    assert decoy.read_bytes() == b"@echo off"
    assert final.is_file() and not final.is_symlink()
    assert rig.played == [final]


def clips_is_a_file(rig):
    rig.clips.write_bytes(b"not a folder")


def disk_error(rig):
    rig.write_error = OSError("disk full")


def library_error(rig):
    rig.write_error = RuntimeError("soundfile: bad format")


@pytest.mark.parametrize("arrange", [
    pytest.param(clips_is_a_file, id="clips-is-a-file"),
    pytest.param(disk_error, id="write-fails-after-creating-the-part-file"),
    pytest.param(library_error, id="write-raises-the-library-error"),
])
def test_a_clip_that_cannot_be_written_says_where_and_leaves_no_file_and_plays_nothing(tmp_path, arrange):
    rig = ViewerRig(tmp_path)
    arrange(rig)
    vm = rig.vm()

    vm.play(1)

    assert vm.state().notice == message("viewer_clip_failed", folder=str(rig.session / "clips"))
    assert rig.played == []
    if rig.clips.is_dir():
        assert list(rig.clips.iterdir()) == []
    else:
        assert rig.clips.read_bytes() == b"not a folder"


def play_returns_false(rig):
    rig.play_result = False


def play_raises(rig):
    rig.play_error = OSError("no player")


@pytest.mark.parametrize("arrange", [
    pytest.param(play_returns_false, id="the-pc-could-not-open-it"),
    pytest.param(play_raises, id="opening-raises-an-oserror"),
])
def test_a_clip_that_cannot_be_opened_says_so_and_the_file_stays_for_next_time(tmp_path, arrange):
    rig = ViewerRig(tmp_path)
    arrange(rig)
    vm = rig.vm()

    vm.play(1)

    assert vm.state().notice == message("viewer_play_failed")
    assert (rig.clips / CLIP_1).is_file()
    assert not (rig.clips / CLIP_1_PART).exists()


@pytest.mark.parametrize("act", [
    pytest.param(lambda vm: vm.set_query(""), id="new-query"),
    pytest.param(lambda vm: vm.next_match(), id="next"),
    pytest.param(lambda vm: vm.previous_match(), id="previous"),
    pytest.param(lambda vm: vm.play(0), id="a-successful-play"),
])
def test_the_notice_is_cleared_by_the_next_action(tmp_path, act):
    rig = ViewerRig(tmp_path)
    rig.play_result = False
    vm = rig.vm()
    vm.play(1)
    assert vm.state().notice == message("viewer_play_failed")
    rig.play_result = True

    act(vm)

    assert vm.state().notice == ""


def test_playing_a_line_that_does_not_exist_is_refused_without_touching_audio(tmp_path):
    rig = ViewerRig(tmp_path)
    vm = rig.vm()
    for bad in (5, -1, True, "1"):
        with pytest.raises(ValueError):
            vm.play(bad)
    assert rig.untouched()
    assert not rig.clips.exists()


def no_manifest(rig):
    rig.manifest_path.unlink()


def edit_entry(field, value):
    def apply(rig):
        data = tf_manifest()
        data["chunks"]["mic"][0][field] = value
        rig.manifest_path.write_text(json.dumps(data), encoding="utf-8")
    return apply


def mic_is_an_object(rig):
    data = tf_manifest()
    data["chunks"]["mic"] = {}
    rig.write_manifest(data)


@pytest.mark.parametrize("break_it", [
    pytest.param(no_manifest, id="no-manifest"),
    pytest.param(mic_is_an_object, id="mic-chunks-is-an-object"),
    pytest.param(edit_entry("start", True), id="start-is-a-bool"),
    pytest.param(edit_entry("duration", float("nan")), id="duration-is-nan"),
    pytest.param(edit_entry("file", 3), id="file-is-a-number"),
])
def test_an_unusable_manifest_keeps_the_viewer_open_but_playing_says_the_audio_is_missing(tmp_path, break_it):
    rig = ViewerRig(tmp_path)
    break_it(rig)
    vm = rig.vm()
    assert len(vm.state().lines) == 5

    vm.play(1)

    assert vm.state().notice == message(MISSING)
    assert rig.untouched()
    assert not rig.clips.exists()


def test_chunks_that_cannot_be_decoded_give_the_audio_missing_notice_and_no_clip(tmp_path):
    rig = ViewerRig(tmp_path)
    rig.read_fail = {"mic/chunk_00002.flac", "table/chunk_00002.flac"}
    vm = rig.vm()

    vm.play(1)

    assert vm.state().notice == message(MISSING)
    assert rig.writes == [] and rig.played == []
    assert not rig.clips.exists()


def test_a_real_clip_is_a_16khz_16bit_mono_wav_of_the_mixed_tracks(tmp_path):
    sf = pytest.importorskip("soundfile")
    from app.viewer_vm import TranscriptViewModel
    from core.engines import Engines
    rig = ViewerRig(tmp_path)
    for track, values in (("mic", [0.125, 0.0625, 0.25]), ("table", [0.25, 0.0625, 0.5])):
        (rig.session / track).mkdir()
        for i, v in enumerate(values):
            sf.write(rig.session / track / f"chunk_{i:05d}.flac", np.full(960000, v, np.float32), 16000,
                     subtype="PCM_16")
    engines = Engines()
    vm = TranscriptViewModel(rig.session, play_clip=rig.play, read_range=engines.read_audio_range,
                             write_clip=engines.write_clip)

    vm.play(1)

    final = rig.clips / CLIP_1
    info = sf.info(final)
    assert (info.format, info.subtype, info.samplerate, info.channels, info.frames) == (
        "WAV", "PCM_16", 16000, 1, 320000)
    samples, _ = sf.read(final, dtype="float32")
    assert np.array_equal(samples, np.full(320000, 0.75, np.float32))
    assert rig.played == [final]
