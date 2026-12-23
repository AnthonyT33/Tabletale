import http.client
import io
import json
import socket
import ssl
import urllib.error
import urllib.request

import pytest
from update_fakes import (BODY, FakeClient, api_release, checksum_url, installed_app, installer_url,
                          set_app_version)

@pytest.mark.parametrize("text, expected", [
    ("1.2.3", (1, 2, 3)), ("0.0.0", (0, 0, 0)), ("10.20.30", (10, 20, 30)), ("0.10.0", (0, 10, 0)),
    ("01.2.3", None), ("1.2", None), ("1.2.3.4", None), ("1.2.3rc1", None), (" 1.2.3", None),
    ("1.2.3\n", None), ("v1.2.3", None), ("", None), ("1.2.3-rc1", None)])
def test_parse_version_accepts_plain_x_y_z_as_an_int_tuple_and_nothing_else(text, expected):
    from core.update_check import parse_version
    assert parse_version(text) == expected


def make(mutate=None, **kwargs):
    data = api_release(**kwargs)
    if mutate is not None:
        mutate(data)
    return data


def drop_asset(data, ending):
    data["assets"] = [a for a in data["assets"] if not a["name"].endswith(ending)]


def rename_assets(data, name_for):
    for asset in data["assets"]:
        asset["name"] = name_for(asset["name"])


def set_url(data, index, url):
    data["assets"][index]["browser_download_url"] = url


def set_size(data, size):
    data["assets"][0]["size"] = size


def only_installer_is_a_zip(data):
    data["assets"][0]["name"] += ".zip"


def test_parse_release_returns_the_release_for_the_valid_payload_with_the_body_urls_and_size_verbatim():
    from core.update_check import parse_release
    release = parse_release(api_release())
    assert release is not None
    assert release.version == "0.2.0"
    assert release.notes == BODY
    assert release.installer_url == installer_url()
    assert release.checksum_url == checksum_url()
    assert release.size == 1572864


def test_parse_release_notes_are_empty_unless_the_body_is_a_string():
    from core.update_check import parse_release
    assert parse_release(make(lambda d: d.update(body=None))).notes == ""
    assert parse_release(make(lambda d: d.pop("body"))).notes == ""
    assert parse_release(make(lambda d: d.update(body=5))).notes == ""
    assert parse_release(make(lambda d: d.update(body=""))).notes == ""


@pytest.mark.parametrize("name, mutate", [
    ("tag without v", lambda d: d.update(tag_name="0.2.0")),
    ("tag with a prerelease suffix", lambda d: d.update(tag_name="v0.2.0-rc1")),
    ("tag with a missing part", lambda d: d.update(tag_name="v0.2")),
    ("tag with a capital V", lambda d: d.update(tag_name="V0.2.0")),
    ("draft", lambda d: d.update(draft=True)),
    ("prerelease", lambda d: d.update(prerelease=True)),
    ("no installer asset", lambda d: drop_asset(d, ".exe")),
    ("no checksum asset", lambda d: drop_asset(d, ".sha256")),
    ("only a zipped installer", only_installer_is_a_zip),
    ("assets of another version", lambda d: rename_assets(d, lambda n: n.replace("0.2.0", "0.2.1"))),
    ("no assets", lambda d: d.update(assets=[])),
    ("installer on a foreign host", lambda d: set_url(d, 0, "https://evil.example/Tabletale-Setup-0.2.0.exe")),
    ("checksum on a foreign host", lambda d: set_url(d, 1, "https://evil.example/Tabletale-Setup-0.2.0.exe.sha256")),
    ("host that only starts with github.com", lambda d: set_url(
        d, 0, "https://github.com.evil.example/Tabletale-Setup-0.2.0.exe")),
    ("plain http", lambda d: set_url(d, 0, "http://github.com/x/Tabletale-Setup-0.2.0.exe")),
    ("installer size zero", lambda d: set_size(d, 0)),
    ("installer size a string", lambda d: set_size(d, "1572864")),
    ("installer size missing", lambda d: d["assets"][0].pop("size")),
])
def test_parse_release_rejects_a_payload_that_is_not_one_publishable_matching_release(name, mutate):
    from core.update_check import parse_release
    assert parse_release(make(mutate)) is None, name


def test_parse_release_rejects_payloads_that_are_not_a_json_object():
    from core.update_check import parse_release
    for junk in (None, [], "v0.2.0", 5, [api_release()]):
        assert parse_release(junk) is None, junk


@pytest.mark.parametrize("latest, current, skipped, expected", [
    ("0.2.0", "0.1.0", None, True),
    ("0.1.0", "0.1.0", None, False),
    ("0.0.9", "0.1.0", None, False),
    ("0.2.0", "0.1.0", "0.2.0", False),
    ("0.3.0", "0.1.0", "0.2.0", True),
    ("0.2.0", "0.1.0", "0.3.0", False),
    ("0.10.0", "0.9.0", None, True),
    ("1.0.0", "0.99.99", None, True),
])
def test_should_offer_compares_versions_as_numbers_and_honours_the_skipped_release(
        latest, current, skipped, expected):
    from core.update_check import should_offer
    assert should_offer(latest, current, skipped) is expected


def installed(tmp_path, version="0.1.0"):
    return installed_app(tmp_path, version)


def test_check_for_update_returns_the_newer_release_after_exactly_one_latest_request_when_installed(tmp_path):
    from core.update_check import LATEST_URL, check_for_update
    client = FakeClient()
    release = check_for_update(client, installed(tmp_path), None, platform="win32")
    assert release.version == "0.2.0"
    assert release.notes == BODY
    assert client.calls == [("get_json", LATEST_URL)]


def test_check_for_update_returns_none_for_a_release_that_is_not_newer_or_is_skipped(tmp_path):
    from core.update_check import check_for_update
    app_dir = installed(tmp_path)
    assert check_for_update(FakeClient(), app_dir, "0.2.0", platform="win32") is None
    assert check_for_update(FakeClient(release_version="0.1.0"), app_dir, None, platform="win32") is None
    assert check_for_update(FakeClient(release_version="0.0.9"), app_dir, None, platform="win32") is None
    assert check_for_update(FakeClient(release_version="0.3.0"), app_dir, "0.2.0", platform="win32").version == "0.3.0"


def test_check_for_update_never_calls_the_client_off_windows_in_a_dev_checkout_or_with_an_unknown_version(tmp_path):
    from core.update_check import check_for_update
    app_dir = installed(tmp_path / "ok")

    client = FakeClient()
    assert check_for_update(client, app_dir, None, platform="linux") is None
    assert client.calls == []

    dev = tmp_path / "dev"
    dev.mkdir()
    (dev / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n', encoding="utf-8")
    assert check_for_update(client, dev, None, platform="win32") is None
    assert client.calls == []

    set_app_version(app_dir, "0.1.0rc1")
    assert check_for_update(client, app_dir, None, platform="win32") is None
    assert client.calls == []

    (app_dir / "pyproject.toml").unlink()
    assert check_for_update(client, app_dir, None, platform="win32") is None
    assert client.calls == []

    (app_dir / "pyproject.toml").write_text("this is [not toml", encoding="utf-8")
    assert check_for_update(client, app_dir, None, platform="win32") is None
    assert client.calls == []


def test_check_for_update_swallows_every_failure_of_the_client(tmp_path):
    from core.update_check import UpdateError, check_for_update
    app_dir = installed(tmp_path)
    for error in (UpdateError("offline"), UpdateError("server"), ValueError("bad"), RuntimeError("boom"),
                  OSError("socket")):
        client = FakeClient(json_error=error)
        assert check_for_update(client, app_dir, None, platform="win32") is None
        assert client.kinds() == ["get_json"]


class FakeResponse:
    def __init__(self, body=b"", status=200, headers=None):
        self._body = io.BytesIO(body)
        self.length = len(body)
        self.status = status
        self.code = status
        self.headers = http.client.HTTPMessage()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read(self, size=-1):
        return self._body.read(size)

    def getcode(self):
        return self.status

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def info(self):
        return self.headers

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeUrlopen:
    """Stands in for urllib.request.urlopen: records the Request and either answers or raises."""

    def __init__(self, answer=None, error=None):
        self.answer = answer
        self.error = error
        self.requests = []
        self.kwargs = []

    def __call__(self, request, *args, **kwargs):
        self.requests.append(request)
        self.kwargs.append({"args": args, **kwargs})
        if self.error is not None:
            raise self.error
        return self.answer


def patched(monkeypatch, answer=None, error=None):
    fake = FakeUrlopen(answer, error)
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return fake


def sent_headers(request):
    return {name.lower(): value for name, value in request.header_items()}


def test_the_client_sends_only_a_fixed_user_agent_and_the_json_accept_header_to_the_latest_url(monkeypatch):
    from core import update_check
    from core.update_check import LATEST_URL, UrllibClient
    fake = patched(monkeypatch, FakeResponse(json.dumps({"tag_name": "v9.9.9"}).encode()))

    assert UrllibClient().get_json(LATEST_URL) == {"tag_name": "v9.9.9"}

    request, = fake.requests
    assert request.full_url == LATEST_URL
    assert sent_headers(request) == {"user-agent": "Tabletale", "accept": "application/vnd.github+json"}
    assert update_check.USER_AGENT == "Tabletale"
    assert request.data is None and request.get_method() == "GET"
    kwargs = fake.kwargs[0]
    timeout = kwargs.get("timeout", kwargs["args"][1] if len(kwargs["args"]) > 1 else None)
    assert timeout == update_check.TIMEOUT_S == 15
    context = kwargs.get("context")
    if context is not None:
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_the_client_asks_for_assets_with_the_octet_stream_accept_header_and_still_no_identity(monkeypatch):
    from core.update_check import UrllibClient
    url = installer_url()
    fake = patched(monkeypatch, FakeResponse(b"0123456789", headers={"Content-Length": "10"}))
    assert UrllibClient().get_bytes(url, 1024) == b"0123456789"
    assert sent_headers(fake.requests[0]) == {"user-agent": "Tabletale", "accept": "application/octet-stream"}

    fake = patched(monkeypatch, FakeResponse(b"0123456789", headers={"Content-Length": "10"}))
    chunks, total = UrllibClient().stream(url)
    assert b"".join(chunks) == b"0123456789"
    assert total == 10
    assert fake.requests[0].full_url == url
    assert sent_headers(fake.requests[0]) == {"user-agent": "Tabletale", "accept": "application/octet-stream"}


HF_URL = "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/abc/model.gguf"


def partial_answer(content_range):
    return FakeResponse(b"56789", status=206, headers={"Content-Range": content_range})


@pytest.mark.parametrize("start, answer, expected", [
    pytest.param(0, lambda: FakeResponse(b"0123456789"), (b"0123456789", 0), id="from-the-start"),
    pytest.param(5, lambda: partial_answer("bytes 5-9/10"), (b"56789", 5), id="matching-206"),
    pytest.param(5, lambda: FakeResponse(b"0123456789"), (b"0123456789", 0), id="200-restarts"),
    pytest.param(5, lambda: partial_answer("bytes 3-9/10"), "server", id="206-at-another-offset"),
    pytest.param(5, lambda: urllib.error.HTTPError(HF_URL, 503, "Unavailable", {}, io.BytesIO(b"")), "server",
                 id="http-503"),
])
def test_stream_from_asks_for_the_rest_and_says_where_the_answer_begins(monkeypatch, start, answer, expected):
    from core.update_check import UpdateError, UrllibClient
    monkeypatch.setenv("HF_TOKEN", "hf_" + "secret" * 5)  # split so the publish leak check finds no token
    given = answer()
    failing = isinstance(given, Exception)
    fake = patched(monkeypatch, error=given) if failing else patched(monkeypatch, given)

    if expected == "server":
        with pytest.raises(UpdateError) as caught:
            UrllibClient().stream_from(HF_URL, start)
        assert caught.value.kind == "server"
    else:
        chunks, start_used = UrllibClient().stream_from(HF_URL, start)
        assert (b"".join(chunks), start_used) == expected

    request, = fake.requests
    assert request.full_url == HF_URL
    wanted = {"user-agent": "Tabletale", "accept": "application/octet-stream"}
    if start:
        wanted["range"] = f"bytes={start}-"
    assert sent_headers(request) == wanted


@pytest.mark.parametrize("error, kind", [
    (urllib.error.URLError(socket.gaierror(-2, "Name or service not known")), "offline"),
    (urllib.error.URLError(ConnectionRefusedError()), "offline"),
    (TimeoutError("timed out"), "offline"),
    (ConnectionResetError(), "offline"),
    (urllib.error.HTTPError("https://api.github.com/x", 403, "rate limit exceeded", {}, io.BytesIO(b"")), "server"),
    (urllib.error.HTTPError("https://api.github.com/x", 404, "Not Found", {}, io.BytesIO(b"")), "server"),
    (urllib.error.HTTPError("https://api.github.com/x", 502, "Bad Gateway", {}, io.BytesIO(b"")), "server"),
])
def test_the_client_maps_a_network_failure_to_offline_and_an_http_error_answer_to_server(monkeypatch, error, kind):
    from core.update_check import LATEST_URL, UpdateError, UrllibClient
    patched(monkeypatch, error=error)
    with pytest.raises(UpdateError) as caught:
        UrllibClient().get_json(LATEST_URL)
    assert caught.value.kind == kind


def test_the_client_maps_a_200_answer_that_is_not_json_to_server(monkeypatch):
    from core.update_check import LATEST_URL, UpdateError, UrllibClient
    patched(monkeypatch, FakeResponse(b"not json"))
    with pytest.raises(UpdateError) as caught:
        UrllibClient().get_json(LATEST_URL)
    assert caught.value.kind == "server"
