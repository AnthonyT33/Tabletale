import numpy as np
import pytest

SINE_HZ = 440


def sine(rate, seconds, channels=1):
    wave = (0.5 * np.sin(2 * np.pi * SINE_HZ * np.arange(int(rate * seconds)) / rate)).astype(np.float32)
    return wave if channels == 1 else np.column_stack([wave] * channels)


def write_wav(path):
    import soundfile
    soundfile.write(str(path), sine(44100, 2.0, channels=2), 44100)
    return 2.0


def write_flac(path):
    import soundfile
    soundfile.write(str(path), sine(16000, 1.5), 16000, format="FLAC")
    return 1.5


def write_ogg(path):
    import soundfile
    soundfile.write(str(path), sine(48000, 1.0), 48000, format="OGG", subtype="VORBIS")
    return 1.0


def write_m4a(path):
    import av
    rate = 44100
    output = av.open(str(path), "w")
    stream = output.add_stream("aac", rate=rate)
    stream.layout = "mono"
    frame = av.AudioFrame.from_ndarray(sine(rate, 2.0).reshape(1, -1), format="flt", layout="mono")
    frame.sample_rate = rate
    for packet in stream.encode(frame):
        output.mux(packet)
    for packet in stream.encode(None):
        output.mux(packet)
    output.close()
    return 2.0


@pytest.mark.parametrize("suffix, write", [("wav", write_wav), ("flac", write_flac), ("ogg", write_ogg),
                                           ("m4a", write_m4a)])
def test_each_supported_format_decodes_to_16k_mono_float32_blocks_of_the_right_length_and_pitch(
        tmp_path, suffix, write):
    from core.importer import AvDecoder
    path = tmp_path / f"tone.{suffix}"
    seconds = write(path)
    decoder = AvDecoder()

    blocks = list(decoder.blocks(str(path)))

    assert blocks and all(b.ndim == 1 and b.dtype == np.float32 for b in blocks)
    joined = np.concatenate(blocks)
    assert abs(len(joined) - seconds * 16000) <= 1600
    assert abs(decoder.duration(str(path)) - seconds) <= 0.1
    spectrum = np.abs(np.fft.rfft(joined))
    assert abs(int(np.argmax(spectrum)) * 16000 / len(joined) - SINE_HZ) <= 10


@pytest.mark.parametrize("name, content", [("notes.mp3", b"this is not audio, just words"),
                                           ("empty.m4a", b"")])
def test_a_file_that_is_not_audio_raises_decode_error_and_nothing_else(tmp_path, name, content):
    from core.importer import AvDecoder, DecodeError
    path = tmp_path / name
    path.write_bytes(content)

    with pytest.raises(DecodeError):
        list(AvDecoder().blocks(str(path)))
