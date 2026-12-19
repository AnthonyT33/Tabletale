import numpy as np
import pytest

SR = 16000
FRAMES = 3 * SR


@pytest.mark.parametrize("first, count", [
    pytest.param(16000, 8000, id="a-the-middle-of-the-file"),
    pytest.param(40000, 16000, id="b-a-read-running-past-the-end-is-cut-short"),
    pytest.param(FRAMES, 16000, id="c-starting-exactly-at-the-end-is-empty"),
    pytest.param(FRAMES + 5000, 16000, id="d-starting-past-the-end-is-empty-not-an-error"),
])
def test_a_ranged_read_equals_the_same_slice_of_the_whole_file_and_is_empty_float32_past_the_end(
        tmp_path, first, count):
    sf = pytest.importorskip("soundfile")
    from core.engines import Engines
    path = tmp_path / "ramp.flac"
    sf.write(path, np.linspace(-0.9, 0.9, FRAMES, dtype=np.float32), SR, subtype="PCM_16")
    engines = Engines()

    part = engines.read_audio_range(path, first, count)

    whole = engines.read_audio(path)
    assert part.dtype == np.float32
    assert np.array_equal(part, whole[first:first + count])
    assert len(part) == max(0, min(count, FRAMES - first))
