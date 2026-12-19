"""Session folders, a fake audio seam and tree helpers shared by the lean-sessions tests."""
import errno
import json
import os
import pathlib
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np

SR = 16000
NAME = "2026-11-01_1900"
WORK_FILES = ("mic_segments.json", "table_words.json", "diarization.json", "embeddings.npy")
CHUNK_NAME = re.compile(r"chunk_\d+\.flac(\.part)?$")
MODES = ("merge", "delete")


def write_sized(path, size, fill=b"x"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(fill * size)
    return size


def samples_for(seed, n=SR):
    data = np.random.default_rng(seed).integers(-32768, 32768, n, dtype=np.int16)
    data[:3] = (30000, -32768, 32767)
    return data


def raw_writer(path, samples):
    Path(path).write_bytes(np.asarray(samples, "<i2").tobytes())


def flac_writer(path, samples, rate=SR):
    import soundfile
    soundfile.write(str(path), np.asarray(samples, np.int16), rate, format="FLAC", subtype="PCM_16")


def chunk_entry(track, index, start, samples):
    return {"index": index, "file": f"{track}/chunk_{index:05d}.flac", "start": start,
            "duration": round(len(samples) / SR, 3)}


def default_spec():
    """Two runs with a 2 s resume gap; the table track's first chunk starts late, at 0.5 s."""
    return {"mic": [(0, 0.0, samples_for(1)), (1, 1.0, samples_for(2)), (4, 4.0, samples_for(3))],
            "table": [(0, 0.5, samples_for(4)), (4, 4.0, samples_for(5))]}


def build_session(root, spec=None, *, writer=raw_writer, ended=True, name=NAME, chunk_seconds=1,
                  extra=None):
    """A processed, ended session with chunk files; `root` is the campaign folder."""
    root = Path(root)
    session = root / "sessions" / name
    session.mkdir(parents=True)
    spec = default_spec() if spec is None else spec
    chunks = {}
    for track in ("mic", "table"):
        chunks[track] = []
        for index, start, samples in spec.get(track, []):
            entry = chunk_entry(track, index, start, samples)
            (session / track).mkdir(exist_ok=True)
            writer(session / entry["file"], samples)
            chunks[track].append(entry)
    manifest = {"session_start_epoch": 1760000000.0, "chunk_seconds": chunk_seconds, "sample_rate": SR,
                "runs": [{"start_offset": 0.0, "started": "2026-11-01T19:00:00"},
                         {"start_offset": 4.0, "started": "2026-11-01T19:30:00"}],
                "chunks": chunks, "future_key": {"keep": [1, 2]}}
    if ended is not None:
        manifest["ended"] = ended
    manifest.update(extra or {})
    (session / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel, text in (("transcript.md", "# Transcript\n"), ("for_ai.md", "hand-off\n"),
                      ("session_notes.md", "Typed notes.\n"), ("speakers.json", "{}"),
                      ("transcript.json", "[]"), ("work/mic_segments.json", "[]"),
                      ("work/table_words.json", "[]"), ("work/diarization.json", "{}")):
        (session / rel).parent.mkdir(exist_ok=True)
        (session / rel).write_text(text, encoding="utf-8")
    np.save(session / "work" / "embeddings.npy", np.zeros((1, 3), np.float32))
    write_sized(session / "speakers" / "SPEAKER_00.flac", 211)
    write_sized(session / "clips" / "x.wav", 223)
    return SimpleNamespace(root=root, session=session, manifest=manifest)


def read_manifest(session):
    return json.loads((Path(session) / "manifest.json").read_text(encoding="utf-8"))


def rewrite_manifest(session, change):
    data = read_manifest(session)
    change(data)
    (Path(session) / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


def snapshot(root):
    """Every file's bytes, every symlink's target and every folder, without following links."""
    out = {}
    for here, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(here) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                out[rel] = ("link", os.readlink(path))
            elif path.is_dir():
                out[rel] = "dir"
            else:
                out[rel] = path.read_bytes()
    return out


def tree_bytes(root):
    return sum(p.stat().st_size for p in Path(root).rglob("*") if p.is_file() and not p.is_symlink())


def chunk_files(session):
    session = Path(session)
    return sorted(p for t in ("mic", "table") if (session / t).is_dir()
                  for p in (session / t).iterdir() if CHUNK_NAME.match(p.name))


def symlink_or_skip(link, target, directory=False):
    import pytest
    try:
        os.symlink(target, link, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks cannot be created here")


def directory_link_or_skip(link, target):
    """A directory link; on Windows without symlink rights, an NTFS junction instead."""
    import pytest
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        return
    pytest.skip("symlinks cannot be created here")


def hook_removals(monkeypatch, hook):
    """Calls hook(Path) before any file removal; the hook may raise to fail that removal."""
    real_remove, real_unlink, real_path_unlink = os.remove, os.unlink, pathlib.Path.unlink

    def remove(path, *args, **kwargs):
        if isinstance(path, (str, bytes, os.PathLike)):
            hook(Path(os.fsdecode(path)))
        return real_remove(path, *args, **kwargs)

    def unlink(path, *args, **kwargs):
        if isinstance(path, (str, bytes, os.PathLike)):
            hook(Path(os.fsdecode(path)))
        return real_unlink(path, *args, **kwargs)

    def path_unlink(self, *args, **kwargs):
        hook(Path(self))
        return real_path_unlink(self, *args, **kwargs)
    monkeypatch.setattr(os, "remove", remove)
    monkeypatch.setattr(os, "unlink", unlink)
    monkeypatch.setattr(pathlib.Path, "unlink", path_unlink)


class FakeWriter:
    def __init__(self, audio, path):
        self.audio, self.path = audio, Path(path)
        self.file = open(path, "wb")
        self.blocks = audio.blocks.setdefault(self.path.name, [])

    def write(self, block):
        failure = self.audio.fail_write
        if failure and self.path.name.startswith(failure):
            raise OSError(errno.ENOSPC, "No space left on device")
        self.blocks.append(len(block))
        self.file.write(np.asarray(block, "<i2").tobytes())

    def close(self):
        self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeAudio:
    """The `audio=` seam of reclaim_raw_audio, backed by raw little-endian int16 files.

    read_chunk(path) -> (int16 samples, rate, channels); open_writer(path) -> writer with
    write(block) and close(); frame_count(path) -> int. `short` maps a track to frames to understate.
    """

    def __init__(self, *, fail_write=None, fail_read=None, short=None):
        self.fail_write, self.fail_read, self.short = fail_write, fail_read, short or {}
        self.blocks = {}
        self.opened = []
        self.reads = []

    def read_chunk(self, path):
        path = Path(path)
        self.reads.append(path)
        if self.fail_read and self.fail_read in path.as_posix():
            raise OSError(errno.EIO, "read failed")
        return np.frombuffer(path.read_bytes(), "<i2"), SR, 1

    def open_writer(self, path):
        self.opened.append(Path(path))
        return FakeWriter(self, path)

    def frame_count(self, path):
        path = Path(path)
        return path.stat().st_size // 2 - self.short.get(path.name.split(".")[0], 0)
