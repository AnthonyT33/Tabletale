import hashlib
import importlib
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
NAME = "Tabletale-Setup-0.1.0.exe"
DATA = b"a" * (1 << 20) + b"xyz"


def release():
    return importlib.import_module("tools.release")


def build_tool():
    return importlib.import_module("tools.build_installer")


def make_root(tmp_path, version="0.1.0", lock_version="0.1.0", lock=True):
    tmp_path.mkdir(parents=True, exist_ok=True)
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    text = re.sub(r'^version = ".*"$', f'version = "{version}"', text, count=1, flags=re.M)
    assert tomllib.loads(text)["project"]["version"] == version
    (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
    if lock:
        (tmp_path / "uv.lock").write_text(
            'version = 1\n\n'
            '[[package]]\nname = "numpy"\nversion = "2.0.0"\n\n'
            f'[[package]]\nname = "tabletale"\nversion = "{lock_version}"\n\n'
            '[[package]]\nname = "zzz"\nversion = "3.0.0"\n',
            encoding="utf-8")
    return tmp_path


def write_installer(root, name=NAME, data=DATA):
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    (dist / name).write_bytes(data)
    return dist / name


def expected_line(data=DATA, name=NAME):
    return hashlib.sha256(data).hexdigest().encode() + b"  " + name.encode() + b"\n"


def test_check_ref_accepts_only_a_tag_equal_to_v_plus_a_version_the_lock_agrees_with(tmp_path):
    rel = release()
    root = make_root(tmp_path / "ok")

    assert rel.check_ref(root, "tag", "v0.1.0") == "0.1.0"
    assert rel.check_ref(root, "branch", "main") == "0.1.0"

    with pytest.raises(rel.ReleaseError) as wrong:
        rel.check_ref(root, "tag", "v0.1.1")
    assert "v0.1.1" in str(wrong.value) and "v0.1.0" in str(wrong.value)
    for ref_type, ref_name in [("tag", "0.1.0"), ("tag", "v0.1.0.1"), ("tag", "V0.1.0"),
                               ("", "v0.1.0")]:
        with pytest.raises(rel.ReleaseError):
            rel.check_ref(root, ref_type, ref_name)

    rc = make_root(tmp_path / "rc", version="0.1.0rc1", lock_version="0.1.0rc1")
    with pytest.raises(rel.ReleaseError):
        rel.check_ref(rc, "tag", "v0.1.0rc1")

    stale = make_root(tmp_path / "stale", version="0.2.0", lock_version="0.1.0")
    with pytest.raises(rel.ReleaseError) as drift:
        rel.check_ref(stale, "tag", "v0.2.0")
    assert "uv.lock" in str(drift.value)

    unlocked = make_root(tmp_path / "unlocked", lock=False)
    with pytest.raises(rel.ReleaseError):
        rel.check_ref(unlocked, "tag", "v0.1.0")


def test_write_checksum_writes_one_sha256sum_line_beside_the_installer(tmp_path):
    installer = write_installer(make_root(tmp_path))

    path = release().write_checksum(installer)

    assert path == tmp_path / "dist" / (NAME + ".sha256")
    assert path.read_bytes() == expected_line()
    assert build_tool().sha256_file(installer) == hashlib.sha256(DATA).hexdigest()


@pytest.mark.skipif(shutil.which("sha256sum") is None, reason="sha256sum is not installed")
def test_checksum_file_passes_sha256sum_strict_check(tmp_path):
    installer = write_installer(make_root(tmp_path))
    path = release().write_checksum(installer)

    done = subprocess.run(["sha256sum", "--check", "--strict", path.name], cwd=path.parent,
                          capture_output=True, text=True)

    assert done.returncode == 0, done.stdout + done.stderr


def test_package_writes_checksum_and_notes_for_the_pyproject_version_only(tmp_path):
    rel = release()
    root = make_root(tmp_path / "present")
    write_installer(root)
    said = []

    assert rel.package(root, out=said.append) == 0
    checksum = root / "dist" / (NAME + ".sha256")
    assert checksum.read_bytes() == expected_line()
    notes = (root / "dist" / "release-notes.md").read_text(encoding="utf-8")
    assert NAME in notes
    assert checksum.read_bytes()[:64].decode() in notes

    empty = make_root(tmp_path / "empty")
    (empty / "dist").mkdir()
    said = []
    assert rel.package(empty, out=said.append) == 1
    assert NAME in " ".join(said)
    assert list((empty / "dist").iterdir()) == []

    other = make_root(tmp_path / "other")
    write_installer(other, name="Tabletale-Setup-0.0.9.exe")
    assert rel.package(other, out=lambda *_: None) == 1
    assert list((other / "dist").glob("*.sha256")) == []


def test_release_notes_name_the_version_file_and_digest_in_neutral_ascii():
    digest = hashlib.sha256(DATA).hexdigest()

    text = release().release_notes("0.1.0", NAME, digest)

    assert "0.1.0" in text and NAME in text and digest in text
    assert ".sha256" in text
    assert text.isascii()
    for word in ("claude", "d&d", "dnd", "dungeons"):
        assert word not in text.lower()


def test_main_dispatches_check_and_rejects_unknown_commands(capsys):
    rel = release()
    version = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    environ = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v" + version}
    before = dict(environ)

    assert rel.main(["check"], environ) == 0
    assert environ == before

    bad = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v9.9.9"}
    capsys.readouterr()
    assert rel.main(["check"], bad) == 1
    assert "v9.9.9" in capsys.readouterr().out

    assert rel.main([], environ) == 2
    assert rel.main(["bogus"], environ) == 2

    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(GITHUB_REF_TYPE="branch", GITHUB_REF_NAME="main")
    done = subprocess.run([sys.executable, "tools/release.py", "check"], cwd=REPO, env=env,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"Release check passed for {version}." in done.stdout
