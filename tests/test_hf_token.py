import logging
import os
from pathlib import Path

import pytest

TOK = "hf_SENTINELabcd1234"
READ = {"auth": {"accessToken": {"role": "read"}}}
FG = {"auth": {"accessToken": {"role": "fineGrained"}}}
SERVICE_USER = ("Tabletale", "huggingface")


class FakeHub:
    """`whoami` is a dict to return or a HubError kind to raise; `fetch` maps repo to ok or a kind."""

    def __init__(self, whoami=READ, fetch=None):
        self.whoami_result = whoami
        self.fetch = dict(fetch or {})
        self.calls = []

    def whoami(self, token):
        from core.hf_token import HubError
        self.calls.append(("whoami", token))
        if isinstance(self.whoami_result, str):
            raise HubError(self.whoami_result)
        return self.whoami_result

    def fetch_config(self, repo, token):
        from core.hf_token import HubError
        self.calls.append(("fetch", repo, token))
        outcome = self.fetch.get(repo, "ok")
        if outcome != "ok":
            raise HubError(outcome)
        return "config.yaml"


class FakeStore:
    def __init__(self, data=None, fail=()):
        self.data = dict(data or {})
        self.fail = set(fail)
        self.log = []

    def get_password(self, service, username):
        self.log.append(("get", service, username))
        if "get" in self.fail:
            raise RuntimeError("no keyring backend")
        return self.data.get((service, username))

    def set_password(self, service, username, password):
        self.log.append(("set", service, username))
        if "set" in self.fail:
            raise RuntimeError("no keyring backend")
        self.data[(service, username)] = password

    def delete_password(self, service, username):
        self.log.append(("delete", service, username))
        if "delete" in self.fail:
            raise RuntimeError("no keyring backend")
        self.data.pop((service, username), None)


def hub_for(whoami, d_out, s_out):
    from core.hf_token import REPOS
    return FakeHub(whoami, {REPOS[0]: d_out, REPOS[1]: s_out})


@pytest.mark.parametrize("raw", ["", "   ", "hello", "hf_", "hf_ab cd", "hf_ab\x00"])
def test_a_malformed_token_is_not_recognised_without_touching_the_hub_or_the_store(raw):
    from core.hf_token import check_token
    hub, store = FakeHub(), FakeStore()
    result = check_token(raw, hub, store)
    assert result.kind == "token_unknown"
    assert hub.calls == []
    assert store.log == []


@pytest.mark.parametrize("raw, sent", [(" hf_valid123 \n", "hf_valid123"), ("hf_A-b_9", "hf_A-b_9")])
def test_a_pasted_token_is_stripped_and_that_exact_text_goes_to_the_hub_and_the_store(raw, sent):
    from core.hf_token import REPOS, check_token
    hub, store = FakeHub(), FakeStore()
    assert check_token(raw, hub, store).kind == "token_ok"
    assert hub.calls == [("whoami", sent), ("fetch", REPOS[0], sent), ("fetch", REPOS[1], sent)]
    assert store.data == {SERVICE_USER: sent}


@pytest.mark.parametrize("kind, expected", [
    ("unauthorized", "token_unknown"), ("offline", "token_no_internet"),
    ("other", "token_unexpected"), ("gated", "token_unexpected")])
def test_a_failed_account_lookup_maps_to_one_message_and_never_checks_the_models(kind, expected):
    from core.hf_token import check_token
    hub, store = FakeHub(kind), FakeStore()
    assert check_token(TOK, hub, store).kind == expected
    assert hub.calls == [("whoami", TOK)]
    assert store.log == []


T3_ROWS = [
    pytest.param("ok", "ok", "token_ok", (), id="both-ok"),
    pytest.param("gated", "ok", "token_terms", (0,), id="first-gated"),
    pytest.param("ok", "gated", "token_terms", (1,), id="second-gated"),
    pytest.param("gated", "gated", "token_terms", (0, 1), id="both-gated"),
    pytest.param("gated", "offline", "token_no_internet", (), id="gated-then-offline"),
    pytest.param("other", "gated", "token_unexpected", (), id="other-then-gated"),
    pytest.param("other", "offline", "token_no_internet", (), id="other-then-offline"),
    pytest.param("unauthorized", "ok", "token_unexpected", (), id="unauthorized-fetch"),
]


@pytest.mark.parametrize("d_out, s_out, kind, repo_indexes", T3_ROWS)
def test_both_models_are_always_checked_and_outcomes_combine_with_the_documented_precedence(
        d_out, s_out, kind, repo_indexes):
    from core.hf_token import KEYRING_SERVICE, KEYRING_USER, REPOS, check_token
    hub, store = hub_for(READ, d_out, s_out), FakeStore()
    result = check_token(TOK, hub, store)
    assert result.kind == kind
    assert result.repos == tuple(REPOS[i] for i in repo_indexes)
    assert hub.calls == [("whoami", TOK), ("fetch", REPOS[0], TOK), ("fetch", REPOS[1], TOK)]
    if kind == "token_ok":
        assert (KEYRING_SERVICE, KEYRING_USER) == SERVICE_USER
        assert result.masked == "hf_…1234"
        assert store.data == {SERVICE_USER: TOK}
        assert store.log == [("set", *SERVICE_USER)]
    else:
        assert result.masked == ""
        assert store.log == []


@pytest.mark.parametrize("whoami, d_out, s_out, kind, repo_indexes", [
    pytest.param(FG, "gated", "gated", "token_fine_grained", (), id="fine-grained-nothing-open"),
    pytest.param(FG, "ok", "gated", "token_terms", (1,), id="fine-grained-one-open"),
    pytest.param(FG, "ok", "ok", "token_ok", (), id="fine-grained-both-open"),
    pytest.param({}, "gated", "gated", "token_terms", (0, 1), id="empty-whoami"),
    pytest.param({"auth": "x"}, "gated", "gated", "token_terms", (0, 1), id="auth-not-a-dict"),
    pytest.param([], "gated", "gated", "token_terms", (0, 1), id="whoami-not-a-dict"),
    pytest.param({"auth": {"accessToken": "x"}}, "gated", "gated", "token_terms", (0, 1),
                 id="token-not-a-dict"),
    pytest.param({"auth": {"accessToken": {"role": "write"}}}, "gated", "gated", "token_terms",
                 (0, 1), id="write-role"),
])
def test_only_a_fine_grained_role_with_no_open_model_is_reported_as_fine_grained(
        whoami, d_out, s_out, kind, repo_indexes):
    from core.hf_token import REPOS, check_token
    result = check_token(TOK, hub_for(whoami, d_out, s_out), FakeStore())
    assert result.kind == kind
    assert result.repos == tuple(REPOS[i] for i in repo_indexes)


def test_a_failed_check_keeps_the_previously_stored_token():
    from core.hf_token import check_token
    store = FakeStore({SERVICE_USER: "hf_oldtoken9999"})
    result = check_token(TOK, hub_for(READ, "gated", "ok"), store)
    assert result.kind == "token_terms"
    assert store.data == {SERVICE_USER: "hf_oldtoken9999"}
    assert [entry[0] for entry in store.log if entry[0] in ("set", "delete")] == []


def test_a_store_that_cannot_save_gives_a_plain_result_instead_of_raising():
    from core.hf_token import check_token
    store = FakeStore(fail={"set"})
    result = check_token(TOK, hub_for(READ, "ok", "ok"), store)
    assert result.kind == "token_store_failed"
    assert result.masked == ""
    assert store.data == {}


T7_CASES = [
    pytest.param(TOK, READ, d, s, set(), id=f"t3-{i}") for i, (d, s) in enumerate(
        [("ok", "ok"), ("gated", "ok"), ("ok", "gated"), ("gated", "gated"),
         ("gated", "offline"), ("other", "gated"), ("other", "offline"),
         ("unauthorized", "ok")])
] + [
    pytest.param("hf_SENTINEL abcd", READ, "ok", "ok", set(), id="malformed"),
    pytest.param(TOK, READ, "ok", "ok", {"set"}, id="store-failed"),
]


@pytest.mark.parametrize("raw, whoami, d_out, s_out, fail", T7_CASES)
def test_the_token_never_appears_in_a_result_a_log_the_output_or_any_file(
        raw, whoami, d_out, s_out, fail, tmp_path, caplog, capsys):
    from core.hf_token import check_token
    from core.wizard import mark_done, save_data_root
    caplog.set_level(logging.DEBUG)
    result = check_token(raw, hub_for(whoami, d_out, s_out), FakeStore(fail=fail))
    mark_done(tmp_path / "cfg", "welcome")
    save_data_root(tmp_path / "cfg", tmp_path / "data", {})
    captured = capsys.readouterr()
    assert "SENTINEL" not in repr(result)
    assert "SENTINEL" not in str(result)
    assert "SENTINEL" not in caplog.text
    assert "SENTINEL" not in captured.out + captured.err
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"SENTINEL" not in path.read_bytes(), path


@pytest.mark.parametrize("token, masked", [
    ("hf_abcdefgh1234", "hf_…1234"),
    ("hf_12345678", "hf_…5678"),
    ("hf_1234567", "hf_…"),
    ("hf_abc", "hf_…"),
])
def test_a_masked_token_shows_only_the_last_four_characters_and_only_when_long_enough(token, masked):
    from core.hf_token import mask_token
    assert mask_token(token) == masked


@pytest.mark.parametrize("action, data, fail, expected", [
    ("read", {SERVICE_USER: "hf_stored1234"}, set(), "hf_stored1234"),
    ("read", {}, set(), None),
    ("read", {}, {"get"}, "error"),
    ("remove", {SERVICE_USER: "hf_stored1234"}, set(), "removed"),
    ("remove", {}, {"delete"}, "removed"),
    ("remove", {SERVICE_USER: "hf_stored1234"}, {"delete"}, "error"),
    ("remove", {SERVICE_USER: "hf_stored1234"}, {"delete", "get"}, "error"),
])
def test_reading_and_removing_the_stored_token_report_a_failure_only_when_it_really_failed(
        action, data, fail, expected):
    from core.hf_token import TokenStoreError, read_token, remove_token
    store = FakeStore(data, fail)
    call = read_token if action == "read" else remove_token
    if expected == "error":
        with pytest.raises(TokenStoreError) as caught:
            call(store)
        assert "hf_stored" not in str(caught.value)
        return
    result = call(store)
    if action == "read":
        assert result == expected
    else:
        assert store.data == {}


def _response(status):
    import requests
    response = requests.Response()
    response.status_code = status
    return response


def _build(name, status):
    import requests
    from huggingface_hub import errors as hf
    response = None if status is None else _response(status)
    if name == "requests.HTTPError":
        return requests.HTTPError("x", response=response)
    if name in ("GatedRepoError", "RepositoryNotFoundError", "HfHubHTTPError"):
        return getattr(hf, name)("x", response=response)
    if name in ("LocalEntryNotFoundError", "OfflineModeIsEnabled"):
        return getattr(hf, name)("x")
    if name in ("requests.ConnectionError", "requests.Timeout"):
        return getattr(requests, name.split(".")[1])("x")
    return {"ConnectionError": ConnectionError, "TimeoutError": TimeoutError,
            "PermissionError": PermissionError, "ValueError": ValueError}[name]("x")


@pytest.mark.parametrize("name, status, kind", [
    ("GatedRepoError", 403, "gated"),
    ("RepositoryNotFoundError", 404, "other"),
    ("requests.HTTPError", 401, "unauthorized"),
    ("HfHubHTTPError", 401, "unauthorized"),
    ("HfHubHTTPError", 403, "gated"),
    ("HfHubHTTPError", 500, "other"),
    ("HfHubHTTPError", None, "other"),
    ("requests.HTTPError", None, "other"),
    ("LocalEntryNotFoundError", None, "offline"),
    ("requests.ConnectionError", None, "offline"),
    ("requests.Timeout", None, "offline"),
    ("OfflineModeIsEnabled", None, "offline"),
    ("ConnectionError", None, "offline"),
    ("TimeoutError", None, "offline"),
    ("PermissionError", None, "other"),
    ("ValueError", None, "other"),
])
def test_hub_errors_are_classified_with_real_huggingface_and_requests_exceptions(name, status, kind):
    from core.hf_token import hub_error_kind
    assert hub_error_kind(_build(name, status)) == kind


def test_the_real_hub_client_uses_a_throwaway_cache_and_the_given_token_never_the_environment(
        monkeypatch):
    import huggingface_hub
    from huggingface_hub.errors import GatedRepoError

    from core.hf_token import REPOS, HubClient, HubError
    monkeypatch.setenv("HF_TOKEN", "hf_fromenv")
    whoami_tokens, downloads, state = [], [], {"raise": None}

    def fake_whoami(self, token=None, **kwargs):
        whoami_tokens.append(token)
        return {"name": "me"}

    def fake_download(**kwargs):
        cache = Path(kwargs["cache_dir"])
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "config.yaml").write_text("x", encoding="utf-8")
        downloads.append(kwargs)
        if state["raise"]:
            raise state["raise"]
        return str(cache / "config.yaml")

    monkeypatch.setattr(huggingface_hub.HfApi, "whoami", fake_whoami)
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fake_download)
    client = HubClient()

    assert client.whoami("hf_tok") == {"name": "me"}
    assert whoami_tokens == ["hf_tok"]

    client.fetch_config(REPOS[0], "hf_tok")
    first = downloads[-1]
    assert (first["repo_id"], first["filename"], first["token"]) == (REPOS[0], "config.yaml", "hf_tok")
    assert first["cache_dir"] is not None
    assert not Path(first["cache_dir"]).exists()

    state["raise"] = GatedRepoError("x")
    with pytest.raises(HubError) as caught:
        client.fetch_config(REPOS[1], "hf_tok")
    assert caught.value.kind == "gated"
    assert caught.value.__cause__ is state["raise"]
    assert not Path(downloads[-1]["cache_dir"]).exists()
    assert downloads[-1]["cache_dir"] != first["cache_dir"]
    assert os.environ["HF_TOKEN"] == "hf_fromenv"
