"""Downloading and verifying a release installer, handing over to it, and the state that survives the restart."""
import contextlib
import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from core.fileio import atomic_write_json
from core.update_check import UpdateError, installer_name, parse_version

MUTEX_NAME = "TabletaleAppRunning"
DOWNLOAD_DIR_NAME = "Tabletale-update"
PENDING_FILE = "pending_update.json"
INSTALLER_FLAGS = ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/SP-", "/FROMAPP=1")
CHECKSUM_LIMIT = 1024
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

_DIGEST_RE = re.compile(r"[0-9a-f]{64}")


class UpdateCancelled(Exception):
    """The user cancelled the download."""


@dataclass(frozen=True)
class Pending:
    kind: str
    version: str
    from_version: str
    notes: str


def parse_checksum(data, name):
    """The digest in a `<64 lowercase hex>  <name>\\n` file, or None for any other shape."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    digest = text[:64]
    if _DIGEST_RE.fullmatch(digest) is None or text[64:] != "  " + name + "\n":
        return None
    return digest


def _remove(path):
    with contextlib.suppress(OSError):
        Path(path).unlink(missing_ok=True)


def _empty_folder(folder):
    """Make `folder` exist and be empty; a regular file in its place is a disk error and is left alone."""
    try:
        if folder.exists() and not folder.is_dir():
            raise OSError(f"{folder} is not a folder")
        folder.mkdir(parents=True, exist_ok=True)
        for child in folder.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    except OSError as error:
        raise UpdateError("disk") from error


def write_chunks(part, chunks, progress, cancelled, hasher, received=0, limit=None):
    """Write `chunks` to `part` and return the bytes it then holds.

    A non-zero `received` appends to the bytes already there; more than `limit` bytes is a mismatch.
    `progress(received)` follows each chunk, and `hasher` is fed what is written.
    """
    try:
        with open(part, "ab" if received else "wb") as out:
            for chunk in chunks:
                received += len(chunk)
                if limit is not None and received > limit:
                    raise UpdateError("mismatch")
                out.write(chunk)
                hasher.update(chunk)
                progress(received)
                if cancelled():
                    raise UpdateCancelled()
    except OSError as error:
        raise UpdateError("disk") from error
    finally:
        close = getattr(chunks, "close", None)
        if close is not None:
            close()
    return received


def download_installer(release, dest_dir, client, progress, cancelled):
    """Download and verify the installer into a freshly emptied `dest_dir`; returns its path, leaves no partial file."""
    if parse_version(release.version) is None:
        raise UpdateError("mismatch")
    dest = Path(dest_dir)
    name = installer_name(release.version)
    part, final = dest / (name + ".part"), dest / name
    _empty_folder(dest)
    try:
        expected = parse_checksum(client.get_bytes(release.checksum_url, CHECKSUM_LIMIT), name)
        if expected is None:
            raise UpdateError("mismatch")
        chunks, total = client.stream(release.installer_url)
        hasher = hashlib.sha256()
        write_chunks(part, chunks, lambda received: progress(received, total), cancelled, hasher)
        if hasher.hexdigest() != expected:
            raise UpdateError("mismatch")
        try:
            part.replace(final)
        except OSError as error:
            raise UpdateError("disk") from error
    except BaseException:
        _remove(part)
        _remove(final)
        raise
    return final


def installer_argv(path):
    return [str(path), *INSTALLER_FLAGS]


def hand_over(installer, release, current, settings_dir, launch):
    """Record what the next start should show, then start the installer; a failed start leaves no record."""
    folder = Path(settings_dir)
    pending = folder / PENDING_FILE
    try:
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write_json(pending, {"version": release.version, "from_version": current, "notes": release.notes})
    except OSError as error:
        _remove(pending)
        raise UpdateError("disk") from error
    try:
        launch(installer_argv(installer))
    except OSError as error:
        _remove(pending)
        raise UpdateError("launch") from error


def launch_detached(argv):
    """Start `argv` without waiting, so the installer outlives this process."""
    flags = (DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
    subprocess.Popen(argv, close_fds=True, creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _read_pending(path):
    """The pending file's fields when every one is valid, else None."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    version, source, notes = data.get("version"), data.get("from_version"), data.get("notes")
    if parse_version(version) is None or parse_version(source) is None or not isinstance(notes, str):
        return None
    return version, source, notes


def pending_outcome(settings_dir, running):
    """What the last update attempt came to, judged by the version now running; untrusted files are deleted."""
    path = Path(settings_dir) / PENDING_FILE
    if not path.exists():
        return None
    fields = _read_pending(path)
    if fields is not None:
        version, source, notes = fields
        if running == version:
            return Pending("updated", version, source, notes)
        if running == source:
            return Pending("unfinished", version, source, notes)
    _remove(path)
    return None


def finish_pending(settings_dir, download_dir):
    """Remove the pending file and the download folder; never raises."""
    _remove(Path(settings_dir) / PENDING_FILE)
    shutil.rmtree(download_dir, ignore_errors=True)


def hold_app_mutex(platform=sys.platform):
    """Create the named mutex the installer waits on and keep it for the process lifetime; None when unavailable."""
    if platform != "win32":
        return None
    try:
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        return kernel.CreateMutexW(None, False, MUTEX_NAME) or None
    except Exception:  # the mutex only helps the installer wait; the app runs without it
        return None
