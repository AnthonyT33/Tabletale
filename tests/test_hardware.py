import subprocess
from types import SimpleNamespace

import pytest

GTX_1060 = "NVIDIA GeForce GTX 1060 6GB"


@pytest.mark.parametrize("text, expected", [
    ("NVIDIA GeForce GTX 1060 6GB, 6.1, 6144\n", (GTX_1060, (6, 1), 6144)),
    ("NVIDIA GeForce GTX 1060 6GB, 6.1, 6144\nRTX 3060, 8.6, 12288\n", (GTX_1060, (6, 1), 6144)),
    ("Quadro P2000, Mobile, 6.1, 4096", ("Quadro P2000, Mobile", (6, 1), 4096)),
    ("X, 12.0, 32607", ("X", (12, 0), 32607)),
    ("\n\nX, 8.6, 12288\n", ("X", (8, 6), 12288)),
    ("", None),
    ("garbage", None),
    ("X, [N/A], 4096", None),
    ("X, 6.1, [N/A]", None),
])
def test_parse_nvidia_smi_reads_the_first_gpu_line_or_gives_none(text, expected):
    from core.hardware import GpuInfo, parse_nvidia_smi
    assert parse_nvidia_smi(text) == (GpuInfo(*expected) if expected else None)


@pytest.mark.parametrize("outcome, expected", [
    (SimpleNamespace(returncode=0, stdout="NVIDIA GeForce GTX 1060 6GB, 6.1, 6144\n"),
     (GTX_1060, (6, 1), 6144)),
    (FileNotFoundError("nvidia-smi"), None),
    (subprocess.TimeoutExpired("nvidia-smi", 5), None),
    (SimpleNamespace(returncode=9, stdout="NVIDIA GeForce GTX 1060 6GB, 6.1, 6144\n"), None),
])
def test_probe_gpu_asks_nvidia_smi_with_a_timeout_and_gives_none_on_any_failure(outcome, expected):
    from core.hardware import GpuInfo, probe_gpu
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    assert probe_gpu(run=run) == (GpuInfo(*expected) if expected else None)
    (args, kwargs), = calls
    assert args[0][0] == "nvidia-smi"
    assert "--query-gpu=name,compute_cap,memory.total" in args[0]
    assert kwargs["timeout"] > 0


@pytest.mark.parametrize("platform, outcome, expected, asked", [
    pytest.param("win32", 17_092_861_952, 16301, 1, id="whole-megabytes"),
    pytest.param("linux", 17_092_861_952, None, 0, id="not-windows"),
    pytest.param("win32", OSError("no such call"), None, 1, id="read-fails"),
    pytest.param("win32", 0, None, 1, id="not-positive"),
])
def test_probe_ram_mb_gives_whole_megabytes_on_windows_and_none_otherwise(platform, outcome, expected, asked):
    from core.hardware import probe_ram_mb
    calls = []

    def read():
        calls.append(True)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    assert probe_ram_mb(platform=platform, read=read) == expected
    assert len(calls) == asked


def _resolve(spec):
    import core.hardware as hardware
    if isinstance(spec, tuple):
        name, delta = spec
        return getattr(hardware, name) + delta
    return spec


GPU_FAST = dict(device="cuda", gpu_usable=True, live_tier="balanced", final_tier="most_accurate",
                text_key="hw_gpu_fast")
GPU_SMALL = dict(device="cuda", gpu_usable=True, live_tier="fastest", final_tier="balanced",
                 text_key="hw_gpu_small")
GPU_OFF = dict(device="cpu", compute_type="int8", gpu_usable=False, live_tier="fastest",
               final_tier="balanced", text_key="hw_gpu_unusable")
CPU_ONLY = dict(device="cpu", compute_type="int8", gpu_usable=False, live_tier="fastest",
                text_key="hw_cpu", text_params={})


@pytest.mark.parametrize("gpu, cores, ram_mb, expected", [
    pytest.param((GTX_1060, (6, 1), 6144), 6, 16301,
                 dict(GPU_FAST, compute_type="int8", text_params={"gpu": GTX_1060},
                      summary_params={"cores": 6, "ram_gb": 16},
                      models=("small", "large-v3-turbo")), id="a-gtx1060"),
    pytest.param(("RTX 3060", (8, 6), 12288), 8, 16384,
                 dict(GPU_FAST, compute_type="int8_float16"), id="b-ampere-fp16"),
    pytest.param(("Titan V", (7, 0), 8192), 8, 16384,
                 dict(GPU_FAST, compute_type="int8_float16"), id="c-volta-fp16-boundary"),
    pytest.param(("GTX 1050", (6, 1), ("LOW_VRAM_MB", -1)), 8, 16384,
                 dict(GPU_SMALL, compute_type="int8"), id="d-just-below-low-vram"),
    pytest.param(("GTX 1050 Ti", (6, 1), ("LOW_VRAM_MB", 0)), 8, 16384,
                 dict(GPU_FAST, compute_type="int8"), id="e-exactly-low-vram"),
    pytest.param(("GTX 960", (6, 0), 8192), 8, 16384,
                 dict(GPU_OFF, text_params={"gpu": "GTX 960"}), id="f-compute-capability-too-old"),
    pytest.param(("GTX 750", (5, 2), 4096), 8, 16384, GPU_OFF, id="g-maxwell"),
    pytest.param(("GT 1030", (6, 1), ("MIN_GPU_VRAM_MB", -1)), 8, 16384, GPU_OFF,
                 id="h-just-below-vram-floor"),
    pytest.param(("GT 1030", (6, 1), ("MIN_GPU_VRAM_MB", 0)), 8, 16384,
                 dict(GPU_SMALL, compute_type="int8"), id="h-exactly-vram-floor"),
    pytest.param(("RTX 5090", (12, 0), 32607), 16, 65536,
                 dict(GPU_OFF, text_key="hw_gpu_too_new", text_params={"gpu": "RTX 5090"}),
                 id="i-blackwell-has-no-kernels-in-the-locked-build"),
    pytest.param(("B200", (10, 0), 183359), 16, 65536,
                 dict(GPU_OFF, text_key="hw_gpu_too_new", text_params={"gpu": "B200"}),
                 id="i2-exactly-the-first-unsupported-capability"),
    pytest.param(("H100", (9, 0), 81559), 16, 65536,
                 dict(GPU_FAST, compute_type="int8_float16"), id="i3-hopper-is-still-supported"),
    pytest.param(None, 8, 16384, dict(CPU_ONLY, final_tier="balanced"), id="j-no-gpu"),
    pytest.param(None, ("CPU_MIN_CORES", -1), 16384, dict(CPU_ONLY, final_tier="fastest"),
                 id="k-too-few-cores"),
    pytest.param(None, 8, ("CPU_MIN_RAM_MB", -1), dict(CPU_ONLY, final_tier="fastest"),
                 id="l-too-little-ram"),
    pytest.param(None, ("CPU_MIN_CORES", 0), ("CPU_MIN_RAM_MB", 0),
                 dict(CPU_ONLY, final_tier="balanced"), id="m-exact-cpu-minimums"),
    pytest.param(None, 1, 0, dict(CPU_ONLY, final_tier="fastest", summary_params={
        "cores": 1, "ram_gb": 0}), id="n-smallest-valid-facts"),
])
def test_assess_picks_device_compute_type_tiers_and_text(gpu, cores, ram_mb, expected):
    from core.hardware import GpuInfo, HardwareFacts, assess, model_for
    expected = dict(expected)
    models = expected.pop("models", None)
    info = GpuInfo(gpu[0], gpu[1], _resolve(gpu[2])) if gpu else None
    result = assess(HardwareFacts(info, _resolve(cores), _resolve(ram_mb)))
    if models:
        assert (model_for("live", result.live_tier), model_for("final", result.final_tier)) == models
    for field, value in expected.items():
        assert getattr(result, field) == value, field
    if gpu is None:
        assert result.text_params == {}


@pytest.mark.parametrize("cores, ram_mb", [(0, 16384), ("4", 16384), (None, 16384), (True, 16384),
                                           (4, -1)])
def test_assess_rejects_impossible_cpu_and_memory_facts(cores, ram_mb):
    from core.hardware import HardwareFacts, assess
    with pytest.raises(ValueError):
        assess(HardwareFacts(None, cores, ram_mb))


def test_explicit_tiers_win_one_at_a_time_and_an_unusable_gpu_does_not_enable_live(tmp_path):
    from core.hardware import GpuInfo, HardwareFacts, assess, effective_tiers, model_for
    from core.settings import live_transcript_enabled, load_settings, update_settings
    fast = assess(HardwareFacts(GpuInfo(GTX_1060, (6, 1), 6144), 6, 16301))
    old_gpu = assess(HardwareFacts(GpuInfo("GTX 960", (6, 0), 8192), 8, 16384))
    cpu = assess(HardwareFacts(None, 8, 16384))

    defaults = load_settings(tmp_path)
    assert effective_tiers(defaults, fast) == ("balanced", "most_accurate")
    assert effective_tiers(defaults, cpu) == ("fastest", "balanced")

    live_pick = update_settings(tmp_path, live_tier="most_accurate")
    assert effective_tiers(live_pick, cpu) == ("most_accurate", "balanced")
    final_pick = update_settings(tmp_path, live_tier=None, final_tier="fastest")
    assert effective_tiers(final_pick, fast) == ("balanced", "fastest")

    assert live_transcript_enabled(defaults, old_gpu.gpu_usable) is False
    assert live_transcript_enabled(defaults, fast.gpu_usable) is True

    with pytest.raises(ValueError):
        model_for("live", "x")
    with pytest.raises(ValueError):
        model_for("x", "fastest")


GPU_MATRIX = [
    pytest.param(None, "none", ("cpu", "cpu", "install_cpu", {}), id="no-gpu"),
    pytest.param(("GTX 960", (6, 0), 8192), "unusable",
                 ("cpu", "cpu", "install_cpu", {"gpu": "GTX 960"}), id="too-old"),
    pytest.param((GTX_1060, (6, 1), 6144), "usable",
                 ("cu126", "cuda", "install_gpu", {"gpu": GTX_1060}), id="pascal"),
    pytest.param(("RTX 4090", (8, 9), 24564), "usable",
                 ("cu126", "cuda", "install_gpu", {"gpu": "RTX 4090"}), id="ada"),
    pytest.param(("H100", (9, 0), 81559), "usable",
                 ("cu126", "cuda", "install_gpu", {"gpu": "H100"}), id="hopper"),
    pytest.param(("B200", (10, 0), 183359), "too_new",
                 ("unsupported", "cpu", "install_gpu_too_new", {"gpu": "B200"}), id="first-too-new-capability"),
    pytest.param(("RTX 5090", (12, 0), 32607), "too_new",
                 ("unsupported", "cpu", "install_gpu_too_new", {"gpu": "RTX 5090"}), id="blackwell"),
]


@pytest.mark.parametrize("gpu, status, plan", GPU_MATRIX)
def test_gpu_status_and_torch_plan_follow_the_capability_range_of_the_locked_build(gpu, status, plan):
    import dataclasses

    from core.hardware import GpuInfo, gpu_status, torch_plan
    info = GpuInfo(*gpu) if gpu else None
    assert gpu_status(info) == status
    result = torch_plan(info)
    assert (result.needs, result.device, result.text_key, result.text_params) == plan
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.needs = "cu126"


LARGE = "large_gpu"
SMALL = "small_gpu"
CPU = "small_cpu"
HANDOFF = "handoff"
GTX_960 = ("GTX 960", (6, 0), 8192)


def _plan_row(kinds, recommended, plan_key, params=None, cpu_key=None):
    return dict(kinds=kinds, recommended=recommended, plan_key=plan_key, params=params or {},
                cpu_key=cpu_key)


@pytest.mark.parametrize("gpu, cores, ram_mb, expected", [
    pytest.param((GTX_1060, (6, 1), 6144), 6, 0,
                 _plan_row((SMALL, HANDOFF), SMALL, "ai_plan_small_gpu", {"gpu": GTX_1060}),
                 id="a-owner-gtx1060-6gb-gets-the-small-gpu-model"),
    pytest.param(("RTX 3070", (8, 6), 8188), 8, 16384,
                 _plan_row((LARGE, SMALL, HANDOFF), LARGE, "ai_plan_large_gpu", {"gpu": "RTX 3070"}),
                 id="a2-an-8gb-card-reporting-8188-gets-the-large-gpu-model"),
    pytest.param(("RTX 3060", (8, 6), 12288), 8, 16384,
                 _plan_row((LARGE, SMALL, HANDOFF), LARGE, "ai_plan_large_gpu", {"gpu": "RTX 3060"}),
                 id="b-rtx3060"),
    pytest.param(("X", (7, 5), ("AI_LARGE_GPU_MIN_VRAM_MB", 0)), 8, 16384,
                 _plan_row((LARGE, SMALL, HANDOFF), LARGE, "ai_plan_large_gpu", {"gpu": "X"}),
                 id="c-exactly-large-threshold"),
    pytest.param(("X", (7, 5), ("AI_LARGE_GPU_MIN_VRAM_MB", -1)), 8, 16384,
                 _plan_row((SMALL, HANDOFF), SMALL, "ai_plan_small_gpu", {"gpu": "X"}),
                 id="d-just-below-large-threshold"),
    pytest.param(("X", (7, 5), ("AI_SMALL_GPU_MIN_VRAM_MB", 0)), 8, 16384,
                 _plan_row((SMALL, HANDOFF), SMALL, "ai_plan_small_gpu", {"gpu": "X"}),
                 id="e-exactly-small-threshold"),
    pytest.param(("X", (7, 5), ("AI_SMALL_GPU_MIN_VRAM_MB", -1)), 8, 16384,
                 _plan_row((CPU, HANDOFF), CPU, "ai_plan_small_cpu", cpu_key="ai_opt_small_cpu"),
                 id="f-just-below-small-threshold-falls-to-cpu"),
    pytest.param(("X", (7, 5), 8192), 1, 0,
                 _plan_row((LARGE, SMALL, HANDOFF), LARGE, "ai_plan_large_gpu", {"gpu": "X"}),
                 id="p-gpu-options-ignore-cores-and-ram"),
    pytest.param(GTX_960, 8, 16384,
                 _plan_row((CPU, HANDOFF), CPU, "ai_plan_small_cpu", cpu_key="ai_opt_small_cpu"),
                 id="g-unusable-gpu-uses-cpu-rule"),
    pytest.param(("RTX 5090", (12, 0), 32607), 16, 65536,
                 _plan_row((CPU, HANDOFF), CPU, "ai_plan_small_cpu", cpu_key="ai_opt_small_cpu"),
                 id="h-too-new-gpu-uses-cpu-rule"),
    pytest.param(None, 8, 16384,
                 _plan_row((CPU, HANDOFF), CPU, "ai_plan_small_cpu", cpu_key="ai_opt_small_cpu"),
                 id="i-no-gpu"),
    pytest.param(None, ("AI_CPU_MIN_CORES", 0), ("AI_CPU_MIN_RAM_MB", 0),
                 _plan_row((CPU, HANDOFF), CPU, "ai_plan_small_cpu", cpu_key="ai_opt_small_cpu"),
                 id="j-exact-cpu-minimums"),
    pytest.param(None, ("AI_CPU_MIN_CORES", -1), 16384,
                 _plan_row((HANDOFF,), HANDOFF, "ai_plan_too_weak"), id="k-too-few-cores"),
    pytest.param(None, 8, ("AI_CPU_MIN_RAM_MB", -1),
                 _plan_row((HANDOFF,), HANDOFF, "ai_plan_too_weak"), id="l-too-little-ram"),
    pytest.param(None, 8, 0,
                 _plan_row((CPU, HANDOFF), HANDOFF, "ai_plan_ram_unknown",
                           cpu_key="ai_opt_small_cpu_unchecked"), id="m-unknown-ram-lists-but-does-not-recommend-cpu"),
    pytest.param(None, 8, 1,
                 _plan_row((HANDOFF,), HANDOFF, "ai_plan_too_weak"), id="n-one-mb-is-known-and-too-small"),
    pytest.param(None, ("AI_CPU_MIN_CORES", -1), 0,
                 _plan_row((HANDOFF,), HANDOFF, "ai_plan_too_weak"), id="o-unknown-ram-and-too-few-cores"),
    pytest.param(("GT 1030", (6, 1), ("MIN_GPU_VRAM_MB", 0)), 8, 0,
                 _plan_row((CPU, HANDOFF), HANDOFF, "ai_plan_ram_unknown",
                           cpu_key="ai_opt_small_cpu_unchecked"), id="q-usable-but-tiny-gpu-unknown-ram"),
    pytest.param(GTX_960, 2, 4096,
                 _plan_row((HANDOFF,), HANDOFF, "ai_plan_too_weak"), id="r-weak-pc-gets-the-handoff-alone"),
])
def test_local_ai_plan_lists_options_and_recommends_one_from_the_hardware(gpu, cores, ram_mb, expected):
    from core.hardware import GpuInfo, HardwareFacts, local_ai_plan
    info = GpuInfo(gpu[0], gpu[1], _resolve(gpu[2])) if gpu else None
    plan = local_ai_plan(HardwareFacts(info, _resolve(cores), _resolve(ram_mb)))
    assert tuple(option.kind for option in plan.options) == expected["kinds"]
    assert plan.recommended == expected["recommended"]
    assert plan.text_key == expected["plan_key"]
    assert plan.text_params == expected["params"]
    if expected["cpu_key"]:
        cpu_option, = [option for option in plan.options if option.kind == CPU]
        assert cpu_option.text_key == expected["cpu_key"]


def test_local_ai_plan_option_records_carry_class_device_text_key_and_params():
    from core.hardware import AiOption, GpuInfo, HardwareFacts, local_ai_plan
    gpu_plan = local_ai_plan(HardwareFacts(GpuInfo("RTX 3060", (8, 6), 12288), 8, 16384))
    assert gpu_plan.options == (
        AiOption("large_gpu", "large", "cuda", "ai_opt_large_gpu", {"gpu": "RTX 3060"}),
        AiOption("small_gpu", "small", "cuda", "ai_opt_small_gpu", {"gpu": "RTX 3060"}),
        AiOption("handoff", None, None, "ai_opt_handoff", {}),
    )
    known = local_ai_plan(HardwareFacts(None, 8, 16384))
    unknown = local_ai_plan(HardwareFacts(None, 8, 0))
    assert known.options[0] == AiOption("small_cpu", "small", "cpu", "ai_opt_small_cpu", {})
    assert unknown.options[0] == AiOption("small_cpu", "small", "cpu", "ai_opt_small_cpu_unchecked", {})


@pytest.mark.parametrize("cores, ram_mb", [(0, 16384), ("4", 16384), (None, 16384), (True, 16384),
                                           (4, -1)])
def test_local_ai_plan_rejects_impossible_cpu_and_memory_facts(cores, ram_mb):
    from core.hardware import HardwareFacts, local_ai_plan
    with pytest.raises(ValueError):
        local_ai_plan(HardwareFacts(None, cores, ram_mb))


def test_local_ai_plan_is_immutable_with_a_tuple_of_options():
    import dataclasses

    from core.hardware import GpuInfo, HardwareFacts, local_ai_plan
    plan = local_ai_plan(HardwareFacts(GpuInfo("RTX 3060", (8, 6), 12288), 8, 16384))
    assert isinstance(plan.options, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.recommended = "handoff"
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.options[0].kind = "handoff"
