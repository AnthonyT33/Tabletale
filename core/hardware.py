"""Reading the PC's GPU, CPU and memory facts and choosing a device and model tiers from them."""
import re
import subprocess
import sys
from dataclasses import dataclass

NVIDIA_SMI_ARGS = ("nvidia-smi", "--query-gpu=name,compute_cap,memory.total",
                   "--format=csv,noheader,nounits")
GPU_PROBE_TIMEOUT = 5

MIN_GPU_CC = (6, 1)
MIN_GPU_VRAM_MB = 2048
LOCKED_TORCH_MAX_CC = (10, 0)
LOW_VRAM_MB = 4096
FAST_FP16_CC = (7, 0)
CPU_MIN_CORES = 4
CPU_MIN_RAM_MB = 8192

# Provisional local-AI thresholds, set a little below the nominal size because the
# probes report less than the label; to be tuned once a model is measured.
AI_LARGE_GPU_MIN_VRAM_MB = 7500
AI_SMALL_GPU_MIN_VRAM_MB = 4000
AI_CPU_MIN_CORES = 4
AI_CPU_MIN_RAM_MB = 7500
RAM_UNKNOWN_MB = 0

TIERS = ("fastest", "balanced", "most_accurate")
MODEL_TIERS = {
    "live": {"fastest": "base", "balanced": "small", "most_accurate": "medium"},
    "final": {"fastest": "small", "balanced": "medium", "most_accurate": "large-v3-turbo"},
}

_CAPABILITY = re.compile(r"([0-9]+)\.([0-9]+)")
_MEMORY = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class GpuInfo:
    name: str
    compute_capability: tuple[int, int]
    vram_mb: int


@dataclass(frozen=True)
class HardwareFacts:
    gpu: GpuInfo | None
    cpu_cores: int
    ram_mb: int


@dataclass(frozen=True)
class Assessment:
    device: str
    compute_type: str
    gpu_usable: bool
    live_tier: str
    final_tier: str
    text_key: str
    text_params: dict
    summary_params: dict


@dataclass(frozen=True)
class TorchPlan:
    needs: str
    device: str
    text_key: str
    text_params: dict


@dataclass(frozen=True)
class AiOption:
    kind: str
    model_class: str | None
    device: str | None
    text_key: str
    text_params: dict


@dataclass(frozen=True)
class AiPlan:
    options: tuple
    recommended: str
    text_key: str
    text_params: dict


def parse_nvidia_smi(text):
    """The first GPU of `nvidia-smi` CSV output as a GpuInfo, or None if it can't be read."""
    line = next((line for line in text.splitlines() if line.strip()), "")
    parts = [part.strip() for part in line.rsplit(",", 2)]
    if len(parts) != 3 or not parts[0]:
        return None
    name, capability, memory = parts
    cc = _CAPABILITY.fullmatch(capability)
    if not cc or not _MEMORY.fullmatch(memory):
        return None
    return GpuInfo(name, (int(cc.group(1)), int(cc.group(2))), int(memory))


def probe_gpu(run=subprocess.run):
    """The installed NVIDIA GPU, or None when `nvidia-smi` is missing, slow or fails."""
    try:
        result = run(NVIDIA_SMI_ARGS, capture_output=True, text=True, timeout=GPU_PROBE_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return parse_nvidia_smi(result.stdout)


def _physical_memory_bytes():
    """Windows physical memory in bytes, from GlobalMemoryStatusEx."""
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    *((name, ctypes.c_uint64) for name in (
                        "total_physical", "free_physical", "total_page", "free_page",
                        "total_virtual", "free_virtual", "free_extended"))]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed")
    return status.total_physical


def probe_ram_mb(platform=sys.platform, read=_physical_memory_bytes):
    """This PC's memory in whole MB, or None off Windows or when it can't be read."""
    if platform != "win32":
        return None
    try:
        total = read()
        return total // (1024 * 1024) if total > 0 else None
    except Exception:  # an unreadable figure means "unknown", never a failed check
        return None


def _check_count(value, minimum, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}: {value!r}")


def gpu_status(gpu):
    """How this GPU fits the locked torch: none, unusable (too old or too little memory), too_new or usable."""
    if gpu is None:
        return "none"
    if gpu.compute_capability < MIN_GPU_CC or gpu.vram_mb < MIN_GPU_VRAM_MB:
        return "unusable"
    if gpu.compute_capability >= LOCKED_TORCH_MAX_CC:
        return "too_new"
    return "usable"


def torch_plan(gpu):
    """Which build of the speech software this GPU would ideally run, and the text that says so."""
    status = gpu_status(gpu)
    if status == "usable":
        return TorchPlan("cu126", "cuda", "install_gpu", {"gpu": gpu.name})
    if status == "too_new":
        return TorchPlan("unsupported", "cpu", "install_gpu_too_new", {"gpu": gpu.name})
    if status == "unusable":
        return TorchPlan("cpu", "cpu", "install_cpu", {"gpu": gpu.name})
    return TorchPlan("cpu", "cpu", "install_cpu", {})


def assess(facts):
    """Device, compute type, default model tiers and plain-words text key for these facts."""
    _check_count(facts.cpu_cores, 1, "cpu_cores")
    _check_count(facts.ram_mb, 0, "ram_mb")
    gpu = facts.gpu
    summary = {"cores": facts.cpu_cores, "ram_gb": round(facts.ram_mb / 1024)}
    status = gpu_status(gpu)
    if status == "usable":
        compute_type = "int8_float16" if gpu.compute_capability >= FAST_FP16_CC else "int8"
        if gpu.vram_mb >= LOW_VRAM_MB:
            live, final, key = "balanced", "most_accurate", "hw_gpu_fast"
        else:
            live, final, key = "fastest", "balanced", "hw_gpu_small"
        return Assessment("cuda", compute_type, True, live, final, key, {"gpu": gpu.name}, summary)
    roomy = facts.cpu_cores >= CPU_MIN_CORES and facts.ram_mb >= CPU_MIN_RAM_MB
    final = "balanced" if roomy else "fastest"
    if status in ("unusable", "too_new"):
        key = "hw_gpu_too_new" if status == "too_new" else "hw_gpu_unusable"
        return Assessment("cpu", "int8", False, "fastest", final, key, {"gpu": gpu.name}, summary)
    return Assessment("cpu", "int8", False, "fastest", final, "hw_cpu", {}, summary)


def local_ai_plan(facts):
    """The local-AI options this PC can run, in catalogue order, and the one to recommend."""
    _check_count(facts.cpu_cores, 1, "cpu_cores")
    _check_count(facts.ram_mb, 0, "ram_mb")
    gpu = facts.gpu
    gpu_ok = gpu_status(gpu) == "usable"
    gpu_params = {"gpu": gpu.name} if gpu_ok else {}
    options = []
    if gpu_ok and gpu.vram_mb >= AI_LARGE_GPU_MIN_VRAM_MB:
        options.append(AiOption("large_gpu", "large", "cuda", "ai_opt_large_gpu", gpu_params))
    if gpu_ok and gpu.vram_mb >= AI_SMALL_GPU_MIN_VRAM_MB:
        options.append(AiOption("small_gpu", "small", "cuda", "ai_opt_small_gpu", gpu_params))
    ram_unchecked = False
    if not options and facts.cpu_cores >= AI_CPU_MIN_CORES:
        if facts.ram_mb == RAM_UNKNOWN_MB:
            ram_unchecked = True
            options.append(AiOption("small_cpu", "small", "cpu", "ai_opt_small_cpu_unchecked", {}))
        elif facts.ram_mb >= AI_CPU_MIN_RAM_MB:
            options.append(AiOption("small_cpu", "small", "cpu", "ai_opt_small_cpu", {}))
    options.append(AiOption("handoff", None, None, "ai_opt_handoff", {}))
    if not ram_unchecked and options[0].kind != "handoff":
        kind = options[0].kind
        return AiPlan(tuple(options), kind, f"ai_plan_{kind}", dict(options[0].text_params))
    key = "ai_plan_ram_unknown" if ram_unchecked else "ai_plan_too_weak"
    return AiPlan(tuple(options), "handoff", key, {})


def model_for(use, tier):
    """The Whisper model name for a use ("live" or "final") at a tier."""
    if use not in MODEL_TIERS or tier not in TIERS:
        raise ValueError(f"unknown use or tier: {use!r}, {tier!r}")
    return MODEL_TIERS[use][tier]


def effective_tiers(settings, assessment):
    """(live, final) tiers: each explicit setting wins on its own, else the recommendation."""
    return (settings["live_tier"] or assessment.live_tier,
            settings["final_tier"] or assessment.final_tier)
