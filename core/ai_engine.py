"""A client for a local llama.cpp server: loopback only, a one-time key, a streamed reply."""
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

LOOPBACK = "127.0.0.1"
MAX_TOKENS = 4096
TEMPERATURE = 0.2
STALL_S = 600
DEADLINE_S = 7200
MAX_RESPONSE_CHARS = 200_000

_KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{16,128}")
_MESSAGES = {
    "offline": "The local AI isn't running or can't be reached. Start it again, then retry.",
    "server": "The local AI sent back something unexpected. Try again, and restart it if this keeps happening.",
    "stalled": "The local AI stopped answering. It may be too slow for this PC; try a smaller model.",
    "deadline": "The local AI took too long on this part. Try again, or pick a smaller model.",
    "cancelled": "Stopped at your request.",
}


class EngineError(Exception):
    """The engine call failed; `kind` is offline, server, stalled, deadline or cancelled, and `str(e)` a fixed sentence."""

    def __init__(self, kind):
        super().__init__(_MESSAGES[kind])
        self.kind = kind


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str
    prompt_tokens: int
    completion_tokens: int
    seconds: float


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _line_limit():
    return MAX_RESPONSE_CHARS + 4096


class _Lines:
    def __init__(self, response):
        self._response = response

    def __iter__(self):
        return self

    def __next__(self):
        try:
            raw = self._response.readline(_line_limit())
        except TimeoutError as e:
            raise EngineError("stalled") from e
        except (OSError, http.client.HTTPException) as e:
            raise EngineError("server") from e
        if not raw:
            raise StopIteration
        if len(raw) >= _line_limit() and not raw.endswith(b"\n"):
            raise EngineError("server")
        return raw.decode("utf-8", errors="replace").rstrip("\r\n")

    def close(self):
        self._response.close()


class UrllibTransport:
    """Opens a POST with no proxy and no redirect; the result iterates text lines and has `close()`."""

    def __init__(self):
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

    def open(self, url, headers, body, timeout):
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            response = self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as e:
            e.close()
            raise EngineError("server") from e
        except TimeoutError as e:
            raise EngineError("stalled") from e
        except urllib.error.URLError as e:
            raise EngineError("stalled" if isinstance(e.reason, TimeoutError) else "offline") from e
        except (OSError, http.client.HTTPException) as e:
            raise EngineError("server") from e
        if response.status != 200:
            response.close()
            raise EngineError("server")
        return _Lines(response)


def _count(usage, name):
    value = usage.get(name) if isinstance(usage, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


class LocalEngine:
    def __init__(self, port, key, *, host=LOOPBACK, transport=None, clock=time.monotonic, max_tokens=MAX_TOKENS,
                 temperature=TEMPERATURE, stall_s=STALL_S, deadline_s=DEADLINE_S):
        if host != LOOPBACK:
            raise ValueError("the local AI must be on 127.0.0.1")
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            raise ValueError("the port must be a whole number from 1 to 65535")
        if not isinstance(key, str) or not _KEY_PATTERN.fullmatch(key):
            raise ValueError("the key has an unusable shape")
        self._url = f"http://{LOOPBACK}:{port}/v1/chat/completions"
        self._key = key
        self._transport = transport or UrllibTransport()
        self._clock = clock
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._stall_s = stall_s
        self._deadline_s = deadline_s

    def _request(self, system, user, schema):
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                   "Accept": "text/event-stream"}
        body = {"model": "local",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "campaign_memory", "strict": True, "schema": schema}},
                "max_tokens": self._max_tokens, "temperature": self._temperature, "stream": True,
                "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False}}
        return headers, json.dumps(body).encode("utf-8")

    def complete(self, system, user, schema, should_cancel=lambda: False):
        """Send one prompt and read the streamed reply; raises `EngineError`."""
        if should_cancel():
            raise EngineError("cancelled")
        headers, body = self._request(system, user, schema)
        start = self._clock()
        stream = self._transport.open(self._url, headers, body, self._stall_s)
        text, finish, usage, finished = "", "", None, False
        try:
            for line in stream:
                if should_cancel():
                    raise EngineError("cancelled")
                if self._clock() - start > self._deadline_s:
                    raise EngineError("deadline")
                if len(line) > _line_limit():
                    raise EngineError("server")
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    finished = True
                    break
                try:
                    event = json.loads(payload)
                except ValueError as e:
                    raise EngineError("server") from e
                if not isinstance(event, dict) or "error" in event:
                    raise EngineError("server")
                usage = event.get("usage", usage)
                choices = event.get("choices")
                choice = choices[0] if isinstance(choices, list) and choices else None
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta")
                content = delta.get("content") if isinstance(delta, dict) else None
                if isinstance(content, str):
                    text += content
                    if len(text) > MAX_RESPONSE_CHARS:
                        text, finish, finished = text[:MAX_RESPONSE_CHARS], "length", True
                        break
                if isinstance(choice.get("finish_reason"), str):
                    finish = choice["finish_reason"]
            if not finished:
                raise EngineError("server")
        finally:
            stream.close()
        return Completion(text, finish, _count(usage, "prompt_tokens"), _count(usage, "completion_tokens"),
                          self._clock() - start)
