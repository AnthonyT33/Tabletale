"""Which speech models the app needs, and downloading them file by file with resume."""
import errno
import os
from dataclasses import dataclass
from fnmatch import fnmatchcase

from core.hardware import effective_tiers, model_for
from core.hf_token import REPOS, HubError, hub_error_kind
from core.install import ignore_failure
from core.settings import live_transcript_enabled

PYANNOTE_REPOS = REPOS + ("pyannote/wespeaker-voxceleb-resnet34-LM",)
PYANNOTE_FILES = ("config.yaml", "pytorch_model.bin")
WHISPER_FILES = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*")
WHISPER_REPOS = {
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
    "medium": "Systran/faster-whisper-medium",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}

_FAILURES = {"offline": "download_offline", "disk": "download_disk",
             "gated": "download_refused", "unauthorized": "download_refused"}


@dataclass(frozen=True)
class ModelItem:
    """One repo to fetch: the file patterns wanted and which cache holds it ("pyannote" or "hub")."""
    repo: str
    patterns: tuple
    cache: str


def pyannote_cache_dir(env):
    """Where pyannote looks for models: `PYANNOTE_CACHE` from `env`, else its default under the home folder."""
    if "PYANNOTE_CACHE" in env:
        return env["PYANNOTE_CACHE"]
    return os.path.expanduser("~/.cache/torch/pyannote")


def models_to_download(settings, assessment):
    """The speaker models, then the final Whisper model, then the live one if it is used and differs."""
    live_tier, final_tier = effective_tiers(settings, assessment)
    items = [ModelItem(repo, PYANNOTE_FILES, "pyannote") for repo in PYANNOTE_REPOS]
    names = [model_for("final", final_tier)]
    if live_transcript_enabled(settings, assessment.gpu_usable):
        names.append(model_for("live", live_tier))
    for name in dict.fromkeys(names):
        items.append(ModelItem(WHISPER_REPOS[name], WHISPER_FILES, "hub"))
    return items


def download_models(items, token, fetcher, on_progress, env, on_failure=ignore_failure):
    """Fetch every wanted file of every item; returns download_done or the kind of the first failure."""
    try:
        plan = []
        for item in items:
            wanted = [(name, size or 0) for name, size in fetcher.list_files(item.repo, token)
                      if any(fnmatchcase(name, pattern) for pattern in item.patterns)]
            if not wanted:
                return "download_failed"
            cache_dir = pyannote_cache_dir(env) if item.cache == "pyannote" else None
            plan.extend((item.repo, name, size, cache_dir) for name, size in wanted)
        total = sum(size for _, _, size, _ in plan)
        done = 0
        on_progress(done, total)
        for repo, name, size, cache_dir in plan:
            fetcher.fetch(repo, name, token, cache_dir)
            done += size
            on_progress(done, total)
    except HubError as exc:
        on_failure(exc)
        return _FAILURES.get(exc.kind, "download_failed")
    except Exception as exc:
        on_failure(exc)
        return "download_failed"
    return "download_done"


def _hub_failure(exc):
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return HubError("disk")
    return HubError(hub_error_kind(exc))


class ModelFetcher:
    """The real Hugging Face adapter: every failure becomes a HubError with the original as its cause."""

    def list_files(self, repo, token):
        import huggingface_hub
        try:
            info = huggingface_hub.model_info(repo, token=token, files_metadata=True)
            return [(sibling.rfilename, sibling.size) for sibling in info.siblings]
        except Exception as exc:
            raise _hub_failure(exc) from exc

    def fetch(self, repo, name, token, cache_dir):
        import huggingface_hub
        try:
            return huggingface_hub.hf_hub_download(repo_id=repo, filename=name, token=token,
                                                   cache_dir=cache_dir)
        except Exception as exc:
            raise _hub_failure(exc) from exc
