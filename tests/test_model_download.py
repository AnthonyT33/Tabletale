import errno
import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
from wizard_fakes import SERVICE_USER, TOK, FakeFetcher, gtx, hub_for

import core.settings
from core.hardware import GpuInfo

PYANNOTE_PATTERNS = ("config.yaml", "pytorch_model.bin")
WHISPER_PATTERNS = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json",
                    "vocabulary.*")
WESPEAKER = "pyannote/wespeaker-voxceleb-resnet34-LM"


def plan(tmp_path, *, gpu="gtx", cores=6, ram=16301, **seed):
    from core.hardware import HardwareFacts, assess
    from core.model_download import models_to_download
    if seed:
        core.settings.update_settings(tmp_path / "s", **seed)
    settings = core.settings.load_settings(tmp_path / "s")
    return models_to_download(settings, assess(HardwareFacts(gtx() if gpu == "gtx" else gpu, cores, ram)))


@pytest.mark.parametrize("case, kwargs, whisper_names", [
    pytest.param("a-gpu", {}, ["large-v3-turbo", "small"], id="a-gtx-final-then-live"),
    pytest.param("b-cpu", {"gpu": None, "cores": 8, "ram": 16384}, ["medium"], id="b-cpu-final-only"),
    pytest.param("c-cpu-live-on", {"gpu": None, "cores": 8, "ram": 16384, "live_transcript": True},
                 ["medium", "base"], id="c-cpu-live-transcript-on"),
    pytest.param("d-same-repo", {"final_tier": "fastest"}, ["small"], id="d-live-and-final-share-a-repo"),
    pytest.param("e-too-new-gpu", {"gpu": GpuInfo("RTX 5090", (12, 0), 32607), "cores": 16, "ram": 65536},
                 ["medium"], id="e-blackwell-downloads-the-cpu-model-only"),
])
def test_the_download_list_is_the_three_speaker_models_then_the_final_then_the_live_whisper_model(
        tmp_path, case, kwargs, whisper_names):
    from core.hf_token import REPOS
    from core.model_download import PYANNOTE_REPOS, WHISPER_REPOS
    d, s = REPOS
    assert PYANNOTE_REPOS == (d, s, WESPEAKER)
    items = plan(tmp_path, **kwargs)
    expected = ([(repo, PYANNOTE_PATTERNS, "pyannote") for repo in (d, s, WESPEAKER)]
                + [(WHISPER_REPOS[name], WHISPER_PATTERNS, "hub") for name in whisper_names])
    assert [(i.repo, tuple(i.patterns), i.cache) for i in items] == expected
    assert len({i.repo for i in items}) == len(items)
    with pytest.raises(AttributeError):
        items[0].repo = "x"


def test_whisper_repos_cover_every_tier_model_and_pyannote_patterns_are_the_loader_files():
    from core.hardware import MODEL_TIERS
    from core.model_download import PYANNOTE_FILES, WHISPER_FILES, WHISPER_REPOS
    names = {name for use in MODEL_TIERS.values() for name in use.values()}
    assert names <= set(WHISPER_REPOS)
    assert all(isinstance(WHISPER_REPOS[name], str) and "/" in WHISPER_REPOS[name] for name in names)
    assert tuple(PYANNOTE_FILES) == PYANNOTE_PATTERNS
    assert tuple(WHISPER_FILES) == WHISPER_PATTERNS


def test_whisper_repos_and_patterns_match_what_faster_whisper_downloads(monkeypatch):
    import faster_whisper.utils as fw_utils
    import huggingface_hub

    from core.hardware import MODEL_TIERS
    from core.model_download import WHISPER_FILES, WHISPER_REPOS
    calls = []

    def record(repo_id, **kwargs):
        calls.append((repo_id, kwargs))
        return "/cache"

    monkeypatch.setattr(huggingface_hub, "snapshot_download", record)
    names = sorted({name for use in MODEL_TIERS.values() for name in use.values()})
    for name in names:
        calls.clear()
        fw_utils.download_model(name)
        assert len(calls) == 1, name
        repo_id, kwargs = calls[0]
        assert repo_id == WHISPER_REPOS[name], name
        assert tuple(kwargs["allow_patterns"]) == tuple(WHISPER_FILES), name


def test_the_pyannote_cache_dir_is_the_environment_key_else_the_home_default_pyannote_reads():
    from pyannote.audio.core import model as pyannote_model
    from pyannote.audio.core import pipeline as pyannote_pipeline

    from core.model_download import PYANNOTE_FILES, pyannote_cache_dir
    assert pyannote_cache_dir({"PYANNOTE_CACHE": "X"}) == "X"
    assert pyannote_cache_dir({}) == os.path.expanduser("~/.cache/torch/pyannote")
    assert pyannote_cache_dir(os.environ) == pyannote_model.CACHE_DIR
    assert set(PYANNOTE_FILES) == {pyannote_model.HF_PYTORCH_WEIGHTS_NAME,
                                   pyannote_model.HF_LIGHTNING_CONFIG_NAME,
                                   pyannote_pipeline.PIPELINE_PARAMS_NAME}


def test_the_pyannote_cache_dir_defaults_under_the_users_home_when_the_key_is_absent(
        tmp_path, monkeypatch):
    from core.model_download import pyannote_cache_dir
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert Path(pyannote_cache_dir({})) == tmp_path / ".cache" / "torch" / "pyannote"
    assert pyannote_cache_dir({"PYANNOTE_CACHE": str(tmp_path / "elsewhere")}) == str(
        tmp_path / "elsewhere")


def _d4_fetcher(items):
    noise = [("README.md", 7), ("sub/config.yaml", 7), ("model.safetensors", 7)]
    d, s, e = (item.repo for item in items[:3])
    files = {
        d: [("config.yaml", 100)] + noise,
        s: [("config.yaml", 100)] + noise + [("pytorch_model.bin", 1000)],
        e: [("config.yaml", 100)] + noise + [("pytorch_model.bin", 1000)],
    }
    for item in items[3:]:
        files[item.repo] = [(name, 10) for name in
                            ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json",
                             "vocabulary.json")] + [("README.md", 7)]
    return FakeFetcher(files=files)


def test_every_repo_is_listed_before_any_download_and_only_the_wanted_files_are_fetched_in_order(
        tmp_path):
    from core.model_download import download_models
    items = plan(tmp_path)
    fetcher, progress = _d4_fetcher(items), []
    cache = str(tmp_path / "pc")
    result = download_models(items, TOK, fetcher, lambda done, total: progress.append((done, total)),
                             {"PYANNOTE_CACHE": cache})
    assert result == "download_done"
    assert fetcher.listings() == [("list", item.repo, TOK) for item in items]
    assert [call[0] for call in fetcher.calls] == ["list"] * 5 + ["fetch"] * 15
    d, s, e, turbo, small = (item.repo for item in items)
    expected = [("fetch", d, "config.yaml", TOK, cache),
                ("fetch", s, "config.yaml", TOK, cache), ("fetch", s, "pytorch_model.bin", TOK, cache),
                ("fetch", e, "config.yaml", TOK, cache), ("fetch", e, "pytorch_model.bin", TOK, cache)]
    for repo in (turbo, small):
        expected += [("fetch", repo, name, TOK, None) for name in
                     ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json",
                      "vocabulary.json")]
    assert fetcher.fetches() == expected
    assert progress == [(0, 2400), (100, 2400), (200, 2400), (1200, 2400), (1300, 2400), (2300, 2400),
                        (2310, 2400), (2320, 2400), (2330, 2400), (2340, 2400), (2350, 2400),
                        (2360, 2400), (2370, 2400), (2380, 2400), (2390, 2400), (2400, 2400)]


def test_a_file_whose_size_is_unknown_counts_as_zero_bytes(tmp_path):
    from core.model_download import download_models
    items = plan(tmp_path)
    fetcher = FakeFetcher(files={items[0].repo: [("config.yaml", None)],
                                 items[1].repo: [("config.yaml", 50)]})
    progress = []
    result = download_models(items, TOK, fetcher, lambda done, total: progress.append((done, total)),
                             {"PYANNOTE_CACHE": str(tmp_path / "pc")})
    assert result == "download_done"
    assert progress[:3] == [(0, 50), (0, 50), (50, 50)]
    assert progress[-1] == (50, 50)


def _exception(kind):
    from core.hf_token import HubError
    return RuntimeError("boom") if kind == "runtime" else HubError(kind)


@pytest.mark.parametrize("where, kind, expected", [
    pytest.param("list", "offline", "download_offline", id="listing-offline"),
    pytest.param("fetch", "offline", "download_offline", id="fetch-offline"),
    pytest.param("fetch", "disk", "download_disk", id="fetch-disk-full"),
    pytest.param("fetch", "gated", "download_refused", id="fetch-gated"),
    pytest.param("fetch", "unauthorized", "download_refused", id="fetch-unauthorized"),
    pytest.param("fetch", "other", "download_failed", id="fetch-other"),
    pytest.param("fetch", "runtime", "download_failed", id="fetch-unexpected-error"),
])
def test_the_first_failure_stops_the_download_and_maps_to_one_plain_kind(tmp_path, where, kind, expected):
    from core.hf_token import REPOS
    from core.model_download import download_models
    d, s = REPOS
    items = plan(tmp_path)
    cache = str(tmp_path / "pc")
    files = {d: [("config.yaml", 10)], s: [("config.yaml", 20)]}
    if where == "list":
        fetcher = FakeFetcher(files=files, list_fail={s: _exception(kind)})
    else:
        fetcher = FakeFetcher(files=files, fail={(s, "config.yaml"): _exception(kind)})
    progress = []
    result = download_models(items, TOK, fetcher, lambda done, total: progress.append((done, total)),
                             {"PYANNOTE_CACHE": cache})
    assert result == expected
    if where == "list":
        assert fetcher.calls == [("list", d, TOK), ("list", s, TOK)]
        assert progress == []
    else:
        assert fetcher.calls[-1] == ("fetch", s, "config.yaml", TOK, cache)
        assert fetcher.fetches() == [("fetch", d, "config.yaml", TOK, cache),
                                     ("fetch", s, "config.yaml", TOK, cache)]
        assert progress == [(0, 30), (10, 30)]


def test_a_repo_that_lists_none_of_the_wanted_files_fails_before_anything_is_fetched(tmp_path):
    from core.model_download import download_models
    items = plan(tmp_path)
    fetcher = FakeFetcher(files={items[2].repo: [("README.md", 7)]})
    progress = []
    result = download_models(items, TOK, fetcher, lambda done, total: progress.append((done, total)),
                             {"PYANNOTE_CACHE": str(tmp_path / "pc")})
    assert result == "download_failed"
    assert fetcher.fetches() == []
    assert progress == []


def _hub_fakes(monkeypatch):
    import huggingface_hub
    monkeypatch.setenv("HF_TOKEN", "hf_fromenv")
    infos, downloads, state = [], [], {"raise": None}

    def fake_model_info(repo_id, **kwargs):
        infos.append((repo_id, kwargs))
        if state["raise"] is not None:
            raise state["raise"]
        return SimpleNamespace(siblings=[SimpleNamespace(rfilename="config.yaml", size=100),
                                         SimpleNamespace(rfilename="x.bin", size=None)])

    def fake_download(repo_id, filename, **kwargs):
        downloads.append((repo_id, filename, kwargs))
        if state["raise"] is not None:
            raise state["raise"]
        return "/c/" + filename

    monkeypatch.setattr(huggingface_hub, "model_info", fake_model_info)
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fake_download)
    return infos, downloads, state


def test_the_real_fetcher_lists_with_file_sizes_and_downloads_with_the_given_token_and_cache(monkeypatch):
    from core.hf_token import REPOS
    from core.model_download import ModelFetcher
    infos, downloads, _ = _hub_fakes(monkeypatch)
    before = dict(os.environ)
    fetcher = ModelFetcher()

    listing = fetcher.list_files(REPOS[1], "hf_tok")
    assert [tuple(pair) for pair in listing] == [("config.yaml", 100), ("x.bin", None)]
    repo_id, kwargs = infos[-1]
    assert repo_id == REPOS[1]
    assert kwargs["token"] == "hf_tok"
    assert kwargs["files_metadata"] is True

    fetcher.fetch(REPOS[1], "x.bin", "hf_tok", "/c")
    repo_id, filename, kwargs = downloads[-1]
    assert (repo_id, filename, kwargs["token"], kwargs["cache_dir"]) == (REPOS[1], "x.bin", "hf_tok", "/c")
    assert not kwargs.get("force_download")

    fetcher.fetch(REPOS[0], "config.json", "hf_tok", None)
    assert downloads[-1][2]["cache_dir"] is None
    assert dict(os.environ) == before


@pytest.mark.parametrize("call", ["fetch", "list_files"])
@pytest.mark.parametrize("name, kind", [
    ("GatedRepoError", "gated"),
    ("ENOSPC", "disk"),
    ("PermissionError", "other"),
    ("requests.ConnectionError", "offline"),
])
def test_the_real_fetcher_wraps_every_failure_as_a_hub_error_with_the_original_as_its_cause(
        monkeypatch, call, name, kind):
    import requests
    from huggingface_hub.errors import GatedRepoError

    from core.hf_token import REPOS, HubError
    from core.model_download import ModelFetcher
    _, _, state = _hub_fakes(monkeypatch)
    state["raise"] = {"GatedRepoError": lambda: GatedRepoError("x"),
                      "ENOSPC": lambda: OSError(errno.ENOSPC, "No space left on device"),
                      "PermissionError": lambda: PermissionError("x"),
                      "requests.ConnectionError": lambda: requests.ConnectionError("x")}[name]()
    fetcher = ModelFetcher()
    with pytest.raises(HubError) as caught:
        if call == "fetch":
            fetcher.fetch(REPOS[0], "config.yaml", "hf_tok", "/c")
        else:
            fetcher.list_files(REPOS[0], "hf_tok")
    assert caught.value.kind == kind
    assert caught.value.__cause__ is state["raise"]
    assert os.environ["HF_TOKEN"] == "hf_fromenv"


class Backend:
    def __init__(self):
        self.calls = []

    def get_password(self, service, username):
        self.calls.append(("get", service, username))
        return "hf_stored1234"

    def set_password(self, service, username, password):
        self.calls.append(("set", service, username, password))

    def delete_password(self, service, username):
        self.calls.append(("delete", service, username))


def test_the_keyring_store_builds_its_backend_once_on_first_use_and_forwards_exact_arguments():
    from core.hf_token import KeyringStore
    made, backend = [], Backend()

    def make():
        made.append(1)
        return backend

    store = KeyringStore(make_backend=make)
    assert made == []
    assert store.get_password("svc", "user") == "hf_stored1234"
    store.set_password("svc", "user", "pw")
    store.delete_password("svc2", "user2")
    assert made == [1]
    assert backend.calls == [("get", "svc", "user"), ("set", "svc", "user", "pw"),
                             ("delete", "svc2", "user2")]


def test_a_missing_keyring_package_is_a_store_failure_not_a_crash(monkeypatch):
    from core.hf_token import KeyringStore, TokenStoreError, check_token, read_token
    for name in [n for n in sys.modules if n.startswith("keyring.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "keyring", None)
    store = KeyringStore()
    with pytest.raises(TokenStoreError):
        read_token(store)
    assert check_token(TOK, hub_for(), store).kind == "token_store_failed"


def test_the_default_keyring_backend_is_windows_credential_manager_never_the_auto_selected_one(
        monkeypatch):
    from core.hf_token import KeyringStore
    created = []

    class WinVaultKeyring:
        def __init__(self):
            self.calls = []
            created.append(self)

        def get_password(self, service, username):
            self.calls.append(("get", service, username))
            return "hf_stored1234"

        def set_password(self, service, username, password):
            self.calls.append(("set", service, username, password))

        def delete_password(self, service, username):
            self.calls.append(("delete", service, username))

    def auto_backend(*args, **kwargs):
        raise AssertionError("the auto-selected keyring backend was used")

    package = types.ModuleType("keyring")
    package.__path__ = []
    package.get_password = package.set_password = package.delete_password = auto_backend
    backends = types.ModuleType("keyring.backends")
    backends.__path__ = []
    windows = types.ModuleType("keyring.backends.Windows")
    windows.WinVaultKeyring = WinVaultKeyring
    package.backends, backends.Windows = backends, windows
    for name, module in (("keyring", package), ("keyring.backends", backends),
                         ("keyring.backends.Windows", windows)):
        monkeypatch.setitem(sys.modules, name, module)

    store = KeyringStore()
    store.set_password(*SERVICE_USER, TOK)
    assert store.get_password(*SERVICE_USER) == "hf_stored1234"
    store.delete_password(*SERVICE_USER)
    assert len(created) == 1
    assert created[0].calls == [("set", *SERVICE_USER, TOK), ("get", *SERVICE_USER),
                                ("delete", *SERVICE_USER)]
