import configparser
import fcntl
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import FROZEN_ENV, KEY

from aiportal import cli
from aiportal.gateway import GatewayClient
from aiportal.poll import poll_once, poll_report
from aiportal.testing.standin import StandInGateway

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
KEYS = {
    "at",
    "gateway_version",
    "gateway",
    "on_duty",
    "probed",
    "outcome",
    "usable",
    "finish_reason",
    "status_code",
    "routed_via",
    "authorship",
    "fallback_trail",
    "retry_at",
    "duration_s",
}


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    # Never the owner's key file or data directory, never the real gateway.
    monkeypatch.setenv("AIPORTAL_GATEWAY_URL", "http://standin")
    monkeypatch.setenv("AIPORTAL_GATEWAY_KEY_FILE", str(tmp_path / "gateway.key"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AIPORTAL_ROSTER_FILE", FROZEN_ENV["AIPORTAL_ROSTER_FILE"])
    monkeypatch.delenv("AIPORTAL_POLL_UNTIL", raising=False)
    monkeypatch.setattr(cli, "_gateway_version", lambda: "9.9.9")


@pytest.fixture
def made_clients(monkeypatch, g, tmp_path):
    made = []

    def make_client(settings):
        made.append(settings)
        return GatewayClient("http://standin", KEY, transport=g.transport, call_log=tmp_path / "data" / "calls.jsonl")

    monkeypatch.setattr(cli, "make_client", make_client)
    return made


def ready(roster, *not_ready):
    return [
        {"id": editor.id, "execution_status": "cooling_down" if editor.id in not_ready else "ready"}
        for editor in roster.editors
    ]


def answer_all(g, roster):
    for editor in roster.editors:
        g.answer(editor.id, "ready", routed_via=f"host/{editor.id}")


def tick(client, roster, tmp_path, *, now=NOW, until=None):
    return poll_once(
        client,
        roster,
        state_path=tmp_path / "data" / "poll-state.json",
        out_path=tmp_path / "data" / "availability.jsonl",
        now=now,
        until=until,
        gateway_version="1.2.3",
    )


def lines(tmp_path):
    return [json.loads(line) for line in (tmp_path / "data" / "availability.jsonl").read_text().splitlines()]


def completions(g):
    return [json.loads(request.content) for request in g.requests if request.method == "POST"]


def test_rotation_advances_one_editor_per_tick(g, client, roster, tmp_path):
    g.set_models(ready(roster))
    answer_all(g, roster)
    ids = [editor.id for editor in roster.editors]
    assert len(ids) == 9

    for _ in range(10):
        tick(client, roster, tmp_path)

    assert [body["model"] for body in completions(g)] == ids + ids[:1]
    assert [line["probed"] for line in lines(tmp_path)] == ids + ids[:1]
    assert completions(g)[0] == {
        "model": ids[0],
        "messages": [{"role": "user", "content": "Reply with the single word: ready"}],
        "max_tokens": 512,
        "stream": False,
    }
    assert g.requests[-1].extensions["timeout"]["read"] == 60
    calls = (tmp_path / "logs" / "calls.jsonl").read_text().splitlines()
    assert {json.loads(call)["purpose"] for call in calls} == {"poll"}


def test_state_is_advanced_before_the_probe(g, client, roster, tmp_path, monkeypatch):
    g.set_models(ready(roster))
    answer_all(g, roster)

    def die(*args, **kwargs):
        raise RuntimeError("tick died mid-probe")

    with monkeypatch.context() as patch:
        patch.setattr(client, "complete", die)
        with pytest.raises(RuntimeError):
            tick(client, roster, tmp_path)

    assert tick(client, roster, tmp_path)["probed"] == roster.editors[1].id
    assert [body["model"] for body in completions(g)] == [roster.editors[1].id]


def test_unreadable_state_starts_at_zero(g, client, roster, tmp_path):
    g.set_models(ready(roster))
    answer_all(g, roster)
    state = tmp_path / "data" / "poll-state.json"
    state.parent.mkdir(parents=True)
    state.write_text("garbage")

    assert tick(client, roster, tmp_path)["probed"] == roster.editors[0].id
    assert [body["model"] for body in completions(g)] == [roster.editors[0].id]


def test_not_ready_editor_costs_no_call(g, client, roster, tmp_path):
    first, second = roster.editors[0].id, roster.editors[1].id
    g.set_models(ready(roster, first))
    answer_all(g, roster)

    line = tick(client, roster, tmp_path)

    assert completions(g) == []
    assert line["probed"] == first
    assert line["outcome"] == "not_ready"
    assert line["usable"] is None
    assert line["authorship"] is None
    assert lines(tmp_path) == [line]
    assert tick(client, roster, tmp_path)["probed"] == second


def test_gateway_down_is_recorded_not_raised(g, client, roster, tmp_path):
    g.down()

    line = tick(client, roster, tmp_path)

    assert lines(tmp_path) == [line]
    assert line["gateway"] == "connect"
    assert line["probed"] is None
    assert line["on_duty"] is None
    assert line["outcome"] is None
    assert completions(g) == []

    up = StandInGateway()
    up.set_models(ready(roster))
    answer_all(up, roster)
    with GatewayClient("http://standin", KEY, transport=up.transport) as up_client:
        assert tick(up_client, roster, tmp_path)["probed"] == roster.editors[0].id


def test_expired_does_nothing(g, client, roster, tmp_path):
    g.set_models(ready(roster))

    for until in (NOW, NOW - timedelta(seconds=1)):
        assert tick(client, roster, tmp_path, until=until) == {"skipped": "expired"}

    assert g.requests == []
    assert not (tmp_path / "data").exists()


def test_every_line_has_every_key_and_no_secrets(g, client, roster, tmp_path):
    ids = [editor.id for editor in roster.editors]
    g.set_models(ready(roster, ids[2]))
    g.answer(ids[0], "ready", routed_via=f"groq/{roster.editors[0].upstream_ids[0]}", fallback_trail="a/b key1=x")
    g.refuse(ids[1], retry_after_s=30)

    answered = tick(client, roster, tmp_path)
    refused = tick(client, roster, tmp_path)
    not_ready = tick(client, roster, tmp_path)
    g.down()
    down = tick(client, roster, tmp_path)

    written = lines(tmp_path)
    assert written == [answered, refused, not_ready, down]
    assert [set(line) for line in written] == [KEYS] * 4
    assert KEY not in (tmp_path / "data" / "availability.jsonl").read_text()
    assert KEY not in (tmp_path / "data" / "poll-state.json").read_text()

    assert answered["at"] == "2026-12-23T12:00:00+00:00"
    assert answered["gateway_version"] == "1.2.3"
    assert answered["gateway"] == "ok"
    assert answered["on_duty"] == [id for id in ids if id != ids[2]]
    assert answered["outcome"] == "answered"
    assert answered["usable"] is True
    assert answered["finish_reason"] == "stop"
    assert answered["status_code"] == 200
    assert answered["routed_via"] == f"groq/{roster.editors[0].upstream_ids[0]}"
    assert answered["authorship"] is True
    assert answered["fallback_trail"] == "a/b key1=x"
    assert answered["retry_at"] is None
    assert answered["duration_s"] >= 0
    assert refused["outcome"] == "refused"
    assert refused["usable"] is False
    assert refused["authorship"] is None
    assert refused["status_code"] == 429
    assert refused["retry_at"] == "2026-12-23T12:00:30+00:00"
    assert not_ready["outcome"] == "not_ready"
    assert not_ready["authorship"] is None
    assert down["gateway"] == "connect"
    assert down["authorship"] is None


@pytest.mark.parametrize("routed_via", ["host/some-other-model", None], ids=["another-model", "no-header"])
def test_answer_not_from_the_editor_fails_authorship(g, client, roster, tmp_path, routed_via):
    g.set_models(ready(roster))
    if routed_via is None:
        g.omit_header(roster.editors[0].id, "ready")
    else:
        g.answer(roster.editors[0].id, "ready", routed_via=routed_via)

    line = tick(client, roster, tmp_path)

    assert line["outcome"] == "answered"
    assert line["authorship"] is False


@pytest.mark.parametrize("outcome", ["timeout", "error", "unreachable"])
def test_probe_without_an_answer_has_no_authorship(g, client, roster, tmp_path, monkeypatch, outcome):
    g.set_models(ready(roster))
    if outcome == "timeout":
        g.hang(roster.editors[0].id)
    elif outcome == "error":
        g.server_error(roster.editors[0].id)
    else:  # the gateway goes away between the model list and the probe
        list_models = client.list_models

        def list_then_go_down():
            models = list_models()
            g.down()
            return models

        monkeypatch.setattr(client, "list_models", list_then_go_down)

    line = tick(client, roster, tmp_path)

    assert line["outcome"] == outcome
    assert line["authorship"] is None


def test_report_lists_distinct_routed_via_and_survives_bad_lines(g, client, roster, tmp_path):
    first, second, third = (editor.id for editor in roster.editors[:3])
    own = f"groq/{roster.editors[0].upstream_ids[0]}"
    g.set_models(ready(roster, third))

    # Three rounds of the first three editors, then one tick with the gateway down.
    for routed_via in (own, own, "other/model"):
        g.answer(first, "ready", routed_via=routed_via)
        g.refuse(second)
        for _ in range(len(roster.editors)):
            line = tick(client, roster, tmp_path)
            if line["probed"] == third:
                break
        (tmp_path / "data" / "poll-state.json").unlink()
    g.down()
    tick(client, roster, tmp_path)
    with (tmp_path / "data" / "availability.jsonl").open("ab") as file:
        file.write(b"not json\n")

    report = poll_report(tmp_path / "data" / "availability.jsonl").splitlines()

    assert (
        f"{first}: on-duty=9 probes=3 answered=3 usable=3 authorship-ok=2 refused=0 timeouts=0 errors=0 "
        "unreachable=0"
    ) in report
    assert f"  routed-via: {own}, other/model" in report
    assert (
        f"{second}: on-duty=9 probes=3 answered=0 usable=0 authorship-ok=0 refused=3 timeouts=0 errors=0 "
        "unreachable=0"
    ) in report
    assert (
        f"{third}: on-duty=0 probes=0 answered=0 usable=0 authorship-ok=0 refused=0 timeouts=0 errors=0 "
        "unreachable=0"
    ) in report
    assert "gateway-not-ok=1" in report
    assert "unreadable-lines=1" in report


@pytest.mark.parametrize(
    "bad",
    [b"[1]", b"{}", b"\xff\xfe", b"", b"[" * 100_000],
    ids=["not-an-object", "no-keys", "not-utf-8", "blank", "too-deep"],
)
def test_report_counts_any_unreadable_line(tmp_path, bad):
    out = tmp_path / "availability.jsonl"
    wrong_type = dict.fromkeys(KEYS) | {"gateway": "ok", "probed": ["a"]}
    out.write_bytes(bad + b"\n" + json.dumps(wrong_type).encode() + b"\n")

    assert "unreadable-lines=2" in poll_report(out).splitlines()


def test_torn_last_line_does_not_swallow_the_next(g, client, roster, tmp_path):
    g.set_models(ready(roster))
    answer_all(g, roster)
    out = tmp_path / "data" / "availability.jsonl"
    out.parent.mkdir(parents=True)
    out.write_text('{"at": "2026-')  # a tick killed while writing

    line = tick(client, roster, tmp_path)

    assert json.loads(out.read_text().splitlines()[1]) == line
    assert "unreadable-lines=1" in poll_report(out).splitlines()


def test_unwritable_out_file_costs_no_call(g, client, roster, tmp_path):
    g.set_models(ready(roster))
    answer_all(g, roster)
    (tmp_path / "data" / "availability.jsonl").mkdir(parents=True)

    with pytest.raises(OSError):
        tick(client, roster, tmp_path)

    assert g.requests == []


def test_poll_until_must_have_an_offset(g, made_clients, tmp_path, monkeypatch, capsys):
    assert not (tmp_path / "gateway.key").exists()
    for value in ("2026-12-30", "2026-12-30T12:00:00", "soon", ""):
        monkeypatch.setenv("AIPORTAL_POLL_UNTIL", value)

        assert cli.main(["poll-once"]) == 1

        captured = capsys.readouterr()
        assert "AIPORTAL_POLL_UNTIL" in captured.err
        assert len(captured.err.splitlines()) == 1
    assert made_clients == []
    assert g.requests == []


def test_expired_command_touches_nothing(g, made_clients, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AIPORTAL_POLL_UNTIL", "2020-01-01T00:00:00+00:00")

    assert cli.main(["poll-once"]) == 0

    assert made_clients == []
    assert g.requests == []
    assert not (tmp_path / "data").exists()
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_second_tick_while_locked_does_nothing(g, made_clients, roster, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AIPORTAL_POLL_UNTIL", "2999-01-01T00:00:00+00:00")
    g.set_models(ready(roster))
    answer_all(g, roster)
    data = tmp_path / "data"
    data.mkdir()

    with (data / "poll.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        assert cli.main(["poll-once"]) == 0

        assert made_clients == []
        assert g.requests == []
        assert not (data / "availability.jsonl").exists()
        assert not (data / "poll-state.json").exists()
    capsys.readouterr()

    # Control: with the lock free the same command does tick.
    assert cli.main(["poll-once"]) == 0

    [line] = lines(tmp_path)
    assert line["probed"] == roster.editors[0].id
    assert line["gateway_version"] == "9.9.9"
    assert datetime.fromisoformat(line["at"]).utcoffset() == timedelta(0)
    assert (data / "poll-state.json").exists()
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_report_without_a_file(tmp_path, capsys):
    assert poll_report(tmp_path / "availability.jsonl") == "no poll data yet"
    assert cli.main(["poll-report"]) == 0
    assert capsys.readouterr().out == "no poll data yet\n"


def test_unit_files_are_well_formed():
    def read(name):
        parser = configparser.ConfigParser(strict=False, interpolation=None)
        parser.read_string((Path(__file__).parents[1] / "ops" / "dev" / name).read_text(encoding="utf-8"))
        return parser

    service = read("aiportal-poll.service")["Service"]
    assert service["Type"] == "oneshot"
    assert service["ExecStart"].endswith("aiportal poll-once")
    assert service["ExecStart"].startswith("%h/.local/share/aiportal-runtime/poll")
    assert service["WorkingDirectory"].startswith("%h/.local/share/aiportal-runtime/poll")
    assert service["TimeoutStartSec"] == "5min"
    name, _, until = service["Environment"].partition("=")
    assert name == "AIPORTAL_POLL_UNTIL"
    assert until == "2026-12-30T04:00:00+00:00"
    assert datetime.fromisoformat(until).utcoffset() is not None

    timer = read("aiportal-poll.timer")
    assert timer["Timer"]["Unit"] == "aiportal-poll.service"
    assert timer["Timer"]["OnCalendar"] == "*:0/30"
    assert timer["Install"]["WantedBy"] == "timers.target"


@pytest.mark.parametrize(
    ("content", "position"),
    [("", 0), ("-1", 0), ("999", 0), ('{"next": -1}', 8), ('{"next": 999}', 0), ('{"next": 1000}', 1)],
)
def test_odd_state_still_probes_a_roster_editor(g, client, roster, tmp_path, content, position):
    g.set_models(ready(roster))
    answer_all(g, roster)
    state = tmp_path / "data" / "poll-state.json"
    state.parent.mkdir(parents=True)
    state.write_text(content)

    assert tick(client, roster, tmp_path)["probed"] == roster.editors[position].id
    assert [body["model"] for body in completions(g)] == [roster.editors[position].id]


def test_command_records_a_gateway_that_is_down(g, made_clients, tmp_path):
    g.down()

    assert cli.main(["poll-once"]) == 0

    [line] = lines(tmp_path)
    assert line["gateway"] == "connect"
    assert completions(g) == []


def test_report_counts_timeouts_errors_and_unreachable(g, client, roster, tmp_path, monkeypatch):
    first, second, third = (editor.id for editor in roster.editors[:3])
    g.set_models(ready(roster))
    g.hang(first)
    g.server_error(second)
    tick(client, roster, tmp_path)
    tick(client, roster, tmp_path)
    list_models = client.list_models

    def list_then_go_down():
        models = list_models()
        g.down()
        return models

    monkeypatch.setattr(client, "list_models", list_then_go_down)
    tick(client, roster, tmp_path)

    report = poll_report(tmp_path / "data" / "availability.jsonl").splitlines()

    for id, counts in (
        (first, "timeouts=1 errors=0 unreachable=0"),
        (second, "timeouts=0 errors=1 unreachable=0"),
        (third, "timeouts=0 errors=0 unreachable=1"),
    ):
        assert f"{id}: on-duty=3 probes=1 answered=0 usable=0 authorship-ok=0 refused=0 {counts}" in report


def two_editor_file(tmp_path, *ids):
    out = tmp_path / "data" / "availability.jsonl"
    out.parent.mkdir(parents=True)
    ticks = [
        dict.fromkeys(KEYS) | {"gateway": "ok", "on_duty": [id], "probed": id, "outcome": "refused"} for id in ids
    ]
    out.write_text("".join(json.dumps(tick) + "\n" for tick in ticks))
    return out


def row(id, seen):
    return (
        f"{id}: on-duty={seen} probes={seen} answered=0 usable=0 authorship-ok=0 refused={seen} timeouts=0 "
        "errors=0 unreachable=0"
    )


TRAILER = ["gateway-not-ok=0", "unreadable-lines=0"]


def test_report_has_a_row_for_every_roster_id_in_roster_order(roster, tmp_path):
    ids = [editor.id for editor in roster.editors]
    out = two_editor_file(tmp_path, ids[4], ids[1], "retired-b", "retired-a")

    report = poll_report(out, roster).splitlines()

    seen = {ids[1], ids[4]}
    assert report == [row(id, int(id in seen)) for id in ids] + [row("retired-a", 1), row("retired-b", 1)] + TRAILER


def test_report_without_a_roster_lists_only_what_the_file_holds(roster, tmp_path):
    first, second = roster.editors[1].id, roster.editors[4].id
    out = two_editor_file(tmp_path, second, first)

    assert poll_report(out).splitlines() == [row(id, 1) for id in sorted([first, second])] + TRAILER


def test_report_command_names_every_roster_id(roster, tmp_path, capsys):
    two_editor_file(tmp_path, roster.editors[0].id, roster.editors[1].id)

    assert cli.main(["poll-report"]) == 0

    rows = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in rows[:-2]] == [editor.id for editor in roster.editors]


def test_report_with_a_roster_and_no_file(roster, tmp_path):
    assert poll_report(tmp_path / "availability.jsonl", roster) == "no poll data yet"


@pytest.mark.parametrize("on_duty", ["ab", [1], {"a": 1}, ["a", None]], ids=["text", "number", "table", "null-in-list"])
def test_report_drops_a_line_whose_on_duty_is_not_a_list_of_ids(tmp_path, on_duty):
    out = tmp_path / "availability.jsonl"
    out.write_text(json.dumps(dict.fromkeys(KEYS) | {"gateway": "ok", "on_duty": on_duty}) + "\n")

    assert poll_report(out).splitlines() == ["gateway-not-ok=0", "unreadable-lines=1"]
