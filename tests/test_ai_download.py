"""Fetching the engine and the model: order, resume, verification, free space and safe unpacking."""
from pathlib import Path

import pytest
from local_ai_fakes import (CHUNK, CPU_ENGINE, CUDART, ENGINE, LARGE, LOTS, MARKER, MEMBERS, MODEL, SERVER,
                            SPARE, UNPACKED, Files, RangeClient, blob, engine_dir, fetch, model_path, on_write,
                            option, part_path, write_part, zip_bytes)


def parts(root):
    return sorted(path.name for path in Path(root).rglob("*.part"))


def markers(root):
    return list(Path(root).rglob(MARKER))


def engine_only(root, files):
    fetch(root, "small_gpu", files)
    model_path(root).unlink()


def refused(root, files, client, kind, **kwargs):
    from core.update_check import UpdateError
    with pytest.raises(UpdateError) as caught:
        fetch(root, "small_gpu", files, client, **kwargs)
    assert caught.value.kind == kind


@pytest.mark.parametrize("kind, device, zips, model_name", [
    ("small_gpu", "cuda", (ENGINE, CUDART), MODEL),
    ("large_gpu", "cuda", (ENGINE, CUDART), LARGE),
    ("small_cpu", "cpu", (CPU_ENGINE,), MODEL),
])
def test_a_fresh_run_fetches_each_zip_then_the_model_and_ends_ready(tmp_path, kind, device, zips, model_name):
    from core.ai_files import ready_paths
    root, files = tmp_path / "ai", Files()
    client, seen = RangeClient(files), []

    result = fetch(root, kind, files, client, progress=lambda *call: seen.append(call))

    assert client.requests == [(name, 0) for name in (*zips, model_name)]
    assert result == ready_paths(root, option(kind), catalogue=files.catalogue) == (
        engine_dir(root, device) / SERVER, model_path(root, model_name))
    for name in zips:
        for member, data in MEMBERS[name]:
            assert (engine_dir(root, device) / member).read_bytes() == data, member
    marker = (engine_dir(root, device) / MARKER).read_text(encoding="utf-8")
    assert marker.splitlines() == [files.sha(name) for name in zips]
    assert model_path(root, model_name).read_bytes() == files.data[model_name]
    assert parts(root) == []
    total = files.size(*zips, model_name)
    assert {call[2] for call in seen} == {total}
    received = [call[1] for call in seen]
    assert received == sorted(received) and received[-1] == total
    assert {call[0] for call in seen} == {"downloading", "unpacking"}
    assert seen[0][0] == "downloading"


@pytest.mark.parametrize("ready", ["model", "engine", "everything", "the-other-model"])
def test_whatever_is_already_ready_is_not_fetched_again(tmp_path, ready):
    from core.ai_files import ready_paths
    root, files = tmp_path / "ai", Files()
    first = fetch(root, "small_gpu", files)
    if ready == "model":
        (engine_dir(root, "cuda") / MARKER).unlink()
    elif ready == "engine":
        model_path(root).unlink()
    kind = "large_gpu" if ready == "the-other-model" else "small_gpu"
    client, asked = RangeClient(files), []

    result = fetch(root, kind, files, client, free_bytes=lambda folder: asked.append(folder) or LOTS)

    wanted = {"model": [(ENGINE, 0), (CUDART, 0)], "engine": [(MODEL, 0)], "everything": [],
              "the-other-model": [(LARGE, 0)]}[ready]
    assert client.requests == wanted
    if ready == "the-other-model":
        assert result == (first[0], model_path(root, LARGE))
        assert ready_paths(root, option("small_gpu"), catalogue=files.catalogue) == first
    else:
        assert result == first
    if ready == "everything":
        assert asked == []


def test_a_cancelled_model_download_keeps_its_bytes_and_the_next_run_asks_only_for_the_rest(tmp_path):
    from core.ai_files import space_needed
    from core.update_install import UpdateCancelled
    root, files = tmp_path / "ai", Files()
    kept = files.size(ENGINE, CUDART) + 2 * CHUNK
    stop, seen = [], []

    def progress(stage, received, total):
        if received >= kept:
            stop.append(True)

    with pytest.raises(UpdateCancelled):
        fetch(root, "small_gpu", files, progress=progress, cancelled=lambda: bool(stop))

    assert part_path(root, files, MODEL).read_bytes() == files.data[MODEL][:2 * CHUNK]
    assert space_needed(root, option("small_gpu"), catalogue=files.catalogue) == files.size(MODEL) - 2 * CHUNK + SPARE

    client = RangeClient(files)
    _, model = fetch(root, "small_gpu", files, client, progress=lambda *call: seen.append(call))

    assert client.requests == [(MODEL, 2 * CHUNK)]
    assert model.read_bytes() == files.data[MODEL]
    assert {call[2] for call in seen} == {files.size(MODEL)}
    assert seen[0][1] >= 2 * CHUNK and seen[-1][1] == files.size(MODEL)


@pytest.mark.parametrize("case, held, restart, asked", [
    ("server-restarts", lambda data: data[:3000], True, [(MODEL, 3000)]),
    ("partial-is-complete", lambda data: data, False, []),
    ("partial-is-over-long", lambda data: data + b"extra", False, [(MODEL, 0)]),
])
def test_a_partial_model_that_cannot_simply_be_appended_to_still_gives_the_exact_file(
        tmp_path, case, held, restart, asked):
    root, files = tmp_path / "ai", Files()
    engine_only(root, files)
    write_part(root, files, MODEL, held(files.data[MODEL]))
    client = RangeClient(files, restart=restart)

    _, model = fetch(root, "small_gpu", files, client)

    assert client.requests == asked
    assert model.read_bytes() == files.data[MODEL]
    assert parts(root) == []


def test_a_cancel_while_the_partial_is_being_hashed_leaves_it_untouched(tmp_path):
    from core.update_install import UpdateCancelled
    # several hashing blocks long for any block size up to 1 MiB
    root, files = tmp_path / "ai", Files(model=blob(7, 6 * 1024 * 1024))
    engine_only(root, files)
    held = files.data[MODEL][:5 * 1024 * 1024]
    part = write_part(root, files, MODEL, held)
    client, checks = RangeClient(files), []

    with pytest.raises(UpdateCancelled):
        fetch(root, "small_gpu", files, client, cancelled=lambda: checks.append(1) or len(checks) > 1)

    assert client.requests == []
    assert part.read_bytes() == held


@pytest.mark.parametrize("how", ["raises-offline", "just-ends"])
def test_a_stream_that_stops_early_is_offline_and_keeps_the_partial(tmp_path, how):
    from core.update_check import UpdateError
    root, files = tmp_path / "ai", Files()
    client = RangeClient(files)
    client.cut[MODEL] = UpdateError("offline") if how == "raises-offline" else None

    refused(root, files, client, "offline")

    assert part_path(root, files, MODEL).read_bytes() == files.data[MODEL][:CHUNK]
    assert not model_path(root).exists()


@pytest.mark.parametrize("damage", ["wrong-bytes", "corrupt-partial", "stream-too-long"])
def test_a_damaged_download_is_deleted_and_the_next_run_starts_it_again(tmp_path, damage):
    root, files = tmp_path / "ai", Files()
    engine_only(root, files)
    good = files.data[MODEL]
    client = RangeClient(files)
    if damage == "wrong-bytes":
        client.bodies[MODEL] = blob(8, len(good))
    elif damage == "corrupt-partial":
        write_part(root, files, MODEL, bytes([good[0] ^ 1]) + good[1:2048])
    else:
        client.bodies[MODEL] = good + b"x" * (50 * CHUNK)

    refused(root, files, client, "mismatch")

    if damage == "stream-too-long":
        assert client.handed <= len(good) + CHUNK
    assert parts(root) == []
    assert list((root / "models").glob("*")) == []
    again = RangeClient(files)
    fetch(root, "small_gpu", files, again)
    assert again.requests == [(MODEL, 0)]


@pytest.mark.parametrize("free", ["one-byte-short", "exactly-enough", "unreadable"])
def test_too_little_free_space_is_refused_before_any_request(tmp_path, free):
    root, files = tmp_path / "ai", Files()
    needed = files.size(ENGINE, CUDART, MODEL) + UNPACKED["cuda"] + SPARE
    client, asked = RangeClient(files), []

    def free_bytes(folder):
        asked.append(Path(folder))
        if free == "unreadable":
            raise OSError("cannot read the disk")
        return needed if free == "exactly-enough" else needed - 1

    if free == "one-byte-short":
        refused(root, files, client, "space", free_bytes=free_bytes)
        assert client.requests == []
    else:
        fetch(root, "small_gpu", files, client, free_bytes=free_bytes)
        assert model_path(root).read_bytes() == files.data[MODEL]
    assert asked == [root]


def evil_cudart(name):
    return zip_bytes(*MEMBERS[CUDART], (name, b"evil"))


@pytest.mark.parametrize("replaced", [
    pytest.param(dict(cudart=evil_cudart("../evil.dll")), id="dot-dot-slash"),
    pytest.param(dict(cudart=evil_cudart("..\\evil.dll")), id="dot-dot-backslash"),
    pytest.param(dict(cudart=evil_cudart("/evil.dll")), id="absolute"),
    pytest.param(dict(cudart=evil_cudart("C:\\evil.dll")), id="drive-absolute"),
    pytest.param(dict(cudart=evil_cudart("C:evil.dll")), id="drive-relative"),
    pytest.param(dict(cudart=b"this is not a zip file" * 20), id="not-a-zip"),
    pytest.param(dict(engine=zip_bytes(("ggml-cuda.dll", b"dll"))), id="no-server-program"),
])
def test_an_unsafe_or_unusable_engine_zip_is_refused_and_deleted(tmp_path, replaced):
    from core.ai_files import ready_paths
    root, files = tmp_path / "ai", Files(**replaced)
    unsafe_name = b"evil" in files.data[CUDART]

    refused(root, files, RangeClient(files), "mismatch")

    assert markers(root) == []
    assert parts(root) == []
    assert ready_paths(root, option("small_gpu"), catalogue=files.catalogue) is None
    if unsafe_name:
        assert [p for p in tmp_path.rglob("*") if p.is_file() and root / "download" not in p.parents] == []


@pytest.mark.parametrize("stop", ["cancel", "disk-error"])
def test_an_unfinished_unpack_is_not_ready_and_the_next_run_redoes_it_without_downloading(
        tmp_path, monkeypatch, stop):
    from core.ai_files import ready_paths, space_needed
    from core.update_install import UpdateCancelled
    root, files = tmp_path / "ai", Files()
    flags = []

    if stop == "cancel":
        def progress(stage, received, total):
            if stage == "unpacking":
                flags.append(True)

        with pytest.raises(UpdateCancelled):
            fetch(root, "small_gpu", files, progress=progress, cancelled=lambda: bool(flags))
    else:
        def full_disk():
            flags.append(True)
            raise OSError(28, "No space left on device")

        on_write(monkeypatch, "ggml", full_disk)
        refused(root, files, RangeClient(files), "disk")
        monkeypatch.undo()

    assert flags
    assert markers(root) == []
    needed = files.size(MODEL) + UNPACKED["cuda"] + SPARE
    assert space_needed(root, option("small_gpu"), catalogue=files.catalogue) == needed
    for name in (ENGINE, CUDART):
        assert part_path(root, files, name).read_bytes() == files.data[name], name

    stray = engine_dir(root, "cuda") / "stray.dll"
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_bytes(b"left over")
    client = RangeClient(files)

    result = fetch(root, "small_gpu", files, client)

    assert client.requests == [(MODEL, 0)]
    assert not stray.exists()
    assert result == ready_paths(root, option("small_gpu"), catalogue=files.catalogue) is not None


def test_a_root_that_is_a_file_is_a_disk_error_with_no_request(tmp_path):
    root, files = tmp_path / "ai", Files()
    root.write_bytes(b"in the way")
    client = RangeClient(files)

    refused(root, files, client, "disk")

    assert client.requests == []
