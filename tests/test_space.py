import gzip
import json
import logging
import ssl
from datetime import UTC, datetime

import httpx
import pytest
from space_standin import EVENTS, HOST, PICTURE_URL, SPACE, TOKEN, StandInSpace

from aiportal import gateway
from aiportal.gateway import Painting, RoutedVia
from aiportal.settings import read_gateway_key
from aiportal.space import SpaceClient, SpaceRefused, SpaceUnreached, wait_until_awake

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
PAINTER = "flux-2-klein-4b"
PROMPT = "a private face 5c1d"
STEPS = ["call", "events", "picture"]
RUNTIME = "https://huggingface.co/api/spaces/ckir/portrait-painter/runtime"
_FILE = "/gradio_api/file=/tmp/gradio/a/image.png"
_ON_THE_WAY = "transport-text-31aa"


@pytest.fixture
def space(tmp_path):
    standin = StandInSpace()
    log = tmp_path / "logs" / "calls.jsonl"
    with SpaceClient(SPACE, TOKEN, transport=standin.transport, call_log=log, clock=lambda: NOW) as client:
        yield standin, client


@pytest.fixture(autouse=True)
def the_token_is_written_nowhere(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    yield
    log = tmp_path / "logs" / "calls.jsonl"
    assert TOKEN not in (log.read_text(encoding="utf-8") if log.exists() else "")
    assert TOKEN not in caplog.text


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    false_clock = _Clock()
    monkeypatch.setattr(gateway, "_monotonic", lambda: false_clock.now)
    monkeypatch.setattr("aiportal.space._sleep", false_clock.sleep)
    return false_clock


def _log_lines(tmp_path):
    log = tmp_path / "logs" / "calls.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def _paint(client, timeout_s=120):
    return client.paint(PAINTER, PROMPT, purpose="painting", timeout_s=timeout_s)


def _status(status_code, **fields):
    return lambda request: httpx.Response(status_code, **fields)


def _lost(kind, text=_ON_THE_WAY):
    def behave(request):
        raise kind(text, request=request)

    return behave


def _fault(fault):
    """A status when `fault` is a number, else a transport error of that kind."""
    return _status(fault) if isinstance(fault, int) else _lost(fault)


def _elsewhere(request):
    return httpx.Response(302, headers={"Location": "https://evil.example/x"})


def _gzipped(body: bytes):
    # As a stream: httpx would unpack a body that is given whole.
    return _status(200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(gzip.compress(body)))


def _stream(text):
    return _status(200, headers={"Content-Type": "text/event-stream"}, text=text)


def _complete(data=None):
    return "event: complete\ndata: " + (json.dumps([{"url": PICTURE_URL}]) if data is None else data) + "\n\n"


def _timeouts(request, seconds):
    return request.extensions["timeout"] == dict.fromkeys(("connect", "read", "write", "pool"), seconds)


def _is_failure(painting, outcome, status_code):
    attempt = painting.attempt
    assert (attempt.outcome, attempt.status_code) == (outcome, status_code)
    assert (painting.picture, painting.painted_by) == (None, None)
    return True


# The stage


def test_the_stage_is_asked_of_hugging_face(space):
    standin, client = space
    assert client.stage() == "RUNNING"
    (request,) = standin.requests
    assert (request.method, str(request.url)) == ("GET", RUNTIME)
    assert request.headers["Authorization"] == "Bearer " + TOKEN
    assert request.headers["Accept-Encoding"] == "identity"
    assert _timeouts(request, 20)


@pytest.mark.parametrize(
    "fault",
    [httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError, 429, 500, 503],
)
def test_a_lost_stage_question_is_unreached(space, fault):
    standin, client = space
    standin.stages = [_fault(fault)]
    with pytest.raises(SpaceUnreached) as raised:
        client.stage()
    assert _ON_THE_WAY not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__context__ is None


@pytest.mark.parametrize("behave", [_status(404), _status(401), _elsewhere], ids=["404", "401", "302"])
def test_a_refused_stage_question(space, behave):
    standin, client = space
    standin.stages = [behave]
    with pytest.raises(SpaceRefused) as raised:
        client.stage()
    assert raised.value.status_code == behave(None).status_code
    assert len(standin.requests) == 1


@pytest.mark.parametrize(
    "behave",
    [
        _status(200, json=[]),
        _status(200, json={}),
        _status(200, json={"stage": 1}),
        _status(200, json={"stage": "sleeping now"}),
        _status(200, json={"stage": "A" * 41}),
        _status(200, json={"stage": "RUNNING\n"}),
        _status(200, text="<html>no JSON</html>"),
        _gzipped(b'{"stage": "RUNNING"}'),
    ],
)
def test_an_answer_without_a_stage(space, behave):
    standin, client = space
    standin.stages = [behave]
    with pytest.raises(SpaceRefused) as raised:
        client.stage()
    assert raised.value.status_code is None


# The waking


def test_waking_paints_nothing(space):
    standin, client = space
    standin.on("wake", _status(200, json={"event_id": "abc"}))
    assert client.wake() is None
    (request,) = standin.requests
    assert (request.method, str(request.url)) == ("POST", HOST + "/gradio_api/call/paint")
    assert json.loads(request.content) == {"data": []}
    assert request.headers["Authorization"] == "Bearer " + TOKEN
    assert _timeouts(request, 10)


@pytest.mark.parametrize(
    "behave",
    [
        _lost(httpx.ReadTimeout),
        _lost(httpx.WriteTimeout),
        _lost(httpx.PoolTimeout),
        _lost(httpx.ReadError),
        _lost(httpx.RemoteProtocolError),
        _lost(httpx.LocalProtocolError),
        _status(404),
        _status(500),
        _status(200, json={"event_id": "abc"}),
        _gzipped(b'{"event_id": "abc"}'),
    ],
)
def test_waking_needs_no_answer(space, behave):
    standin, client = space
    standin.on("wake", behave)
    assert client.wake() is None
    assert standin.asked() == ["wake"]


@pytest.mark.parametrize("kind", [httpx.ConnectError, httpx.ConnectTimeout])
def test_waking_without_a_connection_is_unreached(space, kind):
    standin, client = space
    standin.on("wake", _lost(kind))
    with pytest.raises(SpaceUnreached) as raised:
        client.wake()
    assert _ON_THE_WAY not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__context__ is None


# The painting


def test_a_picture_is_painted(space, tmp_path):
    standin, client = space
    standin.paint(b"png")
    painting = _paint(client)
    assert (painting.picture, painting.painted_by) == (b"png", PAINTER)
    attempt = painting.attempt
    assert (attempt.outcome, attempt.status_code, attempt.purpose, attempt.model_id) == ("answered", 200, "painting", PAINTER)
    assert attempt.routed_via_raw == "huggingface/ckir/portrait-painter/flux-2-klein-4b"
    assert attempt.routed_via == RoutedVia("huggingface", "ckir/portrait-painter/flux-2-klein-4b")
    assert attempt.started_at == NOW
    assert standin.asked() == STEPS
    call, events, picture = standin.requests
    assert (call.method, str(call.url)) == ("POST", HOST + "/gradio_api/call/paint")
    prompt, painter, seed = json.loads(call.content)["data"]
    assert (prompt, painter) == (PROMPT, PAINTER)
    assert type(seed) is int and 0 <= seed <= 2147483647
    assert (events.method, str(events.url)) == ("GET", HOST + "/gradio_api/call/paint/3f9c1a7be2d44c06a1d7")
    assert (picture.method, str(picture.url)) == ("GET", PICTURE_URL)
    for request in standin.requests:
        assert request.headers["Authorization"] == "Bearer " + TOKEN
        assert request.headers["Accept-Encoding"] == "identity"
    (line,) = _log_lines(tmp_path)
    assert (line["purpose"], line["model_id"], line["outcome"], line["status_code"]) == ("painting", PAINTER, "answered", 200)
    assert line["routed_via"] == "huggingface/ckir/portrait-painter/flux-2-klein-4b"


def test_the_seed_changes(space):
    standin, client = space
    standin.paint(b"png")
    for _ in range(5):
        _paint(client)
    seeds = {json.loads(request.content)["data"][2] for request in standin.requests if request.method == "POST"}
    assert len(seeds) > 1


@pytest.mark.parametrize(
    "body",
    [{"event_id": event_id} for event_id in ("", "a/b", "..", "a?b", "a#b", "a" * 101, "é", "a\n", 7)] + [{}, []],
)
def test_the_event_id_is_checked(space, tmp_path, body):
    standin, client = space
    standin.paint(b"png")
    standin.on("call", _status(200, json=body))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == ["call"]
    assert [line["outcome"] for line in _log_lines(tmp_path)] == ["error"]


def test_the_longest_event_id_is_asked_for(space):
    standin, client = space
    standin.paint(b"png")
    standin.on("call", _status(200, json={"event_id": "aZ0_-" * 20}))
    assert _paint(client).picture == b"png"
    assert standin.requests[1].url.path == "/gradio_api/call/paint/" + "aZ0_-" * 20


@pytest.mark.parametrize(
    "text",
    [
        "event: heartbeat\ndata: null\n\n" * 3 + _complete(),
        ": comment\n\n: another\n" + _complete(),
        'event: generating\ndata: [{"url": "https://evil.example/x"}]\n\n' + _complete(),
        ("event: heartbeat\ndata: null\n\n" + _complete()).replace("\n", "\r\n"),
        # Without a last blank line: the end of the text ends the event too.
        _complete().rstrip("\n"),
        # An event's data are its first data line.
        _complete().rstrip("\n") + "\ndata: null\n\n",
    ],
)
def test_other_events_and_comments_are_passed_over(space, text):
    standin, client = space
    standin.paint(b"png")
    standin.on("events", _stream(text))
    assert _paint(client).picture == b"png"
    assert standin.asked() == STEPS


def test_an_error_with_a_picture_list_gives_no_picture(space):
    standin, client = space
    standin.paint(b"png")
    standin.on("events", _stream(EVENTS.replace("event: complete", "event: error")))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == ["call", "events"]


def test_the_first_end_decides(space):
    standin, client = space
    standin.paint(b"png")
    standin.on("events", _stream('event: error\ndata: {"error": "no GPU"}\n\n' + _complete()))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == ["call", "events"]
    standin.on("events", _stream(_complete() + "event: error\ndata: null\n\n"))
    assert _paint(client).picture == b"png"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "event: heartbeat\ndata: null\n\n" * 3,
        "event: complete\n\n",
        "event: complete\n",
        EVENTS[: EVENTS.index('"url"') + 20],
        # A data line that belongs to no ending.
        "data: " + json.dumps([{"url": PICTURE_URL}]) + "\n\n",
    ],
)
def test_half_a_stream_is_an_error(space, text):
    standin, client = space
    standin.paint(b"png")
    standin.on("events", _stream(text))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == ["call", "events"]


@pytest.mark.parametrize(
    "data",
    ["null", "[]", "[null]", "[{}]", '[{"url": 1}]', '{"url": "x"}', "no JSON", "[" * 100000],
    ids=["null", "empty", "null-in-list", "no-url", "url-number", "no-list", "no-json", "deep"],
)
def test_data_in_another_form_is_an_error(space, data):
    standin, client = space
    standin.paint(b"png")
    standin.on("events", _stream(_complete(data)))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == ["call", "events"]


@pytest.mark.parametrize(
    "address",
    [
        "http://ckir-portrait-painter.hf.space" + _FILE,
        "https://evil.example" + _FILE,
        HOST + ":444" + _FILE,
        "https://u@ckir-portrait-painter.hf.space" + _FILE,
        "https://ckir-portrait-painter.hf.space\\@evil.example" + _FILE,
        "https://ckir-portrait-painter.hf.space." + _FILE,
        "https://ckir-portrait-painter.hf.space.evil.example" + _FILE,
        HOST + "/other/file=/a",
        HOST + "/gradio_api/file=/tmp/../a",
        HOST + "/gradio_api/file=/tmp/b/../a",
        HOST + "/gradio_api/file=/tmp/%2e%2e/a",
        HOST + "/gradio_api/file=/tmp/b/%2E%2e/a",
        HOST + "/gradio_api/file=/tmp/./a",
        HOST + "/gradio_api/file=/tmp/%2e/a",
        HOST + "/gradio_api/file=/tmp/a/..",
        HOST + "/gradio_api/file=/a?x=1",
        HOST + "/gradio_api/file=/a#x",
        HOST + "/gradio_api/file=/a\n",
        HOST + ":99999" + _FILE,
        # What the library cannot read at all: a lone surrogate, a host that is no name.
        HOST + "/gradio_api/file=/a\ud800.png",
        "https://\ud800@h/",
        "https://xn--a/a",
        _FILE,
        "",
    ],
)
def test_the_address_of_the_picture_is_judged(space, address):
    standin, client = space
    standin.paint(b"png")
    standin.on("events", _stream(_complete(json.dumps([{"url": address}]))))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == ["call", "events"]


def test_the_address_is_read_as_the_library_reads_it(space):
    standin, client = space
    standin.paint(b"png")
    address = "https://CKIR-Portrait-Painter.HF.space:443/gradio_api/file=/tmp/gradio/a/my image.png"
    standin.on("events", _stream(_complete(json.dumps([{"url": address}]))))
    assert _paint(client).picture == b"png"
    assert str(standin.requests[-1].url) == HOST + "/gradio_api/file=/tmp/gradio/a/my%20image.png"


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize(
    "behave,outcome,status_code",
    [
        (_status(404), "error", 404),
        (_status(500), "error", 500),
        (_status(429), "refused", 429),
        (_elsewhere, "error", 302),
        (_lost(httpx.ReadTimeout), "timeout", None),
        (_lost(httpx.ReadError), "error", None),
    ],
    ids=["404", "500", "429", "302", "silent", "reset"],
)
def test_a_fault_of_a_step(space, tmp_path, step, behave, outcome, status_code):
    standin, client = space
    standin.paint(b"png")
    standin.on(step, behave)
    assert _is_failure(_paint(client), outcome, status_code)
    # Nothing after the step that failed, and so nothing at the other host either.
    assert standin.asked() == STEPS[: STEPS.index(step) + 1]
    (line,) = _log_lines(tmp_path)
    assert (line["outcome"], line["status_code"]) == (outcome, status_code)
    assert line["routed_via"] == "huggingface/ckir/portrait-painter/flux-2-klein-4b"


@pytest.mark.parametrize(
    "step,kind,outcome",
    [
        ("call", httpx.ConnectError, "unreachable"),
        ("call", httpx.ConnectTimeout, "unreachable"),
        ("events", httpx.ConnectError, "error"),
        ("events", httpx.ConnectTimeout, "timeout"),
        ("picture", httpx.ConnectError, "error"),
        ("picture", httpx.ConnectTimeout, "timeout"),
    ],
)
def test_only_a_first_call_without_a_connection_is_unreached(space, step, kind, outcome):
    standin, client = space
    standin.paint(b"png")
    standin.on(step, _lost(kind))
    assert _is_failure(_paint(client), outcome, None)


def _taking(standin, clock, *seconds):
    """The three steps of a good painting take so many `seconds` of the false clock."""
    standin.paint(b"png")
    for step, taken in zip(STEPS, seconds, strict=True):

        def slow(request, answer=standin._steps[step], taken=taken):
            clock.now += taken
            return answer(request)

        standin.on(step, slow)


@pytest.mark.parametrize("last,outcome", [(20, "answered"), (50, "timeout")])
def test_the_three_steps_share_one_deadline(space, clock, last, outcome):
    standin, client = space
    _taking(standin, clock, 50, 50, last)
    painting = _paint(client, timeout_s=120)
    assert (painting.attempt.outcome, painting.attempt.duration_s) == (outcome, 100 + last)
    timeouts = [request.extensions["timeout"] for request in standin.requests]
    assert [timeout["read"] for timeout in timeouts] == [60, 60, 20]
    for name in ("connect", "write", "pool"):
        assert [timeout[name] for timeout in timeouts] == [120, 70, 20]


@pytest.mark.parametrize(
    "seconds,asked",
    [((50, 50, 50), STEPS), ((50, 50, 21), STEPS), ((60, 60, 0), ["call", "events"]), ((120, 0, 0), ["call"]), ((121, 0, 0), ["call"])],
)
def test_a_painting_that_outlasts_the_deadline_is_a_timeout(space, clock, seconds, asked):
    standin, client = space
    _taking(standin, clock, *seconds)
    assert _is_failure(_paint(client, timeout_s=120), "timeout", None)
    assert standin.asked() == asked


def test_heartbeats_without_an_end_stop_at_the_deadline(space, clock):
    standin, client = space
    standin.paint(b"png")

    class Heartbeats(httpx.SyncByteStream):
        """As from a Space that paints on and on: a sign of life every 15 seconds."""

        def __iter__(self):
            for _ in range(100):
                clock.now += 15
                yield b"event: heartbeat\ndata: null\n\n"

    standin.on("events", _status(200, headers={"Content-Type": "text/event-stream"}, stream=Heartbeats()))
    painting = _paint(client, timeout_s=120)
    assert _is_failure(painting, "timeout", None)
    assert 120 <= painting.attempt.duration_s <= 135
    assert standin.asked() == ["call", "events"]


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("fault", ["long", "compressed"])
def test_a_body_too_long_or_compressed(space, monkeypatch, step, fault):
    standin, client = space
    standin.paint(b"png")
    if fault == "long":
        # Longer than the event id's answer, shorter than the padded ones below.
        monkeypatch.setattr(gateway, "_MAX_BODY_BYTES", 300)
        good = standin._steps[step](None).content
        standin.on(step, _status(200, stream=httpx.ByteStream(good + b" " * 300)))
    else:
        standin.on(step, _gzipped(standin._steps[step](None).content))
    assert _is_failure(_paint(client), "error", 200)
    assert standin.asked() == STEPS[: STEPS.index(step) + 1]


def test_an_empty_picture_is_an_error(space):
    standin, client = space
    standin.paint(b"")
    painting = _paint(client)
    assert _is_failure(painting, "error", 200)
    assert painting.picture is None
    assert standin.asked() == STEPS


def _holds_the_token(error):
    return TOKEN in str(error) or TOKEN in repr(error) or error.__context__ is not None or error.__cause__ is not None


def test_an_error_that_quotes_the_token_is_not_repeated(space, tmp_path, caplog):
    standin, client = space
    quoting = _lost(httpx.LocalProtocolError, f"Illegal header value b'Bearer {TOKEN}'")
    standin.stages = [quoting]
    with pytest.raises(SpaceUnreached) as raised:
        client.stage()
    assert not _holds_the_token(raised.value)
    standin.on("wake", quoting)
    assert client.wake() is None
    for step in STEPS:
        standin.paint(b"png")
        standin.on(step, quoting)
        painting = _paint(client)
        assert _is_failure(painting, "error", None)
        assert TOKEN not in repr(painting)
    assert len(_log_lines(tmp_path)) == 3
    assert TOKEN not in json.dumps(_log_lines(tmp_path)) and TOKEN not in caplog.text


def test_a_token_that_no_header_can_carry_is_not_repeated(tmp_path):
    # Not read from a file, which would refuse it: the client itself must not quote it either.
    standin = StandInSpace()
    standin.paint(b"png")
    with SpaceClient(SPACE, "hf_bäd-secret-888", transport=standin.transport, call_log=tmp_path / "calls.jsonl") as client:
        with pytest.raises(SpaceUnreached) as raised:
            client.stage()
        assert "secret-888" not in str(raised.value) and raised.value.__context__ is None
        assert client.wake() is None
        painting = _paint(client)
    assert painting.attempt.outcome == "error" and "secret-888" not in repr(painting)
    assert standin.requests == []
    assert "secret-888" not in (tmp_path / "calls.jsonl").read_text(encoding="utf-8")


def test_no_proxy_of_the_environment_is_used(monkeypatch):
    # Not with a real socket, as the gateway's test has it: the Space's address is fixed in the client,
    # and a client that did use the proxy would be found out only by asking Hugging Face itself.
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        for variable in (name, name.lower()):
            monkeypatch.setenv(variable, "http://127.0.0.1:9")
    for variable in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(variable, raising=False)
    # That the look can see a proxy at all: a plain client does take it.
    with httpx.Client() as plain:
        assert plain.trust_env and plain._mounts
    with SpaceClient(SPACE, TOKEN) as client:
        assert not client._http.trust_env and not client._http._mounts
        assert not client._http.follow_redirects


def test_certificates_are_checked():
    with SpaceClient(SPACE, TOKEN) as client:
        context = client._http._transport._pool._ssl_context
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_the_line_end_of_a_token_file_does_no_harm(tmp_path):
    token_file = tmp_path / "hf.token"
    token_file.write_bytes(TOKEN.encode() + b"\r\n")
    token_file.chmod(0o600)
    standin = StandInSpace()
    with SpaceClient(SPACE, read_gateway_key(token_file, kind="token file"), transport=standin.transport) as client:
        assert client.stage() == "RUNNING"
    assert standin.requests[0].headers["Authorization"] == "Bearer " + TOKEN


def test_a_painting_is_the_gateway_s_own_kind(space):
    standin, client = space
    standin.paint(b"png")
    assert isinstance(_paint(client), Painting)


# Waiting for a command


def _waited(client):
    said = []
    return wait_until_awake(client, said.append), said


def test_awake_at_once(space, clock):
    standin, client = space
    assert _waited(client) == (None, [])
    assert standin.asked() == ["stage"] and clock.sleeps == []


@pytest.mark.parametrize("stage", ["RUNNING_BUILDING", "RUNNING_APP_STARTING"])
def test_a_space_that_is_rebuilt_while_it_runs_may_paint(space, clock, stage):
    standin, client = space
    standin.stages = [stage]
    assert _waited(client) == (None, [])


def test_asleep(space, clock):
    standin, client = space
    standin.stages = ["SLEEPING", "APP_STARTING", "APP_STARTING", "RUNNING"]
    assert _waited(client) == (None, ["waking the painter, this takes about two minutes"])
    assert standin.asked() == ["stage", "wake", "stage", "stage", "stage"]
    assert clock.sleeps == [5, 5, 5]


def test_still_asleep(space, clock):
    standin, client = space
    standin.stages = ["SLEEPING", "SLEEPING", "RUNNING"]
    assert _waited(client) == (None, ["waking the painter, this takes about two minutes"])
    assert standin.asked() == ["stage", "wake", "stage", "wake", "stage"]


def test_starting(space, clock):
    standin, client = space
    standin.stages = ["BUILDING", "RUNNING"]
    assert _waited(client) == (None, ["waking the painter, this takes about two minutes"])
    assert standin.asked() == ["stage", "stage"]


def test_a_question_and_a_waking_call_lost_on_the_way(space, clock):
    standin, client = space
    standin.stages = ["SLEEPING", _lost(httpx.ReadError), _status(503), "RUNNING"]
    standin.on("wake", _lost(httpx.ConnectError))
    assert _waited(client) == (None, ["waking the painter, this takes about two minutes"])
    # A lost question tells nothing of the Space, so it is not woken again on its account.
    assert standin.asked() == ["stage", "wake", "stage", "stage", "stage"]


@pytest.mark.parametrize("fault", [httpx.ConnectError, httpx.ReadTimeout, 429, 500])
def test_the_first_question_lost(space, clock, fault):
    standin, client = space
    standin.stages = [_fault(fault), "RUNNING"]
    assert _waited(client) == ("the painter cannot be reached", [])
    assert standin.asked() == ["stage"] and clock.sleeps == []


@pytest.mark.parametrize("before", [[], ["SLEEPING"]])
def test_paused(space, clock, before):
    standin, client = space
    standin.stages = [*before, "PAUSED"]
    result, _ = _waited(client)
    assert result == "the painter is not running (PAUSED)"
    assert "stage" == standin.asked()[-1]


def test_refused(space, clock):
    standin, client = space
    standin.stages = [_status(404)]
    assert _waited(client) == ("the painter refused the question (status 404); check the token file", [])
    assert clock.sleeps == []


def test_no_stage(space, clock):
    standin, client = space
    standin.stages = [_status(200, json={})]
    assert _waited(client) == ("the painter's answer was not understood", [])
    assert clock.sleeps == []


@pytest.mark.parametrize("question_takes", [0, 3])
def test_never(space, clock, question_takes):
    standin, client = space

    def starting(request):
        clock.now += question_takes
        return httpx.Response(200, json={"stage": "APP_STARTING"})

    standin.stages = [starting]
    result, said = _waited(client)
    assert result == "the painter did not wake (APP_STARTING)"
    assert said == ["waking the painter, this takes about two minutes"]
    assert 290 <= clock.now <= 300
    assert set(clock.sleeps) == {5}
    assert "wake" not in standin.asked()
