import json
import re

import numpy as np
import pytest
from av_fixtures import amp, dominant_hz, track, write_media
from import_fakes import seed_other_session


FORMATS = [
    pytest.param("mkv", dict(audio=[track("aac", 44100, 440, 2.0)], video_seconds=2.0), id="mkv-aac-with-video"),
    pytest.param("mp4", dict(audio=[track("aac", 44100, 440, 2.0)], video_seconds=2.0), id="mp4-aac-with-video"),
    pytest.param("mov", dict(audio=[track("aac", 44100, 440, 2.0)]), id="mov-aac"),
    pytest.param("webm", dict(audio=[track("libopus", 48000, 440, 2.0)]), id="webm-opus"),
    pytest.param("avi", dict(audio=[track("pcm_s16le", 44100, 440, 2.0)], video_seconds=2.0), id="avi-pcm-with-video"),
    pytest.param("aac", dict(audio=[track("aac", 44100, 440, 2.0)], container="adts"), id="aac-adts"),
    pytest.param("opus", dict(audio=[track("libopus", 48000, 440, 2.0)], container="ogg"), id="opus-ogg"),
    pytest.param("wma", dict(audio=[track("wmav2", 44100, 440, 2.0)], container="asf"), id="wma-wmav2"),
    pytest.param("aiff", dict(audio=[track("pcm_s16be", 44100, 440, 2.0)]), id="aiff-pcm"),
]


@pytest.mark.parametrize("suffix, spec", FORMATS)
def test_each_new_format_decodes_to_16k_mono_float32_blocks_of_the_right_length_and_pitch(tmp_path, suffix, spec):
    from core.importer import AvDecoder
    path = write_media(tmp_path / f"take.{suffix}", **spec)
    decoder = AvDecoder()

    blocks = list(decoder.blocks(str(path)))

    assert blocks and all(b.ndim == 1 and b.dtype == np.float32 for b in blocks)
    samples = np.concatenate(blocks)
    assert abs(len(samples) - 32000) <= 1600
    assert abs(dominant_hz(samples) - 440) <= 10
    length = decoder.duration(str(path))
    if suffix == "aac":
        assert length is None or abs(length - 2.0) <= 0.5
    else:
        assert abs(length - 2.0) <= 0.1


def two_flac_tracks_with_video(path):
    return write_media(path, audio=[track("flac", 16000, 440, 2.0), track("flac", 16000, 1000, 1.0)],
                       video_seconds=2.0)


def test_every_audio_stream_of_an_mkv_is_mixed_and_the_shorter_one_counts_as_silence_after_it_ends(tmp_path):
    from core.importer import AvDecoder
    path = two_flac_tracks_with_video(tmp_path / "obs.mkv")
    decoder = AvDecoder()

    samples = np.concatenate(list(decoder.blocks(str(path))))

    assert abs(len(samples) - 32000) <= 1600
    assert abs(decoder.duration(str(path)) - 2.0) <= 0.1
    both = samples[0:16000]
    assert amp(both, 440) == pytest.approx(0.25, abs=0.03)
    assert amp(both, 1000) == pytest.approx(0.25, abs=0.03)
    tail = samples[17600:30400]
    assert amp(tail, 440) == pytest.approx(0.25, abs=0.03)
    assert amp(tail, 1000) < 0.02


def test_every_audio_stream_of_an_mp4_is_mixed(tmp_path):
    from core.importer import AvDecoder
    path = write_media(tmp_path / "two.mp4", audio=[track("aac", 44100, 440, 2.0), track("aac", 44100, 1000, 2.0)])

    samples = np.concatenate(list(AvDecoder().blocks(str(path))))

    assert 0.15 <= amp(samples, 440) <= 0.35
    assert 0.15 <= amp(samples, 1000) <= 0.35


@pytest.fixture
def silent_video(tmp_path):
    return write_media(tmp_path / "screen.mp4", video_seconds=2.0)


def test_a_video_with_no_audio_stream_yields_nothing_and_raises_nothing(silent_video):
    from core.importer import AvDecoder

    assert list(AvDecoder().blocks(str(silent_video))) == []


def test_importing_a_video_with_no_audio_stream_fails_as_no_audio_for_that_file_and_leaves_the_sessions_alone(
        tmp_path, silent_video):
    import os

    from core.importer import AvDecoder, ImportFailed, import_recording
    from core.recorder import FlacEncoder
    campaign = tmp_path / "Camp"
    campaign.mkdir()
    seed_other_session(campaign)
    before = sorted(os.listdir(campaign / "sessions"))

    with pytest.raises(ImportFailed) as caught:
        import_recording(campaign, [silent_video], name="Night", start_epoch=1700000000.0, decoder=AvDecoder(),
                         encoder=FlacEncoder())

    assert (caught.value.kind, caught.value.file) == ("no_audio", 0)
    assert sorted(os.listdir(campaign / "sessions")) == before


def test_a_voice_sample_from_a_video_with_no_audio_stream_fails_as_no_audio(tmp_path, silent_video):
    from core.importer import AvDecoder
    from core.recorder import FlacEncoder
    from core.voice_sample import VoiceSampleError, save_voice_sample
    campaign = tmp_path / "Camp"
    campaign.mkdir()

    with pytest.raises(VoiceSampleError) as caught:
        save_voice_sample(campaign, silent_video, "Jordan", decoder=AvDecoder(), encoder=FlacEncoder())

    assert caught.value.kind == "no_audio"


def test_a_two_track_mkv_imports_as_one_table_session_of_audio_chunks_with_no_video_kept(tmp_path):
    from core.importer import AvDecoder, import_recording
    from core.recorder import FlacEncoder
    path = two_flac_tracks_with_video(tmp_path / "obs.mkv")
    campaign = tmp_path / "Camp"
    campaign.mkdir()

    folder = import_recording(campaign, [path], name="Night", start_epoch=1700000000.0, decoder=AvDecoder(),
                              encoder=FlacEncoder(), chunk_seconds=1)

    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert sum(c["duration"] for c in manifest["chunks"]["table"]) == pytest.approx(2.0, abs=0.1)
    assert manifest["chunks"]["mic"] == []
    assert manifest["source"] == "import"
    kept = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    assert kept and all(k == "manifest.json" or re.fullmatch(r"table/chunk_\d{5}\.flac", k) for k in kept)
