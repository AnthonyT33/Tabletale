"""Checking a Hugging Face token against the gated speaker models and keeping it in a keyring store."""
import re
import shutil
import tempfile
from dataclasses import dataclass

from core.install import ignore_failure

KEYRING_SERVICE = "Tabletale"
LEGACY_KEYRING_SERVICE = "DnD Transcriber"
KEYRING_USER = "huggingface"
REPOS = ("pyannote/speaker-diarization-3.1", "pyannote/segmentation-3.0")

ENV_TOKEN_NAMES = ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")

_TOKEN_FORMAT = re.compile(r"hf_[A-Za-z0-9_-]+")


class HubError(Exception):
    """A Hugging Face failure. `kind` is unauthorized, gated, offline, disk (downloads only) or other."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class TokenStoreError(Exception):
    """The credential store could not be read or changed."""


@dataclass(frozen=True)
class TokenResult:
    kind: str
    repos: tuple = ()
    masked: str = ""


JOIN_URL = "https://huggingface.co/join"
TOKENS_URL = "https://huggingface.co/settings/tokens"


def terms_url(repo):
    return "https://huggingface.co/" + repo


def hub_error_kind(exc):
    """Classify an exception from huggingface_hub or requests as unauthorized, gated, offline or other."""
    import requests
    from huggingface_hub import errors

    if isinstance(exc, errors.LocalEntryNotFoundError):
        return "offline"
    if isinstance(exc, (requests.ConnectionError, requests.Timeout, ConnectionError, TimeoutError)):
        return "offline"
    if isinstance(exc, errors.GatedRepoError):
        return "gated"
    # A requests.Response is falsy for 4xx/5xx, so compare with None rather than testing truth.
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        if exc.response.status_code == 401:
            return "unauthorized"
        if exc.response.status_code == 403:
            return "gated"
    return "other"


class HubClient:
    """The real Hugging Face adapter: every failure becomes a HubError."""

    def whoami(self, token):
        import huggingface_hub
        try:
            return huggingface_hub.HfApi().whoami(token=token)
        except Exception as exc:
            raise HubError(hub_error_kind(exc)) from exc

    def fetch_config(self, repo, token):
        import huggingface_hub
        cache = tempfile.mkdtemp(prefix="hf-check-")
        try:
            return huggingface_hub.hf_hub_download(repo_id=repo, filename="config.yaml",
                                                   token=token, cache_dir=cache)
        except Exception as exc:
            raise HubError(hub_error_kind(exc)) from exc
        finally:
            shutil.rmtree(cache, ignore_errors=True)


class KeyringStore:
    """Windows Credential Manager through keyring; the backend is built on first use."""

    def __init__(self, make_backend=None):
        self._make_backend = make_backend or _windows_backend
        self._backend = None

    def _use(self):
        if self._backend is None:
            self._backend = self._make_backend()
        return self._backend

    def get_password(self, service, username):
        return self._use().get_password(service, username)

    def set_password(self, service, username, password):
        self._use().set_password(service, username, password)

    def delete_password(self, service, username):
        self._use().delete_password(service, username)


def _windows_backend():
    """Always Credential Manager: keyring's auto-selected backend could be a plaintext file."""
    from keyring.backends.Windows import WinVaultKeyring
    return WinVaultKeyring()


def mask_token(token):
    return "hf_…" + token[-4:] if len(token) >= 11 else "hf_…"


def env_token(env):
    """The first non-blank token in the environment (stripped, `HF_TOKEN` first), or None."""
    for name in ENV_TOKEN_NAMES:
        value = env.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _role(whoami):
    auth = whoami.get("auth") if isinstance(whoami, dict) else None
    access = auth.get("accessToken") if isinstance(auth, dict) else None
    return access.get("role") if isinstance(access, dict) else None


def check_token(raw, hub, store, on_failure=ignore_failure):
    """Verify a pasted token against the account and both gated models; store it only if all pass."""
    token = raw.strip()
    if not _TOKEN_FORMAT.fullmatch(token):
        return TokenResult("token_unknown")
    try:
        whoami = hub.whoami(token)
    except HubError as exc:
        on_failure(exc)
        return TokenResult({"unauthorized": "token_unknown",
                            "offline": "token_no_internet"}.get(exc.kind, "token_unexpected"))
    role = _role(whoami)

    outcomes, causes = {}, {}
    for repo in REPOS:
        try:
            hub.fetch_config(repo, token)
            outcomes[repo] = "ok"
        except HubError as exc:
            outcomes[repo] = "other" if exc.kind == "unauthorized" else exc.kind
            causes.setdefault(outcomes[repo], exc)
    kinds = list(outcomes.values())
    gated = tuple(repo for repo in REPOS if outcomes[repo] == "gated")
    if "offline" in kinds:
        on_failure(causes["offline"])
        return TokenResult("token_no_internet")
    if "other" in kinds:
        on_failure(causes["other"])
        return TokenResult("token_unexpected")
    if gated:
        on_failure(causes["gated"])
        if role == "fineGrained" and "ok" not in kinds:
            return TokenResult("token_fine_grained")
        return TokenResult("token_terms", repos=gated)
    try:
        store.set_password(KEYRING_SERVICE, KEYRING_USER, token)
    except Exception as exc:
        on_failure(exc)
        return TokenResult("token_store_failed")
    return TokenResult("token_ok", masked=mask_token(token))


def read_token(store):
    """The stored token (or one saved under the pre-rename service name), or None when there isn't one."""
    try:
        for service in (KEYRING_SERVICE, LEGACY_KEYRING_SERVICE):
            token = store.get_password(service, KEYRING_USER)
            if token is not None:
                return token
    except Exception as exc:
        raise TokenStoreError("could not read the stored token") from exc
    return None


def remove_token(store):
    """Delete the stored token under both service names; a delete that fails only matters if it is still there."""
    for service in (KEYRING_SERVICE, LEGACY_KEYRING_SERVICE):
        _remove_from(store, service)


def _remove_from(store, service):
    try:
        store.delete_password(service, KEYRING_USER)
        return
    except Exception as exc:
        failure = exc
    try:
        remaining = store.get_password(service, KEYRING_USER)
    except Exception as exc:
        raise TokenStoreError("could not remove the stored token") from exc
    if remaining is not None:
        raise TokenStoreError("could not remove the stored token") from failure
