"""Wizard data: the page list, links, injected dependencies, the render state and the pure status helpers."""
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from app.messages import MESSAGES
from core.devices import DeviceList
from core.hf_token import (JOIN_URL, REPOS, TOKENS_URL, TokenStoreError, read_token, terms_url)
from core.settings import load_settings
from core.wizard import STEPS, effective_data_root, step_status

PAGES = STEPS
VERIFY = "verify_download"
INSTALL = "install"
AUDIO = "audio"
CAMPAIGN = "campaign"

_TERMS_LINKS = tuple((MESSAGES["link_terms"].format(model=repo), terms_url(repo)) for repo in REPOS)
LINKS = {
    "hf_account": ((MESSAGES["link_join"], JOIN_URL),),
    "model_terms": _TERMS_LINKS,
    "create_token": ((MESSAGES["link_tokens"], TOKENS_URL),),
    VERIFY: ((MESSAGES["link_tokens"], TOKENS_URL),) + _TERMS_LINKS,
}
MB = 1048576


def token_saved(store):
    """Whether the store holds a token; no store, no token or an unreadable store all count as no."""
    if store is None:
        return False
    try:
        return bool(read_token(store))
    except TokenStoreError:
        return False


def page_status(settings, saved):
    status = step_status(settings, saved)
    return {page: status[page] for page in PAGES}


def needs_wizard(settings_dir, store):
    """Whether any of the wizard's pages is not done yet, or no token is stored."""
    return not all(page_status(load_settings(settings_dir), token_saved(store)).values())


def data_root_for(settings_dir, default):
    """The saved data folder, or `default` when none is saved."""
    return effective_data_root(load_settings(settings_dir), default)


@dataclass(frozen=True)
class WizardDeps:
    open_url: Callable[[str], bool]
    submit: Callable[[Callable[[], Any]], Any]
    env: Mapping[str, str]
    probe_gpu: Callable[[], Any]
    cpu_count: Callable[[], Any]
    probe_ram_mb: Callable[[], Any]
    store: Any = None
    hub: Any = None
    fetcher: Any = None
    installer: Any = None
    list_devices: Callable[[], DeviceList] = None
    make_source: Callable[[str, str], Any] = None
    clock: Callable[[], float] = time.monotonic


@dataclass(frozen=True)
class WizardState:
    step: str = None
    title: str = ""
    body: str = ""
    position: str = ""
    links: tuple = ()
    folder: str = ""
    hardware_lines: tuple = ()
    notice: str = ""
    busy: bool = False
    back_enabled: bool = False
    next_enabled: bool = False
    next_label: str = "Next"
    modal: str = None
    modal_text: str = ""
    finished: bool = False
    token_line: str = ""
    token_ok: bool = False
    check_enabled: bool = False
    env_offer: str = ""
    use_env_enabled: bool = False
    download_enabled: bool = False
    download_label: str = "Download"
    download_line: str = ""
    progress: int = None
    progress_busy: bool = False
    install_plan: str = ""
    install_enabled: bool = False
    install_label: str = "Install"
    install_line: str = ""
    mic_options: tuple = ()
    output_options: tuple = ()
    mic_index: int = 0
    output_index: int = 0
    audio_enabled: bool = False
    testing: bool = False
    test_label: str = "Test"
    meters: tuple = ()
    audio_line: str = ""
    audio_notice: str = ""
    campaign_name: str = ""
    players: tuple = ()
    campaign_enabled: bool = False
    campaign_notice: str = ""
    on_call: str = ""
    glossary: str = ""
