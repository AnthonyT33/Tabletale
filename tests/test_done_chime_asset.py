import importlib
import io
import struct
import wave
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FULL_SCALE = 32768


def read_wav(source):
    with wave.open(source) as w:
        params = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes())
        raw = w.readframes(w.getnframes())
    return params, list(struct.unpack(f"<{len(raw) // 2}h", raw))


def test_the_shipped_chime_is_a_short_quiet_click_free_mono_48k_16_bit_file_under_150_kb():
    from app.done_chime import CHIME_PATH
    path = Path(CHIME_PATH)
    assert path.is_absolute()
    assert path.as_posix().endswith("app/assets/sounds/done-chime.wav")
    assert path.is_file()
    assert path.stat().st_size <= 150 * 1024

    (channels, width, rate, frames), samples = read_wav(str(path))
    assert (channels, width, rate) == (1, 2, 48000)
    assert 0.3 <= frames / rate <= 1.5
    assert 0.2 * FULL_SCALE <= max(abs(s) for s in samples) <= 0.6 * FULL_SCALE
    edge = rate // 100
    assert max(abs(s) for s in samples[:edge]) <= 0.05 * FULL_SCALE
    assert max(abs(s) for s in samples[-edge:]) <= 0.05 * FULL_SCALE


def test_the_shipped_chime_is_what_the_generator_writes_within_one_step_per_sample():
    from app.done_chime import CHIME_PATH
    build_chime = importlib.import_module("tools.build_chime")
    first = build_chime.chime_bytes()
    assert first == build_chime.chime_bytes()

    made_params, made = read_wav(io.BytesIO(first))
    shipped_params, shipped = read_wav(str(CHIME_PATH))
    assert made_params == shipped_params
    assert len(made) == len(shipped)
    assert max(abs(a - b) for a, b in zip(made, shipped, strict=True)) <= 1


def test_the_readme_licence_section_names_the_generated_chime_and_its_mit_licence():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## License"):]
    for needle in ("app/assets/sounds", "tools/build_chime.py", "MIT licence"):
        assert needle in section, needle


GITIGNORES = {"private-gitignore": REPO / ".gitignore", "public-gitignore": REPO / "publish" / "public.gitignore"}


@pytest.fixture(params=GITIGNORES)
def is_ignored(request, tmp_path):
    import shutil
    import subprocess
    if not GITIGNORES[request.param].is_file():
        pytest.skip("publish/ files are not part of this checkout")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    shutil.copy(GITIGNORES[request.param], tmp_path / ".gitignore")

    def check(rel):
        result = subprocess.run(["git", "check-ignore", "--no-index", "-q", rel],
                                cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
        assert result.returncode in (0, 1), result.stderr
        return result.returncode == 0

    return check


def test_the_chime_file_is_not_swallowed_by_either_gitignore(is_ignored):
    assert is_ignored("app/assets/sounds/done-chime.wav") is False


@pytest.mark.parametrize("rel", [
    "x.wav", "app/x.wav", "core/x.wav", "docs/a.wav", "campaigns/c/x.wav",
    "app/assets/x.wav",
])
def test_wav_files_outside_the_chime_folder_stay_ignored_by_either_gitignore(rel, is_ignored):
    assert is_ignored(rel) is True
