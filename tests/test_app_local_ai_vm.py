"""The Local AI view-model: what it offers, how the download is shown, and how it fails or is cancelled."""
import shutil

import pytest
from local_ai_fakes import (CHUNK, CPU_ENGINE, CUDART, ENGINE, GB, GPU_NAME, LARGE, MODEL, SERVER, SPARE,
                            UNPACKED, LocalAiRig, blob, fetch, model_path, on_write, write_part)

BOTH = ("large_gpu", "small_gpu")


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def size(n):
    from app.storage_sizes import format_size
    return format_size(n)


def sizes(left, needed):
    return message("local_ai_sizes", download=size(left), needed=size(needed), free=size(3 * GB))


def fresh_sizes(rig, name):
    left = rig.files.size(ENGINE, CUDART, name)
    return sizes(left, left + UNPACKED["cuda"] + SPARE)


def about(model_class):
    return message("local_ai_about", model=message(f"ai_model_{model_class}"))


def ready_text(*model_classes):
    return message("local_ai_ready", models=" and ".join(message(f"ai_model_{c}") for c in model_classes))


def offered(state):
    return state.kind, state.options, state.selected, state.sizes, state.about


@pytest.mark.parametrize("why", ["not-idle", "not-windows", "working"])
def test_open_starts_nothing_when_busy_off_windows_or_while_already_working(tmp_path, why):
    rig = LocalAiRig(tmp_path, platform="linux" if why == "not-windows" else "win32")
    if why == "working":
        rig.opened()
        rig.vm.download()
    submitted = len(rig.submit.calls)

    assert rig.vm.open(why != "not-idle") is False

    assert len(rig.submit.calls) == submitted
    assert rig.vm.available() is (why != "not-windows")
    state = rig.vm.state()
    assert (None if state is None else state.kind) == ("working" if why == "working" else None)


@pytest.mark.parametrize("facts, kind, key, listed, zips, model_name", [
    pytest.param(dict(gpu="8gb"), "offer", "ai_plan_large_gpu", BOTH, (ENGINE, CUDART), LARGE, id="8gb-card"),
    pytest.param({}, "offer", "ai_plan_small_gpu", ("small_gpu",), (ENGINE, CUDART), MODEL, id="6gb-card"),
    pytest.param(dict(gpu=None), "offer", "ai_plan_small_cpu", ("small_cpu",), (CPU_ENGINE,), MODEL,
                 id="processor"),
    pytest.param(dict(gpu=RuntimeError("no driver")), "offer", "ai_plan_small_cpu", ("small_cpu",), (CPU_ENGINE,),
                 MODEL, id="gpu-probe-raises"),
    pytest.param(dict(gpu=None, cores=2, ram=4096), "unsupported", "ai_plan_too_weak", (), (), None, id="too-weak"),
    pytest.param(dict(gpu=None, ram=None), "unsupported", "ai_plan_ram_unknown", (), (), None, id="ram-unknown"),
])
def test_the_check_offers_what_this_pc_can_run_and_downloads_the_selected_model(
        tmp_path, facts, kind, key, listed, zips, model_name):
    rig = LocalAiRig(tmp_path, **facts)
    assert rig.vm.open(True) is True
    assert rig.vm.state().kind == "checking"

    state = rig.run()

    assert state.kind == kind
    assert state.message == message(key, **({"gpu": GPU_NAME} if key.endswith("_gpu") else {}))
    assert rig.client.requests == []
    if kind == "offer":
        assert (state.options, state.selected) == (listed, listed[0])
        rig.vm.download()
        assert rig.run().kind == "ready"
        assert rig.client.requests == [(name, 0) for name in (*zips, model_name)]


@pytest.mark.parametrize("disk", ["empty", "partial", "free-unreadable"])
def test_the_offer_shows_what_is_left_what_is_needed_and_what_is_free(tmp_path, disk):
    rig = LocalAiRig(tmp_path, free=OSError("no such disk") if disk == "free-unreadable" else 3 * GB)
    left = rig.files.size(ENGINE, CUDART, MODEL)
    if disk == "partial":
        write_part(rig.root, rig.files, MODEL, rig.files.data[MODEL][:16384])
        left -= 16384
    needed = left + UNPACKED["cuda"] + SPARE

    state = rig.opened()

    assert state.kind == "offer"
    if disk == "free-unreadable":
        assert state.sizes == message("local_ai_sizes_unknown", download=size(left), needed=size(needed))
    else:
        assert state.sizes == message("local_ai_sizes", download=size(left), needed=size(needed), free="3.0 GB")


@pytest.mark.parametrize("card, held", [("6gb", ("small",)), ("8gb", ("large", "small"))])
def test_every_offered_model_already_there_opens_at_ready_with_no_request(tmp_path, card, held):
    rig = LocalAiRig(tmp_path, gpu=card)
    for model_class in held:
        fetch(rig.root, f"{model_class}_gpu", rig.files)

    state = rig.opened()

    assert (state.kind, state.message, state.can_get_other) == ("ready", ready_text(*held), False)
    assert rig.client.requests == []


def test_a_download_counts_from_the_bytes_on_disk_through_unpacking_to_ready(tmp_path, monkeypatch):
    rig = LocalAiRig(tmp_path)
    held = 1500
    write_part(rig.root, rig.files, ENGINE, rig.files.data[ENGINE][:held])
    engine, cudart, model = (rig.files.size(name) for name in (ENGINE, CUDART, MODEL))
    total = engine + cudart + model

    def working(received):
        return ("working", message("local_ai_progress", received=size(received), total=size(total)),
                pytest.approx(received / total))

    def shown():
        state = rig.vm.state()
        return state.kind, state.message, state.progress

    rig.opened()
    seen, unpacking = [], []
    rig.client.after_chunk = lambda name: seen.append(shown())
    on_write(monkeypatch, SERVER, lambda: unpacking.append(shown()))

    rig.vm.download()
    at_start = shown()
    state = rig.run()

    assert at_start == working(held)
    expected = []
    for before, length, have in ((0, engine, held), (engine, cudart, 0), (engine + cudart, model, 0)):
        while have < length:
            have = min(have + CHUNK, length)
            expected.append(working(before + have))
    assert seen == expected
    assert unpacking == [("working", message("local_ai_unpacking"), None)]
    assert state.kind == "ready"


def break_download(rig, failure):
    from core.update_check import UpdateError
    if failure in ("offline", "server"):
        rig.client.error = UpdateError(failure)
    elif failure == "mismatch":
        rig.client.bodies[MODEL] = blob(9, rig.files.size(MODEL))
    elif failure == "space":
        rig.free = 1000
    elif failure == "disk":
        shutil.rmtree(rig.root, ignore_errors=True)
        rig.root.write_bytes(b"in the way")
    else:
        rig.client.error = RuntimeError("boom")


def repair(rig, failure):
    rig.client.error = None
    rig.client.bodies = dict(rig.files.data)
    rig.free = 3 * GB
    if failure == "disk":
        rig.root.unlink()


@pytest.mark.parametrize("failure", ["offline", "server", "mismatch", "space", "disk", "unexpected"])
def test_a_failed_download_says_why_reports_once_and_can_be_tried_again(tmp_path, failure):
    rig = LocalAiRig(tmp_path)
    rig.opened()
    break_download(rig, failure)
    rig.vm.download()
    rig.submit.complete()
    assert rig.errors == []

    state = rig.vm.state()
    rig.vm.state()
    rig.vm.state()

    key = "local_ai_failed" if failure == "unexpected" else f"local_ai_{failure}"
    needed = rig.files.size(ENGINE, CUDART, MODEL) + UNPACKED["cuda"] + SPARE
    fields = {"needed": size(needed), "free": size(1000)} if failure == "space" else {}
    assert (state.kind, state.message) == ("failed", message(key, **fields))
    assert rig.errors == [("local_ai", key)]
    assert rig.traces[0][0] == ("RuntimeError" if failure == "unexpected" else "core.update_check.UpdateError")

    repair(rig, failure)
    rig.vm.try_again()
    assert rig.vm.state().kind == "working"
    assert rig.run().kind == "ready"
    assert rig.errors == [("local_ai", key)]


@pytest.mark.parametrize("during", ["check", "download"])
def test_a_cancelled_attempt_stays_cancelled_and_its_late_result_is_not_shown(tmp_path, during):
    rig = LocalAiRig(tmp_path)
    if during == "download":
        rig.opened()
        rig.vm.download()
    else:
        rig.vm.open(True)
    old = len(rig.submit.calls) - 1

    assert rig.vm.cancel() is True
    assert rig.vm.state() is None
    assert rig.vm.open(True) is True

    assert rig.run(old).kind == "checking"
    assert rig.client.handed <= CHUNK
    assert not model_path(rig.root).exists()
    assert rig.run().kind == "offer"
    assert rig.errors == []


def test_an_unexpected_error_while_checking_is_a_failure_that_checks_again(tmp_path):
    rig = LocalAiRig(tmp_path)
    rig.ram = RuntimeError("boom")

    state = rig.opened()
    rig.vm.state()

    assert (state.kind, state.message) == ("failed", message("local_ai_failed"))
    assert rig.errors == [("local_ai", "local_ai_failed")]
    assert rig.traces[0][0] == "RuntimeError"

    rig.ram = 16301
    rig.vm.try_again()
    assert rig.vm.state().kind == "checking"
    assert rig.run().kind == "offer"


def test_the_chosen_model_is_shown_at_once_and_is_the_one_downloaded_and_tried_again(tmp_path):
    from core.update_check import UpdateError
    rig = LocalAiRig(tmp_path, gpu="8gb")
    first = offered(rig.opened())
    assert first == ("offer", BOTH, "large_gpu", fresh_sizes(rig, LARGE), about("large"))
    submitted = len(rig.submit.calls)

    rig.vm.choose("small_cpu")
    assert offered(rig.vm.state()) == first

    rig.vm.choose("small_gpu")
    assert offered(rig.vm.state()) == ("offer", BOTH, "small_gpu", fresh_sizes(rig, MODEL), about("small"))
    assert len(rig.submit.calls) == submitted

    rig.client.cut[MODEL] = UpdateError("offline")
    rig.vm.download()
    working = rig.vm.state()
    rig.vm.choose("large_gpu")
    assert rig.vm.state() == working
    assert rig.run().kind == "failed"

    del rig.client.cut[MODEL]
    rig.vm.try_again()
    state = rig.run()

    assert [name for name, _ in rig.client.requests if name.endswith(".gguf")] == [MODEL, MODEL]
    assert (state.kind, state.message, state.can_get_other) == ("ready", ready_text("small"), True)


def test_a_pc_with_one_of_its_two_models_can_go_on_to_get_the_other(tmp_path):
    rig = LocalAiRig(tmp_path, gpu="8gb")
    fetch(rig.root, "small_gpu", rig.files)

    state = rig.opened()
    assert (state.kind, state.message, state.can_get_other) == ("ready", ready_text("small"), True)

    rig.vm.other_model()
    large = rig.files.size(LARGE)
    assert offered(rig.vm.state()) == (
        "offer", ("large_gpu",), "large_gpu", sizes(large, large + SPARE), about("large"))

    rig.vm.download()
    state = rig.run()

    assert (state.kind, state.message, state.can_get_other) == ("ready", ready_text("large", "small"), False)
    assert rig.client.requests == [(LARGE, 0)]


@pytest.mark.parametrize("partials, selected", [
    pytest.param((), "large_gpu", id="nothing-started"),
    pytest.param((MODEL,), "small_gpu", id="small-was-cancelled"),
    pytest.param((MODEL, LARGE), "large_gpu", id="both-started"),
])
def test_the_offer_selects_the_recommended_model_unless_only_the_other_was_started(tmp_path, partials, selected):
    rig = LocalAiRig(tmp_path, gpu="8gb")
    for name in partials:
        write_part(rig.root, rig.files, name, rig.files.data[name][:CHUNK])

    state = rig.opened()

    assert (state.options, state.selected) == (BOTH, selected)


@pytest.mark.parametrize("chosen, model_class, model_file", [
    pytest.param("large_gpu", "large", LARGE, id="8gb-recommended"),
    pytest.param("small_gpu", "small", MODEL, id="8gb-small-chosen"),
])
def test_every_working_state_names_the_model_being_downloaded_and_no_other_state_does(
        tmp_path, monkeypatch, chosen, model_class, model_file):
    from core.update_check import UpdateError
    rig = LocalAiRig(tmp_path, gpu="8gb")
    seen, unpacking = [], []

    def note(into=seen):
        state = rig.vm.state()
        into.append((state.kind, state.downloading))

    rig.vm.open(True)
    assert rig.vm.state().downloading == ""
    state = rig.run()
    assert (state.kind, state.downloading) == ("offer", "")
    rig.vm.choose(chosen)
    rig.client.after_chunk = lambda name: note()
    on_write(monkeypatch, SERVER, lambda: note(unpacking))
    rig.client.cut[model_file] = UpdateError("offline")

    rig.vm.download()
    note()
    state = rig.run()
    assert (state.kind, state.downloading) == ("failed", "")

    del rig.client.cut[model_file]
    rig.vm.try_again()
    note()
    state = rig.run()
    assert (state.kind, state.downloading) == ("ready", "")

    named = ("working", message("local_ai_downloading", model=message(f"ai_model_{model_class}")))
    assert set(seen) == {named}
    assert unpacking and set(unpacking) == {named}
