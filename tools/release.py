"""Release helpers run by the release workflow, from the repo root.

    python tools/release.py check     # the tag, pyproject version and uv.lock agree
    python tools/release.py package   # write the installer's .sha256 file and the release notes

Reads GITHUB_REF_TYPE and GITHUB_REF_NAME for `check`.
"""
import os
import re
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.build_installer import OUT_DIR, installer_name, project_version, sha256_file  # noqa: E402

CHECKSUM_SUFFIX = ".sha256"
NOTES_NAME = "release-notes.md"
VERSION_RE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


class ReleaseError(Exception):
    """A release check failed; the message is one plain line."""


def _locked_version(root):
    try:
        with open(Path(root) / "uv.lock", "rb") as f:
            packages = tomllib.load(f).get("package", [])
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ReleaseError(f"uv.lock could not be read: {exc}") from exc
    for package in packages:
        if package.get("name") == "tabletale":
            return package.get("version")
    return None


def check_ref(root, ref_type, ref_name):
    """Return the version if it is releasable and the ref agrees with it; raise ReleaseError otherwise."""
    try:
        version = project_version(root)
    except (OSError, KeyError, ValueError) as exc:
        raise ReleaseError(f"The version could not be read from pyproject.toml: {exc}") from exc
    if not VERSION_RE.fullmatch(version):
        raise ReleaseError(f"Version {version} is not a plain X.Y.Z version, so it cannot be released.")
    locked = _locked_version(root)
    if locked != version:
        raise ReleaseError(f"uv.lock has tabletale {locked}, but pyproject.toml has {version}. "
                           "Run uv lock and commit it.")
    if ref_type == "tag":
        if ref_name != "v" + version:
            raise ReleaseError(f"The tag {ref_name} must be v{version} to match the project version.")
    elif ref_type != "branch":
        raise ReleaseError(f"Unknown ref type '{ref_type}': expected tag or branch.")
    return version


def write_checksum(installer):
    """Write `<installer>.sha256` beside the installer in sha256sum format and return its path."""
    installer = Path(installer)
    line = f"{sha256_file(installer)}  {installer.name}\n"
    path = installer.with_name(installer.name + CHECKSUM_SUFFIX)
    path.write_bytes(line.encode("ascii"))
    return path


def release_notes(version, filename, digest):
    return (f"Tabletale {version}\n\n"
            "Edit these notes before publishing.\n\n"
            f"Installer: {filename}\n"
            f"SHA-256: {digest}\n\n"
            f"The {filename}{CHECKSUM_SUFFIX} asset holds the same value.\n")


def package(root, out=print):
    """Write the checksum file and release notes for the project version's installer; return 0 or 1."""
    root = Path(root)
    try:
        version = project_version(root)
        name = installer_name(version)
        installer = root / OUT_DIR / name
        if not installer.is_file():
            out(f"The installer {name} was not found in {OUT_DIR}.")
            return 1
        checksum = write_checksum(installer)
        digest = checksum.read_bytes()[:64].decode("ascii")
        (root / OUT_DIR / NOTES_NAME).write_bytes(release_notes(version, name, digest).encode("ascii"))
    except (ReleaseError, OSError) as exc:
        out(str(exc))
        return 1
    return 0


def main(argv, environ=os.environ):
    root = Path(__file__).resolve().parent.parent
    if argv == ["check"]:
        try:
            version = check_ref(root, environ.get("GITHUB_REF_TYPE", ""), environ.get("GITHUB_REF_NAME", ""))
        except ReleaseError as exc:
            print(exc)
            return 1
        print(f"Release check passed for {version}.")
        return 0
    if argv == ["package"]:
        return package(root)
    print("usage: python tools/release.py check | package")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
