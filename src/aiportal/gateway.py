"""The only code that talks to the gateway."""

import base64
import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, Self, TextIO

import httpx

_LOGGER = logging.getLogger(__name__)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# ValueError covers a header that cannot be encoded; its text quotes the key.
_TRANSPORT_ERRORS = (httpx.HTTPError, httpx.InvalidURL, ValueError)
# One name for every elapsed-time reading, so that tests can patch it.
_monotonic = time.monotonic
# The real model list is about 0.4 MB.
_MAX_BODY_BYTES = 8 * 1024 * 1024
# The gateway gives up a silent stream after 90 seconds.
_MAX_PIECE_WAIT_S = 95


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
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_chars: int | None = None

    @property
    def is_usable(self) -> bool:
        return self.outcome == "answered" and self.finish_reason == "stop" and bool((self.text or "").strip())


@dataclass(frozen=True)
class Painting:
    attempt: Attempt
    picture: bytes | None
    # From the gateway the answer's own word, never the painter that was asked. A Space names
    # none and refuses a name it does not have: there this is the painter asked for.
    painted_by: str | None


class GatewayUnreachable(Exception):
    """The model list could not be read. Carries this code's own words only."""

    def __init__(self, reason: Literal["connect", "timeout", "status", "malformed"], message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _int_or_none(value: object) -> int | None:
    # `type`, not `isinstance`: a bool is not a count.
    return value if type(value) is int else None


def _check_deadline(deadline: float) -> None:
    if _monotonic() > deadline:
        raise httpx.ReadTimeout("the whole call took too long")


class _DeadlineStream(httpx.SyncByteStream):
    """A response body that stops being read once the call's time is up or it grows too long."""

    def __init__(self, stream: httpx.SyncByteStream, deadline: float) -> None:
        self._stream = stream
        self._deadline = deadline
        self.too_long = False

    def __iter__(self) -> Iterator[bytes]:
        received = 0
        for chunk in self._stream:
            _check_deadline(self._deadline)
            received += len(chunk)
            if received > _MAX_BODY_BYTES:
                self.too_long = True
                return
            yield chunk

    def close(self) -> None:
        self._stream.close()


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
    if text is not None:
        # JSON can carry a lone surrogate, which cannot be written as UTF-8.
        text = text.encode("utf-8", "replace").decode("utf-8")
    return text, _text_or_none(finish_reason)


def _read_token_use(response: httpx.Response) -> dict[str, int | None]:
    """Token counts and reasoning length of a body `_read_answer` has accepted."""
    body = response.json()
    usage = body.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    reasoning = body["choices"][0]["message"].get("reasoning")
    return {
        "prompt_tokens": _int_or_none(usage.get("prompt_tokens")),
        "completion_tokens": _int_or_none(usage.get("completion_tokens")),
        "reasoning_chars": len(reasoning) if isinstance(reasoning, str) else None,
    }


def _read_completion(response: httpx.Response) -> tuple[dict, None] | None:
    """What a completion's body adds to the attempt; None if the body is not one."""
    answer = _read_answer(response)
    if answer is None:
        return None
    text, finish_reason = answer
    return {"text": text, "finish_reason": finish_reason, **_read_token_use(response)}, None


def _read_stream(response: httpx.Response) -> tuple[dict, None] | None:
    """What a streamed completion's events add to the attempt; None if they are not one."""
    pieces: list[str] = []
    finish_reason = prompt_tokens = completion_tokens = reasoning_chars = None
    has_choice = False
    # Decoded whole, so that a letter cut between two network reads is one again.
    # Not `splitlines`: a JSON string may hold one of the other breaks that it knows.
    for line in response.content.decode("utf-8", "replace").split("\n"):
        line = line.removesuffix("\r")
        if not line.startswith("data:"):
            continue
        data = line.removeprefix("data:").removeprefix(" ")
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
            if chunk.get("error") is not None:
                return None
            usage = chunk.get("usage")
            if isinstance(usage, dict):
                prompt_tokens = _int_or_none(usage.get("prompt_tokens"))
                completion_tokens = _int_or_none(usage.get("completion_tokens"))
            if not chunk.get("choices"):
                continue
            choice = chunk["choices"][0]
            delta = choice.get("delta") or {}
            content = delta.get("content")
            reasoning = _text_or_none(delta.get("reasoning")) or _text_or_none(delta.get("reasoning_content"))
            ended = choice.get("finish_reason")
        except (ValueError, RecursionError, LookupError, TypeError, AttributeError):
            return None
        if not isinstance(content, str | None):
            return None
        has_choice = True
        if ended is not None:
            finish_reason = _text_or_none(ended)
        if content is not None:
            pieces.append(content)
        if reasoning is not None:
            reasoning_chars = (reasoning_chars or 0) + len(reasoning)
    if not has_choice:
        return None
    # As in `_read_answer`: a lone surrogate cannot be written as UTF-8.
    text = "".join(pieces).encode("utf-8", "replace").decode("utf-8")
    fields = {"text": text, "finish_reason": finish_reason, "reasoning_chars": reasoning_chars}
    return {**fields, "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}, None


def _read_picture(response: httpx.Response) -> tuple[dict, tuple[bytes, str | None]] | None:
    """The picture of a painter's body and who the body says painted it; None if it holds no picture."""
    try:
        body = response.json()
        encoded = body["data"][0]["b64_json"]
        # ValueError: what is not base64 is refused, not skipped over.
        picture = base64.b64decode(encoded, validate=True) if isinstance(encoded, str) else b""
    except (ValueError, RecursionError, LookupError, TypeError):
        return None
    if not picture:
        return None
    return {}, (picture, _text_or_none(body.get("model")))


def send_bounded(http: httpx.Client, request: httpx.Request, deadline: float) -> httpx.Response:
    """The whole answer to `request`, read within the deadline and the bound on a body's size."""
    # The request's own timeout bounds each operation; the deadline bounds the whole call.
    response = http.send(request, stream=True)
    stream = _DeadlineStream(response.stream, deadline)
    # Asked for or not, a compressed body can expand far past the bound: it is not read.
    compressed = response.headers.get("Content-Encoding", "").strip().lower() not in ("", "identity")
    try:
        if not compressed:
            response.stream = stream
            response.read()
        _check_deadline(deadline)
    finally:
        response.close()
    if compressed or stream.too_long:
        # The body is dropped whole, so callers treat it as one they cannot parse.
        headers = response.headers.copy()
        headers.pop("Content-Encoding", None)
        return httpx.Response(response.status_code, headers=headers)
    return response


class LoggedCalls:
    """A client that writes each of its calls to a model as one line of the call log."""

    _call_log: Path | None

    def _open_log(self):
        if self._call_log is None:
            return nullcontext()
        self._call_log.parent.mkdir(parents=True, exist_ok=True)
        return self._call_log.open("a", encoding="utf-8")

    def _log(self, file: TextIO, attempt: Attempt) -> None:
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
            "prompt_tokens": attempt.prompt_tokens,
            "completion_tokens": attempt.completion_tokens,
            "reasoning_chars": attempt.reasoning_chars,
        }
        file.write(json.dumps(line) + "\n")

    def _logged[T](self, call: Callable[[], tuple[Attempt, T]]) -> tuple[Attempt, T]:
        """What `call` gives, with its attempt written to the call log as one line."""
        result = None
        try:
            # Opened before the request: an unwritable log must cost no call.
            with self._open_log() as log:
                result = call()
                if log is not None:
                    self._log(log, result[0])
        except OSError as error:
            if result is None:
                raise
            # The call is made and paid for: a log that fails now must not lose its answer.
            _LOGGER.warning("the call log could not be written: %s", error.strerror)
        return result


class GatewayClient(LoggedCalls):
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
        # Uncompressed, so that the bound on a body's size is a bound on what is held.
        self._http = httpx.Client(transport=transport, trust_env=False, headers={"Accept-Encoding": "identity"})

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _send(
        self,
        method: str,
        path: str,
        *,
        timeout_s: float,
        body: dict | None = None,
        read_timeout_s: float | None = None,
    ) -> httpx.Response:
        deadline = _monotonic() + timeout_s
        # The key goes on each request, so an unusable one fails inside the caller's `try`.
        request = self._http.build_request(
            method,
            self._base_url + path,
            headers={"Authorization": f"Bearer {self._key}"},
            json=body,
            timeout=timeout_s if read_timeout_s is None else httpx.Timeout(timeout_s, read=read_timeout_s),
        )
        return send_bounded(self._http, request, deadline)

    def list_models(self, *, timeout_s: float = 20.0) -> list[ModelEntry]:
        # Raised after the `try`: inside `except` the new error would keep the transport's
        # one as its context, and that one's text can quote the key.
        failure = None
        try:
            response = self._send("GET", "/v1/models", timeout_s=timeout_s)
        except httpx.TimeoutException:
            failure = ("timeout", "the gateway did not list its models in time")
        except _TRANSPORT_ERRORS:
            failure = ("connect", "cannot get the model list from the gateway")
        if failure is not None:
            raise GatewayUnreachable(*failure)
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
        stream: bool = False,
        temperature: float | None = None,
    ) -> Attempt:
        """With `stream`, the answer comes in pieces: the gateway cuts any other call after a minute."""
        body = {"model": model_id, "messages": messages, "max_tokens": max_tokens, "stream": stream}
        if temperature is not None:
            body["temperature"] = temperature
        attempt, _ = self._call(
            "/v1/chat/completions",
            body,
            _read_stream if stream else _read_completion,
            purpose=purpose,
            timeout_s=timeout_s,
            # A silent stream must not outlast the deadline by a whole `timeout_s`.
            read_timeout_s=min(timeout_s, _MAX_PIECE_WAIT_S) if stream else None,
        )
        return attempt

    def paint(self, painter_id: str, prompt: str, *, purpose: str, timeout_s: float) -> Painting:
        body = {"model": painter_id, "prompt": prompt, "size": "1024x1024", "response_format": "b64_json"}
        attempt, painted = self._call(
            "/v1/images/generations", body, _read_picture, purpose=purpose, timeout_s=timeout_s
        )
        return Painting(attempt, *(painted or (None, None)))

    def _call[T](
        self,
        path: str,
        body: dict,
        read: Callable[[httpx.Response], tuple[dict, T] | None],
        *,
        purpose: str,
        timeout_s: float,
        read_timeout_s: float | None = None,
    ) -> tuple[Attempt, T | None]:
        """One logged request to a model. `read` takes a 200's body apart; None from it makes the call an error."""

        def call() -> tuple[Attempt, T | None]:
            status_code = routed_via_raw = fallback_trail = retry_at = None
            from_body = None
            answer: dict = {"text": None, "finish_reason": None}
            started_at = self._clock()
            start = _monotonic()
            try:
                response = self._send(
                    "POST", path, timeout_s=timeout_s, body=body, read_timeout_s=read_timeout_s
                )
            # A connect timeout never reached the gateway, so it goes before the other timeouts.
            except (httpx.ConnectError, httpx.ConnectTimeout):
                outcome = "unreachable"
            except httpx.TimeoutException:
                outcome = "timeout"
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
                elif status_code == 200 and (read_body := read(response)) is not None:
                    outcome = "answered"
                    answer_fields, from_body = read_body
                    answer.update(answer_fields)
            return Attempt(
                model_id=body["model"],
                purpose=purpose,
                outcome=outcome,
                status_code=status_code,
                routed_via=parse_routed_via(routed_via_raw),
                routed_via_raw=routed_via_raw,
                fallback_trail=fallback_trail,
                retry_at=retry_at,
                started_at=started_at,
                duration_s=_monotonic() - start,
                **answer,
            ), from_body

        return self._logged(call)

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
