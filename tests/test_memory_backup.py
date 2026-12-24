"""The safety copy of the campaign memory, and the pass hook it is made from."""
import builtins
import io
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pytest
from ai_pass_helpers import (FakeComplete, completion, make_env, memory_files, run_pass, session_rows, snapshot)
from memory_select_fakes import ent, write_store

NOW = datetime(2026, 12, 18, 21, 0, 0)
SESSION = "2026-12-18_1900"
NAME = f"2026-12-18_210000-{SESSION}"
FILES = {"entities/person-zoe.toml": 'name = "Zoë"\r\n'.encode(), "log/old.toml": b"x = 1\n",
         "pastes/old.md": b"pasted", "hooks.toml": b"", "audit/deep/er/audit.md": b"deep"}


def write_memory(campaign):
    for rel, data in FILES.items():
        path = campaign / "memory" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def files_under(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def final_folders(campaign):
    backups = campaign / "memory_backups"
    if not backups.is_dir():
        return []
    return [p.name for p in backups.iterdir() if re.fullmatch(re.escape(NAME) + r"[-_.]?\d*", p.name)]


def test_a_backup_is_a_full_dated_copy_a_taken_name_gets_another_and_no_memory_makes_nothing(tmp_path):
    from core.memory_backup import back_up_memory
    bare = tmp_path / "Bare"
    bare.mkdir()
    assert back_up_memory(bare, SESSION, NOW) is None
    assert snapshot(bare) == {}

    campaign = tmp_path / "Camp"
    write_memory(campaign)
    first = back_up_memory(campaign, SESSION, NOW)
    (campaign / "memory" / "hooks.toml").write_bytes(b"changed")
    second = back_up_memory(campaign, SESSION, NOW)

    assert first == campaign / "memory_backups" / NAME
    assert second.parent == first.parent and second != first and second.name.startswith(NAME)
    assert files_under(first) == FILES
    assert files_under(second) == {**FILES, "hooks.toml": b"changed"}
    assert sorted(p.name for p in first.parent.iterdir()) == sorted([first.name, second.name])


def fail_reading(monkeypatch, source, watch):
    """Makes reading `source` fail, however it is copied; `watch()` runs at every read under its memory folder."""
    memory = source.parents[1]

    def check(path):
        if not isinstance(path, (str, os.PathLike)):
            return
        path = Path(os.fsdecode(path))
        if memory not in path.parents:
            return
        watch()
        if path == source:
            raise OSError(5, "the disk could not be read")

    real_open = io.open

    def opening(file, mode="r", *args, **kwargs):
        if not set(mode) & set("wxa"):
            check(file)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opening)
    monkeypatch.setattr(io, "open", opening)
    if sys.platform == "win32":
        import _winapi
        if hasattr(_winapi, "CopyFile2"):
            real_copy = _winapi.CopyFile2

            def copying(src, dst, *args, **kwargs):
                check(src)
                return real_copy(src, dst, *args, **kwargs)

            monkeypatch.setattr(_winapi, "CopyFile2", copying)
    else:
        real_copyfile = shutil.copyfile

        def copyfile(src, dst, *args, **kwargs):
            check(src)
            return real_copyfile(src, dst, *args, **kwargs)

        monkeypatch.setattr(shutil, "copyfile", copyfile)


def test_a_copy_that_fails_partway_raises_and_never_leaves_a_folder_under_a_final_name(tmp_path, monkeypatch):
    from core.memory_backup import back_up_memory
    campaign = tmp_path / "Camp"
    write_memory(campaign)
    seen_while_copying = []
    fail_reading(monkeypatch, campaign / "memory" / "log" / "old.toml",
                 lambda: seen_while_copying.extend(final_folders(campaign)))

    with pytest.raises(OSError):
        back_up_memory(campaign, SESSION, NOW)

    assert seen_while_copying == []
    assert final_folders(campaign) == []
    assert (campaign / "memory" / "log" / "old.toml").exists()


class Boom(OSError):
    pass


@pytest.mark.parametrize("how", ["full", "cancelled", "engine-failed", "nothing-usable", "already-saved",
                                 "hook-raises"])
def test_the_hook_runs_once_after_the_last_part_and_before_memory_changes_and_only_when_saving(tmp_path, how):
    from core.ai_engine import EngineError
    env = make_env(tmp_path, session_rows()[:120])
    write_store(env.campaign, (ent("person-old", "Old Tom"),))
    replies, over = {}, {}
    if how == "engine-failed":
        replies = {2: EngineError("server")}
    if how == "nothing-usable":
        replies = {n: completion("not json", n) for n in (1, 2)}
    if how == "cancelled":
        over["should_cancel"] = lambda: (env.ai_dir / "chunk-001.json").exists()
    if how == "already-saved":
        run_pass(env, FakeComplete())
    before = memory_files(env)
    model = FakeComplete(replies)
    calls = []

    def hook():
        calls.append((model.indices[:], memory_files(env)))
        if how == "hook-raises":
            raise Boom("no room")

    if how == "hook-raises":
        with pytest.raises(Boom):
            run_pass(env, model, before_ingest=hook)
        assert memory_files(env) == before
        rerun = FakeComplete()
        assert run_pass(env, rerun).outcome == "done"
        assert rerun.indices == []
    else:
        run_pass(env, model, before_ingest=hook, **over)

    saving = how in ("full", "hook-raises")
    assert calls == ([([1, 2], before)] if saving else [])
    if how == "full":
        assert memory_files(env) != before
