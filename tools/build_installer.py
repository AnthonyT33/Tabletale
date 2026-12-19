"""Build the Windows installer: fetch the pinned standalone Python, check it, and run Inno Setup.

    py -3.11 tools\\build_installer.py

Needs Python 3.11.4 or later and Inno Setup 6.3 or later; set ISCC to ISCC.exe if it is not in the default folder.
The installer is written to dist\\Tabletale-Setup-<version>.exe.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20260718/"
              "cpython-3.11.15%2B20260718-x86_64-pc-windows-msvc-install_only.tar.gz")
PYTHON_SHA256 = "c3d782be3733f779d585633da374ff1bd92400d4d74c0c3922aee1526446096b"
DEFAULT_ISCC = r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
SCRIPT = Path("installer") / "tabletale.iss"
BUILD_DIR = Path("build") / "installer"
OUT_DIR = Path("dist")
ICON = Path("app") / "assets" / "icon" / "tabletale.ico"


class BuildError(Exception):
    """A build step failed; the message is one plain line for the person running the build."""


def project_version(root):
    with open(Path(root) / "pyproject.toml", "rb") as f:
        return tomllib.load(f)["project"]["version"]


def installer_name(version):
    return "Tabletale-Setup-" + version + ".exe"


def find_iscc(env, exists=os.path.exists):
    path = env.get("ISCC") or DEFAULT_ISCC
    if not exists(path):
        raise BuildError("Inno Setup 6 was not found. Install it, or set ISCC to ISCC.exe.")
    return path


def sha256_file(path):
    """Return the file's SHA-256 as lowercase hex, read in blocks."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_sha256(path, expected):
    """Check the file's SHA-256; a mismatch deletes the file."""
    if sha256_file(path) != expected:
        Path(path).unlink()
        raise BuildError("The downloaded Python archive does not match its expected checksum.")


def extract_python(archive, dest):
    """Unpack the archive under dest and return dest/python, which must hold python.exe and pythonw.exe."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(dest, filter="data")
    except tarfile.TarError as exc:
        raise BuildError(f"The Python archive could not be unpacked: {exc}") from exc
    python_dir = dest / "python"
    if not (python_dir / "python.exe").is_file() or not (python_dir / "pythonw.exe").is_file():
        raise BuildError("The Python archive does not contain python.exe and pythonw.exe.")
    return python_dir


def iscc_command(iscc, version, python_dir, out_dir, script):
    return [str(iscc), "/DAppVersion=" + version, "/DPythonDir=" + str(python_dir),
            "/O" + str(out_dir), str(script)]


def build(root, env, fetch, run, out=print):
    """Run the whole build; returns 0 on success and 1 after printing why it stopped."""
    root = Path(root).resolve()
    try:
        iscc = find_iscc(env)
        if not (root / ICON).is_file():
            raise BuildError("The app icon is missing (app\\assets\\icon\\tabletale.ico). "
                             "Rebuild it with tools\\build_icons.py.")
        build_dir = root / BUILD_DIR
        shutil.rmtree(build_dir, ignore_errors=True)
        try:
            build_dir.mkdir(parents=True)
        except OSError as exc:
            raise BuildError(f"Could not prepare {BUILD_DIR} (is a file in it open?): {exc}") from exc
        archive = build_dir / "python.tar.gz"
        try:
            fetch(PYTHON_URL, archive)
        except OSError as exc:
            raise BuildError(f"Could not download Python: {exc}") from exc
        verify_sha256(archive, PYTHON_SHA256)
        python_dir = extract_python(archive, build_dir / "extract")
        version = project_version(root)
        command = iscc_command(iscc, version, python_dir, root / OUT_DIR, root / SCRIPT)
        try:
            code = run(command)
        except OSError as exc:
            raise BuildError(f"Inno Setup could not be started: {exc}") from exc
        if code != 0:
            raise BuildError(f"Inno Setup failed (exit code {code}).")
    except BuildError as exc:
        out(str(exc))
        return 1
    out(f"Built {OUT_DIR}\\{installer_name(version)}")
    return 0


def _fetch(url, dest):
    with urllib.request.urlopen(url, timeout=60) as response, open(dest, "wb") as f:
        shutil.copyfileobj(response, f)


def _run(command):
    return subprocess.run(command).returncode


def main():
    return build(Path(__file__).resolve().parent.parent, os.environ, _fetch, _run)


if __name__ == "__main__":
    sys.exit(main())
