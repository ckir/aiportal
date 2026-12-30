import base64
import errno
import gzip
import io
import json
import logging
import socket
import threading
import traceback
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest
from conftest import KEY, MSG

from aiportal import gateway
from aiportal.gateway import GatewayClient, GatewayUnreachable, RoutedVia
from aiportal.translation_text import read

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def test_answer_carries_routed_via(g, client):
    g.answer("gpt-oss-120b", "hello", routed_via="groq/openai/gpt-oss-120b", fallback_trail="ovh/gpt-oss-120b key1=rate_limited")
    a = client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "answered" and a.is_usable
    assert a.routed_via == RoutedVia("groq", "openai/gpt-oss-120b") and a.routed_via_raw == "groq/openai/gpt-oss-120b"
    assert a.fallback_trail.startswith("ovh/")


def test_request_is_pinned_non_streaming_and_authorised(g, client):
    g.answer("gpt-oss-120b", "hello", routed_via="groq/openai/gpt-oss-120b")
    client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    request = g.requests[-1]
    body = json.loads(request.content)
    assert body["model"] == "gpt-oss-120b"
    assert body["stream"] is False
    assert body["max_tokens"] == 16
    assert request.headers["Authorization"] == "Bearer " + KEY


@pytest.mark.parametrize("text,finish", [("", "stop"), ("   ", "stop"), (None, "length"), ("cut off", "length")])
def test_empty_or_unfinished_is_not_usable(g, client, text, finish):
    g.answer("gpt-oss-120b", text, routed_via="groq/openai/gpt-oss-120b", finish_reason=finish)
    a = client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "answered"
    assert not a.is_usable


def test_missing_header_gives_no_routed_via(g, client):
    g.omit_header("gpt-oss-120b", "hello")
    a = client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.routed_via is None
    assert a.routed_via_raw is None
    assert a.outcome == "answered"


def test_refusal_keeps_its_trail(g, client):
    g.refuse("glm-5.3", fallback_trail="openrouter/z-ai/glm-5.3:free key1=rate_limited")
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.fallback_trail == "openrouter/z-ai/glm-5.3:free key1=rate_limited"
    assert a.routed_via is None


def test_refusal_retry_at_from_body_ms(g, client):
    g.refuse("glm-5.3", retry_at_ms=1797974299285)
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.retry_at == datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=1797974299285)
    assert a.retry_at.utcoffset() == timedelta(0)


def test_refusal_retry_at_from_header(g, client):
    g.refuse("glm-5.3", retry_after_s=600)
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.retry_at == NOW + timedelta(seconds=600)


@pytest.mark.parametrize("ms,after", [(None, None), ("soon", None), (-1, None), (True, None), (None, "Wed, 21 Oct 2026 07:28:00 GMT")])
def test_refusal_without_usable_retry_time(g, client, ms, after):
    g.refuse("glm-5.3", retry_at_ms=ms, retry_after_s=after)
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "refused"
    assert a.retry_at is None


def test_hang_is_timeout(g, client):
    g.hang("glm-5.3")
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "timeout"
    assert a.status_code is None


def test_server_error_is_error(g, client):
    g.server_error("glm-5.3")
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "error"
    assert a.status_code == 500


def test_gateway_down(g, client):
    g.down()
    a = client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "unreachable"
    with pytest.raises(GatewayUnreachable) as raised:
        client.list_models()
    assert raised.value.reason == "connect"


def test_list_models_reads_the_envelope_and_keeps_missing_fields(g, client):
    g.set_models([{"id": "auto", "name": "Auto"}, {"id": "glm-5.3", "name": None, "context_window": None, "execution_status": "ready"}])
    m = client.list_models()
    assert m[0].is_alias and not m[0].is_ready and m[1].is_ready
    assert g.requests[-1].headers["Authorization"] == "Bearer " + KEY


def test_list_models_failures_are_gateway_unreachable(g, client):
    cases = [
        (lambda: g.models_raw(401, '{"error": "unauthorised"}'), "status"),
        (lambda: g.models_raw(500, "boom"), "status"),
        (lambda: g.models_raw(200, "[]"), "malformed"),
        (lambda: g.models_raw(200, "not json"), "malformed"),
        (g.models_hang, "timeout"),
    ]
    for arrange, reason in cases:
        arrange()
        with pytest.raises(GatewayUnreachable) as raised:
            client.list_models()
        assert raised.value.reason == reason
        assert KEY not in str(raised.value)


def test_call_log_has_no_secrets(g, client, tmp_path):
    g.answer("gpt-oss-120b", "private-answer-9b2e", routed_via="groq/openai/gpt-oss-120b")
    g.refuse("glm-5.3", retry_after_s=600)
    client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    client.complete("glm-5.3", MSG, purpose="t", max_tokens=16, timeout_s=5)
    log = (tmp_path / "logs" / "calls.jsonl").read_text(encoding="utf-8")
    lines = [json.loads(line) for line in log.splitlines()]
    assert len(lines) == 2
    keys = ["started_at", "purpose", "model_id", "outcome", "status_code", "routed_via", "fallback_trail", "retry_at", "duration_s",
            "prompt_tokens", "completion_tokens", "reasoning_chars"]
    assert [list(line) for line in lines] == [keys, keys]
    assert lines[0]["routed_via"] == "groq/openai/gpt-oss-120b"
    assert lines[1]["started_at"] == NOW.isoformat()
    assert lines[1]["retry_at"] == (NOW + timedelta(seconds=600)).isoformat()
    for secret in ("Bearer", KEY, MSG[0]["content"], "private-answer-9b2e"):
        assert secret not in log


class _LocalStandIn(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"data": [{"id": "local"}]}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def test_client_ignores_proxy_environment(monkeypatch):
    # A real socket: with a transport passed in, httpx would not read the proxy variables at all.
    with socket.socket() as closed, HTTPServer(("127.0.0.1", 0), _LocalStandIn) as server:
        closed.bind(("127.0.0.1", 0))  # bound and never listening: it refuses every connection
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
            for variable in (name, name.lower()):
                monkeypatch.setenv(variable, f"http://127.0.0.1:{closed.getsockname()[1]}")
        for variable in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(variable, raising=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with GatewayClient(f"http://127.0.0.1:{server.server_port}", KEY) as client:
                assert [model.id for model in client.list_models(timeout_s=5)] == ["local"]
        finally:
            server.shutdown()
            thread.join()


def test_unwritable_call_log_costs_no_call(g, client, tmp_path):
    (tmp_path / "logs" / "calls.jsonl").mkdir(parents=True)
    g.answer("m", "hello", routed_via="standin/m")
    with pytest.raises(OSError):
        client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert g.requests == []


def test_a_transport_error_quoting_the_key_is_not_repeated(tmp_path):
    def handle(request):
        raise httpx.LocalProtocolError(f"Illegal header value b'Bearer {KEY}'", request=request)

    log = tmp_path / "calls.jsonl"
    with GatewayClient("http://standin", KEY, transport=httpx.MockTransport(handle), call_log=log) as client:
        with pytest.raises(GatewayUnreachable) as raised:
            client.list_models()
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert KEY not in "".join(traceback.format_exception(raised.value))
    assert attempt.outcome == "error"
    assert KEY not in log.read_text(encoding="utf-8")


def test_a_non_ascii_key_is_an_error_outcome(g, tmp_path):
    with GatewayClient("http://standin", "freellmapi-\u03ba", transport=g.transport, call_log=tmp_path / "calls.jsonl") as client:
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert attempt.outcome == "error"


def test_answer_text_has_no_lone_surrogate(g, client):
    g.answer("m", "before \ud800 after", routed_via="standin/m")
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert attempt.outcome == "answered"
    assert attempt.text.encode("utf-8")


class _SlowBody(httpx.SyncByteStream):
    """Arrives in pieces; the second one comes after the patched clock has passed the limit."""

    def __init__(self, now, body):
        self._now = now
        self._body = body
        self.drained = False

    def __iter__(self):
        yield self._body[:5]
        self._now[0] += 100.0
        yield self._body[5:]
        self.drained = True


@pytest.fixture
def slow(monkeypatch, tmp_path):
    now = [0.0]
    monkeypatch.setattr(gateway, "_monotonic", lambda: now[0])
    bodies = []

    def handle(request):
        payload = {"data": [], "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}
        bodies.append(_SlowBody(now, json.dumps(payload).encode()))
        return httpx.Response(200, stream=bodies[-1])

    log = tmp_path / "calls.jsonl"
    with GatewayClient("http://standin", KEY, transport=httpx.MockTransport(handle), call_log=log) as client:
        yield client, log, bodies


def test_a_slow_body_is_a_timeout_logged_once(slow):
    client, log, bodies = slow
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert (attempt.outcome, attempt.text) == ("timeout", None)
    assert [json.loads(line)["outcome"] for line in log.read_text(encoding="utf-8").splitlines()] == ["timeout"]
    assert not bodies[0].drained  # enforced while reading, not only afterwards


def test_a_slow_model_list_is_a_timeout(slow):
    client, _, _ = slow
    with pytest.raises(GatewayUnreachable) as raised:
        client.list_models(timeout_s=5)
    assert raised.value.reason == "timeout"


def _used(attempt):
    return (attempt.prompt_tokens, attempt.completion_tokens, attempt.reasoning_chars)


def test_token_use_is_read_and_logged(g, client, tmp_path):
    usage = {
        "prompt_tokens": 45,
        "completion_tokens": 107,
        "total_tokens": 152,
        "completion_tokens_details": {"reasoning_tokens": 94},
        "provider_extra": "x",
    }
    g.answer("m", "hello", routed_via="standin/m", usage=usage, reasoning="pondering")
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert _used(attempt) == (45, 107, 9)
    line = json.loads((tmp_path / "logs" / "calls.jsonl").read_text(encoding="utf-8"))
    assert (line["prompt_tokens"], line["completion_tokens"], line["reasoning_chars"]) == (45, 107, 9)
    assert "pondering" not in json.dumps(line)


@pytest.mark.parametrize(
    "usage, reasoning",
    [(None, None), ("lots", 7), ({"prompt_tokens": True, "completion_tokens": "107"}, ["x"])],
)
def test_missing_or_malformed_token_use_is_none(g, client, usage, reasoning):
    g.answer("m", "hello", routed_via="standin/m", usage=usage, reasoning=reasoning)
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert attempt.outcome == "answered"
    assert _used(attempt) == (None, None, None)


class _Pieces(httpx.SyncByteStream):
    """A body in 100-byte pieces, as a real transport would hand it over."""

    def __init__(self, body):
        self._body = body
        self.drained = False

    def __iter__(self):
        for start in range(0, len(self._body), 100):
            yield self._body[start : start + 100]
        self.drained = True


@pytest.fixture
def sized(monkeypatch, tmp_path):
    """A client limited to 1000 bytes of body; `serve(size)` sets the size of each valid answer."""
    monkeypatch.setattr(gateway, "_MAX_BODY_BYTES", 1000)
    bodies, size = [], [0]

    def handle(request):
        payload = {"data": [{"id": "m"}], "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}
        bodies.append(_Pieces(json.dumps(payload).encode().ljust(size[0])))
        return httpx.Response(200, headers={"X-Routed-Via": "standin/m"}, stream=bodies[-1])

    log = tmp_path / "calls.jsonl"
    with GatewayClient("http://standin", KEY, transport=httpx.MockTransport(handle), call_log=log) as client:
        yield client, log, bodies, lambda bytes_: size.__setitem__(0, bytes_)


def test_an_oversized_model_list_is_malformed(sized):
    client, _, bodies, serve = sized
    serve(5000)
    with pytest.raises(GatewayUnreachable) as raised:
        client.list_models()
    assert raised.value.reason == "malformed"
    assert not bodies[0].drained


def test_an_oversized_answer_is_an_error_logged_once(sized):
    client, log, bodies, serve = sized
    serve(5000)
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert (attempt.outcome, attempt.text, attempt.status_code) == ("error", None, 200)
    assert [json.loads(line)["outcome"] for line in log.read_text(encoding="utf-8").splitlines()] == ["error"]
    assert not bodies[0].drained


@pytest.mark.parametrize("size", [900, 1000])
def test_a_body_within_the_limit_is_read(sized, size):
    client, _, _, serve = sized
    serve(size)
    assert [model.id for model in client.list_models()] == ["m"]
    assert client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5).text == "hi"


def test_no_request_asks_for_compression(g, client):
    g.set_models([])
    g.answer("m", "hello", routed_via="standin/m")
    client.list_models()
    client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert [request.headers["accept-encoding"] for request in g.requests] == ["identity", "identity"]


def _encoded(encoding, body, log):
    """A client whose every answer is `body`, labelled with this `Content-Encoding`."""
    bodies = []

    def handle(request):
        bodies.append(_Pieces(body))
        return httpx.Response(200, headers={"Content-Encoding": encoding, "X-Routed-Via": "standin/m"}, stream=bodies[-1])

    return GatewayClient("http://standin", KEY, transport=httpx.MockTransport(handle), call_log=log), bodies


ANSWER = json.dumps({"data": [{"id": "m"}], "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}).encode()


@pytest.mark.parametrize("encoding", ["gzip", "br", "zstd", "deflate"])
def test_a_compressed_answer_is_refused_unread(tmp_path, encoding):
    body = gzip.compress(ANSWER.ljust(100_000))
    assert len(body) < 1000
    log = tmp_path / "calls.jsonl"
    client, bodies = _encoded(encoding, body, log)
    with client:
        with pytest.raises(GatewayUnreachable) as raised:
            client.list_models()
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert raised.value.reason == "malformed"
    assert (attempt.outcome, attempt.text, attempt.status_code) == ("error", None, 200)
    assert attempt.routed_via_raw == "standin/m"
    assert [json.loads(line)["outcome"] for line in log.read_text(encoding="utf-8").splitlines()] == ["error"]
    assert not any(sent.drained for sent in bodies)


def test_an_identity_answer_is_read(tmp_path):
    client, _ = _encoded("Identity", ANSWER, tmp_path / "calls.jsonl")
    with client:
        assert [model.id for model in client.list_models()] == ["m"]
        assert client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5).text == "hi"


@pytest.mark.parametrize(
    "failure, reason", [(httpx.LocalProtocolError, "connect"), (httpx.ReadTimeout, "timeout")], ids=["protocol", "timeout"]
)
def test_nothing_that_quotes_the_key_travels_with_the_error(failure, reason):
    def handle(request):
        raise failure(f"Illegal header value b'Bearer {KEY}'", request=request)

    with GatewayClient("http://standin", KEY, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(GatewayUnreachable) as raised:
            client.list_models()
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert raised.value.reason == reason
    assert raised.value.__context__ is None and raised.value.__cause__ is None
    assert not any(isinstance(value, BaseException) for value in vars(attempt).values())
    assert KEY not in repr(attempt)


@pytest.mark.parametrize("encoding", ["", "  "], ids=["empty", "blank"])
def test_an_empty_content_encoding_is_no_encoding(tmp_path, encoding):
    client, _ = _encoded(encoding, ANSWER, tmp_path / "calls.jsonl")
    with client:
        assert [model.id for model in client.list_models()] == ["m"]
        assert client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5).text == "hi"


@pytest.mark.parametrize(
    "failure, outcome",
    [
        (httpx.ConnectTimeout, "unreachable"),
        (httpx.ReadTimeout, "timeout"),
        (httpx.WriteTimeout, "timeout"),
        (httpx.PoolTimeout, "timeout"),
    ],
)
def test_only_a_connect_timeout_is_unreachable(failure, outcome):
    def handle(request):
        raise failure("too slow", request=request)

    with GatewayClient("http://standin", KEY, transport=httpx.MockTransport(handle)) as client:
        assert client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5).outcome == outcome
        with pytest.raises(GatewayUnreachable) as raised:
            client.list_models()
    assert raised.value.reason == "timeout"


_DISK_FULL = "the call log could not be written: No space left on device"


def _answered_despite_the_log(g, client, caplog):
    g.answer("m", "private-answer-9b2e", routed_via="standin/m")
    with caplog.at_level(logging.WARNING, logger="aiportal.gateway"):
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert (attempt.outcome, attempt.text) == ("answered", "private-answer-9b2e")
    assert len(g.requests) == 1
    assert caplog.record_tuples == [("aiportal.gateway", logging.WARNING, _DISK_FULL)]


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="no /dev/full here")
def test_a_full_disk_under_the_call_log_keeps_the_answer(g, caplog):
    with GatewayClient("http://standin", KEY, transport=g.transport, call_log=Path("/dev/full")) as client:
        _answered_despite_the_log(g, client, caplog)


@pytest.mark.parametrize("failing", ["write", "flush", "close"])
def test_a_call_log_that_fails_keeps_the_answer(g, client, caplog, monkeypatch, failing):
    def full():
        raise OSError(errno.ENOSPC, "No space left on device")

    class Log(io.StringIO):
        def write(self, text):
            if failing == "write":
                full()
            return super().write(text)

        def close(self):
            if self.closed:
                return
            super().close()
            if failing in ("flush", "close"):  # a buffered file flushes as it closes
                full()

    monkeypatch.setattr(client, "_open_log", Log)
    _answered_despite_the_log(g, client, caplog)


def test_messages_are_sent_unchanged(g, client):
    messages = [
        {"role": "system", "content": "  Be brief.\n"},
        {"role": "user", "content": "K\u00f6ln?"},
        {"role": "assistant", "content": ""},
        {"role": "user", "content": "again"},
    ]
    g.answer("m", "hello", routed_via="standin/m")
    client.complete("m", messages, purpose="t", max_tokens=17, timeout_s=5)
    assert json.loads(g.requests[-1].content) == {"model": "m", "messages": messages, "max_tokens": 17, "stream": False}


def test_the_limit_is_checked_after_the_body_is_read(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(gateway, "_monotonic", lambda: now[0])
    ended = []

    class LateEnd(httpx.SyncByteStream):
        def __iter__(self):
            yield ANSWER  # the only chunk, in time
            now[0] += 100.0
            ended.append(True)

    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=LateEnd()))
    with GatewayClient("http://standin", KEY, transport=transport) as client:
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert ended == [True]
    assert (attempt.outcome, attempt.text) == ("timeout", None)


@pytest.mark.parametrize(
    "ms, after, expected",
    [
        (10**20, None, None),
        (10**20, 600, NOW + timedelta(seconds=600)),
        (None, "9" * 30, None),
        (None, "9" * 5000, None),
        (10**20, "9" * 30, None),
    ],
    ids=["ms", "ms-then-header", "seconds", "digits", "both"],
)
def test_a_retry_time_too_large_to_be_a_date(g, client, ms, after, expected):
    g.refuse("m", retry_at_ms=ms, retry_after_s=after)
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert (attempt.outcome, attempt.retry_at) == ("refused", expected)


def _paint(client):
    return client.paint("@cf/x/p", "private-words-77", purpose="painting", timeout_s=5)


def test_paint_asks_for_one_square_picture_and_returns_its_bytes(g, client):
    g.paint("@cf/x/p", b"picture")
    painting = client.paint("@cf/x/p", "private-words-77", purpose="painting", timeout_s=5)
    assert (painting.picture, painting.painted_by, painting.attempt.outcome) == (b"picture", "@cf/x/p", "answered")
    [request] = g.requests
    assert request.url.path == "/v1/images/generations"
    assert json.loads(request.content) == {"model": "@cf/x/p", "prompt": "private-words-77", "size": "1024x1024",
                                           "response_format": "b64_json"}


def test_paint_says_who_the_gateway_names(g, client):
    g.paint("@cf/x/p", b"picture", model="sana")
    assert client.paint("@cf/x/p", "w", purpose="painting", timeout_s=5).painted_by == "sana"


@pytest.mark.parametrize("body", ["{}", "[]", "no json", '{"data": []}', '{"data": [{"b64_json": 5}]}',
                                  '{"data": [{"b64_json": "%%%"}]}', '{"data": [{"b64_json": ""}]}'])
def test_a_200_without_a_picture_is_an_error(body):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    with GatewayClient("http://standin", KEY, transport=transport) as client:
        painting = _paint(client)
    assert (painting.attempt.outcome, painting.attempt.status_code, painting.picture) == ("error", 200, None)


@pytest.mark.parametrize("named", [{}, {"model": None}, {"model": ""}, {"model": 7}])
def test_paint_does_not_guess_who_painted(g, client, named):
    body = {"data": [{"b64_json": base64.b64encode(b"picture").decode()}], **named}
    g._behaviours["@cf/x/p"] = lambda request: httpx.Response(200, json=body)
    painting = _paint(client)
    assert (painting.picture, painting.attempt.outcome) == (b"picture", "answered")
    assert not painting.painted_by


def test_paint_tells_the_failures_apart(g, client):
    g.refuse("@cf/x/p", retry_after_s=600)
    refused = _paint(client)
    assert (refused.attempt.outcome, refused.attempt.retry_at) == ("refused", NOW + timedelta(seconds=600))
    g.server_error("@cf/x/p")
    failed = _paint(client)
    assert (failed.attempt.outcome, failed.attempt.status_code) == ("error", 500)
    g.hang("@cf/x/p")
    hung = _paint(client)
    assert hung.attempt.outcome == "timeout"
    g.disconnect("@cf/x/p")
    unreached = _paint(client)
    assert unreached.attempt.outcome == "unreachable"
    assert [painting.picture for painting in (refused, failed, hung, unreached)] == [None] * 4


def test_a_picture_over_the_body_limit_is_an_error(g, client, monkeypatch):
    monkeypatch.setattr(gateway, "_MAX_BODY_BYTES", 100)
    g.paint("@cf/x/p", b"x" * 200)
    painting = _paint(client)
    assert (painting.attempt.outcome, painting.picture) == ("error", None)


def test_the_call_log_of_a_picture_holds_neither_prompt_nor_picture(g, client, tmp_path):
    picture = b"private-picture-5c1a"
    g.paint("@cf/x/p", picture)
    assert _paint(client).picture == picture
    log = (tmp_path / "logs" / "calls.jsonl").read_text(encoding="utf-8")
    [line] = [json.loads(line) for line in log.splitlines()]
    assert (line["purpose"], line["model_id"]) == ("painting", "@cf/x/p")
    for secret in ("private-words-77", base64.b64encode(picture).decode(), KEY):
        assert secret not in log


def test_an_unwritable_call_log_costs_no_picture(g, client, tmp_path):
    (tmp_path / "logs" / "calls.jsonl").mkdir(parents=True)
    g.paint("@cf/x/p", b"picture")
    with pytest.raises(OSError):
        _paint(client)
    assert g.requests == []


def test_a_call_log_that_fails_keeps_the_picture(g, client, caplog, monkeypatch):
    class Full(io.StringIO):
        def write(self, text):
            raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(client, "_open_log", Full)
    g.paint("@cf/x/p", b"picture")
    with caplog.at_level(logging.WARNING, logger="aiportal.gateway"):
        painting = _paint(client)
    assert (painting.attempt.outcome, painting.picture, painting.painted_by) == ("answered", b"picture", "@cf/x/p")
    assert len(g.requests) == 1
    assert caplog.record_tuples == [("aiportal.gateway", logging.WARNING, _DISK_FULL)]


def test_the_request_without_a_stream_is_the_same_bytes(g, client):
    g.answer("m", "hello", routed_via="standin/m")
    client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert g.requests[-1].content == (
        b'{"model":"m","messages":[{"role":"user","content":"private-prompt-4f1c"}],"max_tokens":16,"stream":false}'
    )


@pytest.mark.parametrize("stream", [False, True])
def test_a_temperature_is_sent_only_when_given(g, client, stream):
    g.answer("m", "hello", routed_via="standin/m")
    client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5, stream=stream)
    client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5, stream=stream, temperature=0.0)
    without, given = (json.loads(request.content) for request in g.requests)
    assert without == {"model": "m", "messages": MSG, "max_tokens": 16, "stream": stream}
    assert given == {**without, "temperature": 0.0}


def _data(chunk, end="\n\n"):
    return "data: " + json.dumps(chunk, ensure_ascii=False) + end


def _delta(content, finish_reason=None, **more):
    return {"choices": [{"index": 0, "delta": {"content": content, **more}, "finish_reason": finish_reason}]}


def _streamed(g, client, *pieces, timeout_s=5):
    """A streamed call answered with these network reads."""

    class Body(httpx.SyncByteStream):
        def __iter__(self):
            yield from (piece if isinstance(piece, bytes) else piece.encode() for piece in pieces)

    headers = {"Content-Type": "text/event-stream", "X-Routed-Via": "standin/m"}
    g._behaviours["m"] = lambda request: httpx.Response(200, headers=headers, stream=Body())
    return client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=timeout_s, stream=True)


def _got(attempt):
    return (attempt.outcome, attempt.text, attempt.finish_reason)


def test_a_stream_is_joined_whole_though_a_letter_is_cut(g, client):
    whole = (_data(_delta("Καλη")) + _data(_delta("μέρα ")) + _data(_delta("σας", "stop")) + "data: [DONE]\n\n").encode()
    cut = whole.index("μ".encode()) + 1
    attempt = _streamed(g, client, whole[:cut], whole[cut:])
    assert _got(attempt) == ("answered", "Καλημέρα σας", "stop")
    assert attempt.is_usable and attempt.routed_via == RoutedVia("standin", "m")


def test_what_the_chunks_hold_is_read_and_logged(g, client, tmp_path):
    attempt = _streamed(
        g,
        client,
        _data(_delta(None, reasoning="hmm")),
        _data(_delta(None, reasoning_content="well")),
        _data(_delta("hi", "stop", reasoning=7)),
        _data(_delta(None)),
        _data({"choices": [], "usage": {"prompt_tokens": 45, "completion_tokens": 107}}),
        _data({"usage": None}),
    )
    assert _got(attempt) == ("answered", "hi", "stop")
    assert _used(attempt) == (45, 107, 7)
    line = json.loads((tmp_path / "logs" / "calls.jsonl").read_text(encoding="utf-8"))
    assert (line["outcome"], line["completion_tokens"], line["reasoning_chars"]) == ("answered", 107, 7)


def test_blank_lines_comments_and_other_fields_are_passed_over(g, client):
    attempt = _streamed(
        g,
        client,
        ": ping\r\n\r\nevent: message\r\nid: 1\r\n",
        _data(_delta("a\u2028b\u0085c"), "\r\n\r\n"),
        "data:" + json.dumps(_delta("d", "stop")) + "\r\n",
        "data: [DONE]\r\n",
        "data: after the end\r\n",
    )
    assert _got(attempt) == ("answered", "a\u2028b\u0085cd", "stop")


@pytest.mark.parametrize("finish_reason", ["stop", None])
def test_a_stream_without_done(g, client, finish_reason):
    attempt = _streamed(g, client, _data(_delta("hi", finish_reason)))
    assert _got(attempt) == ("answered", "hi", finish_reason)


@pytest.mark.parametrize(
    "rest",
    [
        _data({"error": {"message": f"Bearer {KEY}"}}) + "data: [DONE]\n",
        "data: not json\n",
        "data: [1]\n",
        "data: " + "[" * 100_000 + "\n",
        _data({"choices": "x"}),
        _data({"choices": [7]}),
        _data({"choices": [{"delta": "x"}]}),
        _data(_delta(7)),
    ],
    ids=["error", "no json", "no object", "deep", "choices", "choice", "delta", "content"],
)
def test_a_stream_that_goes_wrong_is_an_error(g, client, rest):
    attempt = _streamed(g, client, _data(_delta("half")), rest)
    assert _got(attempt) == ("error", None, None)
    assert attempt.status_code == 200 and KEY not in repr(attempt)


@pytest.mark.parametrize(
    "body", ["", "data: [DONE]\n", _data({"choices": []}), '{"choices": [{"message": {"content": "hi"}}]}']
)
def test_a_stream_without_a_choice_is_an_error(g, client, body):
    assert _got(_streamed(g, client, body)) == ("error", None, None)


def test_a_stream_that_says_nothing_is_an_answer_without_an_end(g, client):
    # Seen for real: 49 seconds, status 200, no content and no finish_reason.
    attempt = _streamed(g, client, _data(_delta(None)), _data({"choices": [{"delta": {}}]}))
    assert _got(attempt) == ("answered", "", None)
    assert not attempt.is_usable
    assert read(attempt.text, attempt.finish_reason, range(1, 3))[1] == ["not_finished", "wrong_numbers"]


def test_a_lone_surrogate_in_a_stream_is_replaced(g, client):
    chunk = 'data: {"choices": [{"delta": {"content": "a \\ud800 b"}, "finish_reason": "stop"}]}\n'
    assert _streamed(g, client, chunk, b"\xff\n").text == "a ? b"


@pytest.mark.parametrize(
    "stream, timeout_s, read_s", [(True, 170, 95), (True, 30, 30), (False, 170, 170)], ids=["long", "short", "no stream"]
)
def test_the_wait_for_the_next_piece(g, client, stream, timeout_s, read_s):
    g.answer("m", "hello", routed_via="standin/m")
    client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=timeout_s, stream=stream)
    assert g.requests[-1].extensions["timeout"] == {
        "connect": timeout_s, "read": read_s, "write": timeout_s, "pool": timeout_s,
    }


def test_the_deadline_passing_in_a_stream_is_a_timeout(g, client, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(gateway, "_monotonic", lambda: now[0])

    class Late(httpx.SyncByteStream):
        def __iter__(self):
            yield _data(_delta("half")).encode()
            now[0] += 100.0
            yield _data(_delta("more", "stop")).encode()

    g._behaviours["m"] = lambda request: httpx.Response(200, stream=Late())
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5, stream=True)
    assert _got(attempt) == ("timeout", None, None)


def test_a_refused_stream_is_refused(g, client):
    g.refuse("m", retry_after_s=600)
    attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5, stream=True)
    assert (attempt.outcome, attempt.retry_at) == ("refused", NOW + timedelta(seconds=600))
