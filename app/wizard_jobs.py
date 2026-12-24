"""Wizard background jobs: the hardware probe, the torch plan and the model download, run off the UI thread."""
from app.messages import MESSAGES, TIER_NAMES
from app.wizard_render import model_names
from core.hardware import HardwareFacts, assess, effective_tiers, torch_plan
from core.hf_token import TokenStoreError, read_token
from core.model_download import download_models, models_to_download
from core.settings import live_transcript_enabled, load_settings


def _count(value, minimum):
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def facts(deps, tolerate_gpu_failure=False):
    cores = deps.cpu_count()
    cores = cores if _count(cores, 1) else 1
    ram = deps.probe_ram_mb()
    ram_known = _count(ram, 0)
    try:
        gpu = deps.probe_gpu()
    except Exception:
        if not tolerate_gpu_failure:
            raise
        gpu = None
    return HardwareFacts(gpu, cores, ram if ram_known else 0), ram_known


def probe(deps, settings_dir, on_failure):
    try:
        hw, ram_known = facts(deps)
        assessment = assess(hw)
        settings = load_settings(settings_dir)
        live, final = effective_tiers(settings, assessment)
        lines = [MESSAGES[assessment.text_key].format(**assessment.text_params)]
        if ram_known:
            lines.append(MESSAGES["hw_summary"].format(**assessment.summary_params))
        if live_transcript_enabled(settings, assessment.gpu_usable):
            lines.append(MESSAGES["hw_tier_live"].format(tier=TIER_NAMES[live]))
        lines.append(MESSAGES["hw_tier_final"].format(tier=TIER_NAMES[final]))
        return tuple(lines)
    except Exception as exc:
        on_failure(exc)
        return (MESSAGES["hw_probe_failed"],)


def plan(deps):
    try:
        gpu = deps.probe_gpu()
    except Exception:
        gpu = None
    return torch_plan(gpu)


def download(deps, settings_dir, report, on_failure):
    try:
        token = read_token(deps.store)
    except TokenStoreError as exc:
        on_failure(exc)
        token = None
    if not token:
        return "download_no_token"
    hw, _ = facts(deps, tolerate_gpu_failure=True)
    items = models_to_download(load_settings(settings_dir), assess(hw))
    models = model_names(items)
    return download_models(items, token, deps.fetcher, lambda done, total: report(done, total, models),
                           deps.env, on_failure=on_failure)
