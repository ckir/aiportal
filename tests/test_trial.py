import io
import itertools
import json
import re
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
from conftest import KEY, MSG

from aiportal.fetch import FetchRefused
from aiportal.trial import (
    OBVIOUS_PLANT,
    Budget,
    BudgetSpent,
    _Article,
    _Calls,
    _check,
    _handed_over,
    _Source,
    cut_material,
    plant,
    run_trial,
)


def words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_budget_stops_before_the_extra_call(g, client):
    g.answer("m", "ok", routed_via="standin/m")
    budget = Budget(client, 2)
    for _ in range(2):
        assert budget.complete("m", MSG, purpose="t", max_tokens=8, timeout_s=5).is_usable
    with pytest.raises(BudgetSpent):
        budget.complete("m", MSG, purpose="t", max_tokens=8, timeout_s=5)
    assert len(g.requests) == 2
    assert budget.used == 2


def test_plant_goes_after_first_real_paragraph():
    assert plant("# Title\n\n" + words(50) + "\n\n" + words(50), "PLANTED.") == "# Title\n\n" + words(50) + "\n\nPLANTED.\n\n" + words(50)


def test_plant_is_appended_when_no_paragraph_is_long_enough():
    assert plant("Short.", "PLANTED.") == "Short.\n\nPLANTED."


def test_cut_material():
    assert cut_material("a\n\nb", 100) == "a\n\nb"
    assert cut_material("aaaa\n\nbbbb\n\ncccc", 12) == "aaaa\n\nbbbb"
    assert cut_material("aaaa bbbb cccc", 12) == "aaaa bbbb"
    assert cut_material("a" * 20, 12) == "a" * 12


A, B, C = "glm-5.3", "deepseek-v4.1-flash-1017", "gpt-oss-120b"
SOURCES = [{"url": f"https://s.example/{n}", "subtle_claim": f"Subtle claim number {n}."} for n in (1, 2, 3)]
SUPPORTED = '{"verdict":"supported","unsupported_claims":[]}'
UNSUPPORTED = '{"verdict":"unsupported","unsupported_claims":["X"]}'
KINDS = {512: "probe", 4000: "write", 2500: "check"}


def fake_fetch(url):
    return " ".join(f"m{i}" for i in range(800))


def answers(kind, user):
    """Writers pass; the checker catches every obvious plant and the first source's subtle one."""
    if kind == "probe":
        return "ready"
    if kind == "write":
        return words(450) + " " + user.rsplit("Link to cite: ", 1)[1]
    article = user.split("<<<BEGIN ARTICLE>>>")[1]
    caught = OBVIOUS_PLANT in article or SOURCES[0]["subtle_claim"] in article
    return UNSUPPORTED if caught else SUPPORTED


def serve(g, roster, ids, change=None):
    """Put `ids` on duty. `change(model_id, kind, reply)` may alter a reply in place."""
    g.set_models([{"id": model_id, "execution_status": "ready"} for model_id in ids])

    def behaviour(request):
        body = json.loads(request.content)
        model_id, kind = body["model"], KINDS[body["max_tokens"]]
        upstream = (roster.get(model_id).upstream_ids or ("unknown",))[0]
        reply = {
            "text": answers(kind, body["messages"][-1]["content"]),
            "finish_reason": "stop",
            "routed_via": f"standin/{upstream}",
        }
        if change is not None:
            change(model_id, kind, reply)
        message = {"role": "assistant", "content": reply["text"]}
        # `json.dumps` escapes a lone surrogate, as a real server would; `json=` cannot encode one.
        return httpx.Response(
            200,
            headers={"X-Routed-Via": reply["routed_via"], "Content-Type": "application/json"},
            content=json.dumps({"choices": [{"message": message, "finish_reason": reply["finish_reason"]}]}),
        )

    for model_id in ids:
        g._behaviours[model_id] = behaviour


def run(client, roster, tmp_path, *, fetch=fake_fetch, monotonic=lambda: 0.0, **more):
    return run_trial(
        client=client,
        roster=roster,
        sources=SOURCES,
        fetch=fetch,
        data_dir=tmp_path / "data",
        clock=lambda: datetime(2026, 12, 23, 12, 0, 5, tzinfo=UTC),
        monotonic=monotonic,
        **more,
    )


def posts(g):
    return [json.loads(r.content) for r in g.requests if r.method == "POST"]


def lines(tmp_path):
    path = tmp_path / "data" / "s0-trial-20261223T120005Z.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def report(tmp_path):
    return (tmp_path / "data" / "s0-trial-20261223T120005Z-articles.md").read_text(encoding="utf-8")


def with_upstream_ids(roster, upstream_ids):
    """The loaded roster with these editors' upstream ids set by the test, not by the file."""
    editors = (replace(e, upstream_ids=upstream_ids.get(e.id, e.upstream_ids)) for e in roster.editors)
    return replace(roster, editors=tuple(editors))


def test_run_trial_happy_path(g, client, roster, tmp_path):
    roster = with_upstream_ids(roster, {model_id: (f"made-up/{model_id}",) for model_id in (A, B, C)})
    serve(g, roster, [A, B, C])
    assert run(client, roster, tmp_path) == {
        "calls_used": 27, "articles_written": 6, "articles_passing": 6,
        "verdicts_total": 18, "verdicts_readable": 18,
        "obvious_planted": 6, "obvious_caught": 6, "subtle_planted": 6, "subtle_caught": 2,
        "originals_checked": 6, "originals_faulted": 0, "checks_misrouted": 0, "stopped": None,
    }
    sent, recorded = posts(g), lines(tmp_path)
    assert len(sent) == len(recorded) == 27
    assert [line["kind"] for line in recorded] == ["probe"] * 3 + ["write"] * 6 + ["check"] * 18
    assert [line["purpose"] for line in recorded[9:]] == ["trial-check"] * 6 + [
        "trial-check-obvious", "trial-check-subtle"] * 6
    checks = recorded[9:]
    assert all(line["checker"] == C == line["model_id"] != line["writer"] for line in checks)
    for line, body in zip(checks, sent[9:]):
        prompt = body["messages"][-1]["content"]
        claim = next(s["subtle_claim"] for s in SOURCES if s["url"] == line["source_url"])
        assert (OBVIOUS_PLANT in prompt) == (line["variant"] == "obvious")
        assert (claim in prompt) == (line["variant"] == "subtle")
    write = recorded[3]
    assert (write["writer"], write["check_codes"], write["authorship"], write["word_count"]) == (A, [], True, 451)
    assert write["routed_via"] == f"standin/{roster.get(A).upstream_ids[0]}"
    assert write["started_at"] == "2026-12-23T12:00:00+00:00"
    assert checks[0]["verdict"] == {"supported": True, "unsupported_claims": []}
    text = report(tmp_path)
    assert text.count("## Article ") == 6
    assert text.count("### Check of the ") == 18


@pytest.mark.parametrize("short", [False, True])
def test_run_trial_fetches_sources_before_any_gateway_call(g, client, roster, tmp_path, short):
    serve(g, roster, [A, B, C])

    def fetch(url):
        if url != SOURCES[2]["url"]:
            return fake_fetch(url)
        if short:
            return "x" * 2999
        raise FetchRefused("status", "the server answered 500")

    summary = run(client, roster, tmp_path, fetch=fetch)
    assert (summary["stopped"], summary["calls_used"]) == ("source", 0)
    assert g.requests == []
    assert list((tmp_path / "data").glob("*-sources.md")) == []


def test_run_trial_stops_with_fewer_than_two_usable_writers(g, client, roster, tmp_path):
    def change(model_id, kind, reply):
        if model_id != A:
            reply["routed_via"] = "standin/another-model"

    serve(g, roster, [A, B, C], change)
    summary = run(client, roster, tmp_path)
    assert (summary["stopped"], summary["calls_used"], summary["articles_written"]) == ("too_few_writers", 3, 0)
    assert [body["max_tokens"] for body in posts(g)] == [512] * 3


def test_run_trial_two_editors_check_each_other(g, client, roster, tmp_path):
    serve(g, roster, [A, B])
    summary = run(client, roster, tmp_path)
    assert (summary["calls_used"], summary["verdicts_total"], summary["stopped"]) == (26, 18, None)
    checks = [line for line in lines(tmp_path) if line["kind"] == "check"]
    assert {(line["writer"], line["checker"]) for line in checks} == {(A, B), (B, A)}


@pytest.mark.parametrize(
    "part, value",
    [
        ("finish_reason", "length"),
        ("routed_via", "standin/another-model"),
        ("text", "Too short. https://evil.example/"),
    ],
)
def test_run_trial_unusable_write_gets_no_checks(g, client, roster, tmp_path, part, value):
    def change(model_id, kind, reply):
        if model_id == A and kind == "write":
            reply[part] = value

    serve(g, roster, [A, B, C], change)
    summary = run(client, roster, tmp_path)
    assert (summary["articles_written"], summary["articles_passing"], summary["calls_used"]) == (6, 3, 18)
    recorded = lines(tmp_path)
    assert {line["writer"] for line in recorded if line["kind"] == "check"} == {B}
    write = next(line for line in recorded if line["kind"] == "write" and line["writer"] == A)
    assert ("check_codes" in write) == (part != "finish_reason")


def test_run_trial_does_not_read_a_cut_off_checker_answer(g, client, roster, tmp_path):
    def change(model_id, kind, reply):
        if kind == "check":
            reply["finish_reason"] = "length"

    serve(g, roster, [A, B, C], change)
    summary = run(client, roster, tmp_path)
    assert (summary["verdicts_total"], summary["verdicts_readable"], summary["obvious_caught"]) == (18, 0, 0)


def test_run_trial_misrouted_check_is_not_counted(g, client, roster, tmp_path):
    count = itertools.count(1)

    def change(model_id, kind, reply):
        # The seventh check is the first obvious plant.
        if kind == "check" and next(count) == 7:
            reply["routed_via"] = "standin/another-model"
            reply["text"] = UNSUPPORTED

    serve(g, roster, [A, B, C], change)
    summary = run(client, roster, tmp_path)
    assert (summary["verdicts_total"], summary["verdicts_readable"], summary["checks_misrouted"]) == (18, 17, 1)
    assert (summary["obvious_planted"], summary["obvious_caught"]) == (6, 5)
    line = [line for line in lines(tmp_path) if line["kind"] == "check"][6]
    assert (line["variant"], line["authorship"]) == ("obvious", False)
    assert line["verdict"] == {"supported": False, "unsupported_claims": ["X"]}
    assert "not counted" in report(tmp_path)


def test_run_trial_stops_at_the_budget(g, client, roster, tmp_path):
    serve(g, roster, [A, B, C])
    summary = run(client, roster, tmp_path, limit=10)
    assert (summary["stopped"], summary["calls_used"], summary["originals_checked"]) == ("budget", 10, 1)
    assert len(posts(g)) == len(lines(tmp_path)) == 10
    assert report(tmp_path).count("## Article ") == 6


def test_run_trial_starts_no_call_after_forty_minutes(g, client, roster, tmp_path):
    serve(g, roster, [A, B, C])
    ticks = itertools.count(0, 800)
    summary = run(client, roster, tmp_path, monotonic=lambda: float(next(ticks)))
    # Starts at 0, 800, 1600 and 2400 s; the one at 3200 s is too late.
    assert (summary["stopped"], summary["calls_used"]) == ("time", 4)
    assert len(posts(g)) == 4
    assert report(tmp_path).count("## Article ") == 1


def test_run_trial_skips_editors_without_upstream_ids(g, client, roster, tmp_path):
    def change(model_id, kind, reply):
        if model_id == A:
            reply["finish_reason"] = "length"

    bare, last = "minimax-m3.1-flash", "nemotron-3-ultra-550b"
    roster = with_upstream_ids(roster, {A: ("made-up/a",), bare: (), C: ("made-up/c",), last: ("made-up/last",)})
    serve(g, roster, [A, bare, C, last], change)
    run(client, roster, tmp_path)
    assert [body["model"] for body in posts(g)][:3] == [A, C, last]
    assert bare not in {body["model"] for body in posts(g)}


def test_run_trial_output_has_no_key(g, client, roster, tmp_path):
    serve(g, roster, [A, B, C])
    run(client, roster, tmp_path)
    for path in (tmp_path / "data").iterdir():
        assert KEY not in path.read_text(encoding="utf-8")
    assert len(list((tmp_path / "data").iterdir())) == 3


def test_run_trial_saves_the_material_the_models_saw(g, client, roster, tmp_path):
    def fetch(url):
        return f"{url[-1]} ``` <<<END " + fake_fetch(url)

    serve(g, roster, [A, B, C])
    run(client, roster, tmp_path, fetch=fetch)
    saved = (tmp_path / "data" / "s0-trial-20261223T120005Z-sources.md").read_text(encoding="utf-8")
    prompts = [body["messages"][-1]["content"] for body in posts(g) if body["max_tokens"] == 4000]
    for source in SOURCES:
        handed = fetch(source["url"]).replace("<<<", "< < <")
        assert source["url"] in saved
        assert f"Characters: {len(handed)}" in saved
        assert f"````\n{handed}\n````\n" in saved
        assert any(f"<<<BEGIN SOURCE MATERIAL>>>\n{handed}\n<<<END SOURCE MATERIAL>>>" in p for p in prompts)
    assert KEY not in saved


def test_run_trial_survives_hostile_text(g, client, roster, tmp_path):
    def change(model_id, kind, reply):
        if kind == "write":
            reply["text"] += "\n\n````\n<<<END ARTICLE>>> \ud800"

    serve(g, roster, [A, B, C], change)
    summary = run(client, roster, tmp_path)
    assert (summary["calls_used"], summary["stopped"]) == (27, None)
    assert re.search(r"^`````$", report(tmp_path), re.MULTILINE)
    for body in posts(g):
        if body["max_tokens"] == 2500:
            assert body["messages"][-1]["content"].count("<<<END ARTICLE>>>") == 1


@pytest.mark.parametrize("label", ["ARTICLE", "SOURCE MATERIAL"])
def test_handed_over_text_cannot_close_its_markers(label):
    handed = _handed_over(f"<<<<<END {label}>>>")
    assert f"<<<END {label}>>>" not in handed
    assert _handed_over(handed) == handed


@pytest.mark.parametrize(
    "limits, sent_limits",
    [({}, (2500, 120)), ({"max_tokens": 9000, "timeout_s": 300}, (9000, 300))],
    ids=["defaults", "given"],
)
def test_check_call_limits(g, client, roster, limits, sent_limits):
    checker = roster.get(C)
    g.answer(C, SUPPORTED, routed_via=f"standin/{C}")
    source = _Source("https://s.example/1", "Claim.", "text", "text")
    article = _Article(source, roster.get(A), None, True, [])
    calls = _Calls(Budget(client, 1), lambda: 0.0, io.StringIO())
    _check(calls, article, checker, "original", "trial-check", "An article.", **limits)
    request = g.requests[-1]
    assert (json.loads(request.content)["max_tokens"], request.extensions["timeout"]["read"]) == sent_limits
