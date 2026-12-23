import gzip
import json
import traceback
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import KEY, MSG

from aiportal import gateway
from aiportal.gateway import GatewayClient, GatewayUnreachable, RoutedVia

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


def test_client_ignores_proxy_environment(monkeypatch):
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.invalid:9")
    with GatewayClient("http://standin", KEY) as client:
        assert client._http.trust_env is False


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
