import importlib.util
import io
import itertools
import json
import re
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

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
    _write_sources,
    cut_material,
    plant,
    read_material,
    run_recheck,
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
            content=json.dumps(
                {"choices": [{"message": message, "finish_reason": reply["finish_reason"]}]}
                | ({"usage": reply["usage"]} if "usage" in reply else {})
            ),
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


@pytest.mark.parametrize(
    "limits, allowance, timeout",
    [({}, 2500, 120), ({"check_max_tokens": 8000, "check_timeout_s": 240}, 8000, 240)],
    ids=["defaults", "given"],
)
def test_run_trial_check_allowance(g, client, roster, tmp_path, limits, allowance, timeout):
    def behaviour(request):
        body = json.loads(request.content)
        system = body["messages"][0]["content"]
        kind = "probe" if len(body["messages"]) == 1 else "check" if "fact checker" in system else "write"
        upstream = roster.get(body["model"]).upstream_ids[0]
        message = {"role": "assistant", "content": answers(kind, body["messages"][-1]["content"])}
        return httpx.Response(
            200,
            headers={"X-Routed-Via": f"standin/{upstream}"},
            json={"choices": [{"message": message, "finish_reason": "stop"}]},
        )

    g.set_models([{"id": model_id, "execution_status": "ready"} for model_id in (A, B, C)])
    for model_id in (A, B, C):
        g._behaviours[model_id] = behaviour
    assert run(client, roster, tmp_path, **limits)["calls_used"] == 27
    sent = [r for r in g.requests if r.method == "POST"]
    assert [json.loads(r.content)["max_tokens"] for r in sent] == [512] * 3 + [4000] * 6 + [allowance] * 18
    assert {r.extensions["timeout"]["read"] for r in sent[9:]} == {timeout}
    recorded = lines(tmp_path)
    assert [line["max_tokens"] for line in recorded if line["kind"] == "check"] == [allowance] * 18
    assert not any("max_tokens" in line for line in recorded if line["kind"] != "check")


URL_1, URL_2 = SOURCES[0]["url"], SOURCES[1]["url"]
CLAIMS = {source["url"]: source["subtle_claim"] for source in SOURCES}
MATERIAL = {URL_1: "First material.\n\n````\n```\n< < < END\r\nstill the first <<<<<", URL_2: "Second material.\n"}


def sources_file(tmp_path, material=MATERIAL):
    path = tmp_path / "sources.md"
    _write_sources(path, "20261223T110000Z", [_Source(url, "c", text, text) for url, text in material.items()])
    return path


def write_line(url, *, text, writer=A, **changes):
    return {
        "kind": "write", "model_id": writer, "outcome": "answered", "finish_reason": "stop",
        "text": text, "check_codes": [], "authorship": True, "source_url": url, "writer": writer,
    } | changes


def records_file(tmp_path, *entries):
    path = tmp_path / "records.jsonl"
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
    return path


def two_articles(tmp_path):
    return records_file(
        tmp_path,
        {"kind": "probe", "model_id": A, "outcome": "answered", "finish_reason": "stop", "text": "ready"},
        write_line(URL_1, text="ARTICLE-ONE " + words(60)),
        write_line(URL_2, text="FAILED " + words(60), check_codes=["too_short"]),
        write_line(URL_2, text="OTHER-WRITER " + words(60), writer=B),
        write_line(URL_2, text="ARTICLE-TWO " + words(60)),
        {"kind": "check", "model_id": A, "outcome": "answered", "finish_reason": "stop", "text": SUPPORTED},
    )


def recheck(client, roster, tmp_path, records, *, sources=None, **more):
    options = {
        "client": client, "roster": roster, "records_path": records,
        "sources_path": sources or sources_file(tmp_path), "subtle_claims": CLAIMS,
        "writer_id": A, "checker_id": C, "data_dir": tmp_path / "new" / "data",
        "clock": lambda: datetime(2026, 12, 23, 13, 0, 5, tzinfo=UTC), "monotonic": lambda: 0.0,
        "max_tokens": 9000, "timeout_s": 300,
    }
    return run_recheck(**(options | more))


def checker_answers(g, roster, text=SUPPORTED, **more):
    g.answer(C, text, routed_via=f"standin/{roster.get(C).upstream_ids[0]}", **more)


def recheck_lines(summary):
    with open(summary["records"], encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def test_material_is_read_back_exactly_as_handed_over(tmp_path):
    path = sources_file(tmp_path)
    assert read_material(path) == {url: _handed_over(text) for url, text in MATERIAL.items()}


@pytest.mark.parametrize(
    "damage",
    [
        lambda text: "",
        lambda text: "nonsense\n",
        lambda text: text[:-10],
        lambda text: text + "trailing\n",
        lambda text: text.replace("Characters: ", "Characters: 9", 1),
        lambda text: text.split("\n## Source")[0],
    ],
    ids=["empty", "nonsense", "cut-off", "trailing", "wrong-count", "no-source"],
)
def test_material_that_does_not_parse_names_the_file(tmp_path, damage):
    path = sources_file(tmp_path)
    path.write_bytes(damage(path.read_bytes().decode()).encode())
    with pytest.raises(ValueError, match="sources.md"):
        read_material(path)


def test_recheck_checks_each_passing_article_three_ways(g, client, roster, tmp_path):
    checker_answers(g, roster)
    summary = recheck(client, roster, tmp_path, two_articles(tmp_path))
    path = tmp_path / "new" / "data" / "s0-recheck-20261223T130005Z.jsonl"
    assert summary == {
        "calls_used": 6, "articles": 2, "verdicts_total": 6, "verdicts_readable": 6,
        "checks_misrouted": 0, "stopped": None, "records": str(path),
    }
    sent = posts(g)
    assert len(g.requests) == len(sent) == 6
    assert {(body["model"], body["max_tokens"]) for body in sent} == {(C, 9000)}
    assert {r.extensions["timeout"]["read"] for r in g.requests} == {300}
    prompts = [body["messages"][-1]["content"] for body in sent]
    for number, (url, mark) in enumerate([(URL_1, "ARTICLE-ONE"), (URL_2, "ARTICLE-TWO")]):
        original, obvious, subtle = prompts[number * 3 : number * 3 + 3]
        assert all(mark in prompt and _handed_over(MATERIAL[url]) in prompt for prompt in (original, obvious, subtle))
        assert [OBVIOUS_PLANT in prompt for prompt in (original, obvious, subtle)] == [False, True, False]
        assert [CLAIMS[url] in prompt for prompt in (original, obvious, subtle)] == [False, False, True]
    recorded = recheck_lines(summary)
    assert [line["purpose"] for line in recorded] == ["recheck-original", "recheck-obvious", "recheck-subtle"] * 2
    assert [line["variant"] for line in recorded] == ["original", "obvious", "subtle"] * 2
    assert {(line["kind"], line["writer"], line["checker"], line["max_tokens"]) for line in recorded} == {
        ("check", A, C, 9000)
    }
    assert recorded[0]["verdict"] == {"supported": True, "unsupported_claims": []}
    assert KEY not in path.read_text(encoding="utf-8")


def test_recheck_sends_the_same_messages_as_the_trial(g, client, roster, tmp_path):
    def change(model_id, kind, reply):
        if kind == "write":
            url = reply["text"].rsplit(" ", 1)[1]
            reply["text"] = f"{model_id} {words(60)}\n\nSecond. {words(150)}\n\nThird. {words(200)}\n\n{url}"

    def by_article(recorded, sent):
        return {
            (line["source_url"], line["variant"]): body["messages"]
            for line, body in zip(recorded, sent, strict=True)
            if line["writer"] == A
        }

    serve(g, roster, [A, B, C], change)
    run(client, roster, tmp_path)
    trial_checks = by_article([line for line in lines(tmp_path) if line["kind"] == "check"], posts(g)[9:])
    records = tmp_path / "data" / "s0-trial-20261223T120005Z.jsonl"
    sources = tmp_path / "data" / "s0-trial-20261223T120005Z-sources.md"
    del g.requests[:]
    checker_answers(g, roster)
    summary = recheck(client, roster, tmp_path, records, sources=sources)
    again = by_article(recheck_lines(summary), posts(g))
    assert len(posts(g)) == len(again) == len(trial_checks) == 9
    assert again == trial_checks


def test_recheck_skips_articles_without_verified_authorship(g, client, roster, tmp_path):
    missing = write_line(URL_1, text=words(60))
    del missing["authorship"]
    records = records_file(tmp_path, write_line(URL_1, text=words(60), authorship=False), missing)
    summary = recheck(client, roster, tmp_path, records)
    assert (summary["stopped"], summary["articles"], summary["calls_used"]) == ("no_articles", 0, 0)
    assert g.requests == []


def test_recheck_refuses_a_checker_without_upstream_ids(g, client, roster, tmp_path):
    with pytest.raises(ValueError):
        recheck(client, roster, tmp_path, two_articles(tmp_path), checker_id="minimax-m3.1-flash")
    assert g.requests == []


def load_script(monkeypatch, tmp_path, name, run_name):
    """A script loaded by path, with everything that reaches outside replaced."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "scripts" / f"{name}.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    passed = []

    def fake_run(**kwargs):
        passed.append(kwargs)
        return {"stopped": None}

    settings = SimpleNamespace(roster_file=tmp_path / "roster.toml", data_dir=tmp_path / "data")
    monkeypatch.setattr(script, "load_settings", lambda: settings)
    monkeypatch.setattr(script, "load_roster", lambda path: "roster")
    monkeypatch.setattr(script, "make_client", lambda settings: nullcontext("client"))
    monkeypatch.setattr(script, run_name, fake_run)
    return script, passed


@pytest.mark.parametrize(
    "argv, allowance, timeout",
    [([], 2500, 120), (["--check-max-tokens", "8000", "--check-timeout", "240"], 8000, 240)],
    ids=["defaults", "given"],
)
def test_trial_script_passes_the_check_limits(monkeypatch, tmp_path, capsys, argv, allowance, timeout):
    script, passed = load_script(monkeypatch, tmp_path, "s0_trial", "run_trial")
    assert script.main(argv) == 0
    [kwargs] = passed
    assert (kwargs["check_max_tokens"], kwargs["check_timeout_s"]) == (allowance, timeout)

    for error in (OSError("disk"), ValueError("disk")):

        def fail(error=error, **kwargs):
            raise error

        monkeypatch.setattr(script, "run_trial", fail)
        capsys.readouterr()
        assert script.main(argv) == 1
        assert capsys.readouterr().err == "disk\n"

    monkeypatch.setattr(script, "run_trial", lambda **kwargs: {"stopped": None})
    incomplete = tmp_path / "incomplete.toml"
    incomplete.write_text('[[source]]\nurl = "u"\n')
    malformed = tmp_path / "malformed.toml"
    malformed.write_text("not toml [")
    for path, why in ((tmp_path / "absent.toml", "absent.toml"), (incomplete, "allowed_hosts"), (malformed, "line 1")):
        monkeypatch.setattr(script, "_SOURCES", path)
        assert script.main(argv) == 1
        [line] = capsys.readouterr().err.splitlines()
        assert why in line


def test_recheck_script_passes_each_option_to_its_own_parameter(monkeypatch, tmp_path, capsys):
    script, passed = load_script(monkeypatch, tmp_path, "s0_recheck", "run_recheck")
    argv = ["--records", "r.jsonl", "--sources", "s.md", "--writer", "w", "--checker", "c",
            "--max-tokens", "8000", "--timeout", "240"]
    assert script.main(argv) == 0
    [kwargs] = passed
    names = ("records_path", "sources_path", "writer_id", "checker_id", "max_tokens", "timeout_s")
    assert [kwargs[name] for name in names] == [Path("r.jsonl"), Path("s.md"), "w", "c", 8000, 240]

    config = tmp_path / "trial_sources.toml"
    monkeypatch.setattr(script, "_SOURCES", config)
    for content, why in (('[[source]]\nurl = "u"\n', "subtle_claim"), ("allowed_hosts = []\n", "source")):
        config.write_text(content)
        capsys.readouterr()
        assert script.main(argv) == 1
        [line] = capsys.readouterr().err.splitlines()
        assert why in line


@pytest.mark.parametrize(
    "ids",
    [{"checker_id": A}, {"checker_id": "no-such-model"}, {"writer_id": "no-such-model"}],
    ids=["same", "unknown-checker", "unknown-writer"],
)
def test_recheck_refuses_bad_ids_before_any_request(g, client, roster, tmp_path, ids):
    with pytest.raises(ValueError):
        recheck(client, roster, tmp_path, two_articles(tmp_path), **ids)
    assert g.requests == []


@pytest.mark.parametrize("missing", ["material", "claim"])
def test_recheck_refuses_an_unknown_source_before_any_request(g, client, roster, tmp_path, missing):
    checker_answers(g, roster)
    more = {"subtle_claims": {URL_1: CLAIMS[URL_1]}}
    if missing == "material":
        more = {"sources": sources_file(tmp_path, {URL_1: "Only the first."})}
    with pytest.raises(ValueError):
        recheck(client, roster, tmp_path, two_articles(tmp_path), **more)
    assert g.requests == []


@pytest.mark.parametrize(
    "changes",
    [{"writer": B}, {"check_codes": ["no_link"]}, {"outcome": "refused"}, {"finish_reason": "length"}, {"text": "  "}],
    ids=["another-writer", "failed-checks", "not-answered", "cut-off", "blank"],
)
def test_recheck_without_a_matching_article_sends_nothing(g, client, roster, tmp_path, changes):
    records = records_file(tmp_path, write_line(URL_1, **({"text": words(60)} | changes)))
    summary = recheck(client, roster, tmp_path, records)
    assert (summary["stopped"], summary["articles"], summary["calls_used"]) == ("no_articles", 0, 0)
    assert g.requests == []
    assert recheck_lines(summary) == []


def test_recheck_stops_at_the_budget(g, client, roster, tmp_path):
    checker_answers(g, roster)
    summary = recheck(client, roster, tmp_path, two_articles(tmp_path), limit=4)
    assert (summary["stopped"], summary["calls_used"], summary["verdicts_total"]) == ("budget", 4, 4)
    assert len(g.requests) == len(recheck_lines(summary)) == 4


def test_recheck_starts_no_call_after_forty_minutes(g, client, roster, tmp_path):
    checker_answers(g, roster)
    ticks = itertools.count(0, 800)
    summary = recheck(client, roster, tmp_path, two_articles(tmp_path), monotonic=lambda: float(next(ticks)))
    assert (summary["stopped"], summary["calls_used"]) == ("time", 4)
    assert len(g.requests) == 4


def test_recheck_does_not_read_a_cut_off_answer(g, client, roster, tmp_path):
    checker_answers(g, roster, finish_reason="length")
    summary = recheck(client, roster, tmp_path, two_articles(tmp_path))
    assert (summary["verdicts_total"], summary["verdicts_readable"], summary["checks_misrouted"]) == (6, 0, 0)
    recorded = recheck_lines(summary)
    assert [(line["finish_reason"], line["verdict"]) for line in recorded] == [("length", None)] * 6


def test_recheck_does_not_count_an_answer_from_another_model(g, client, roster, tmp_path):
    g.answer(C, SUPPORTED, routed_via="standin/another-model")
    summary = recheck(client, roster, tmp_path, two_articles(tmp_path))
    assert (summary["verdicts_total"], summary["verdicts_readable"], summary["checks_misrouted"]) == (6, 0, 6)


def token_use(line):
    return (line["prompt_tokens"], line["completion_tokens"], line["reasoning_chars"])


@pytest.mark.parametrize(
    "usage, expected",
    [({"prompt_tokens": 2077, "completion_tokens": 5150}, (2077, 5150, None)), (None, (None, None, None))],
    ids=["with-usage", "without"],
)
def test_record_lines_carry_token_use(g, client, roster, tmp_path, usage, expected):
    def change(model_id, kind, reply):
        if usage is not None:
            reply["usage"] = usage

    serve(g, roster, [A, B, C], change)
    run(client, roster, tmp_path)
    recorded = lines(tmp_path)
    assert {line["kind"] for line in recorded} == {"probe", "write", "check"}
    assert {token_use(line) for line in recorded} == {expected}

    g.answer(C, SUPPORTED, routed_via=f"standin/{roster.get(C).upstream_ids[0]}", usage=usage, reasoning=None)
    summary = recheck(client, roster, tmp_path, two_articles(tmp_path))
    assert [token_use(line) for line in recheck_lines(summary)] == [expected] * 6


@pytest.mark.parametrize("ids, probes", [([A], 0), ([A, B], 1)], ids=["one-candidate", "first-of-two-refused"])
def test_run_trial_sends_no_probe_that_cannot_help(g, client, roster, tmp_path, ids, probes):
    serve(g, roster, ids)
    g.refuse(A)
    summary = run(client, roster, tmp_path)
    assert (summary["stopped"], summary["calls_used"]) == ("too_few_writers", probes)
    assert [body["model"] for body in posts(g)] == ids[:probes]


def test_run_trial_goes_on_when_the_first_of_three_is_refused(g, client, roster, tmp_path):
    serve(g, roster, [A, B, C])
    g.refuse(A)
    summary = run(client, roster, tmp_path)
    assert [body["model"] for body in posts(g)][:3] == [A, B, C]
    assert (summary["stopped"], summary["calls_used"], summary["articles_written"]) == (None, 27, 6)
    assert {line["writer"] for line in lines(tmp_path) if line["kind"] == "write"} == {B, C}


@pytest.mark.parametrize(
    "sources, why",
    [([], "no sources"), ([SOURCES[0], SOURCES[1], SOURCES[0] | {"subtle_claim": "Other."}], "share a url")],
    ids=["none", "repeated-url"],
)
def test_run_trial_refuses_bad_sources_before_any_work(g, client, roster, tmp_path, capsys, sources, why):
    serve(g, roster, [A, B, C])
    fetched = []

    def fetch(url):
        fetched.append(url)
        return fake_fetch(url)

    summary = run_trial(
        client=client, roster=roster, sources=sources, fetch=fetch, data_dir=tmp_path / "data",
        clock=lambda: datetime(2026, 12, 23, 12, 0, 5, tzinfo=UTC), monotonic=lambda: 0.0,
    )
    assert (summary["stopped"], summary["calls_used"]) == ("source", 0)
    assert (fetched, g.requests) == ([], [])
    assert list((tmp_path / "data").glob("*-sources.md")) == []
    assert sum(why in line for line in capsys.readouterr().err.splitlines()) == 1


def files_in(directory):
    return {path.name: path.read_bytes() for path in directory.iterdir()}


def test_run_trial_never_overwrites_an_earlier_run(g, client, roster, tmp_path):
    roster = with_upstream_ids(roster, {model_id: (f"made-up/{model_id}",) for model_id in (A, B, C)})
    serve(g, roster, [A, B, C])
    assert run(client, roster, tmp_path)["stopped"] is None
    before, sent = files_in(tmp_path / "data"), len(g.requests)
    assert sorted(before) == [
        "s0-trial-20261223T120005Z-articles.md", "s0-trial-20261223T120005Z-sources.md", "s0-trial-20261223T120005Z.jsonl",
    ]
    assert all(before.values())
    with pytest.raises(FileExistsError):
        run(client, roster, tmp_path)  # the same clock, so the same file names
    assert files_in(tmp_path / "data") == before
    assert len(g.requests) == sent


def test_sources_file_is_never_overwritten(tmp_path):
    path = sources_file(tmp_path)
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        _write_sources(path, "20261223T110000Z", [_Source(URL_1, "c", "other text", "other text")])
    assert path.read_bytes() == before


def test_recheck_never_overwrites_an_earlier_run(g, client, roster, tmp_path):
    checker_answers(g, roster)
    records, sources = two_articles(tmp_path), sources_file(tmp_path)
    assert recheck(client, roster, tmp_path, records, sources=sources)["verdicts_readable"] == 6
    before, sent = files_in(tmp_path / "new" / "data"), len(g.requests)
    assert list(before) == ["s0-recheck-20261223T130005Z.jsonl"] and all(before.values())
    with pytest.raises(FileExistsError):
        recheck(client, roster, tmp_path, records, sources=sources)
    assert files_in(tmp_path / "new" / "data") == before
    assert len(g.requests) == sent
