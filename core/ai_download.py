"""Fetching the local AI: resume, verify against the pinned hashes, unpack the engine, place the model."""
import contextlib
import hashlib
import shutil
import zipfile
import zlib
from pathlib import Path, PureWindowsPath

from core.ai_files import (MARKER_NAME, PINNED, SERVER_NAME, engine_folder, engine_ready, held_bytes, model_file,
                           model_ready, part_file, pending_downloads, ready_paths, space_needed)
from core.fileio import atomic_write_text
from core.update_check import UpdateError
from core.update_install import UpdateCancelled, write_chunks

BLOCK = 1024 * 1024


def fetch_local_ai(root, option, client, progress, cancelled, free_bytes, catalogue=PINNED):
    """Download whatever `option` still lacks and return (llama-server, model file).

    `progress(stage, received, total)` counts bytes over every file this run needs. Raises UpdateError
    (offline, server, mismatch, space or disk) or UpdateCancelled; partial downloads are kept for the next
    run unless they failed their check.
    """
    root = Path(root)
    ready = ready_paths(root, option, catalogue)
    if ready is not None:
        return ready
    _check_space(root, option, free_bytes, catalogue)
    run = _Run(root, client, progress, cancelled, pending_downloads(root, option, catalogue))
    try:
        if not engine_ready(root, option.device, catalogue):
            _fetch_engine(run, engine_folder(root, option.device, catalogue), catalogue.engines[option.device])
        item = catalogue.models[option.model_class]
        if not model_ready(root, item):
            part = run.fetch(item)
            target = model_file(root, item)
            target.parent.mkdir(parents=True, exist_ok=True)
            part.replace(target)
    except OSError as error:
        raise UpdateError("disk") from error
    return ready_paths(root, option, catalogue)


def _check_space(root, option, free_bytes, catalogue):
    needed = space_needed(root, option, catalogue)
    try:
        free = free_bytes(root)
    except OSError:
        return  # unknown free space: a full disk still ends in a plain error
    if free < needed:
        raise UpdateError("space")


def _stop_if(cancelled):
    if cancelled():
        raise UpdateCancelled()


def _discard(path):
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


class _Run:
    def __init__(self, root, client, progress, cancelled, items):
        self.root = root
        self.client = client
        self.progress = progress
        self.cancelled = cancelled
        self.counts = {item.name: held_bytes(root, item) for item in items}
        self.total = sum(item.size for item in items)

    def report(self, stage):
        self.progress(stage, sum(self.counts.values()), self.total)

    def fetch(self, item):
        """The verified partial file holding all of `item`."""
        _stop_if(self.cancelled)
        part = part_file(self.root, item)
        part.parent.mkdir(parents=True, exist_ok=True)
        held = held_bytes(self.root, item)
        hasher = self._hash(part) if held else hashlib.sha256()
        if held < item.size:
            held, hasher = self._download(item, part, held, hasher)
        if hasher.hexdigest() != item.sha256:
            _discard(part)
            raise UpdateError("mismatch")
        return part

    def _hash(self, part):
        hasher = hashlib.sha256()
        with open(part, "rb") as source:
            while block := source.read(BLOCK):
                hasher.update(block)
                _stop_if(self.cancelled)
        return hasher

    def _download(self, item, part, held, hasher):
        self.report("downloading")
        chunks, start = self.client.stream_from(item.url, held)
        if not start:
            hasher = hashlib.sha256()

        def received(count):
            self.counts[item.name] = count
            self.report("downloading")

        try:
            held = write_chunks(part, chunks, received, self.cancelled, hasher, start, item.size)
        except UpdateError as error:
            if error.kind == "mismatch":
                _discard(part)
            raise
        if held < item.size:
            raise UpdateError("offline")  # a dropped connection ends a read without an error
        return held, hasher


def _fetch_engine(run, folder, zips):
    parts = [run.fetch(item) for item in zips]
    run.report("unpacking")
    _stop_if(run.cancelled)
    try:
        _unpack(run, folder, parts)
    except UpdateError:
        for part in parts:
            _discard(part)
        raise
    atomic_write_text(folder / MARKER_NAME, "".join(item.sha256 + "\n" for item in zips))
    for part in parts:
        _discard(part)


def _unsafe(name):
    path = PureWindowsPath(name)
    return bool(path.drive or path.root) or ".." in path.parts


def _unpack(run, folder, parts):
    """Unpack every zip into an emptied `folder`; all member names are checked before anything is written."""
    try:
        for part in parts:
            with zipfile.ZipFile(part) as archive:
                if any(_unsafe(name) for name in archive.namelist()):
                    raise UpdateError("mismatch")
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        for part in parts:
            with zipfile.ZipFile(part) as archive:
                for member in archive.infolist():
                    _stop_if(run.cancelled)
                    _extract(run, archive, member, folder / member.filename)
    except (zipfile.BadZipFile, zlib.error) as error:
        raise UpdateError("mismatch") from error
    if not (folder / SERVER_NAME).is_file():
        raise UpdateError("mismatch")


def _extract(run, archive, member, target):
    if member.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member) as source, open(target, "wb") as out:
        while block := source.read(BLOCK):
            out.write(block)
            _stop_if(run.cancelled)
