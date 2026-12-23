"""Where the local AI files live, what counts as ready, and how much is left to fetch."""
import re
import shutil

import pytest
from local_ai_fakes import (BUILD, CUDART, ENGINE, LARGE, MARKER, MODEL, SERVER, SPARE, UNPACKED, Files,
                            engine_dir, fetch, model_path, option, part_path, write_part)
from test_ai_runner import PORT, Rig


@pytest.mark.parametrize("local_app_data", ["set", "missing", "empty", "relative"])
def test_local_ai_dir_is_in_local_app_data_or_the_home_fallback_and_never_in_onedrive(tmp_path, local_app_data):
    from core.ai_files import local_ai_dir
    from core.wizard import in_onedrive
    home = tmp_path / "home"
    env = {"OneDrive": str(home / "OneDrive"), "APPDATA": str(home / "AppData" / "Roaming")}
    base = home / "AppData" / "Local"
    if local_app_data == "set":
        base = tmp_path / "elsewhere" / "Local"
        env["LOCALAPPDATA"] = str(base)
    elif local_app_data != "missing":
        env["LOCALAPPDATA"] = "" if local_app_data == "empty" else "Local"

    result = local_ai_dir(env, home)

    assert result == base / "Tabletale" / "local-ai"
    assert result.is_absolute()
    assert in_onedrive(home / "OneDrive" / "Documents", env)
    assert not in_onedrive(result, env)
    assert not result.exists()


def test_the_pinned_catalogue_names_https_hosts_hashes_sizes_and_fixed_revisions():
    from core.ai_files import PINNED
    from core.hardware import GpuInfo, HardwareFacts, local_ai_plan
    plan = local_ai_plan(HardwareFacts(GpuInfo("RTX 3060", (8, 6), 12288), 8, 16384))
    engines = [*PINNED.engines["cuda"], *PINNED.engines["cpu"]]
    models = list(PINNED.models.values())
    downloads = [*engines, *models]

    assert (len(PINNED.engines["cuda"]), len(PINNED.engines["cpu"])) == (2, 1)
    assert set(PINNED.models) == {o.model_class for o in plan.options if o.model_class}
    for item in downloads:
        assert item.url.startswith(("https://github.com/", "https://huggingface.co/")), item.url
        assert re.fullmatch(r"[0-9a-f]{64}", item.sha256), item.name
        assert item.size > 0, item.name
    assert len({item.name for item in downloads}) == len(downloads)
    assert PINNED.build and all(PINNED.build in item.url for item in engines)
    for item in models:
        assert re.search(r"/resolve/[0-9a-f]{40}/" + re.escape(item.name) + r"$", item.url), item.url
    assert PINNED.models["large"].size > PINNED.models["small"].size


def keep_first_marker_line(root):
    marker = engine_dir(root, "cuda") / MARKER
    marker.write_text(marker.read_text(encoding="utf-8").splitlines(keepends=True)[0], encoding="utf-8")


def cut_one_byte(root):
    model = model_path(root)
    model.write_bytes(model.read_bytes()[:-1])


DAMAGE = {
    "no-marker": lambda root, files: (engine_dir(root, "cuda") / MARKER).unlink(),
    "marker-lists-one-zip": lambda root, files: keep_first_marker_line(root),
    "no-program": lambda root, files: (engine_dir(root, "cuda") / SERVER).unlink(),
    "no-model": lambda root, files: model_path(root).unlink(),
    "model-one-byte-short": lambda root, files: cut_one_byte(root),
    "only-a-full-part": lambda root, files: model_path(root).replace(part_path(root, files, MODEL)),
}


@pytest.mark.parametrize("damage", ["none", *DAMAGE, "only-the-cpu-engine", "only-the-large-model"])
def test_ready_paths_needs_the_marker_the_program_and_the_whole_model_of_that_option(tmp_path, damage):
    from core.ai_files import ready_paths
    root, files = tmp_path / "ai", Files()
    built = {"only-the-cpu-engine": "small_cpu", "only-the-large-model": "large_gpu"}.get(damage, "small_gpu")
    fetch(root, built, files)
    assert ready_paths(root, option(built), catalogue=files.catalogue) is not None
    if damage in DAMAGE:
        DAMAGE[damage](root, files)

    paths = ready_paths(root, option("small_gpu"), catalogue=files.catalogue)

    if damage == "none":
        assert paths == (engine_dir(root, "cuda") / SERVER, model_path(root))
        assert all(path.is_absolute() for path in paths)
    else:
        assert paths is None


@pytest.mark.parametrize("state", ["nothing-small", "nothing-large", "partial-model", "over-long-partial",
                                   "engine-ready", "model-ready", "all-ready"])
def test_download_left_and_space_needed_count_exactly_what_is_still_to_come(tmp_path, state):
    from core.ai_files import download_left, space_needed
    root, files = tmp_path / "ai", Files()
    zips, model = files.size(ENGINE, CUDART), files.size(MODEL)
    everything = zips + model
    if state == "partial-model":
        write_part(root, files, MODEL, files.data[MODEL][:10000])
    elif state == "over-long-partial":
        write_part(root, files, MODEL, files.data[MODEL] + b"x")
    elif state.endswith("ready"):
        fetch(root, "small_gpu", files)
        if state == "engine-ready":
            model_path(root).unlink()
        elif state == "model-ready":
            shutil.rmtree(engine_dir(root, "cuda"))
    kind = "large_gpu" if state == "nothing-large" else "small_gpu"
    left, needed = {
        "nothing-small": (everything, everything + UNPACKED["cuda"] + SPARE),
        "nothing-large": (zips + files.size(LARGE), zips + files.size(LARGE) + UNPACKED["cuda"] + SPARE),
        "partial-model": (everything - 10000, everything - 10000 + UNPACKED["cuda"] + SPARE),
        "over-long-partial": (everything, everything + UNPACKED["cuda"] + SPARE),
        "engine-ready": (model, model + SPARE),
        "model-ready": (zips, zips + UNPACKED["cuda"] + SPARE),
        "all-ready": (0, 0),
    }[state]

    assert download_left(root, option(kind), catalogue=files.catalogue) == left
    assert space_needed(root, option(kind), catalogue=files.catalogue) == needed


@pytest.mark.parametrize("kind, device, model_name", [
    ("large_gpu", "cuda", LARGE), ("small_gpu", "cuda", MODEL), ("small_cpu", "cpu", MODEL)])
def test_the_downloaded_paths_are_accepted_by_the_engine_runner(tmp_path, kind, device, model_name):
    from core.ai_runner import run_engine
    root, files, rig = tmp_path / "ai", Files(), Rig()
    server, model = fetch(root, kind, files)

    with run_engine(server, model, option(kind), **rig.seams()) as handle:
        assert handle.port == PORT

    assert server.parent.name == f"{BUILD}-{device}"
    assert model.name == model_name
    assert rig.argv[0] == str(server)
    assert rig.argv[list(rig.argv).index("--model") + 1] == str(model)
