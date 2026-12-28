"""A stand-in for the gateway that reproduces its measured wire shapes."""

import base64
import json
from collections.abc import Callable

import httpx

_Behaviour = Callable[[httpx.Request], httpx.Response]


def _completion(
    text: str | None,
    finish_reason: str,
    headers: dict[str, str],
    *,
    usage: object = None,
    reasoning: object = "thinking",
) -> _Behaviour:
    message = {"role": "assistant", "content": text}
    if reasoning is not None:
        message["reasoning"] = reasoning
    body = {"choices": [{"index": 0, "message": message, "finish_reason": finish_reason}]}
    if usage is not None:
        body["usage"] = usage
    # `json.dumps` escapes a lone surrogate, as a real server would; `json=` cannot encode one.
    headers = {"Content-Type": "application/json", **headers}
    return lambda request: httpx.Response(200, headers=headers, content=json.dumps(body))


class StandInGateway:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._handle)
        self._behaviours: dict[str, _Behaviour] = {}
        self._arrivals: dict[str, Callable[[httpx.Request], object]] = {}
        self._down = False
        self.set_models([])

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self._down:
            raise httpx.ConnectError("stand-in is down", request=request)
        if request.method == "GET" and request.url.path == "/v1/models":
            return self._models(request)
        if request.method == "POST" and request.url.path in ("/v1/chat/completions", "/v1/images/generations"):
            model_id = json.loads(request.content)["model"]
            if model_id in self._arrivals:
                self._arrivals[model_id](request)
            behaviour = self._behaviours.get(model_id)
            if behaviour is not None:
                return behaviour(request)
        return httpx.Response(404)

    def set_models(self, models: list[dict]) -> None:
        envelope = {"object": "list", "data": models}
        self._models: _Behaviour = lambda request: httpx.Response(200, json=envelope)

    def models_raw(self, status_code: int, body: str) -> None:
        self._models = lambda request: httpx.Response(status_code, text=body)

    def models_hang(self) -> None:
        self._models = self._time_out

    def answer(
        self,
        model_id: str,
        text: str | None,
        *,
        routed_via: str,
        finish_reason: str = "stop",
        fallback_trail: str | None = None,
        usage: object = None,
        reasoning: object = "thinking",
    ) -> None:
        headers = {"X-Routed-Via": routed_via}
        if fallback_trail is not None:
            headers["X-Fallback-Trail"] = fallback_trail
        self._behaviours[model_id] = _completion(text, finish_reason, headers, usage=usage, reasoning=reasoning)

    def paint(self, painter_id: str, picture: bytes, *, model: str | None = None) -> None:
        """The painter answers with `picture`, and names itself unless `model` says otherwise."""
        body = {
            "created": 1,
            "data": [{"b64_json": base64.b64encode(picture).decode("ascii")}],
            "model": painter_id if model is None else model,
            "provider": "cloudflare",
        }
        headers = {"Content-Type": "application/json"}
        raw = json.dumps(body).encode()
        # An iterator, so the body is streamed as a real one is: the client's limit on its size applies.
        self._behaviours[painter_id] = lambda request: httpx.Response(200, headers=headers, content=iter([raw]))

    def refuse(
        self,
        model_id: str,
        *,
        retry_after_s: object = None,
        retry_at_ms: object = None,
        fallback_trail: str | None = None,
    ) -> None:
        body = {
            "error": {
                "message": "All providers are rate limited",
                "type": "rate_limit_error",
                "code": "rate_limit_exceeded",
                "retryAtMs": retry_at_ms,
                "pausedKeyCount": 1,
                "allReturnSameMinute": False,
                "cause": "rate_limited",
            },
            "execution_id": "stand-in-execution",
        }
        headers = {"X-Fallback-Attempts": "1"}
        if fallback_trail is not None:
            headers["X-Fallback-Trail"] = fallback_trail
        if retry_after_s is not None:
            headers["Retry-After"] = str(retry_after_s)
        self._behaviours[model_id] = lambda request: httpx.Response(429, headers=headers, json=body)

    def hang(self, model_id: str) -> None:
        self._behaviours[model_id] = self._time_out

    def omit_header(self, model_id: str, text: str) -> None:
        self._behaviours[model_id] = _completion(text, "stop", {})

    def server_error(self, model_id: str) -> None:
        self._behaviours[model_id] = lambda request: httpx.Response(500, text="internal error")

    def on_request(self, model_id: str, callback: Callable[[httpx.Request], object]) -> None:
        """Run `callback` when a completion or picture request for the model arrives, before it is answered."""
        self._arrivals[model_id] = callback

    def disconnect(self, model_id: str) -> None:
        """Calls of the model fail to connect, as after `down`; the model list still answers."""
        self._behaviours[model_id] = self._refuse_connection

    def down(self) -> None:
        self._down = True

    @staticmethod
    def _refuse_connection(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("stand-in is down", request=request)

    @staticmethod
    def _time_out(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("stand-in hangs", request=request)
