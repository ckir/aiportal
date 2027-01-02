"""A stand-in for the owner's Space and for Hugging Face's word on it, with the answers measured there."""

import json
from collections.abc import Callable

import httpx
import pytest

TOKEN = "hf_test-secret-777"
SPACE = "ckir/portrait-painter"
HOST = "https://ckir-portrait-painter.hf.space"
PICTURE_URL = HOST + "/gradio_api/file=/tmp/gradio/a/image.png"
# As recorded: a heartbeat while the painter works, then the picture's address.
EVENTS = (
    "event: heartbeat\ndata: null\n\n"
    'event: complete\ndata: [{"path": "/tmp/gradio/a/image.png", "url": "' + PICTURE_URL + '", "orig_name": "image.png"}]\n\n'
)

_Behaviour = Callable[[httpx.Request], httpx.Response]
_HOSTS = ("huggingface.co", "ckir-portrait-painter.hf.space")


def _step(request: httpx.Request) -> str:
    path = request.url.path
    if request.url.host == "huggingface.co":
        return "stage" if (request.method, path) == ("GET", f"/api/spaces/{SPACE}/runtime") else "other"
    if (request.method, path) == ("POST", "/gradio_api/call/paint"):
        return "wake" if json.loads(request.content) == {"data": []} else "call"
    if request.method == "GET" and path.startswith("/gradio_api/call/paint/"):
        return "events"
    if request.method == "GET" and path.startswith("/gradio_api/file="):
        return "picture"
    return "other"


def _time_out(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("the stand-in stays silent", request=request)


class StandInSpace:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._handle)
        self.stages: list[str | _Behaviour] = ["RUNNING"]
        # A Space that is woken did not answer in 30 seconds.
        self._steps: dict[str, _Behaviour] = {"wake": _time_out}

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host not in _HOSTS:
            # Not an `assert`: the code under test may catch an Exception, and this must end the test.
            pytest.fail(f"a request went to {request.url.host}, which is neither Hugging Face nor the Space")
        # As measured: without the token the Space does not exist, and its pictures do not either.
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(404)
        step = _step(request)
        if step == "stage":
            stage = self.stages[min(self.asked().count("stage"), len(self.stages)) - 1]
            if isinstance(stage, str):
                return httpx.Response(200, json={"stage": stage})
            return stage(request)
        behave = self._steps.get(step)
        return httpx.Response(404) if behave is None else behave(request)

    def paint(self, picture: bytes) -> None:
        """From now on a painting succeeds and gives `picture`."""
        self.on("call", lambda request: httpx.Response(200, json={"event_id": "3f9c1a7be2d44c06a1d7"}))
        self.on("events", lambda request: httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=EVENTS))
        self.on("picture", lambda request: httpx.Response(200, headers={"Content-Type": "image/png"}, content=picture))

    def on(self, step: str, behave: _Behaviour) -> None:
        assert step in ("wake", "call", "events", "picture")
        self._steps[step] = behave

    def asked(self) -> list[str]:
        return [_step(request) for request in self.requests]
