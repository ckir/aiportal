import json
from datetime import UTC, datetime, timedelta

import pytest
from conftest import KEY, MSG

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
    keys = ["started_at", "purpose", "model_id", "outcome", "status_code", "routed_via", "fallback_trail", "retry_at", "duration_s"]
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
