import hashlib

import numpy as np
import pytest
from import_fakes import FakeDecoder, FakeFile
from processing_fakes import snapshot
from voice_sample_fakes import (FLAC_NAME, INFO_NAME, SR, FlakyEncoder, one_file, ramp, read_flac,
                                read_info, seconds, sha_of, write_sample)

pytest.importorskip("soundfile")


def save(campaign, path, person, decoder, encoder=None):
    from core.voice_sample import save_voice_sample
    save_voice_sample(campaign, path, person, decoder=decoder, encoder=encoder or FlakyEncoder())


def memo(tmp_path):
    path = tmp_path / "memo.m4a"
    path.write_bytes(b"memo")
    return path


def test_a_long_recording_keeps_exactly_its_first_sixty_seconds_and_stops_decoding_early(tmp_path):
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    campaign.mkdir()
    data = ramp(seconds(75))
    decoder = one_file(path, data, block=7000)

    def refuse_late_blocks(yielded):
        assert yielded < seconds(61), "decoded more than a minute plus one block"
    decoder.before_block = refuse_late_blocks

    save(campaign, path, "  Jordan ", decoder)

    kept = read_flac(campaign / FLAC_NAME)
    assert len(kept) == 960000
    assert np.array_equal(kept, data[:960000])
    assert read_info(campaign) == {"person": "Jordan",
                                   "sha256": hashlib.sha256((campaign / FLAC_NAME).read_bytes()).hexdigest()}
    assert sorted(p.name for p in campaign.iterdir()) == [FLAC_NAME, INFO_NAME]


def test_a_recording_under_a_minute_is_kept_whole(tmp_path):
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    campaign.mkdir()
    data = ramp(seconds(25))

    save(campaign, path, "Jordan", one_file(path, data))

    kept = read_flac(campaign / FLAC_NAME)
    assert len(kept) == 400000
    assert np.array_equal(kept, data)


def test_a_recording_of_exactly_ten_seconds_is_accepted(tmp_path):
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    campaign.mkdir()

    save(campaign, path, "Jordan", one_file(path, ramp(160000)))

    assert len(read_flac(campaign / FLAC_NAME)) == 160000


def broken_open(path):
    return FakeDecoder({path: FakeFile(ramp(SR), block=SR, duration=1.0, fail_on_open=True)}), "unreadable"


def broken_midway(path):
    return FakeDecoder({path: FakeFile(ramp(seconds(30)), block=SR, duration=30.0, fail_after=3)}), "unreadable"


def silent(path):
    return one_file(path, np.zeros(0, np.float32)), "no_audio"


def just_short(path):
    return one_file(path, ramp(159840)), "too_short"


@pytest.mark.parametrize("make", [broken_open, broken_midway, silent, just_short],
                         ids=["a-cannot-open", "b-fails-midway", "c-no-samples", "d-9.99-seconds"])
def test_a_recording_that_cannot_be_used_raises_its_kind_and_leaves_the_old_sample_and_no_part_file(
        tmp_path, make):
    from core.voice_sample import VoiceSampleError
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    write_sample(campaign, 12, person="Old")
    before = snapshot(campaign)
    decoder, kind = make(path)

    with pytest.raises(VoiceSampleError) as caught:
        save(campaign, path, "Jordan", decoder)

    assert caught.value.kind == kind
    assert snapshot(campaign) == before


@pytest.mark.parametrize("person", ["", "-", "   ", " - "], ids=["empty", "dash", "blanks", "dash-with-blanks"])
def test_a_blank_or_dash_person_is_refused_before_the_recording_is_decoded(tmp_path, person):
    from core.voice_sample import VoiceSampleError
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    write_sample(campaign, 12, person="Old")
    before = snapshot(campaign)

    with pytest.raises(VoiceSampleError) as caught:
        save(campaign, path, person, FakeDecoder({}))

    assert caught.value.kind == "bad_person"
    assert snapshot(campaign) == before


def encoder_errors():
    import soundfile
    return [OSError("disk full"), soundfile.LibsndfileError(1, "write failed")]


@pytest.mark.parametrize("which", [0, 1], ids=["a-a-disk-error", "b-an-encoder-library-error"])
def test_an_encoder_error_while_writing_raises_save_failed_and_leaves_the_old_sample_and_no_part_file(tmp_path, which):
    from core.voice_sample import VoiceSampleError
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    write_sample(campaign, 12, person="Old")
    before = snapshot(campaign)

    with pytest.raises(VoiceSampleError) as caught:
        save(campaign, path, "Jordan", one_file(path, ramp(seconds(20))),
             FlakyEncoder(fail=1, error=encoder_errors()[which]))

    assert caught.value.kind == "save_failed"
    assert snapshot(campaign) == before


def test_saving_again_replaces_the_audio_and_the_person_together(tmp_path):
    from core.voice_sample import sample_status
    campaign, path = tmp_path / "Camp", memo(tmp_path)
    campaign.mkdir()
    save(campaign, path, "Jordan", one_file(path, ramp(seconds(12))))
    second = ramp(seconds(15), reverse=True)

    save(campaign, path, "Ann", one_file(path, second))

    assert np.array_equal(read_flac(campaign / FLAC_NAME), second)
    assert read_info(campaign) == {"person": "Ann", "sha256": sha_of(campaign / FLAC_NAME)}
    assert sample_status(campaign) == "Ann"
