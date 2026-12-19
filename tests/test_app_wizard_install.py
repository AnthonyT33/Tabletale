import string
from pathlib import Path

import pytest
from wizard_fakes import FakeInstaller, Held, build_wizard, gtx, settle

import core.settings

RTX5090 = ("RTX 5090", (12, 0), 32607)
OLD_GPU = ("GTX 960", (6, 0), 8192)
DISK_OUT = (2, "failed to write C:\\Users\\SENTINEL (os error 112)")
OFFLINE_OUT = (2, "error sending request for url C:\\Users\\SENTINEL dns error")


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def gpu_info(spec):
    from core.hardware import GpuInfo
    return GpuInfo(*spec)


def done(rig):
    return core.settings.load_settings(rig.settings_dir)["wizard_done"]


def install_rig(tmp_path, held=None, **kwargs):
    held = held if held is not None else Held()
    return held, build_wizard(tmp_path, "one", "install", executor=held, **kwargs)


def ready(tmp_path, **kwargs):
    held, rig = install_rig(tmp_path, **kwargs)
    held.run()
    rig.vm.tick()
    return held, rig


def test_entering_the_page_probes_in_a_job_and_offers_install_only_once_the_plan_is_known(tmp_path):
    held, rig = install_rig(tmp_path)
    state = rig.vm.tick()
    assert len(held.queue) == 1
    assert state.step == "install"
    assert state.install_plan == msg("install_checking")
    assert state.busy is True
    assert state.install_enabled is False
    assert state.next_enabled is False
    assert state.progress is None

    held.run()
    state = rig.vm.tick()
    assert state.install_plan == msg("install_gpu", gpu=gtx().name)
    assert state.busy is False
    assert state.install_enabled is True
    assert state.install_label == "Install"
    assert state.next_enabled is False
    assert rig.installer.calls == []


def test_the_plan_is_kept_so_going_on_and_coming_back_does_not_probe_the_gpu_again(tmp_path):
    held = Held()
    rig = build_wizard(tmp_path, "all", None, executor=held)
    vm = rig.vm
    vm.go_next()
    vm.go_next()
    assert vm.tick().step == "hardware"
    held.run()
    vm.tick()
    vm.go_next()
    assert vm.tick().step == "install"
    held.run()
    vm.tick()
    vm.start_install()
    held.run()
    assert vm.tick().next_enabled is True
    probes_before = rig.probes.gpu_calls

    vm.go_next()
    assert vm.tick().step == "hf_account"
    vm.go_back()
    assert vm.tick().step == "install"
    assert held.queue == []
    assert rig.probes.gpu_calls == probes_before


@pytest.mark.parametrize("gpu, expected_key, expected_params", [
    pytest.param(None, "install_cpu", {}, id="no-gpu"),
    pytest.param(OLD_GPU, "install_cpu", {}, id="gpu-too-old"),
    pytest.param(RuntimeError("nvidia-smi exploded"), "install_cpu", {}, id="probe-raises"),
    pytest.param(RTX5090, "install_gpu_too_new", {"gpu": "RTX 5090"}, id="blackwell"),
])
def test_every_pc_can_install_and_the_plan_text_matches_what_the_gpu_probe_found(
        tmp_path, gpu, expected_key, expected_params):
    if isinstance(gpu, tuple):
        gpu = gpu_info(gpu)
    rig = build_wizard(tmp_path, "one", "install", gpu=gpu)
    state = settle(rig.vm)
    assert state.install_plan == msg(expected_key, **expected_params)
    assert state.install_enabled is True

    rig.vm.start_install()
    state = settle(rig.vm)
    assert len(rig.installer.calls) == 1
    assert state.install_line == msg("install_done")
    assert state.next_enabled is True


def test_installing_shows_a_busy_bar_with_every_button_off_and_only_next_marks_the_page_done(tmp_path):
    held, rig = ready(tmp_path)
    vm = rig.vm
    vm.start_install()
    state = vm.tick()
    assert state.busy is True
    assert state.install_line == msg("install_running")
    assert state.progress == 0
    assert state.progress_busy is True
    assert (state.install_enabled, state.back_enabled, state.next_enabled) == (False, False, False)

    held.run()
    state = vm.tick()
    assert state.install_line == msg("install_done")
    assert state.progress == 100
    assert state.progress_busy is False
    assert state.install_enabled is False
    assert state.next_enabled is True
    assert state.busy is False
    assert "install" not in done(rig)

    vm.go_next()
    assert vm.tick().finished is True
    assert "install" in done(rig)


@pytest.mark.parametrize("outcome, kind", [
    pytest.param(DISK_OUT, "install_disk", id="disk-full"),
    pytest.param(OFFLINE_OUT, "install_offline", id="no-internet"),
    pytest.param((1, "something else"), "install_failed", id="unknown"),
    pytest.param(OSError("cannot start uv"), "install_failed", id="installer-raises"),
])
def test_a_failed_install_shows_the_plain_message_and_try_again_and_a_retry_clears_it(
        tmp_path, outcome, kind):
    held, rig = ready(tmp_path, installer=FakeInstaller([outcome, (0, "")]))
    vm = rig.vm
    vm.start_install()
    held.run()
    state = vm.tick()
    assert state.notice == msg(kind)
    assert "SENTINEL" not in repr(state)
    assert state.install_enabled is True
    assert state.install_label == "Try again"
    assert state.next_enabled is False
    assert state.progress is None
    assert state.progress_busy is False
    assert done(rig) == []

    vm.start_install()
    assert vm.tick().notice == ""
    held.run()
    state = vm.tick()
    assert state.notice == ""
    assert state.install_line == msg("install_done")
    assert len(rig.installer.calls) == 2


def test_install_runs_only_on_its_own_page_one_at_a_time_and_never_again_once_done(tmp_path):
    held = Held()
    (tmp_path / "w").mkdir()
    (tmp_path / "i").mkdir()
    welcome = build_wizard(tmp_path / "w", "all", None, executor=held)
    welcome.vm.start_install()
    assert held.queue == []
    assert welcome.installer.calls == []

    held, rig = install_rig(tmp_path / "i")
    rig.vm.start_install()
    held.run()
    rig.vm.tick()
    assert rig.installer.calls == []
    assert rig.vm.tick().install_enabled is True

    rig.vm.start_install()
    rig.vm.start_install()
    assert len(held.queue) == 1
    held.run()
    assert len(rig.installer.calls) == 1
    assert rig.vm.tick().install_line == msg("install_done")

    rig.vm.start_install()
    assert held.queue == []
    held.run()
    assert len(rig.installer.calls) == 1


def test_next_needs_a_finished_install_and_a_failed_progress_save_keeps_the_page(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    held, rig = install_rig(tmp_path / "a")
    rig.vm.go_next()
    held.run()
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.step == "install"
    assert state.finished is False
    assert not (rig.settings_dir / "settings.json").exists()

    blocker = tmp_path / "settings_is_a_file"
    blocker.write_text("not a folder", encoding="utf-8")
    held, rig = ready(tmp_path / "b", settings_dir=blocker)
    rig.vm.start_install()
    held.run()
    assert rig.vm.tick().next_enabled is True
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.notice == msg("setup_save_failed", path=blocker)
    assert state.step == "install"
    assert state.finished is False
    assert Path(blocker).read_text(encoding="utf-8") == "not a folder"


def test_a_blackwell_gpu_is_reported_as_too_new_and_the_hardware_page_shows_only_the_cpu_tiers(
        tmp_path):
    from app.messages import TIER_NAMES
    rig = build_wizard(tmp_path, "one", "hardware", gpu=gpu_info(RTX5090), cores=16, ram=65536)
    state = settle(rig.vm)
    assert state.hardware_lines == (
        msg("hw_gpu_too_new", gpu="RTX 5090"),
        msg("hw_summary", cores=16, ram_gb=64),
        msg("hw_tier_final", tier=TIER_NAMES["balanced"]))
    assert state.next_enabled is True


def test_the_install_messages_format_with_exactly_their_placeholders_and_every_plan_key_exists():
    from app.messages import MESSAGES, WIZARD_PAGES
    from app.wizard_vm import PAGES
    from core.hardware import GpuInfo, HardwareFacts, assess, torch_plan
    placeholders = {"install_checking": set(), "install_gpu": {"gpu"}, "install_cpu": set(),
                    "install_gpu_too_new": {"gpu"}, "install_running": set(),
                    "install_done": set(), "install_offline": set(), "install_disk": set(),
                    "install_failed": set(), "hw_gpu_too_new": {"gpu"}}
    texts = []
    for key, fields in placeholders.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == fields, key
        rendered = text.format(**{name: "x" for name in fields})
        assert rendered.strip() and "{" not in rendered and "}" not in rendered, key
        texts.append(text)

    assert len(PAGES) == 10
    for step in PAGES:
        title, body = WIZARD_PAGES[step]
        assert title.strip() and body.strip(), step
        texts += [title, body]

    gpus = [None, GpuInfo("GTX 960", (6, 0), 8192), GpuInfo("GTX 1060", (6, 1), 6144),
            GpuInfo("RTX 4090", (8, 9), 24564), GpuInfo("H100", (9, 0), 81559),
            GpuInfo("B200", (10, 0), 183359), GpuInfo(*RTX5090)]
    for gpu in gpus:
        assert torch_plan(gpu).text_key in MESSAGES
        assert assess(HardwareFacts(gpu, 8, 16384)).text_key in MESSAGES
    assert not [t for t in texts if "claude" in t.casefold()]
