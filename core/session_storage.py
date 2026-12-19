"""Measure a session's disk use and reclaim its raw recorded audio (merge into one file per track, or delete)."""
import json
import os
import re
import stat
from collections import namedtuple
from pathlib import Path

import numpy as np

from core.fileio import atomic_write_json
from core.session import MANIFEST, SESSIONS_DIR, TARGET_SR, TRACKS

CHUNK_NAME = re.compile(r"chunk_\d+\.flac(\.part)?")
MERGED_NAMES = frozenset(f"{t}.flac{suffix}" for t in TRACKS for suffix in ("", ".part"))
WORK_CACHES = ("mic_segments.json", "table_words.json", "diarization.json", "embeddings.npy")
MESSAGES = {
    "not_processed": ("This session hasn't been fully processed yet, so its recording can't be changed. "
                      "Process the session first, then try again."),
    "manifest_unreadable": ("This session's manifest.json can't be read. Restore it from a backup, "
                            "then try again."),
    "audio_unreadable": ("A recorded audio file in this session is missing or damaged, so nothing was "
                         "changed. Check the session's mic and table folders."),
    "no_audio": "This session's recording was already deleted, so there is nothing to merge.",
    "write_failed": ("Couldn't write the merged recording, so nothing was changed. Free up disk space, "
                     "then try again."),
    "remove_failed": ("Some recording files couldn't be removed. Close any program using them, "
                      "then run this again to finish."),
    "bundle_failed": ("Couldn't write the share file. Free up disk space or pick another folder, "
                      "then try again."),
}


class StorageError(Exception):
    def __init__(self, kind, message=None):
        super().__init__(message or MESSAGES[kind])
        self.kind = kind


class StorageSize(namedtuple("StorageSize", "chunks merged other")):
    __slots__ = ()

    @property
    def total(self):
        return sum(self)


def is_regular(path):
    """True for a real file, not a symlink and not a folder."""
    try:
        return stat.S_ISREG(Path(path).lstat().st_mode)
    except OSError:
        return False


def listed_chunk(session, track, entry):
    """The file a manifest entry points at, if it is a real file directly inside the session's own track folder."""
    try:
        parts = Path(entry["file"]).parts
    except (KeyError, TypeError):
        return None
    if len(parts) != 2 or parts[0] != track or parts[1] in (".", ".."):
        return None
    folder, path = session / track, session / track / parts[1]
    if folder.is_symlink() or not folder.is_dir() or not is_regular(path):
        return None
    return path


def _files(folder):
    """Every real file under `folder` with its size; symlinks are neither followed nor listed."""
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                yield from _files(entry.path)
            elif entry.is_file(follow_symlinks=False):
                yield Path(entry.path), entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue


def _kind(session, path):
    if path.parent == session and path.name in MERGED_NAMES:
        return "merged"
    if path.parent.parent == session and path.parent.name in TRACKS and CHUNK_NAME.fullmatch(path.name):
        return "chunks"
    return "other"


def session_size(session_dir):
    """Bytes in a session folder, split into recorded chunks, merged track files and everything else."""
    session = Path(session_dir)
    sums = {"chunks": 0, "merged": 0, "other": 0}
    for path, size in _files(session):
        sums[_kind(session, path)] += size
    return StorageSize(**sums)


def campaign_size(campaign_dir):
    """Sum of every session's size; any other file in the campaign folder counts as other."""
    campaign = Path(campaign_dir)
    total = StorageSize(0, 0, 0)
    other = 0
    try:
        top = list(os.scandir(campaign))
    except OSError:
        return total
    for entry in top:
        if entry.is_symlink():
            continue
        if entry.name == SESSIONS_DIR and entry.is_dir(follow_symlinks=False):
            for session in os.scandir(entry.path):
                if session.is_symlink():
                    continue
                if session.is_dir(follow_symlinks=False):
                    total = StorageSize(*(a + b for a, b in zip(total, session_size(session.path))))
                else:
                    other += _size_of(session)
        elif entry.is_dir(follow_symlinks=False):
            other += sum(size for _, size in _files(entry.path))
        else:
            other += _size_of(entry)
    return StorageSize(total.chunks, total.merged, total.other + other)


def _size_of(entry):
    try:
        return entry.stat(follow_symlinks=False).st_size if entry.is_file(follow_symlinks=False) else 0
    except OSError:
        return 0


class _SoundfileAudio:
    """The default audio seam: soundfile loads only when this is built."""

    def __init__(self):
        import soundfile
        self._sf = soundfile

    def read_chunk(self, path):
        data, rate = self._sf.read(str(path), dtype="int16", always_2d=True)
        channels = data.shape[1]
        return (data[:, 0] if channels == 1 else data), rate, channels

    def open_writer(self, path):
        return self._sf.SoundFile(str(path), "w", TARGET_SR, 1, format="FLAC", subtype="PCM_16")

    def frame_count(self, path):
        return self._sf.info(str(path)).frames


def read_manifest(session):
    """The raw manifest dict and its `raw_audio` state; raises manifest_unreadable if either is bad."""
    try:
        data = json.loads((session / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise StorageError("manifest_unreadable") from e
    if not isinstance(data, dict) or data.get("raw_audio", "chunks") not in ("chunks", "merged", "deleted"):
        raise StorageError("manifest_unreadable")
    return data, data.get("raw_audio", "chunks")


def _check_processed(session, manifest):
    epoch = manifest.get("session_start_epoch")
    if (isinstance(epoch, bool) or not isinstance(epoch, (int, float)) or manifest.get("ended") is not True
            or not all(is_regular(session / rel) for rel in
                       ("transcript.md", "for_ai.md", *(f"work/{n}" for n in WORK_CACHES)))):
        raise StorageError("not_processed")


def reclaim_raw_audio(session_dir, mode, *, audio=None):
    """Merge a processed session's chunks into one lossless file per track, or delete its audio; returns bytes freed."""
    if mode not in ("merge", "delete"):
        raise ValueError(f"mode must be 'merge' or 'delete', not {mode!r}")
    session = Path(session_dir)
    manifest, state = read_manifest(session)
    _check_processed(session, manifest)
    if mode == "merge" and state == "deleted":
        raise StorageError("no_audio")
    before = session_size(session).total
    if mode == "merge":
        if state == "chunks":
            _merge(session, manifest, audio or _SoundfileAudio())
        _remove(session, merged_too=False)
    else:
        if state != "deleted":
            chunks = dict(manifest.get("chunks") if isinstance(manifest.get("chunks"), dict) else {})
            chunks.update({t: [] for t in TRACKS})
            _save(session, {**manifest, "chunks": chunks, "raw_audio": "deleted"})
        _remove(session, merged_too=True)
    return before - session_size(session).total


def _save(session, data):
    try:
        atomic_write_json(session / MANIFEST, data)
    except OSError as e:
        raise StorageError("write_failed") from e


def _remove(session, merged_too):
    """Remove chunk-class files (and merged-class ones when asked); a failure does not stop the rest."""
    failures = []
    for path, _ in list(_files(session)):
        kind = _kind(session, path)
        if kind == "chunks" or (kind == "merged" and (merged_too or path.name.endswith(".part"))):
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                failures.append(e)
    for track in TRACKS:
        folder = session / track
        if not folder.is_symlink():
            try:
                folder.rmdir()
            except OSError:
                pass
    if failures:
        raise StorageError("remove_failed") from failures[0]


def _plan(session, manifest):
    """(per-track [(start_sample, entry, path)], total samples, block size) or an error; touches nothing."""
    try:
        chunks = manifest["chunks"]
        every = [c for t in TRACKS for c in chunks[t]]
        total = int(max(c["start"] + c["duration"] for c in every) * TARGET_SR) + 1 if every else 0
        block = max(1, int(float(manifest.get("chunk_seconds", 60)) * TARGET_SR))
        tracks = {t: sorted(((int(round(c["start"] * TARGET_SR)), int(c["index"]), c) for c in chunks[t]),
                            key=lambda item: item[0]) for t in TRACKS}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise StorageError("manifest_unreadable") from e
    plan = {}
    for track, items in tracks.items():
        plan[track] = []
        for start, index, entry in items:
            path = listed_chunk(session, track, entry)
            if path is None or start < 0:
                raise StorageError("audio_unreadable")
            plan[track].append((start, index, path))
    return plan, total, block


def _merge(session, manifest, audio):
    plan, total, block = _plan(session, manifest)
    created = []
    try:
        merged = {}
        for track, items in plan.items():
            if items:
                _write_track(session, track, items, total, block, audio, created)
                entry = {"index": max(i for _, i, _ in items), "file": f"{track}.flac", "start": 0.0,
                         "duration": round(total / TARGET_SR, 3)}
            merged[track] = [entry] if items else []
        _save(session, {**manifest, "chunks": {**manifest["chunks"], **merged}, "raw_audio": "merged"})
    except Exception:
        for path in created:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _write_track(session, track, items, total, block, audio, created):
    part, final = session / f"{track}.flac.part", session / f"{track}.flac"
    try:
        part.unlink(missing_ok=True)
        created.append(part)
        position = 0
        with audio.open_writer(part) as writer:
            for n, (start, _, path) in enumerate(items):
                try:
                    data, rate, channels = audio.read_chunk(path)
                except Exception as e:
                    raise StorageError("audio_unreadable") from e
                if rate != TARGET_SR or channels != 1:
                    raise StorageError("audio_unreadable")
                limit = items[n + 1][0] if n + 1 < len(items) else total
                data = data[:max(0, min(len(data), limit - start, total - start))]
                _silence(writer, start - position, block)
                for i in range(0, len(data), block):
                    writer.write(data[i:i + block])
                position = start + len(data)
            _silence(writer, total - position, block)
        with open(part, "r+b") as handle:
            os.fsync(handle.fileno())
        if audio.frame_count(part) != total:
            raise StorageError("write_failed")
        os.replace(part, final)
        created.append(final)
    except StorageError:
        raise
    except Exception as e:
        raise StorageError("write_failed") from e


def _silence(writer, count, block):
    zeros = np.zeros(min(max(count, 0), block), np.int16)
    while count > 0:
        step = min(count, block)
        writer.write(zeros[:step])
        count -= step
