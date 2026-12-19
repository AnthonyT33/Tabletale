"""The local engine client: loopback guard, request shape, streamed reply, cancel, deadline and error mapping."""
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

KEY = "test-key-0123456789abcdef"
SYSTEM = "zzSYSTEMtext rules for the model"
USER = "qqUSERtext the transcript"
SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"],
          "additionalProperties": False}
KINDS = ("offline", "server", "stalled", "deadline", "cancelled")
DONE = "data: [DONE]"


def delta(content):
    return "data: " + json.dumps({"choices": [{"delta": {"content": content}, "finish_reason": None}]})


def finish(reason):
    return "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": reason}]})


def usage(prompt, completion):
    return "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": prompt, "completion_tokens": completion}})


class FakeStream:
    def __init__(self, lines):
        self.lines = list(lines)
        self.consumed = 0
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        if self.consumed >= len(self.lines):
            raise StopIteration
        self.consumed += 1
        return self.lines[self.consumed - 1]

    def close(self):
        self.closed = True


class FakeTransport:
    def __init__(self, lines):
        self.lines = lines
        self.opened = []
        self.stream = None

    def open(self, url, headers, body, timeout):
        self.opened.append(SimpleNamespace(url=url, headers=headers, body=body, timeout=timeout))
        self.stream = FakeStream(self.lines)
        return self.stream

    @property
    def consumed(self):
        return self.stream.consumed if self.stream else 0


def engine(transport=None, **over):
    from core.ai_engine import LocalEngine
    return LocalEngine(over.pop("port", 8123), KEY, transport=transport, **over)


def parsed_body(opened):
    body = opened.body
    return body if isinstance(body, dict) else json.loads(body)


def assert_clean(error):
    for text in (str(error), repr(error)):
        assert KEY not in text
        for fragment in ("zzSYSTEMtext", "qqUSERtext", "secret-reply"):
            assert fragment not in text


@pytest.mark.parametrize("kwargs, port, key", [
    ({"host": "localhost"}, 8123, KEY),
    ({"host": "::1"}, 8123, KEY),
    ({"host": "127.0.0.2"}, 8123, KEY),
    ({"host": " 127.0.0.1"}, 8123, KEY),
    ({"host": "http://127.0.0.1"}, 8123, KEY),
    ({"host": "127.0.0.1@evil.example"}, 8123, KEY),
    ({"host": "example.com"}, 8123, KEY),
    ({}, True, KEY),
    ({}, 8123, "keykeykeykeykeyk\r\nX-Evil: 1"),
], ids=["localhost", "ipv6_loopback", "other_127", "leading_space", "with_scheme", "userinfo_trick",
        "remote_host", "bool_port", "header_injection_key"])
def test_engine_refuses_anything_but_a_loopback_ip_a_real_port_and_a_header_safe_key(kwargs, port, key):
    from core.ai_engine import LocalEngine
    with pytest.raises(ValueError):
        LocalEngine(port, key, **kwargs)


@pytest.mark.parametrize("port, key", [(0, KEY), (65536, KEY), ("8123", KEY), (8123, "k" * 15),
                                       (8123, "k" * 129), (8123, "key with spaces!!")])
def test_engine_refuses_ports_outside_1_to_65535_and_keys_outside_the_allowed_shape(port, key):
    from core.ai_engine import LocalEngine
    with pytest.raises(ValueError):
        LocalEngine(port, key)


def test_engine_builds_for_the_loopback_ip_at_both_port_limits_and_both_key_length_limits():
    from core.ai_engine import LocalEngine
    LocalEngine(1, "k" * 16, host="127.0.0.1")
    LocalEngine(65535, "A_-" * 40 + "k" * 8)


def test_one_request_goes_to_the_fixed_loopback_url_with_the_three_headers_and_the_stated_body():
    transport = FakeTransport([delta("ok"), DONE])
    engine(transport, port=8123, max_tokens=777, temperature=0.31).complete(SYSTEM, USER, SCHEMA)
    assert len(transport.opened) == 1
    opened = transport.opened[0]
    headers = {name.lower(): value for name, value in opened.headers.items()}
    assert opened.url == "http://127.0.0.1:8123/v1/chat/completions"
    assert headers["authorization"] == f"Bearer {KEY}"
    assert headers["content-type"] == "application/json"
    assert headers["accept"] == "text/event-stream"
    body = parsed_body(opened)
    assert body["messages"] == [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}]
    assert body["response_format"] == {"type": "json_schema",
                                       "json_schema": {"name": "campaign_memory", "strict": True,
                                                       "schema": SCHEMA}}
    assert body["max_tokens"] == 777
    assert body["temperature"] == 0.31
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["model"] == "local"
    raw = opened.body if isinstance(opened.body, (str, bytes)) else json.dumps(opened.body)
    assert KEY not in (raw.decode("utf-8") if isinstance(raw, bytes) else raw)


def test_default_engine_sends_the_module_defaults_for_tokens_and_temperature():
    from core import ai_engine
    transport = FakeTransport([DONE])
    engine(transport).complete(SYSTEM, USER, SCHEMA)
    body = parsed_body(transport.opened[0])
    assert body["max_tokens"] == ai_engine.MAX_TOKENS
    assert body["temperature"] == ai_engine.TEMPERATURE


def test_reply_text_is_the_content_deltas_and_reading_stops_at_the_done_line():
    transport = FakeTransport([
        ": keep-alive",
        "",
        delta("Hel"),
        delta(None),
        delta("lo"),
        finish("stop"),
        usage(900, 120),
        DONE,
        delta("AFTER"),
    ])

    def clock():
        return 100.0 + transport.consumed

    completion = engine(transport, clock=clock).complete(SYSTEM, USER, SCHEMA)
    assert completion.text == "Hello"
    assert completion.finish_reason == "stop"
    assert (completion.prompt_tokens, completion.completion_tokens) == (900, 120)
    assert completion.seconds == pytest.approx(8.0)
    assert transport.stream.consumed == 8


def test_a_reply_without_a_finish_reason_reports_an_empty_one():
    transport = FakeTransport([delta("Hi"), DONE])
    assert engine(transport).complete(SYSTEM, USER, SCHEMA).finish_reason == ""


@pytest.mark.parametrize("usage_events", [
    [usage(True, -1)],
    [],
], ids=["bool_and_negative_counts", "no_usage_event"])
def test_token_counts_are_zero_unless_the_usage_has_non_negative_ints(usage_events):
    transport = FakeTransport([delta("x"), finish("stop"), *usage_events, DONE])
    completion = engine(transport).complete(SYSTEM, USER, SCHEMA)
    assert (completion.prompt_tokens, completion.completion_tokens) == (0, 0)


def test_cancel_before_sending_never_opens_the_transport():
    from core.ai_engine import EngineError
    transport = FakeTransport([delta("x"), DONE])
    with pytest.raises(EngineError) as caught:
        engine(transport).complete(SYSTEM, USER, SCHEMA, should_cancel=lambda: True)
    assert caught.value.kind == "cancelled"
    assert transport.opened == []
    assert_clean(caught.value)


def test_cancel_after_the_second_event_closes_the_stream_and_reads_no_third_event():
    from core.ai_engine import EngineError
    transport = FakeTransport([delta("a"), delta("b"), delta("c"), delta("d"), DONE])

    def should_cancel():
        return transport.consumed >= 2

    with pytest.raises(EngineError) as caught:
        engine(transport).complete(SYSTEM, USER, SCHEMA, should_cancel=should_cancel)
    assert caught.value.kind == "cancelled"
    assert transport.stream.closed
    assert transport.stream.consumed == 2
    assert_clean(caught.value)


def test_deadline_passed_at_the_third_event_stops_the_reply():
    from core.ai_engine import EngineError
    transport = FakeTransport([delta("a"), delta("b"), delta("c"), delta("d"), DONE])

    def clock():
        return 1000.0 if transport.consumed >= 3 else 0.0

    with pytest.raises(EngineError) as caught:
        engine(transport, clock=clock, deadline_s=100).complete(SYSTEM, USER, SCHEMA)
    assert caught.value.kind == "deadline"
    assert transport.stream.consumed == 3


def test_reply_longer_than_the_response_cap_is_cut_at_the_cap_and_closed_as_length(monkeypatch):
    import core.ai_engine
    monkeypatch.setattr(core.ai_engine, "MAX_RESPONSE_CHARS", 20)
    transport = FakeTransport([delta("A" * 12), delta("B" * 12), delta("C" * 6), finish("stop"), DONE])
    completion = engine(transport).complete(SYSTEM, USER, SCHEMA)
    assert completion.text == "A" * 12 + "B" * 8
    assert completion.finish_reason == "length"
    assert transport.stream.closed


CAP = 20
LINE_LIMIT = CAP + 4096
ERROR_EVENT = "data: " + json.dumps({"error": {"message": "secret-reply upstream failure"}})


@pytest.mark.parametrize("lines", [
    [delta("ok"), "data: secret-reply is not json"],
    [delta("ok"), ERROR_EVENT, DONE],
    [delta("ok"), finish("stop")],
    [delta("ok"), delta("A" * (LINE_LIMIT + 1)), DONE],
], ids=["not_json_event", "event_with_an_error_key", "eof_before_done", "line_over_the_line_limit"])
def test_a_broken_stream_is_a_server_error(monkeypatch, lines):
    import core.ai_engine
    from core.ai_engine import EngineError
    monkeypatch.setattr(core.ai_engine, "MAX_RESPONSE_CHARS", CAP)
    with pytest.raises(EngineError) as caught:
        engine(FakeTransport(lines)).complete(SYSTEM, USER, SCHEMA)
    assert caught.value.kind == "server"
    assert_clean(caught.value)


def test_a_stream_that_ends_right_after_the_response_cap_cut_is_length_not_an_error(monkeypatch):
    import core.ai_engine
    monkeypatch.setattr(core.ai_engine, "MAX_RESPONSE_CHARS", CAP)
    transport = FakeTransport([delta("A" * 12), delta("B" * 12)])
    completion = engine(transport).complete(SYSTEM, USER, SCHEMA)
    assert completion.text == "A" * 12 + "B" * 8
    assert completion.finish_reason == "length"


def test_a_long_line_within_the_line_limit_is_read_and_cut_at_the_cap(monkeypatch):
    import core.ai_engine
    monkeypatch.setattr(core.ai_engine, "MAX_RESPONSE_CHARS", CAP)
    transport = FakeTransport([delta("A" * 3900), DONE])
    completion = engine(transport).complete(SYSTEM, USER, SCHEMA)
    assert completion.text == "A" * CAP
    assert completion.finish_reason == "length"


class Loopback:
    """A stdlib HTTP server on 127.0.0.1 and an ephemeral port; `respond(handler, loopback)` writes each reply."""

    def __init__(self, respond):
        self.seen = []
        self.release = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.seen.append(SimpleNamespace(method=self.command, path=self.path,
                                                  auth=self.headers.get("Authorization"), body=body))
                respond(self, outer)

            do_GET = do_POST

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


def stream_ok(handler, _loopback):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.end_headers()
    for line in (": hi", "", delta("Hello "), delta("world"), finish("stop"), usage(12, 34), DONE):
        handler.wfile.write((line + "\n\n").encode("utf-8"))
        handler.wfile.flush()


def status_only(code, extra=()):
    def respond(handler, _loopback):
        handler.send_response(code)
        for name, value in extra:
            handler.send_header(name, value)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
    return respond


def stay_silent(_handler, loopback):
    loopback.release.wait(3)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.parametrize("serve, expected", [
    (None, "offline"),
    (stay_silent, "stalled"),
    (status_only(401), "server"),
], ids=["closed_port", "silent_server_past_the_stall_limit", "unauthorised"])
def test_transport_failures_map_to_their_error_kind(serve, expected):
    from core.ai_engine import EngineError, LocalEngine
    if serve is None:
        with pytest.raises(EngineError) as caught:
            LocalEngine(free_port(), KEY, stall_s=5.0).complete(SYSTEM, USER, SCHEMA)
    else:
        with Loopback(serve) as server, pytest.raises(EngineError) as caught:
            LocalEngine(server.port, KEY, stall_s=0.5, deadline_s=30.0).complete(SYSTEM, USER, SCHEMA)
    assert caught.value.kind == expected
    assert_clean(caught.value)


def test_a_streamed_200_reply_over_real_http_is_parsed_and_carries_the_bearer_key():
    from core.ai_engine import LocalEngine
    with Loopback(stream_ok) as server:
        completion = LocalEngine(server.port, KEY, stall_s=5.0, deadline_s=30.0).complete(SYSTEM, USER, SCHEMA)
    assert (completion.text, completion.finish_reason) == ("Hello world", "stop")
    assert (completion.prompt_tokens, completion.completion_tokens) == (12, 34)
    assert completion.seconds >= 0
    [request] = server.seen
    assert (request.method, request.path) == ("POST", "/v1/chat/completions")
    assert request.auth == f"Bearer {KEY}"
    assert json.loads(request.body)["messages"][1] == {"role": "user", "content": USER}


def test_environment_proxies_are_ignored(monkeypatch):
    from core.ai_engine import LocalEngine
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    with Loopback(status_only(502)) as proxy, Loopback(stream_ok) as target:
        for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.port}")
        completion = LocalEngine(target.port, KEY, stall_s=5.0, deadline_s=30.0).complete(SYSTEM, USER, SCHEMA)
    assert completion.text == "Hello world"
    assert proxy.seen == []
    assert len(target.seen) == 1


def test_a_redirect_is_a_server_error_and_is_not_followed():
    from core.ai_engine import EngineError, LocalEngine
    with Loopback(stream_ok) as other:
        location = f"http://127.0.0.1:{other.port}/v1/chat/completions"
        with Loopback(status_only(302, [("Location", location)])) as first, pytest.raises(EngineError) as caught:
            LocalEngine(first.port, KEY, stall_s=5.0, deadline_s=30.0).complete(SYSTEM, USER, SCHEMA)
    assert caught.value.kind == "server"
    assert other.seen == []
    assert_clean(caught.value)


@pytest.mark.parametrize("kind", KINDS)
def test_error_text_is_a_fixed_sentence_without_the_key_or_any_prompt_text(kind):
    from core.ai_engine import EngineError
    error = EngineError(kind)
    assert error.kind == kind
    assert str(error).strip()
    assert_clean(error)


def test_each_error_kind_has_its_own_sentence():
    from core.ai_engine import EngineError
    assert len({str(EngineError(kind)) for kind in KINDS}) == len(KINDS)
