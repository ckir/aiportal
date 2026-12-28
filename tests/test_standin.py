"""The stand-in gateway against what the real one was seen to send, so that neither drifts from the other unseen."""

import json
from pathlib import Path

import httpx
from conftest import KEY, MSG

from aiportal.gateway import GatewayClient, RoutedVia

RECORDED = json.loads((Path(__file__).parent / "data" / "gateway_recorded.json").read_text(encoding="utf-8"))


def misfits(made, recorded, path="body"):
    """Where `made` has a key the recorded answer lacks, or a value of another type."""
    if type(made) is not type(recorded):
        return [f"{path}: {type(made).__name__}, recorded {type(recorded).__name__}"]
    if isinstance(made, list):
        return [fault for item in made for fault in misfits(item, recorded[0], f"{path}[]")]
    if not isinstance(made, dict):
        return []
    faults = [f"{path}.{key}: not recorded" for key in made.keys() - recorded.keys()]
    for key in made.keys() & recorded.keys():
        faults += misfits(made[key], recorded[key], f"{path}.{key}")
    return faults


def recorded_models():
    return [RECORDED[name] for name in ("model_ready", "model_alias", "model_without_key")]


def test_the_client_reads_what_the_real_gateway_sent():
    def real(request):
        if request.method == "GET":
            return httpx.Response(200, json={"object": "list", "data": recorded_models()})
        return httpx.Response(200, headers=RECORDED["answer_headers"], json=RECORDED["answer"])

    with GatewayClient("http://recorded", KEY, transport=httpx.MockTransport(real)) as client:
        models = client.list_models()
        attempt = client.complete("m", MSG, purpose="t", max_tokens=16, timeout_s=5)

    assert [(model.id, model.is_ready, model.is_alias, model.context_window) for model in models] == [
        ("m", True, False, 1000), ("auto", False, True, 1000), ("n", False, False, None)]
    assert attempt.is_usable and attempt.text == "ready"
    assert attempt.routed_via == RoutedVia("groq", "openai/gpt-oss-120b")
    assert (attempt.prompt_tokens, attempt.completion_tokens, attempt.reasoning_chars) == (10, 5, len("thinking"))


def test_the_stand_in_sends_nothing_the_real_gateway_did_not(g):
    g.set_models(recorded_models())
    g.answer("m", "ready", routed_via="groq/openai/gpt-oss-120b", usage={"prompt_tokens": 10, "completion_tokens": 5})
    with httpx.Client(transport=g.transport, base_url="http://standin") as http:
        listed = http.get("/v1/models")
        answered = http.post("/v1/chat/completions", json={"model": "m"})

    assert listed.json() == {"object": "list", "data": recorded_models()}
    assert misfits(answered.json(), RECORDED["answer"]) == []
    assert {name.lower() for name in RECORDED["answer_headers"]} <= set(answered.headers)


def test_the_client_reads_the_picture_the_real_gateway_sent():
    def real(request):
        return httpx.Response(200, json=RECORDED["picture"])

    with GatewayClient("http://recorded", KEY, transport=httpx.MockTransport(real)) as client:
        painting = client.paint("@cf/m/p", "w", purpose="t", timeout_s=5)

    assert (painting.attempt.outcome, painting.picture, painting.painted_by) == ("answered", b"picture", "@cf/m/p")
    assert painting.attempt.routed_via_raw is None


def test_the_stand_in_sends_no_picture_the_real_gateway_did_not(g):
    g.paint("@cf/m/p", b"picture")
    with httpx.Client(transport=g.transport, base_url="http://standin") as http:
        painted = http.post("/v1/images/generations", json={"model": "@cf/m/p"})

    assert misfits(painted.json(), RECORDED["picture"]) == []
    assert "X-Routed-Via" not in painted.headers


def test_a_misfit_is_seen():
    assert misfits({"a": 1, "b": [{"c": "x"}]}, {"b": [{"c": 1}]}) == [
        "body.a: not recorded", "body.b[].c: str, recorded int"]
