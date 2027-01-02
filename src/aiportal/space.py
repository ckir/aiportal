"""The only code that talks to the owner's Space on Hugging Face, where the backup painter is."""

import json
import random
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Self
from urllib.parse import unquote

import httpx

from aiportal import gateway
from aiportal.gateway import (
    _TRANSPORT_ERRORS,
    Attempt,
    LoggedCalls,
    Painting,
    _utc_now,
    parse_routed_via,
)

ASLEEP: frozenset[str] = frozenset({"SLEEPING"})
STARTING: frozenset[str] = frozenset({"APP_STARTING", "BUILDING"})
PAINTS: frozenset[str] = frozenset({"RUNNING", "RUNNING_BUILDING", "RUNNING_APP_STARTING"})

_HUB = "https://huggingface.co"
_STAGE = re.compile(r"[A-Z_]{1,40}")
# The id becomes part of an address that the token is sent to.
_EVENT_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
_STAGE_TIMEOUT_S = 20
# A sleeping Space gives no answer for 30 seconds and is starting all the same.
_WAKE_TIMEOUT_S = 10
# A picture takes 12 to 23 seconds; a Space silent for longer than this has hung.
_MAX_SILENCE_S = 60
_MAX_SEED = 2147483647
# Waking takes about 105 seconds.
_MAX_WAIT_S = 300
_ASK_EVERY_S = 5
# One name for the waiting, so that tests can patch it.
_sleep = time.sleep


class SpaceUnreached(Exception):
    """Nothing is known of the Space now. Carries this code's own words only."""

    def __init__(self) -> None:
        super().__init__("the painter cannot be reached")


class SpaceRefused(Exception):
    """An answer that says no, or says nothing; `status_code` is None for a 200 without a readable stage."""

    def __init__(self, status_code: int | None) -> None:
        if status_code is None:
            super().__init__("the painter's answer was not understood")
        else:
            super().__init__(f"the painter refused the question (status {status_code})")
        self.status_code = status_code


def _event_id(response: httpx.Response) -> str | None:
    try:
        event_id = response.json()["event_id"]
    except (ValueError, RecursionError, LookupError, TypeError):
        return None
    return event_id if isinstance(event_id, str) and _EVENT_ID.fullmatch(event_id) else None


def _data_of_the_end(response: httpx.Response) -> str | None:
    """The data of the stream's `complete`; None if an `error` comes before it, or neither comes."""
    name = data = None
    # Decoded whole and split at `\n` only, as the gateway's stream is. The empty line added
    # at the end closes an event that the stream did not close.
    for line in [*response.content.decode("utf-8", "replace").split("\n"), ""]:
        line = line.removesuffix("\r")
        if line.startswith("event:"):
            name = line.removeprefix("event:").strip()
        elif line.startswith("data:") and data is None:
            data = line.removeprefix("data:").removeprefix(" ")
        elif line == "":
            # The first end decides. The Space's own words on an error are not kept.
            if name in ("complete", "error"):
                return data if name == "complete" else None
            name = data = None
    return None


def _has_dot_part(path: str) -> bool:
    return any(part in (".", "..") for part in path.split("/"))


def _picture_address(data: str | None, host: str) -> httpx.URL | None:
    """Where the picture is, if that is a file on the Space itself: the token goes there."""
    try:
        address = json.loads(data)[0]["url"]
    # TypeError also for a stream that ended without data.
    except (ValueError, RecursionError, LookupError, TypeError):
        return None
    if not isinstance(address, str):
        return None
    # Judged first as written: the library resolves a plain `..` by itself and would hide it.
    written = unquote(address)
    if "?" in written or "#" in written or _has_dot_part(written):
        return None
    # Then as the library reads it, and that reading is what is fetched.
    try:
        url = httpx.URL(address)
        is_on_the_space = (url.scheme, url.host, url.port, url.userinfo) == ("https", host, None, b"")
        path = url.path
    # ValueError: a lone surrogate cannot be encoded, and a host that is no name fails only when it is read.
    except (httpx.InvalidURL, ValueError):
        return None
    if not is_on_the_space or not path.startswith("/gradio_api/file=") or _has_dot_part(path):
        return None
    return url


class SpaceClient(LoggedCalls):
    def __init__(
        self,
        space: str,
        token: str,
        *,
        transport: httpx.BaseTransport | None = None,
        call_log: Path | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._space = space
        self._host = space.replace("/", "-") + ".hf.space"
        self._token = token
        self._call_log = call_log
        self._clock = clock
        # No proxy variable and no redirect may carry the token elsewhere.
        # Uncompressed, so that the bound on a body's size is a bound on what is held.
        self._http = httpx.Client(
            transport=transport, trust_env=False, follow_redirects=False, headers={"Accept-Encoding": "identity"}
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _send(
        self, method: str, url: str | httpx.URL, *, deadline: float, timeout: float | httpx.Timeout, body: dict | None = None
    ) -> httpx.Response:
        # The token goes on each request, so an unusable one fails inside the caller's `try`.
        request = self._http.build_request(
            method, url, headers={"Authorization": f"Bearer {self._token}"}, json=body, timeout=timeout
        )
        return gateway.send_bounded(self._http, request, deadline)

    def stage(self) -> str:
        """The Space's stage, as Hugging Face tells it. Asking does not wake the Space."""
        # Raised after the `try`: inside `except` the new error would keep the transport's
        # one as its context, and that one's text can quote the token.
        response = None
        try:
            response = self._send(
                "GET",
                f"{_HUB}/api/spaces/{self._space}/runtime",
                deadline=gateway._monotonic() + _STAGE_TIMEOUT_S,
                timeout=_STAGE_TIMEOUT_S,
            )
        except _TRANSPORT_ERRORS:
            pass
        # Too many questions or a fault of Hugging Face's own say nothing of the Space either.
        if response is None or response.status_code == 429 or response.status_code >= 500:
            raise SpaceUnreached
        if response.status_code != 200:
            raise SpaceRefused(response.status_code)
        try:
            stage = response.json()["stage"]
        except (ValueError, RecursionError, LookupError, TypeError):
            stage = None
        if not isinstance(stage, str) or not _STAGE.fullmatch(stage):
            raise SpaceRefused(None)
        return stage

    def wake(self) -> None:
        """Start a sleeping Space with a call that paints nothing."""
        unreached = False
        try:
            self._send(
                "POST",
                f"https://{self._host}/gradio_api/call/paint",
                deadline=gateway._monotonic() + _WAKE_TIMEOUT_S,
                timeout=_WAKE_TIMEOUT_S,
                body={"data": []},
            )
        except (httpx.ConnectError, httpx.ConnectTimeout):
            unreached = True
        except _TRANSPORT_ERRORS:
            # Silence or any answer is well: the call has arrived, and that is what wakes.
            pass
        if unreached:
            raise SpaceUnreached

    def paint(self, painter_id: str, prompt: str, *, purpose: str, timeout_s: float) -> Painting:
        def call() -> tuple[Attempt, bytes | None]:
            started_at = self._clock()
            start = gateway._monotonic()
            outcome, status_code, picture = self._paint(painter_id, prompt, start + timeout_s)
            routed_via_raw = f"huggingface/{self._space}/{painter_id}"
            return Attempt(
                model_id=painter_id,
                purpose=purpose,
                outcome=outcome,
                status_code=status_code,
                text=None,
                finish_reason=None,
                routed_via=parse_routed_via(routed_via_raw),
                routed_via_raw=routed_via_raw,
                fallback_trail=None,
                retry_at=None,
                started_at=started_at,
                duration_s=gateway._monotonic() - start,
            ), picture

        attempt, picture = self._logged(call)
        # The answer names no painter; the Space is the owner's and refuses a name it does not have.
        return Painting(attempt, picture, painter_id if picture is not None else None)

    def _paint(self, painter_id: str, prompt: str, deadline: float) -> tuple[str, int | None, bytes | None]:
        """The outcome, the status of the step that ended the painting, and the picture if there is one."""
        call = f"https://{self._host}/gradio_api/call/paint"
        # A new seed each time, so that a second try is not the same picture.
        seed = random.randint(0, _MAX_SEED)
        fault, status_code, response = self._step(
            "POST", call, deadline, body={"data": [prompt, painter_id, seed]}, is_first=True
        )
        event_id = None if fault else _event_id(response)
        if event_id is None:
            return fault or "error", status_code, None
        fault, status_code, response = self._step("GET", f"{call}/{event_id}", deadline)
        address = None if fault else _picture_address(_data_of_the_end(response), self._host)
        if address is None:
            return fault or "error", status_code, None
        fault, status_code, response = self._step("GET", address, deadline)
        if fault or not response.content:
            return fault or "error", status_code, None
        return "answered", status_code, response.content

    def _step(
        self, method: str, url: str | httpx.URL, deadline: float, *, body: dict | None = None, is_first: bool = False
    ) -> tuple[str | None, int | None, httpx.Response | None]:
        """One request of a painting: the outcome if it ends the painting, its status, and a 200's answer."""
        left = deadline - gateway._monotonic()
        if left <= 0:
            return "timeout", None, None
        try:
            response = self._send(
                method, url, deadline=deadline, timeout=httpx.Timeout(left, read=min(left, _MAX_SILENCE_S)), body=body
            )
        # Only before the first request has arrived is it sure that no GPU worked: later a lost
        # connection is a failure of the day, as every other fault is.
        except httpx.TimeoutException as error:
            return "unreachable" if is_first and isinstance(error, httpx.ConnectTimeout) else "timeout", None, None
        except _TRANSPORT_ERRORS as error:
            return "unreachable" if is_first and isinstance(error, httpx.ConnectError) else "error", None, None
        if response.status_code == 429:
            return "refused", 429, None
        if response.status_code != 200:
            return "error", response.status_code, None
        return None, 200, response


def wait_until_awake(client: SpaceClient, say: Callable[[str], None]) -> str | None:
    """Wake the Space for a command. None when it may paint, else the end of "no portrait made: ..."."""
    give_up_at = gateway._monotonic() + _MAX_WAIT_S
    seen = None
    while True:
        try:
            stage = client.stage()
        except SpaceUnreached:
            # Hugging Face resets a connection now and then: once the Space is waking, ask again.
            if seen is None:
                return "the painter cannot be reached"
            stage = None
        except SpaceRefused as refused:
            if refused.status_code is None:
                return "the painter's answer was not understood"
            return f"the painter refused the question (status {refused.status_code}); check the token file"
        if stage is not None:
            if stage in PAINTS:
                return None
            if stage not in ASLEEP | STARTING:
                return f"the painter is not running ({stage})"
            if seen is None:
                say("waking the painter, this takes about two minutes")
            seen = stage
            if stage in ASLEEP:
                try:
                    client.wake()
                except SpaceUnreached:
                    # The next question finds it asleep still, and it is woken again.
                    pass
        if gateway._monotonic() + _ASK_EVERY_S > give_up_at:
            return f"the painter did not wake ({seen})"
        _sleep(_ASK_EVERY_S)
