"""First-run setup steps, their saved progress, and the data-folder choice."""
from pathlib import Path, PureWindowsPath

from core.hardware import TIERS
from core.install import ignore_failure
from core.legacy_name import is_legacy_default
from core.settings import load_settings, update_settings

STEPS = ("welcome", "data_folder", "hardware", "install", "hf_account", "model_terms", "create_token",
         "verify_download", "audio", "campaign")
MODES = ("first_run", "all", "one")
ONEDRIVE_ENV_KEYS = ("onedrive", "onedriveconsumer", "onedrivecommercial")


def step_status(settings, token_saved):
    """Which steps are done. `verify_download` also needs a token in the store."""
    done = set(settings["wizard_done"])
    status = {step: step in done for step in STEPS}
    status["verify_download"] = status["verify_download"] and bool(token_saved)
    return status


def steps_to_run(status, mode, step=None):
    """The steps to show: the undone ones (`first_run`), every one (`all`) or a single `step`."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    if mode == "one":
        if step not in STEPS:
            raise ValueError(f"unknown step {step!r}")
        return [step]
    if mode == "all":
        return list(STEPS)
    return [s for s in STEPS if not status[s]]


def _with_step(settings_dir, step):
    done = load_settings(settings_dir)["wizard_done"]
    return done if step in done else done + [step]


def mark_done(settings_dir, step, on_failure=ignore_failure):
    """Record a step as done. Returns "ok" or "failed"."""
    if step not in STEPS:
        raise ValueError(f"unknown step {step!r}")
    try:
        update_settings(settings_dir, wizard_done=_with_step(settings_dir, step))
    except OSError as exc:
        on_failure(exc)
        return "failed"
    return "ok"


def in_onedrive(path, env):
    """Whether `path` is inside a OneDrive folder, by environment root or by folder name.

    Windows path rules apply on any host: components are compared whole and case-insensitively.
    """
    parts = tuple(part.casefold() for part in PureWindowsPath(str(path)).parts)
    for key, value in env.items():
        if key.casefold() not in ONEDRIVE_ENV_KEYS:
            continue
        root = PureWindowsPath(str(value))
        if not root.parts[1 if root.anchor else 0:]:
            continue
        root_parts = tuple(part.casefold() for part in root.parts)
        if parts[:len(root_parts)] == root_parts:
            return True
    return any(part == "onedrive" or part.startswith("onedrive - ") for part in parts)


def save_data_root(settings_dir, path, env, allow_cloud=False, on_failure=ignore_failure):
    """Create and remember the data folder. Returns "ok", "onedrive" (refused) or "failed"."""
    if not Path(path).is_absolute():
        raise ValueError(f"data folder must be an absolute path: {str(path)!r}")
    if in_onedrive(path, env) and not allow_cloud:
        return "onedrive"
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        update_settings(settings_dir, data_root=str(path),
                        wizard_done=_with_step(settings_dir, "data_folder"))
    except OSError as exc:
        on_failure(exc)
        return "failed"
    return "ok"


def effective_data_root(settings, default):
    """The saved data folder, or `default` when none is saved or the saved one is the pre-rename default."""
    saved = settings["data_root"]
    if not saved or is_legacy_default(saved, default):
        return Path(default)
    return Path(saved)


def save_model_choice(settings_dir, live_tier, final_tier):
    """Save both tier choices (None keeps the recommendation) and mark `hardware` done, in one write."""
    for tier in (live_tier, final_tier):
        if tier is not None and tier not in TIERS:
            raise ValueError(f"unknown tier {tier!r}")
    try:
        update_settings(settings_dir, live_tier=live_tier, final_tier=final_tier,
                        wizard_done=_with_step(settings_dir, "hardware"))
    except OSError:
        return "failed"
    return "ok"


def save_audio_devices(settings_dir, mic_device, speaker_device, on_failure=ignore_failure):
    """Save both device names ("" is the Windows default) and mark `audio` done, in one write."""
    for name in (mic_device, speaker_device):
        if not isinstance(name, str):
            raise ValueError(f"device name must be a string: {name!r}")
    try:
        update_settings(settings_dir, mic_device=mic_device, speaker_device=speaker_device,
                        wizard_done=_with_step(settings_dir, "audio"))
    except OSError as exc:
        on_failure(exc)
        return "failed"
    return "ok"
