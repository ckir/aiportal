"""The only code that talks to the gateway."""

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, Self

import httpx

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# ValueError covers a header that cannot be encoded; its text quotes the key.
_TRANSPORT_ERRORS = (httpx.HTTPError, httpx.InvalidURL, ValueError)


@dataclass(frozen=True)
class RoutedVia:
    platform: str
    upstream_id: str


def parse_routed_via(value: str | None) -> RoutedVia | None:
    """Split an `X-Routed-Via` header at its first `/`; None if either part is missing."""
    platform, _, upstream_id = (value or "").partition("/")
    if not platform or not upstream_id:
        return None
    return RoutedVia(platform, upstream_id)


@dataclass(frozen=True)
class ModelEntry:
    id: str
    name: str | None
    context_window: int | None
    execution_status: str | None

    @property
    def is_alias(self) -> bool:
        return self.execution_status is None

    @property
    def is_ready(self) -> bool:
        return self.execution_status == "ready"


@dataclass(frozen=True)
class Attempt:
    model_id: str
    purpose: str
    outcome: Literal["answered", "refused", "timeout", "error", "unreachable"]
    status_code: int | None
    text: str | None
    finish_reason: str | None
    routed_via: RoutedVia | None
    routed_via_raw: str | None
    fallback_trail: str | None
    retry_at: datetime | None
    started_at: datetime
    duration_s: float

    @property
    def is_usable(self) -> bool:
        return self.outcome == "answered" and self.finish_reason == "stop" and bool((self.text or "").strip())


class GatewayUnreachable(Exception):
    """The model list could not be read. Carries this code's own words only."""

    def __init__(self, reason: Literal["connect", "timeout", "status", "malformed"], message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _model_entry(entry: dict) -> ModelEntry:
    context_window = entry.get("context_window")
    return ModelEntry(
        id=entry["id"],
        name=_text_or_none(entry.get("name")),
        context_window=context_window if type(context_window) is int else None,
        execution_status=_text_or_none(entry.get("execution_status")),
    )


def _read_answer(response: httpx.Response) -> tuple[str | None, str | None] | None:
    """The text and finish reason of a completion; None if the body is not one."""
    try:
        choice = response.json()["choices"][0]
        text = choice["message"].get("content")
        finish_reason = choice.get("finish_reason")
    except (ValueError, RecursionError, LookupError, TypeError, AttributeError):
        return None
    if not isinstance(text, str | None):
        return None
    return text, _text_or_none(finish_reason)


class GatewayClient:
    def __init__(
        self,
        base_url: str,
        key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        call_log: Path | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._key = key
        self._call_log = call_log
        self._clock = clock
        # The gateway is local: a proxy variable must never route the key elsewhere.
        self._http = httpx.Client(transport=transport, trust_env=False)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _send(self, method: str, path: str, *, timeout_s: float, body: dict | None = None) -> httpx.Response:
        # The key goes on each request, so an unusable one fails inside the caller's `try`.
        return self._http.request(
            method,
            self._base_url + path,
            headers={"Authorization": f"Bearer {self._key}"},
            json=body,
            timeout=timeout_s,
        )

    def list_models(self, *, timeout_s: float = 20.0) -> list[ModelEntry]:
        # `from None` throughout: a wrapped exception's text can quote the key.
        try:
            response = self._send("GET", "/v1/models", timeout_s=timeout_s)
        except httpx.TimeoutException:
            raise GatewayUnreachable("timeout", "the gateway did not list its models in time") from None
        except _TRANSPORT_ERRORS:
            raise GatewayUnreachable("connect", "cannot get the model list from the gateway") from None
        if response.status_code != 200:
            raise GatewayUnreachable("status", f"the gateway answered the model list with status {response.status_code}")
        try:
            entries = response.json()["data"]
        except (ValueError, RecursionError, LookupError, TypeError):
            entries = None
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            raise GatewayUnreachable("malformed", "the gateway's model list is not in the expected form")
        return [_model_entry(entry) for entry in entries if _text_or_none(entry.get("id"))]

    def complete(
        self,
        model_id: str,
        messages: list[dict[str, str]],
        *,
        purpose: str,
        max_tokens: int,
        timeout_s: float,
    ) -> Attempt:
        if self._call_log is not None:
            self._call_log.parent.mkdir(parents=True, exist_ok=True)
        body = {"model": model_id, "messages": messages, "max_tokens": max_tokens, "stream": False}
        status_code = text = finish_reason = routed_via_raw = fallback_trail = retry_at = None
        started_at = self._clock()
        start = time.monotonic()
        try:
            response = self._send("POST", "/v1/chat/completions", timeout_s=timeout_s, body=body)
        except httpx.TimeoutException:
            outcome = "timeout"
        except httpx.ConnectError:
            outcome = "unreachable"
        except _TRANSPORT_ERRORS:
            outcome = "error"
        else:
            status_code = response.status_code
            routed_via_raw = response.headers.get("X-Routed-Via")
            fallback_trail = response.headers.get("X-Fallback-Trail")
            outcome = "error"
            if status_code == 429:
                outcome = "refused"
                retry_at = self._retry_at(response)
            elif status_code == 200 and (answer := _read_answer(response)) is not None:
                outcome = "answered"
                text, finish_reason = answer
        attempt = Attempt(
            model_id=model_id,
            purpose=purpose,
            outcome=outcome,
            status_code=status_code,
            text=text,
            finish_reason=finish_reason,
            routed_via=parse_routed_via(routed_via_raw),
            routed_via_raw=routed_via_raw,
            fallback_trail=fallback_trail,
            retry_at=retry_at,
            started_at=started_at,
            duration_s=time.monotonic() - start,
        )
        self._log(attempt)
        return attempt

    def _retry_at(self, response: httpx.Response) -> datetime | None:
        try:
            retry_at_ms = response.json()["error"]["retryAtMs"]
        except (ValueError, RecursionError, LookupError, TypeError):
            retry_at_ms = None
        # `type`, not `isinstance`: a bool is not a time.
        if type(retry_at_ms) is int and retry_at_ms > 0:
            try:
                return _EPOCH + timedelta(milliseconds=retry_at_ms)
            except OverflowError:
                pass
        retry_after = response.headers.get("Retry-After", "")
        if re.fullmatch(r"[0-9]+", retry_after):
            try:
                return self._clock() + timedelta(seconds=int(retry_after))
            except (OverflowError, ValueError):
                pass
        return None

    def _log(self, attempt: Attempt) -> None:
        if self._call_log is None:
            return
        line = {
            "started_at": attempt.started_at.isoformat(),
            "purpose": attempt.purpose,
            "model_id": attempt.model_id,
            "outcome": attempt.outcome,
            "status_code": attempt.status_code,
            "routed_via": attempt.routed_via_raw,
            "fallback_trail": attempt.fallback_trail,
            "retry_at": attempt.retry_at.isoformat() if attempt.retry_at else None,
            "duration_s": attempt.duration_s,
        }
        with self._call_log.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")
