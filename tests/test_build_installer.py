import hashlib
import importlib
import io
import re
import shutil
import tarfile
import tomllib
from pathlib import Path
from urllib.parse import unquote

import pytest
from packaging.specifiers import SpecifierSet

REPO = Path(__file__).resolve().parent.parent
NOT_FOUND = "Inno Setup 6 was not found. Install it, or set ISCC to ISCC.exe."


def tool():
    return importlib.import_module("tools.build_installer")


def pyproject():
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))


def tar_bytes(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


GOOD = {"python/python.exe": b"exe", "python/pythonw.exe": b"exew", "python/Lib/os.py": b"# os"}


def test_installer_name_follows_the_pyproject_version_and_the_script_output_name():
    bi = tool()
    script = (REPO / "installer" / "tabletale.iss").read_text(encoding="utf-8")
    template = re.search(r"^OutputBaseFilename=(.+)$", script, re.M).group(1).strip()

    assert bi.project_version(REPO) == pyproject()["project"]["version"]
    assert bi.installer_name("9.8.7") == template.replace("{#AppVersion}", "9.8.7") + ".exe"
    assert bi.installer_name("9.8.7").startswith("Tabletale-Setup-")


def test_pinned_python_is_a_3_11_windows_x64_install_only_archive_with_a_sha256():
    bi = tool()
    prefix = "https://github.com/astral-sh/python-build-standalone/releases/download/"

    assert bi.PYTHON_URL.startswith(prefix)
    name = unquote(bi.PYTHON_URL.rsplit("/", 1)[1])
    found = re.fullmatch(
        r"cpython-(3\.11\.\d+)\+\d+-x86_64-pc-windows-msvc-(?:[\w.]+-)*install_only\.tar\.gz", name)
    assert found, name
    assert SpecifierSet(pyproject()["project"]["requires-python"]).contains(found.group(1))
    assert re.fullmatch(r"[0-9a-f]{64}", bi.PYTHON_SHA256)


def test_verify_sha256_keeps_a_matching_file_and_deletes_a_mismatched_one(tmp_path):
    bi = tool()
    path = tmp_path / "archive.bin"
    path.write_bytes(b"payload")

    bi.verify_sha256(path, hashlib.sha256(b"payload").hexdigest())
    assert path.read_bytes() == b"payload"

    with pytest.raises(bi.BuildError):
        bi.verify_sha256(path, hashlib.sha256(b"other").hexdigest())
    assert not path.exists()


def test_extract_python_returns_the_python_folder_and_refuses_escapes_and_a_missing_pythonw(
        tmp_path):
    bi = tool()
    good = tmp_path / "good.tar.gz"
    good.write_bytes(tar_bytes(GOOD))
    dest = tmp_path / "out" / "good"
    result = bi.extract_python(good, dest)
    assert Path(result) == dest / "python"
    for name in GOOD:
        assert (dest / name).is_file()

    escape = tmp_path / "escape.tar.gz"
    escape.write_bytes(tar_bytes({**GOOD, "../escape.txt": b"owned"}))
    with pytest.raises(bi.BuildError):
        bi.extract_python(escape, tmp_path / "out" / "esc")
    assert not (tmp_path / "out" / "escape.txt").exists()

    no_pythonw = tmp_path / "nopythonw.tar.gz"
    no_pythonw.write_bytes(tar_bytes({k: v for k, v in GOOD.items() if "pythonw" not in k}))
    with pytest.raises(bi.BuildError):
        bi.extract_python(no_pythonw, tmp_path / "out" / "nop")


def test_iscc_command_lists_define_output_and_script_and_find_iscc_honours_the_environment(
        tmp_path):
    bi = tool()
    base = tmp_path.resolve()
    iscc, python_dir, out_dir, script = (base / "ISCC.exe", base / "py", base / "dist",
                                         base / "installer" / "tabletale.iss")

    assert bi.iscc_command(iscc, "1.2.3", python_dir, out_dir, script) == [
        str(iscc), "/DAppVersion=1.2.3", f"/DPythonDir={python_dir}", f"/O{out_dir}", str(script)]

    assert str(bi.find_iscc({"ISCC": "X:/inno/ISCC.exe"}, exists=lambda _: True)) == "X:/inno/ISCC.exe"
    assert str(bi.find_iscc({}, exists=lambda _: True)) == bi.DEFAULT_ISCC
    for env in ({}, {"ISCC": "X:/inno/ISCC.exe"}):
        with pytest.raises(bi.BuildError) as raised:
            bi.find_iscc(env, exists=lambda _: False)
        assert str(raised.value) == NOT_FOUND


def project_copy(tmp_path, with_icon=True):
    root = tmp_path / "repo"
    (root / "installer").mkdir(parents=True)
    shutil.copy(REPO / "pyproject.toml", root / "pyproject.toml")
    shutil.copy(REPO / "installer" / "tabletale.iss", root / "installer" / "tabletale.iss")
    if with_icon:
        icon = root / "app" / "assets" / "icon"
        icon.mkdir(parents=True)
        shutil.copy(REPO / "app" / "assets" / "icon" / "tabletale.ico", icon / "tabletale.ico")
    return root.resolve()


class Fetcher:
    def __init__(self, calls, payload):
        self.calls, self.payload, self.urls = calls, payload, []

    def __call__(self, url, dest):
        self.calls.append("fetch")
        self.urls.append(url)
        Path(dest).write_bytes(self.payload)


class Iscc:
    def __init__(self, calls, code=0):
        self.calls, self.code, self.commands = calls, code, []

    def __call__(self, command):
        self.calls.append("run")
        self.commands.append(list(command))
        return self.code


def build_case(tmp_path, monkeypatch, *, payload=None, iscc_code=0, with_iscc=True, with_icon=True):
    bi = tool()
    root = project_copy(tmp_path, with_icon)
    archive = tar_bytes(GOOD)
    monkeypatch.setattr(bi, "PYTHON_SHA256", hashlib.sha256(archive).hexdigest())
    monkeypatch.setattr(bi, "DEFAULT_ISCC", str(tmp_path / "no-such-inno" / "ISCC.exe"))
    iscc = tmp_path / "ISCC.exe"
    iscc.write_bytes(b"")
    env = {"ISCC": str(iscc), "PYTHON_URL": "http://elsewhere/x.tar.gz"} if with_iscc else {}
    calls, outs = [], []
    fetch = Fetcher(calls, archive if payload is None else payload)
    run = Iscc(calls, iscc_code)
    stale = root / bi.BUILD_DIR / "stale.txt"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    code = bi.build(root, env, fetch, run, out=outs.append)
    return bi, root, iscc, code, calls, fetch, run, outs, stale


def test_build_cleans_fetches_verifies_extracts_runs_iscc_and_reports_the_installer_path(
        tmp_path, monkeypatch):
    bi, root, iscc, code, calls, fetch, run, outs, stale = build_case(tmp_path, monkeypatch)

    version = pyproject()["project"]["version"]
    command = run.commands[0]
    assert code == 0
    assert calls == ["fetch", "run"]
    assert fetch.urls == [bi.PYTHON_URL]
    assert not stale.exists()
    assert command[0] == str(iscc)
    assert command[1] == "/DAppVersion=" + version
    assert command[2].startswith("/DPythonDir=")
    python_dir = Path(command[2].removeprefix("/DPythonDir="))
    assert python_dir.name == "python" and root / bi.BUILD_DIR in python_dir.parents
    assert command[3] == "/O" + str(root / bi.OUT_DIR)
    assert command[4] == str(root / bi.SCRIPT)
    assert len(command) == 5
    assert "Tabletale-Setup-" + version + ".exe" in "\n".join(outs)


@pytest.mark.parametrize("case, expected_calls, message", [
    pytest.param(dict(payload=tar_bytes({**GOOD, "python/extra.txt": b"x"})), ["fetch"],
                 "checksum", id="download_hash_mismatch"),
    pytest.param(dict(iscc_code=2), ["fetch", "run"], None, id="iscc_exits_nonzero"),
    pytest.param(dict(with_iscc=False), [], NOT_FOUND, id="iscc_missing_before_download"),
])
def test_build_returns_one_and_prints_a_plain_message_when_a_step_fails(
        tmp_path, monkeypatch, case, expected_calls, message):
    bi, root, _, code, calls, _, _, outs, _ = build_case(tmp_path, monkeypatch, **case)

    assert code == 1
    assert calls == expected_calls
    assert outs and (message is None or message in "\n".join(outs))
    if "payload" in case:
        assert not (root / bi.BUILD_DIR / "python.tar.gz").exists()


def test_build_without_the_app_icon_stops_before_any_download_and_keeps_the_previous_build_folder(
        tmp_path, monkeypatch):
    _, _, _, code, calls, _, _, outs, stale = build_case(tmp_path, monkeypatch, with_icon=False)

    assert code == 1
    assert calls == []
    assert len(outs) == 1 and "tabletale.ico" in outs[0] and "build_icons.py" in outs[0]
    assert stale.exists()
