import fcntl
import io
import json
import logging
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import flask
import httpx
import pytest
from conftest import FROZEN_ENV, KEY
from frontdesk_app import OPERATOR, OPERATOR_TOML
from frontdesk_data import add_matchup, add_votes
from newsroom_data import START, Clock, translated
from space_standin import EVENTS, TOKEN, StandInSpace
from test_db import (
    schema_not_utf_8,
    stored_text_not_utf_8,
    version_1_file,
    version_4_file,
    version_6_file,
)
from test_paintings import Engine
from test_portrait_admin import add_failure, add_portrait
from test_portraits import PICTURE
from test_translations import FIRST, ONE, SECOND, TWO, UP, add_duel
from test_translations import add_interview as add_translated_interview
from test_translations import add_portrait as add_translated_portrait
from werkzeug.serving import make_server

from aiportal import cli, gateway, paintings, pictures
from aiportal.db import SCHEMA_VERSION, open_db, to_db
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.config import load_frontdesk_config
from aiportal.frontdesk.server import SilentRequestHandler
from aiportal.gateway import GatewayClient
from aiportal.newsroom import ANSWER_INSTRUCTIONS
from aiportal.settings import SettingsError, load_settings, read_gateway_key
from aiportal.space import SpaceClient
from aiportal.testing.standin import StandInGateway

FRONTDESK_TOML = """\
host = "127.0.0.1"
port = 31420
site_url = "http://127.0.0.1:31420"
min_votes_per_matchup = 5
min_matchups_for_rating = 3
rating_prior = 1.0
reactions_per_minute = 10
form_token_hours = 12
cookie_secure = false
client_address_header = ""
"""

# The frozen interview settings, and the same file with interviews switched off; portraits switched off.
INTERVIEWS_ON = FROZEN_ENV["AIPORTAL_INTERVIEW_FILE"]
INTERVIEWS_OFF = str(Path(__file__).parent / "data" / "interview-off.toml")
PORTRAITS_OFF = str(Path(__file__).parent / "data" / "portraits-off.toml")
PORTRAITS_ON = str(Path(__file__).parent / "data" / "portraits.toml")
REAL_MAKE_CLIENT = cli.make_client


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    # Never the owner's key file or data directory, never the real gateway.
    monkeypatch.setenv("AIPORTAL_GATEWAY_URL", "http://standin")
    monkeypatch.setenv("AIPORTAL_GATEWAY_KEY_FILE", str(tmp_path / "gateway.key"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AIPORTAL_DB_FILE", raising=False)
    for name, value in FROZEN_ENV.items():
        monkeypatch.setenv(name, value)
    # So that a `newsroom-run` makes the matchup's calls only, unless a test asks for interviews.
    monkeypatch.setenv("AIPORTAL_INTERVIEW_FILE", INTERVIEWS_OFF)
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", PORTRAITS_OFF)


@pytest.fixture
def standin_cli(monkeypatch, g, tmp_path):
    def make_client(settings):
        return GatewayClient("http://standin", KEY, transport=g.transport, call_log=tmp_path / "data" / "calls.jsonl")

    monkeypatch.setattr(cli, "make_client", make_client)
    return g


def test_wording_update_gives_older_rows_the_banks_greek(monkeypatch, tmp_path, capsys):
    bank = tmp_path / "prompts.toml"
    bank.write_text('[[prompt]]\nid = "a-prompt"\ntext = "What would you change?"\ntext_el = "Τι;"\n', "utf-8")
    monkeypatch.setenv("AIPORTAL_PROMPTS_FILE", str(bank))
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_matchup(db)

    # A firing may go on meanwhile: the command takes no lock.
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert cli.main(["wording-update"]) == 0

    assert capsys.readouterr().out == "matchup prompts changed: 1\ninterview group titles changed: 0\n"
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        assert db.execute("SELECT prompt_text_el FROM matchup").fetchone()[0] == "Τι;"


def test_wording_update_without_a_database_creates_none(tmp_path, capsys):
    assert cli.main(["wording-update"]) == 1
    assert capsys.readouterr().err == "no newsroom data yet\n"
    assert not (tmp_path / "data").exists()


def test_wording_update_refuses_an_older_database(tmp_path, capsys):
    (tmp_path / "data").mkdir()
    version_4_file(tmp_path / "data" / "aiportal.db")
    assert cli.main(["wording-update"]) == 1
    assert "db-upgrade" in capsys.readouterr().err
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4


def test_wording_update_with_an_unusable_bank_says_so(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AIPORTAL_PROMPTS_FILE", str(tmp_path / "none.toml"))
    assert cli.main(["wording-update"]) == 1
    assert str(tmp_path / "none.toml") in capsys.readouterr().err


def test_probe_unknown_id_exits_1_without_a_call(standin_cli, capsys):
    assert cli.main(["probe", "no-such-model"]) == 1
    assert standin_cli.requests == []
    captured = capsys.readouterr()
    assert "no-such-model" in captured.err
    assert "Traceback" not in captured.err


def test_probe_prints_outcome_and_authorship(standin_cli, roster, capsys):
    editor = roster.get("gpt-oss-120b")
    routed_via = f"groq/{editor.upstream_ids[0]}"
    standin_cli.answer(editor.id, "ready", routed_via=routed_via, fallback_trail="ovh/x key1=rate_limited")

    assert cli.main(["probe", editor.id]) == 0

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[:5] == [
        "outcome=answered",
        "status=200",
        f"routed-via={routed_via}",
        "fallback-trail=ovh/x key1=rate_limited",
        "retry-at=none",
    ]
    assert lines[5].startswith("duration=")
    assert lines[6:] == ["authorship=ok"]
    assert KEY not in out

    standin_cli.answer(editor.id, "ready", routed_via="groq/some-other-model")
    assert cli.main(["probe", editor.id]) == 0
    assert "authorship=fail" in capsys.readouterr().out.splitlines()


def test_probe_sends_one_short_request_and_logs_it_as_a_probe(standin_cli, tmp_path, capsys):
    standin_cli.answer("gpt-oss-120b", "ready", routed_via="groq/x")

    assert cli.main(["probe", "gpt-oss-120b"]) == 0

    [request] = standin_cli.requests
    body = json.loads(request.content)
    assert body["model"] == "gpt-oss-120b"
    assert body["messages"] == [{"role": "user", "content": "Reply with the single word: ready"}]
    assert body["max_tokens"] == 512
    [line] = (tmp_path / "data" / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["purpose"] == "probe"


def test_models_prints_counts(standin_cli, capsys):
    standin_cli.set_models(
        [
            {"id": "auto", "name": "Auto"},
            {"id": "glm-5.3", "execution_status": "ready"},
            {"id": "gpt-oss-120b", "execution_status": "cooling_down"},
            {"id": "not-on-the-roster", "execution_status": "ready"},
        ]
    )

    assert cli.main(["models"]) == 0

    assert capsys.readouterr().out.splitlines() == ["entries=4", "ready=2", "on-duty=glm-5.3"]


def test_missing_key_file_exits_1_without_traceback(tmp_path, capsys):
    assert cli.main(["models"]) == 1
    captured = capsys.readouterr()
    assert str(tmp_path / "gateway.key") in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""


def test_a_roster_that_cannot_be_used_is_one_line(monkeypatch, standin_cli, tmp_path, capsys):
    path = tmp_path / "no-roster.toml"
    monkeypatch.setenv("AIPORTAL_ROSTER_FILE", str(path))

    assert cli.main(["models"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    [line] = captured.err.splitlines()
    assert str(path) in line


def test_a_gateway_that_cannot_be_reached_is_one_line(standin_cli, capsys):
    standin_cli.down()

    assert cli.main(["models"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "cannot get the model list from the gateway\n"


@pytest.mark.parametrize(
    ("returncode", "stdout", "version"),
    [(0, "1.2.3\n", "1.2.3"), (0, "", None), (1, "1.2.3", None)],
    ids=["a-version", "empty-output", "non-zero-exit"],
)
def test_the_gateway_version_is_what_the_package_manager_says(monkeypatch, returncode, stdout, version):
    def run(args, **options):
        return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(cli.subprocess, "run", run)

    assert cli._gateway_version() == version


@pytest.mark.parametrize(
    "error", [FileNotFoundError("dpkg-query"), subprocess.TimeoutExpired("dpkg-query", 5)],
    ids=["missing-program", "time-out"],
)
def test_the_gateway_version_is_unknown_when_the_program_fails(monkeypatch, error):
    def run(args, **options):
        raise error

    monkeypatch.setattr(cli.subprocess, "run", run)

    assert cli._gateway_version() is None


def test_models_and_the_poll_commands_do_not_print_the_key(monkeypatch, standin_cli, tmp_path, capsys):
    # The key is where the settings say, so that a command reading it for itself could leak it too.
    key_file = tmp_path / "gateway.key"
    key_file.write_text(KEY, encoding="utf-8")
    key_file.chmod(0o600)
    monkeypatch.delenv("AIPORTAL_POLL_UNTIL", raising=False)
    monkeypatch.setattr(cli, "_gateway_version", lambda: "9.9.9")
    standin_cli.set_models([{"id": "glm-5.3", "execution_status": "ready"}])

    for command, start in (("models", "entries=1\n"), ("poll-once", "gateway="), ("poll-report", "")):
        assert cli.main([command]) == 0, command
        captured = capsys.readouterr()
        assert captured.out.startswith(start) and captured.out.strip(), command
        assert KEY not in captured.out + captured.err, command


def test_unwritable_data_dir_exits_1_without_traceback(monkeypatch, g, tmp_path, capsys):
    blocker = tmp_path / "a-file"
    blocker.write_text("")
    data_dir = blocker / "data"
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(data_dir))

    def make_client(settings):
        return GatewayClient("http://standin", KEY, transport=g.transport, call_log=settings.data_dir / "calls.jsonl")

    monkeypatch.setattr(cli, "make_client", make_client)

    assert cli.main(["probe", "gpt-oss-120b"]) == 1

    captured = capsys.readouterr()
    assert str(data_dir) in captured.err
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err
    assert KEY not in captured.err
    assert captured.out == ""
    assert g.requests == []


def test_probe_without_an_answer_prints_no_authorship(standin_cli, capsys):
    standin_cli.refuse("gpt-oss-120b", retry_after_s=30)
    assert cli.main(["probe", "gpt-oss-120b"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "outcome=refused" in out
    assert out[-1] == "authorship=none"


def test_probe_answer_without_the_header_fails_authorship(standin_cli, capsys):
    standin_cli.omit_header("gpt-oss-120b", "ready")
    assert cli.main(["probe", "gpt-oss-120b"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "authorship=fail"


NOW = datetime(2026, 12, 25, 8, 0, tzinfo=UTC)
CHIEF = "gpt-oss-120b"
WRITERS = ("glm-5.3", "gemma-4-31b", "qwen3.5-397b", "llama-3.3-70b")
GOOD = " ".join(["word"] * 100)


@pytest.fixture
def newsroom_cli(monkeypatch, standin_cli):
    monkeypatch.setattr(cli, "_now", lambda: NOW)
    monkeypatch.setattr(cli, "_gateway_version", lambda: "9.9.9")
    return standin_cli


def ready(g, *ids):
    g.set_models([{"id": id, "execution_status": "ready"} for id in ids])


def answers(g, roster, id, text=GOOD):
    g.answer(id, text, routed_via=f"host/{roster.get(id).upstream_ids[0]}")


def full_edition(g, roster):
    ready(g, CHIEF, *WRITERS)

    def behave(request):
        # The chief writes too: only as chief is it asked for suggestions.
        writes = json.loads(request.content)["messages"][0]["content"] == ANSWER_INSTRUCTIONS
        answers(g, roster, CHIEF, GOOD if writes else '{"suggest": []}')

    answers(g, roster, CHIEF)
    g.on_request(CHIEF, behave)
    for id in WRITERS:
        answers(g, roster, id)


def status(capsys):
    assert cli.main(["newsroom-status"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert KEY not in captured.out
    return captured.out.splitlines()


def test_newsroom_run_prints_one_line_and_exits_zero(newsroom_cli, roster, capsys):
    full_edition(newsroom_cli, roster)

    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out == "edition=1 matchup=published calls=5 note=none interview=none portrait=none translation=none painting=none\n"
    assert captured.err == ""


def test_newsroom_run_exits_when_the_lock_is_held(newsroom_cli, roster, tmp_path, capsys):
    full_edition(newsroom_cli, roster)
    (tmp_path / "data").mkdir()

    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert cli.main(["newsroom-run"]) == 0

    assert capsys.readouterr().out == "another run holds the lock: nothing done\n"
    assert newsroom_cli.requests == []
    assert not (tmp_path / "data" / "aiportal.db").exists()


def test_newsroom_run_with_a_bad_config_exits_one(newsroom_cli, monkeypatch, tmp_path, capsys):
    bad = tmp_path / "bad-newsroom.toml"
    bad.write_text("matchup_size = ")
    monkeypatch.setenv("AIPORTAL_NEWSROOM_FILE", str(bad))

    assert cli.main(["newsroom-run"]) == 1

    captured = capsys.readouterr()
    assert str(bad) in captured.err
    assert "Traceback" not in captured.err
    assert KEY not in captured.err
    assert captured.out == ""
    assert newsroom_cli.requests == []


def test_newsroom_status_without_data(newsroom_cli, tmp_path, capsys):
    assert status(capsys) == ["no newsroom data yet"]
    assert not (tmp_path / "data").exists()


def test_newsroom_status_after_an_edition(newsroom_cli, roster, capsys):
    full_edition(newsroom_cli, roster)
    assert cli.main(["newsroom-run"]) == 0
    capsys.readouterr()
    sent = len(newsroom_cli.requests)

    lines = status(capsys)

    at = "2026-12-25T08:00:00.000000Z"
    # Five are on duty for four places: the fifth on the roster sits out.
    last_model = roster.get(WRITERS[-2]).upstream_ids[0]
    assert lines == [
        f"last run: {at}",
        "last edition: day=2026-12-25 state=closed matchup=published planned_by=rotation calls=5/16",
        (
            "last published matchup: prompt=meet-a-person entries=4 voting_closes_at=2026-12-26T08:00:00.000000Z"
            f" published_at={at}"
        ),
        "attempts in the last edition: answered=5",
        "check codes: none",
        "last interview: none",
        "next interview: none (interviews are switched off)",
        "new suggestions: 0 for the daily edition, 0 for interviews",
        "roster on duty by the ready flag: 5",
        "roster answered in the last 24 hours: 4",
        "gateway: answered",
        "gateway version: 9.9.9",
        f"last routed via: host/{last_model}",
    ]
    assert [request.method for request in newsroom_cli.requests[sent:]] == ["GET"]


def add_answer(db, editor_id, hours_ago):
    db.execute(
        "INSERT INTO attempt (editor_id, purpose, started_at, outcome, accepted) VALUES (?, 'answer', ?, 'answered', 1)",
        (editor_id, to_db(NOW - timedelta(hours=hours_ago))),
    )


def test_newsroom_status_counts_answering_models_without_warning(newsroom_cli, roster, tmp_path, capsys):
    ids = [editor.id for editor in roster.editors]
    assert len(ids) == 9
    ready(newsroom_cli, *ids)
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        for editor_id in ids[:4]:
            add_answer(db, editor_id, 1)
        add_answer(db, ids[0], 2)
        add_answer(db, ids[4], 25)
        # Neither a rejected answer nor one by an editor who is not on the roster counts.
        add_answer(db, ids[5], 1)
        db.execute("UPDATE attempt SET accepted = 0 WHERE editor_id = ?", (ids[5],))
        add_answer(db, "not-on-the-roster", 1)

        lines = status(capsys)
        assert "roster on duty by the ready flag: 9" in lines
        assert "roster answered in the last 24 hours: 4" in lines
        assert not [line for line in lines if "fewer than" in line]

        add_answer(db, ids[4], 23)
        lines = status(capsys)
        assert "roster answered in the last 24 hours: 5" in lines
        assert not [line for line in lines if "fewer than" in line]


def add_edition(db, day, started_hours_ago, published_hours_ago=None):
    """One edition; with `published_hours_ago`, its matchup was published then."""
    edition_id = db.execute(
        "INSERT INTO edition (day, started_at, deadline_at, planned_by) VALUES (?, ?, ?, ?)",
        (day, to_db(NOW - timedelta(hours=started_hours_ago)), to_db(NOW), CHIEF),
    ).lastrowid
    published_at = None if published_hours_ago is None else to_db(NOW - timedelta(hours=published_hours_ago))
    db.execute(
        "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at)"
        " VALUES (?, 'prompt', 'meet-a-person', 'text', 'instructions', ?, ?)",
        (edition_id, "open" if published_at is None else "published", published_at),
    )


@pytest.mark.parametrize(
    ("editions", "warned"),
    [
        pytest.param([(50, 47)], False, id="published-47h-ago"),
        pytest.param([(50, 48)], False, id="published-48h-ago"),
        pytest.param([(50, 49)], True, id="published-49h-ago"),
        pytest.param([(49, None)], True, id="never-published-first-edition-49h-old"),
        pytest.param([(1, None)], False, id="never-published-first-edition-1h-old"),
        pytest.param([], False, id="no-edition"),
        pytest.param([(101, 100), (11, 10)], False, id="newest-publication-10h-ago"),
    ],
)
def test_newsroom_status_warns_when_nothing_was_published_for_48_hours(
    newsroom_cli, tmp_path, capsys, editions, warned
):
    warning = "WARNING: no matchup published in the last 48 hours"
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        for number, (started, published) in enumerate(editions):
            add_edition(db, f"day-{number}", started, published)

    lines = status(capsys)

    assert lines.count(warning) == int(warned)
    if warned:
        assert lines[lines.index(warning) - 1].startswith("last published matchup: ")


def test_newsroom_status_tells_the_reasons_apart(newsroom_cli, roster, monkeypatch, tmp_path, capsys):
    g = newsroom_cli
    outputs = {}

    def scenario(name, *, run=True):
        monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / f"{name}.db"))
        if run:
            assert cli.main(["newsroom-run"]) == 0
            capsys.readouterr()
        else:
            open_db(tmp_path / f"{name}.db").close()
        outputs[name] = "\n".join(status(capsys))

    scenario("never", run=False)

    ready(g, WRITERS[0])
    scenario("too_few")

    ready(g, *WRITERS[:2])
    for id in WRITERS[:2]:
        answers(g, roster, id, f"{GOOD} I am ChatGPT.")
    scenario("failed_checks")

    default_config = load_settings(FROZEN_ENV).newsroom_file
    capped = tmp_path / "capped.toml"
    text, replaced = re.subn(r"(?m)^max_calls_per_edition = .*$", "max_calls_per_edition = 1", default_config.read_text())
    assert replaced == 1
    capped.write_text(text)
    monkeypatch.setenv("AIPORTAL_NEWSROOM_FILE", str(capped))
    for id in WRITERS[:2]:
        answers(g, roster, id)
    scenario("cap")
    monkeypatch.setenv("AIPORTAL_NEWSROOM_FILE", str(default_config))

    g.down()
    scenario("closed")

    reasons = {
        "never": "last run: never",
        "too_few": "note: too_few_editors at ",
        "failed_checks": "check codes: names_a_model=",
        "cap": "note: cap_reached at ",
        "closed": "note: gateway_closed at ",
    }
    for name, reason in reasons.items():
        assert [other for other, output in outputs.items() if reason in output] == [name], reason
    assert len(set(outputs.values())) == 5
    assert "gateway: did not answer" in outputs["closed"]
    assert "roster on duty by the ready flag: unknown (the gateway did not answer)" in outputs["closed"]


def test_newsroom_status_tells_a_rejected_key_from_a_closed_gateway(newsroom_cli, capsys):
    g = newsroom_cli
    g.models_raw(401, "bad key")
    assert cli.main(["newsroom-run"]) == 0
    capsys.readouterr()

    lines = status(capsys)

    (note,) = [line for line in lines if line.startswith("note: gateway_closed")]
    assert "status 401" in note
    (gateway,) = [line for line in lines if line.startswith("gateway: ")]
    assert "status 401" in gateway
    assert not [line for line in lines if "did not answer" in line]
    assert not [line for line in lines if KEY in line]

    g.down()
    assert "gateway: did not answer" in status(capsys)


@pytest.mark.parametrize("command", ["newsroom-run", "newsroom-status"])
def test_newsroom_commands_refuse_a_file_that_is_not_a_database(newsroom_cli, tmp_path, capsys, command):
    path = tmp_path / "data" / "aiportal.db"
    path.parent.mkdir()
    path.write_bytes(b"this is not a database\n" * 100)

    assert cli.main([command]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "not a database" in captured.err
    assert "Traceback" not in captured.err
    assert newsroom_cli.requests == []


def test_newsroom_status_without_a_key_still_reports_the_database(monkeypatch, tmp_path, capsys):
    # The real `make_client`: it fails on the absent key file before any request can be made.
    monkeypatch.setattr(cli, "_now", lambda: NOW)
    monkeypatch.setattr(cli, "_gateway_version", lambda: "9.9.9")
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_answer(db, "glm-5.3", 1)
        db.execute("UPDATE attempt SET routed_via = 'host/model'")

    assert cli.main(["newsroom-status"]) == 1

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "last run: never",
        "last edition: none",
        "last published matchup: none",
        "attempts in the last edition: none",
        "check codes: none",
        "last interview: none",
        "next interview: none (interviews are switched off)",
        "new suggestions: 0 for the daily edition, 0 for interviews",
        "roster on duty by the ready flag: unknown (not asked: no usable key)",
        "roster answered in the last 24 hours: 1",
        "gateway: not asked (no usable key)",
        "gateway version: 9.9.9",
        "last routed via: host/model",
    ]
    assert str(tmp_path / "gateway.key") in captured.err
    assert "Traceback" not in captured.err


def test_newsroom_status_prints_no_control_characters(newsroom_cli, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_answer(db, "glm-5.3", 1)
        db.execute("UPDATE attempt SET routed_via = ?", ("host/\x1b[31mmodel\nlast run: forged",))

    lines = status(capsys)

    assert lines[-1] == "last routed via: host/[31mmodellast run: forged"
    assert not [line for line in lines if "\x1b" in line]


def test_newsroom_status_names_interrupted_calls(newsroom_cli, roster, capsys):
    full_edition(newsroom_cli, roster)

    def die(request):
        raise KeyboardInterrupt

    newsroom_cli.on_request(WRITERS[0], die)
    with pytest.raises(KeyboardInterrupt):
        cli.main(["newsroom-run"])
    newsroom_cli.on_request(WRITERS[0], lambda request: None)
    # The chief is the standby: it writes an acceptable answer, so no other code appears.
    answers(newsroom_cli, roster, CHIEF)
    assert cli.main(["newsroom-run"]) == 0
    capsys.readouterr()

    assert "check codes: interrupted=1" in status(capsys)


def add_note(db, kind, at, day, first_at):
    db.execute(
        "INSERT INTO note (at, day, kind, detail) VALUES (?, ?, ?, ?)",
        (at, day, kind, json.dumps({"first_at": first_at, "text": f"text of {kind}"})),
    )


def test_newsroom_status_shows_when_a_note_was_first_written(newsroom_cli, tmp_path, capsys):
    first, last = "2026-12-25T06:00:00.000000Z", "2026-12-25T07:00:00.000000Z"
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_note(db, "gateway_closed", last, "2026-12-25", first)
        add_note(db, "cap_reached", last, "2026-12-25", last)

    lines = status(capsys)

    assert f"note: gateway_closed at {last}, first {first}: text of gateway_closed" in lines
    assert f"note: cap_reached at {last}: text of cap_reached" in lines


def test_newsroom_status_prints_no_note_from_two_days_ago(newsroom_cli, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        for kind, day in (("returned", "2026-12-23"), ("cap_reached", "2026-12-24")):
            add_note(db, kind, f"{day}T08:00:00.000000Z", day, f"{day}T08:00:00.000000Z")

    notes = [line for line in status(capsys) if line.startswith("note: ")]

    assert notes == ["note: cap_reached at 2026-12-24T08:00:00.000000Z: text of cap_reached"]


def test_newsroom_run_refuses_a_database_of_another_version(newsroom_cli, tmp_path, capsys):
    path = tmp_path / "data" / "aiportal.db"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")

    assert cli.main(["newsroom-run"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"database {path} has schema version {SCHEMA_VERSION + 1}; this program knows {SCHEMA_VERSION}\n"
    assert newsroom_cli.requests == []


def test_only_db_upgrade_upgrades_an_older_database(newsroom_cli, roster, tmp_path, capsys):
    full_edition(newsroom_cli, roster)
    path = tmp_path / "data" / "aiportal.db"
    path.parent.mkdir()
    version_4_file(path)
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        # The helper's edition is open and has no matchup, which no run leaves behind.
        db.execute("UPDATE edition SET closed_at = started_at")
    before = path.read_bytes()

    assert cli.main(["newsroom-run"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        f"database {path} has schema version 4; this program needs {SCHEMA_VERSION}. On the public server only"
        " ops/public/release.py upgrades it; elsewhere run aiportal db-upgrade\n"
    )
    assert newsroom_cli.requests == []
    assert path.read_bytes() == before

    assert cli.main(["db-upgrade"]) == 0
    capsys.readouterr()
    assert cli.main(["newsroom-run"]) == 0
    assert capsys.readouterr().err == ""
    assert newsroom_cli.requests != []


def closed_duel(path, hours_ago=1, counting=0):
    """A database with one duel that closed this long ago, two votes in it, and counting numbers past their end."""
    with closing(open_db(path)) as db:
        add_votes(db, add_matchup(db, published_at=NOW - timedelta(hours=24 + hours_ago)), {"alpha-1": 2})
        for number in range(counting):
            db.execute("INSERT INTO counted_reader VALUES (?, '2026-12-25')", (f"number {number}",))
            db.execute("INSERT INTO counted_day VALUES (?, '2026-12-24')", (f"number {number}",))
    return path


def numbers_left(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(
            "SELECT (SELECT count(reader_id) + count(range_digest) FROM reaction),"
            " (SELECT count(range_salt) FROM matchup), (SELECT count(*) FROM counted_day)").fetchone()


def fires_in_vain_but_erases(tmp_path, capsys, named):
    path = closed_duel(tmp_path / "data" / "aiportal.db")
    assert numbers_left(path) == (4, 1, 0)

    assert cli.main(["newsroom-run"]) == 1

    captured = capsys.readouterr()
    assert captured.out == "" and str(named) in captured.err and "Traceback" not in captured.err
    assert numbers_left(path) == (0, 0, 0)


def test_a_firing_erases_first_even_without_a_key(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "_now", lambda: NOW)  # and the real `make_client`, which finds no key file
    fires_in_vain_but_erases(tmp_path, capsys, tmp_path / "gateway.key")


@pytest.mark.parametrize("setting", ["AIPORTAL_PROMPTS_FILE", "AIPORTAL_ROSTER_FILE"])
def test_a_firing_erases_first_even_with_a_broken_prompts_file_or_roster(
    newsroom_cli, monkeypatch, tmp_path, capsys, setting
):
    bad = tmp_path / "bad.toml"
    bad.write_text("this is = not = toml")
    monkeypatch.setenv(setting, str(bad))
    fires_in_vain_but_erases(tmp_path, capsys, bad)
    assert newsroom_cli.requests == []


def test_a_firing_that_finds_the_lock_taken_erases_all_the_same(newsroom_cli, tmp_path, capsys):
    path = closed_duel(tmp_path / "data" / "aiportal.db")
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert cli.main(["newsroom-run"]) == 0
    assert capsys.readouterr().out == "another run holds the lock: nothing done\n"
    assert numbers_left(path) == (0, 0, 0)


@pytest.mark.parametrize("command", ["newsroom-run", "erase-expired"])
def test_a_firing_whose_database_cannot_be_looked_at_says_so(newsroom_cli, monkeypatch, tmp_path, capsys, command):
    folder = tmp_path / "closed"
    folder.mkdir()
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(folder / "a.db"))
    folder.chmod(0)
    try:
        assert cli.main([command]) == 1
    finally:
        folder.chmod(0o700)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"cannot use {folder / 'a.db'}: Permission denied\n"
    assert newsroom_cli.requests == []


def test_a_firing_builds_its_database_in_an_empty_file(newsroom_cli, roster, tmp_path, capsys):
    full_edition(newsroom_cli, roster)
    path = tmp_path / "data" / "aiportal.db"
    path.parent.mkdir()
    path.touch()
    assert cli.main(["newsroom-run"]) == 0
    assert capsys.readouterr().err == "" and path.stat().st_size > 0


def test_erase_expired_says_what_it_did(newsroom_cli, tmp_path, capsys):
    path = tmp_path / "data" / "aiportal.db"
    assert cli.main(["erase-expired"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == f"there is no database at {path}: nothing to erase\n"
    assert not path.parent.exists()

    closed_duel(path, counting=2)
    for said in ("1 closed matchup and 2 counting numbers", "0 closed matchups and 0 counting numbers"):
        assert cli.main(["erase-expired"]) == 0
        captured = capsys.readouterr()
        assert captured.out == f"erased the numbers of {said}\n" and captured.err == ""
        assert numbers_left(path) == (0, 0, 0)
    assert newsroom_cli.requests == []


@pytest.mark.parametrize("command", ["newsroom-run", "erase-expired"])
def test_a_database_locked_for_writing_is_said_in_one_line(newsroom_cli, monkeypatch, tmp_path, capsys, command):
    path = closed_duel(tmp_path / "data" / "aiportal.db", counting=2)
    before = numbers_left(path)
    opened = cli.open_db_frontdesk

    def impatient(database):
        db = opened(database)
        db.execute("PRAGMA busy_timeout = 50")  # not the 5 seconds of a real run
        return db

    monkeypatch.setattr(cli, "open_db_frontdesk", impatient)
    with closing(sqlite3.connect(path, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        assert cli.main([command]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"cannot use database {path}: database is locked\n"
    assert numbers_left(path) == before == (4, 1, 2)
    assert newsroom_cli.requests == []


def test_status_warns_of_what_is_overdue(newsroom_cli, tmp_path, capsys):
    path = closed_duel(tmp_path / "data" / "aiportal.db", hours_ago=2, counting=2)
    lines = status(capsys)
    at = lines.index("WARNING: the numbers of 1 closed matchup are not erased")
    assert lines[at + 1] == "WARNING: 2 counting numbers are past their end"
    with closing(open_db(path)) as db:
        db.execute("DELETE FROM counted_reader WHERE number = 'number 0'")
    assert "WARNING: 1 counting number is past its end" in status(capsys)

    assert cli.main(["erase-expired"]) == 0
    capsys.readouterr()
    assert not [line for line in status(capsys) if line.startswith("WARNING")]


def test_db_upgrade_moves_a_version_1_file(monkeypatch, tmp_path, capsys):
    path = tmp_path / "old.db"
    version_1_file(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    assert cli.main(["db-upgrade"]) == 0

    captured = capsys.readouterr()
    assert captured.out == f"database {path} is at schema version {SCHEMA_VERSION}\n"
    assert captured.err == ""
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_db_upgrade_refuses_while_a_newsroom_run_holds_the_lock(monkeypatch, tmp_path, capsys):
    path = tmp_path / "old.db"
    version_1_file(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))
    (tmp_path / "data").mkdir()

    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert cli.main(["db-upgrade"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "a newsroom run is in progress; try again when it has finished\n"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_db_upgrade_holds_the_newsroom_lock_while_it_upgrades(monkeypatch, tmp_path):
    held = []

    def opener(path, *, upgrade):
        with (tmp_path / "data" / "newsroom.lock").open("a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                held.append(True)
            else:
                held.append(False)
        return open_db(path, upgrade=upgrade)

    (tmp_path / "data").mkdir()
    version_1_file(tmp_path / "data" / "aiportal.db")
    monkeypatch.setattr(cli, "open_db", opener)

    assert cli.main(["db-upgrade"]) == 0
    assert held == [True]


def test_db_upgrade_reports_a_database_it_cannot_reach(monkeypatch, tmp_path, capsys):
    (tmp_path / "plain").write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "plain" / "a.db"))

    assert cli.main(["db-upgrade"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("cannot use ") and len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err


def test_db_upgrade_refuses_a_database_that_is_not_there(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "none.db"))
    assert cli.main(["db-upgrade"]) == 1
    assert not (tmp_path / "none.db").exists()
    # not `open_db_frontdesk`'s wording: this command could have created it
    assert capsys.readouterr().err == f"there is no database at {tmp_path / 'none.db'}; the newsroom's first run creates it\n"


def test_a_command_reads_the_settings_file(monkeypatch, tmp_path, capsys):
    f = tmp_path / "s.toml"; f.write_text("AIPORTAL_DB_FILE = [", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_SETTINGS_FILE", str(f))
    assert cli.main(["newsroom-status"]) == 1
    assert str(f) in capsys.readouterr().err


def test_the_command_needs_neither_flask_nor_werkzeug():
    # A checkout whose environment has no Flask yet must still run the newsroom.
    code = """
import sys
sys.modules["flask"] = None
sys.modules["werkzeug"] = None
import aiportal.cli
assert not [name for name in sys.modules if name.startswith("aiportal.frontdesk")]
aiportal.cli.main(["newsroom-run", "--help"])
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("usage: aiportal newsroom-run")


@pytest.fixture
def frontdesk_files(monkeypatch, tmp_path):
    """The front desk's settings and secret under tmp_path, never the owner's; returns the secret's path."""
    settings = tmp_path / "frontdesk.toml"
    settings.write_text(FRONTDESK_TOML, encoding="utf-8")
    (tmp_path / "operator.toml").write_text(OPERATOR_TOML, encoding="utf-8")
    secret = tmp_path / "config" / "cookie.secret"
    monkeypatch.setenv("AIPORTAL_FRONTDESK_FILE", str(settings))
    monkeypatch.setenv("AIPORTAL_COOKIE_SECRET_FILE", str(secret))
    return secret


@pytest.fixture
def server(monkeypatch):
    """What `Flask.run` was asked to do; nothing is served."""
    calls = []
    monkeypatch.setattr(flask.Flask, "run", lambda self, **options: calls.append(options))
    return calls


def test_frontdesk_refuses_a_missing_database(frontdesk_files, server, capsys):
    assert cli.main(["frontdesk"]) == 1
    captured = capsys.readouterr()
    assert "does not exist" in captured.err and "Traceback" not in captured.err
    assert not frontdesk_files.exists() and server == []
    assert not load_settings().db_file.exists()


def test_frontdesk_starts_the_server(frontdesk_files, server, capsys):
    open_db(load_settings().db_file).close()
    assert cli.main(["frontdesk"]) == 0
    assert server == [
        {"host": "127.0.0.1", "port": 31420, "threaded": True, "debug": False,
         "request_handler": SilentRequestHandler}
    ]
    assert capsys.readouterr().out == "front desk at http://127.0.0.1:31420\n"
    assert frontdesk_files.stat().st_mode & 0o777 == 0o600


def test_frontdesk_reports_a_database_it_cannot_reach(frontdesk_files, server, monkeypatch, capsys, tmp_path):
    (tmp_path / "plain").write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "plain" / "a.db"))
    assert cli.main(["frontdesk"]) == 1
    error = capsys.readouterr().err
    assert error.startswith("cannot use ") and "Traceback" not in error
    assert not frontdesk_files.exists() and server == []


def test_frontdesk_reports_a_secret_it_cannot_create(frontdesk_files, server, monkeypatch, capsys, tmp_path):
    open_db(load_settings().db_file).close()
    (tmp_path / "plain").write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_COOKIE_SECRET_FILE", str(tmp_path / "plain" / "cookie.secret"))
    assert cli.main(["frontdesk"]) == 1
    assert "cannot create cookie secret file" in capsys.readouterr().err and server == []


def test_frontdesk_reports_a_site_url_that_is_no_origin(frontdesk_files, server, capsys, tmp_path):
    (tmp_path / "frontdesk.toml").write_text(
        FRONTDESK_TOML.replace('31420"', '31420/"'), encoding="utf-8"
    )
    assert cli.main(["frontdesk"]) == 1
    assert "site_url" in capsys.readouterr().err and server == []


@pytest.mark.parametrize("content", [None, 'name = "Maro"\n'], ids=["missing", "incomplete"])
def test_frontdesk_reports_the_operator_s_file(frontdesk_files, server, capsys, tmp_path, content):
    open_db(load_settings().db_file).close()
    path = tmp_path / "operator.toml"
    path.unlink()
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert cli.main(["frontdesk"]) == 1
    said = f"cannot read {path}: No such file or directory\n" if content is None else f"{path}: name_el is missing\n"
    assert capsys.readouterr().err == said
    assert not frontdesk_files.exists() and server == []


def send(port, request):
    """Sends the bytes and reads until the server closes; returns the answer's start."""
    answer = b""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
        try:
            connection.sendall(request)
            while data := connection.recv(4096):
                answer += data
        except ConnectionError:  # closed with part of an over-long request unread
            pass
    return answer


def test_the_server_logs_no_address(frontdesk_files, roster, tmp_path, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    open_db(tmp_path / "a.db").close()
    app = create_app(
        db_file=tmp_path / "a.db",
        config=load_frontdesk_config(load_settings().frontdesk_file),
        roster=roster,
        secret="test-secret",
        clock=lambda: NOW,
        timezone=ZoneInfo("Europe/Athens"),
        operator=OPERATOR,
    )
    server = make_server("127.0.0.1", 0, app, request_handler=SilentRequestHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        ordinary = send(server.server_port, b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        send(server.server_port, b"GET / HTTP/9.9\r\n\r\n")
        send(server.server_port, b"garbage\r\n\r\n")
        send(server.server_port, b"GET /" + b"a" * 70_000 + b" HTTP/1.1\r\n\r\n")
        # A target that cannot be split into a URL fails outside the application.
        send(server.server_port, b"GET http://[ HTTP/1.1\r\n\r\n")
        after = send(server.server_port, b"GET /about HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    finally:
        server.shutdown()
        thread.join()
    assert b" 200 OK" in ordinary and b" 200 OK" in after
    logged = capsys.readouterr().err + caplog.text
    assert "127.0.0.1" not in logged and "code 505" not in logged
    failures = [(r.levelname, r.getMessage(), r.exc_info) for r in caplog.records if r.name == "aiportal.frontdesk"]
    assert failures == [("ERROR", "request failed outside the application: ValueError", None)]


def interview_file(path):
    """A database with one published interview and one suggestion."""
    at = "2027-01-04T09:00:00.000000Z"
    with closing(open_db(path)) as db:
        db.execute(
            "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
            " family, state, started_at, deadline_at, published_at) VALUES ('2027-01-03', 'work', 'WORK',"
            " 'WORK-EL', 'glm-5.3', 'GLM', 'Z.ai', 'glm', 'published', ?, ?, ?)",
            (at, at, at),
        )
        db.execute(
            "INSERT INTO question_suggestion (interview_id, question_id, text, created_at) VALUES (1, 'q', 'Why?', ?)",
            (at,),
        )


def test_interview_commands_read_and_write_the_database(monkeypatch, tmp_path, capsys):
    path = tmp_path / "a.db"
    interview_file(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    for argv, out in [
        (["interviews"], "1  2027-01-03  glm-5.3  work  published\n"),
        (["interview-show", "1"], "Interview 1: GLM (Z.ai), WORK, week 2027-01-03, published\n\n"),
        (["interview-withdraw", "1"], "interview 1 withdrawn\n"),
        (["interview-restore", "1"], "interview 1 restored\n"),
        (["suggestions"], "for interviews (config/interview.toml):\ni1  2027-01-04  glm-5.3  new\n  Why?\n"),
        (["suggestions", "--done", "i1"], "suggestion i1 marked done\n"),
        (["suggestions"], "no new suggestions\n(1 done; --all shows them)\n"),
        (["suggestions", "--all"], "for interviews (config/interview.toml):\ni1  2027-01-04  glm-5.3  done\n  Why?\n"),
    ]:
        assert cli.main(argv) == 0, argv
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == (out, ""), argv


def test_done_and_all_together_are_refused_and_mark_nothing(monkeypatch, tmp_path, capsys):
    path = tmp_path / "a.db"
    interview_file(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    with pytest.raises(SystemExit) as stopped:
        cli.main(["suggestions", "--all", "--done", "i1"])

    captured = capsys.readouterr()
    assert (stopped.value.code, captured.out) == (2, "")
    assert "not allowed with argument" in captured.err
    with closing(open_db(path)) as db:
        assert db.execute("SELECT handled_at FROM question_suggestion").fetchone()[0] is None


def test_every_done_on_the_line_counts(monkeypatch, tmp_path, capsys):
    path = tmp_path / "a.db"
    interview_file(path)
    with closing(open_db(path)) as db:
        db.execute("INSERT INTO question_suggestion (interview_id, question_id, text, created_at)"
                   " VALUES (1, 'r', 'How?', 'x')")
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    assert cli.main(["suggestions", "--done", "i1", "--done", "i2"]) == 0
    assert capsys.readouterr().out == "suggestion i1 marked done\nsuggestion i2 marked done\n"


def test_interview_command_refusals_go_to_standard_error(monkeypatch, tmp_path, capsys):
    path = tmp_path / "a.db"
    interview_file(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    for argv, message in [
        (["interview-show", "9"], "no interview 9\n"),
        (["interview-withdraw", "9"], "no interview 9\n"),
        (["interview-restore", "1"], "interview 1 is not withdrawn\n"),
        (["suggestions", "--done", "i1", "p1"], "no suggestion p1\n"),
        (["interview-show", "99999999999999999999"], "no interview 99999999999999999999\n"),
    ]:
        assert cli.main(argv) == 1, argv
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", message), argv


def test_interview_withdraw_runs_while_the_newsroom_lock_is_held(monkeypatch, tmp_path, capsys):
    path = tmp_path / "a.db"
    interview_file(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))
    (tmp_path / "data").mkdir()

    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert cli.main(["interview-withdraw", "1"]) == 0

    assert capsys.readouterr().out == "interview 1 withdrawn\n"


READING = [["interviews"], ["interview-show", "1"], ["suggestions"]]
WRITING = [["interview-withdraw", "1"], ["interview-restore", "1"], ["suggestions", "--done", "i1"]]


def test_interview_commands_without_a_database(tmp_path, capsys):
    for argv in READING:
        assert cli.main(argv) == 0, argv
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("no newsroom data yet\n", ""), argv
    for argv in WRITING:
        assert cli.main(argv) == 1, argv
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", "no newsroom data yet\n"), argv
    assert not (tmp_path / "data").exists()


def test_interview_reading_commands_on_an_empty_database_file(monkeypatch, tmp_path, capsys):
    path = tmp_path / "empty.db"
    path.touch()
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    for argv in READING:
        assert cli.main(argv) == 0, argv
        assert capsys.readouterr().out == "no newsroom data yet\n", argv
    assert path.stat().st_size == 0


@pytest.fixture
def interviews_on(monkeypatch):
    monkeypatch.setenv("AIPORTAL_INTERVIEW_FILE", INTERVIEWS_ON)


def interview_lines(lines):
    """The three lines about interviews, which follow `check codes:`."""
    start = next(number for number, line in enumerate(lines) if line.startswith("check codes: ")) + 1
    return lines[start : start + 3]


def add_interview(db, editor_id, week, state, *, group="existence", answered=0, calls=0, reason=None, withdrawn=False):
    """One interview of two questions, the first `answered` of them answered."""
    at = f"{week}T09:00:00.000000Z"
    interview_id = db.execute(
        "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
        " family, state, started_at, deadline_at, published_at, withdrawn_at, failed_reason, calls_used)"
        " VALUES (?, ?, 'T', 'T-EL', ?, 'Name', 'Maker', 'family', ?, ?, ?, ?, ?, ?, ?)",
        (week, group, editor_id, state, at, at, at if state == "published" else None,
         at if withdrawn else None, reason, calls),
    ).lastrowid
    for position in (1, 2):
        text = "An answer." if position <= answered else None
        db.execute(
            "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
            " asks_for_questions, text, accepted_at) VALUES (?, ?, ?, 'Q?', 'Q-EL', 0, ?, ?)",
            (interview_id, position, f"q0{position}", text, None if text is None else at),
        )
    return interview_id


def add_suggestion(db, interview_id, question_id, *, handled=False):
    at = "2026-12-21T09:00:00.000000Z"
    db.execute(
        "INSERT INTO question_suggestion (interview_id, question_id, text, created_at, handled_at)"
        " VALUES (?, ?, 'Why?', ?, ?)",
        (interview_id, question_id, at, at if handled else None),
    )


def test_newsroom_status_with_no_interview_names_the_next_one(newsroom_cli, interviews_on, tmp_path, capsys):
    open_db(tmp_path / "data" / "aiportal.db").close()

    assert interview_lines(status(capsys)) == [
        "last interview: none",
        "next interview: model=glm-5.3 group=existence",
        "new suggestions: 0 for the daily edition, 0 for interviews",
    ]


def test_newsroom_run_prints_the_interview_state(newsroom_cli, interviews_on, roster, capsys):
    full_edition(newsroom_cli, roster)

    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out == "edition=1 matchup=published calls=6 note=none interview=open portrait=none translation=none painting=none\n"
    assert captured.err == ""


def test_newsroom_status_with_an_open_interview(newsroom_cli, interviews_on, roster, capsys):
    full_edition(newsroom_cli, roster)
    assert cli.main(["newsroom-run"]) == 0
    capsys.readouterr()

    at = "2026-12-25T08:00:00.000000Z"
    edition_line = "last edition: day=2026-12-25 state=closed matchup=published planned_by=rotation calls=5/16"
    published_line = (
        "last published matchup: prompt=meet-a-person entries=4 voting_closes_at=2026-12-26T08:00:00.000000Z"
        f" published_at={at}"
    )
    interview_line = (
        "last interview: id=1 week=2026-12-20 model=glm-5.3 group=existence state=open answers=1/2 calls=1/5"
    )
    # The interview's call is the newest one, and is none of the edition's attempts.
    routed_line = f"last routed via: host/{roster.get('glm-5.3').upstream_ids[0]}"
    assert status(capsys) == [
        f"last run: {at}",
        edition_line,
        published_line,
        "attempts in the last edition: answered=5",
        "check codes: none",
        interview_line,
        "next interview: this week's is made",
        "new suggestions: 0 for the daily edition, 0 for interviews",
        "roster on duty by the ready flag: 5",
        "roster answered in the last 24 hours: 4",
        "gateway: answered",
        "gateway version: 9.9.9",
        routed_line,
    ]


def test_newsroom_status_with_a_failed_interview(newsroom_cli, interviews_on, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_interview(db, "glm-5.3", "2026-12-13", "failed", answered=1, calls=3, reason="checks")

    assert interview_lines(status(capsys))[0] == (
        "last interview: id=1 week=2026-12-13 model=glm-5.3 group=existence state=failed answers=1/2 calls=3/5"
        " reason=checks"
    )


def test_newsroom_status_with_a_withdrawn_interview_and_a_suggestion(newsroom_cli, interviews_on, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_interview(db, "gemma-4-31b", "2026-12-06", "failed", reason="deadline")
        interview_id = add_interview(
            db, "glm-5.3", "2026-12-13", "published", answered=2, calls=2, withdrawn=True
        )
        add_suggestion(db, interview_id, "q01")
        add_suggestion(db, interview_id, "q02", handled=True)
        db.execute("INSERT INTO edition (id, day, started_at, deadline_at, planned_by) VALUES (1, 'd', 'x', 'x', 'x')")
        db.execute("INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state)"
                   " VALUES (1, 'prompt', 'p', 't', 'i', 'open')")
        for handled_at in (None, "x", None):
            db.execute("INSERT INTO suggestion (edition_id, text, suggested_by, created_at, handled_at)"
                       " VALUES (1, 'Why?', 'chief', 'x', ?)", (handled_at,))

    lines = interview_lines(status(capsys))

    assert lines[0] == (
        "last interview: id=2 week=2026-12-13 model=glm-5.3 group=existence state=published answers=2/2 calls=2/5"
        " withdrawn"
    )
    assert lines[2] == "new suggestions: 2 for the daily edition, 1 for interviews"


def test_newsroom_status_with_interviews_switched_off(newsroom_cli, tmp_path, capsys):
    # Checked first: this week has its interview, and the switch is still what the line says.
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_interview(db, "glm-5.3", "2026-12-20", "published", answered=2, calls=2)

    assert interview_lines(status(capsys))[1] == "next interview: none (interviews are switched off)"


def test_newsroom_status_next_interview_goes_to_the_model_interviewed_longest_ago(
    newsroom_cli, interviews_on, tmp_path, capsys
):
    # The first three of the roster have been interviewed; the fourth has no upstream ids.
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        for editor_id, week in (("glm-5.3", "2026-12-13"), ("deepseek-v4.1-flash-1017", "2026-12-06"),
                                (CHIEF, "2026-11-29")):
            add_interview(db, editor_id, week, "failed", reason="checks")

    assert interview_lines(status(capsys))[1] == "next interview: model=nemotron-3-ultra-550b group=existence"


def test_newsroom_status_when_the_questions_are_used_up(newsroom_cli, interviews_on, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        for group_id in ("existence", "future"):
            db.execute("INSERT INTO interview_group (group_id, passed_at) VALUES (?, ?)", (group_id, to_db(NOW)))

    assert interview_lines(status(capsys))[1] == "next interview: none (the questions are used up)"


def test_newsroom_status_when_no_model_may_be_interviewed(
    newsroom_cli, interviews_on, monkeypatch, tmp_path, capsys
):
    text = Path(FROZEN_ENV["AIPORTAL_ROSTER_FILE"]).read_text(encoding="utf-8")
    roster_file = tmp_path / "roster.toml"
    roster_file.write_text(text.replace("[[editor]]\n", "[[editor]]\ninterviews = false\n"), encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_ROSTER_FILE", str(roster_file))
    open_db(tmp_path / "data" / "aiportal.db").close()

    assert interview_lines(status(capsys))[1] == "next interview: none (no roster model may be interviewed)"


SPACE_PAINTER = """
[[painters]]
name = "space-flux-2-klein-4b"
id = "flux-2-klein-4b"
space = "ckir/portrait-painter"
credit = "flux-2-klein-4b"
"""
# On the roster and not among the writers of `full_edition`.
BACKUP_MODEL = "mistral-small-3.2-24b"
NOTHING_ELSE_DUE = "edition=none matchup=none calls={} note={} interview=none portrait={} translation=none painting=none\n"


@pytest.fixture
def token_file(monkeypatch, newsroom_cli, tmp_path):
    """A painter on a Space in the portraits' file, and a model whose kept words the usual painter failed
    yesterday and today; where the token is looked for."""
    portraits = tmp_path / "portraits.toml"
    portraits.write_text(Path(PORTRAITS_ON).read_text(encoding="utf-8") + SPACE_PAINTER, encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", str(portraits))
    path = tmp_path / "hf.token"
    monkeypatch.setenv("AIPORTAL_SPACE_TOKEN_FILE", str(path))
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_portrait(db, BACKUP_MODEL, "words", at=NOW - timedelta(days=2))
        add_failure(db, BACKUP_MODEL, NOW - timedelta(days=1))
        add_failure(db, BACKUP_MODEL, NOW)
    return path


@pytest.mark.parametrize("case", ["missing", "open", "empty"])
def test_without_a_usable_token_file_the_firings_go_on(newsroom_cli, token_file, roster, tmp_path, capsys, case):
    if case != "missing":
        token_file.write_text("hf_open-secret-1" if case == "open" else "", encoding="utf-8")
        token_file.chmod(0o644 if case == "open" else 0o600)
    full_edition(newsroom_cli, roster)

    assert cli.main(["newsroom-run"]) == 0

    # It called models, so it did not come to the portraits.
    captured = capsys.readouterr()
    assert captured.out == "edition=1 matchup=published calls=5 note=none interview=none portrait=none translation=none painting=none\n"
    assert captured.err == ""
    assert stored(tmp_path, "SELECT count(*) FROM note WHERE kind = 'backup_token'") == [(0,)]

    ready(newsroom_cli)
    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out == NOTHING_ELSE_DUE.format(0, "backup_token", "none")
    assert captured.err == ""
    [(detail,)] = stored(tmp_path, "SELECT detail FROM note WHERE kind = 'backup_token'")
    assert "Hugging Face token file" in detail and str(token_file) in detail
    assert "hf_open-secret-1" not in detail
    assert stored(tmp_path, "SELECT count(*) FROM portrait_failure") == [(2,)]
    assert stored(tmp_path, "SELECT state FROM portrait") == [("words",)]


def test_newsroom_run_opens_the_space_with_the_token_file(newsroom_cli, token_file, monkeypatch, tmp_path, capsys):
    standin = StandInSpace()
    standin.paint(PICTURE)
    opened = []

    def make_space_client(settings, space):
        opened.append(settings.space_token_file)
        return SpaceClient(space, TOKEN, transport=standin.transport)

    monkeypatch.setattr(cli, "make_space_client", make_space_client)
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        # Today's edition is over, so that the firing has nothing to do before the portraits.
        db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, planned_by, closed_at)"
            " VALUES ('2026-12-25', ?, ?, 'fallback', ?)",
            (to_db(NOW), to_db(NOW), to_db(NOW)),
        )

    assert cli.main(["newsroom-run"]) == 0

    assert capsys.readouterr().out == NOTHING_ELSE_DUE.format(1, "none", "made")
    assert opened == [token_file]
    assert stored(tmp_path, "SELECT state, painter, made_by FROM portrait") == [("public", "flux-2-klein-4b", "timer")]


def test_the_spaces_client_is_made_from_the_token_file(token_file, tmp_path):
    settings = load_settings()
    with pytest.raises(SettingsError, match="^cannot read Hugging Face token file .*hf.token"):
        cli.make_space_client(settings, "ckir/portrait-painter")
    token_file.write_text("hf_a-secret-2\r\n", encoding="utf-8")
    token_file.chmod(0o600)

    with cli.make_space_client(settings, "ckir/portrait-painter") as client:
        assert (client._space, client._token) == ("ckir/portrait-painter", "hf_a-secret-2")
        assert client._call_log == tmp_path / "data" / "calls.jsonl"


@pytest.fixture(params=["bad", "missing"])
def bad_interview_file(request, monkeypatch, tmp_path):
    path = tmp_path / "bad-interview.toml"
    if request.param == "bad":
        path.write_text("interview_tries = ", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_INTERVIEW_FILE", str(path))
    return path


def test_a_bad_interview_file_does_not_stop_the_matchup(newsroom_cli, bad_interview_file, roster, tmp_path, capsys):
    full_edition(newsroom_cli, roster)

    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out == "edition=1 matchup=published calls=5 note=none interview=none portrait=none translation=none painting=none\n"
    assert str(bad_interview_file) in captured.err
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        assert db.execute("SELECT count(*) FROM interview").fetchone()[0] == 0


@pytest.fixture(params=["bad", "missing"])
def bad_portraits_file(request, monkeypatch, tmp_path):
    path = tmp_path / "bad-portraits.toml"
    if request.param == "bad":
        path.write_text("painters = ", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", str(path))
    return path


def test_a_bad_portraits_file_does_not_stop_the_matchup(newsroom_cli, bad_portraits_file, roster, tmp_path, capsys):
    full_edition(newsroom_cli, roster)

    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out == "edition=1 matchup=published calls=5 note=none interview=none portrait=none translation=none painting=none\n"
    assert str(bad_portraits_file) in captured.err
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        assert db.execute("SELECT count(*) FROM portrait").fetchone()[0] == 0


def test_status_names_a_bad_interview_file(newsroom_cli, bad_interview_file, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        interview_id = add_interview(db, "glm-5.3", "2026-12-13", "published", answered=2, calls=2)
        add_suggestion(db, interview_id, "q01")

    # `status` also asserts exit code 0 and nothing on standard error.
    lines = interview_lines(status(capsys))

    assert lines[0] == (
        "last interview: id=1 week=2026-12-13 model=glm-5.3 group=existence state=published answers=2/2 calls=2/?"
    )
    assert lines[1].startswith("interview settings: ")
    assert str(bad_interview_file) in lines[1]
    assert lines[2] == "new suggestions: 0 for the daily edition, 1 for interviews"


def test_newsroom_status_names_no_next_interview_while_one_is_open(newsroom_cli, interviews_on, tmp_path, capsys):
    # Started the week before `NOW`'s: the 72-hour deadline can cross the week boundary.
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        interview_id = add_interview(db, "glm-5.3", "2026-12-13", "open", calls=1)

    assert interview_lines(status(capsys))[1] == f"next interview: none while interview {interview_id} is open"


def test_db_backup_prints_where(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.delenv("AIPORTAL_BACKUP_DIR", raising=False)
    open_db(tmp_path / "a.db").close()

    assert cli.main(["db-backup"]) == 0

    [copy] = (tmp_path / "data" / "backups").iterdir()
    captured = capsys.readouterr()
    assert captured.out == f"backed up to {copy}\n"
    assert captured.err == ""


def test_db_backup_reports_a_missing_database(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.delenv("AIPORTAL_BACKUP_DIR", raising=False)

    assert cli.main(["db-backup"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"there is no database at {tmp_path / 'a.db'}: nothing to back up\n"
    assert not (tmp_path / "a.db").exists()


@pytest.mark.parametrize("command", [
    "newsroom-run", "newsroom-status", "db-upgrade", "db-backup", "erase-expired", "frontdesk", "readers",
    "interviews",
])
def test_an_error_of_sqlite_says_which_database(frontdesk_files, server, monkeypatch, tmp_path, capsys, command):
    path = tmp_path / "other.db"
    path.write_bytes(b"this is not a database\n" * 100)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    assert cli.main([command]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"cannot use database {path}: file is not a database\n"
    assert server == []


def test_frontdesk_puts_an_ipv6_address_in_brackets(frontdesk_files, server, capsys, tmp_path):
    (tmp_path / "frontdesk.toml").write_text(FRONTDESK_TOML.replace('"127.0.0.1"', '"::1"'), encoding="utf-8")
    open_db(load_settings().db_file).close()

    assert cli.main(["frontdesk"]) == 0

    assert capsys.readouterr().out == "front desk at http://[::1]:31420\n"
    assert server[0]["host"] == "::1"


def test_a_command_says_a_damaged_schema_in_one_line(monkeypatch, tmp_path, capsys):
    path = tmp_path / "other.db"
    schema_not_utf_8(path)
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    assert cli.main(["db-backup"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"database {path} is damaged: its schema holds text that is not UTF-8\n"


def test_a_command_does_not_quote_a_stored_text(monkeypatch, tmp_path, capsys):
    path = tmp_path / "other.db"
    open_db(path).close()
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))
    monkeypatch.setattr(cli.backup, "run", stored_text_not_utf_8)

    assert cli.main(["db-backup"]) == 1

    assert capsys.readouterr().err == f"cannot use database {path}: a stored text is not UTF-8\n"


def test_a_backup_into_a_folder_whose_name_is_not_utf_8_prints_it(tmp_path):
    open_db(tmp_path / "a.db").close()
    (tmp_path / "home").mkdir()
    (tmp_path / "settings.toml").write_text("", encoding="utf-8")
    folder = tmp_path / os.fsdecode(b"backups-\xff")
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "PYTHONPATH": str(Path(cli.__file__).parents[1]),  # the source under test, not whatever is installed
        "HOME": str(tmp_path / "home"),
        "AIPORTAL_SETTINGS_FILE": str(tmp_path / "settings.toml"),
        "AIPORTAL_DB_FILE": str(tmp_path / "a.db"),
        "AIPORTAL_DATA_DIR": str(tmp_path / "data"),
        "AIPORTAL_BACKUP_DIR": str(folder),
        # Strict, as under most locales that are not C: the default that used to fail.
        "PYTHONUTF8": "1",
        "LC_ALL": "C.UTF-8",
        "PYTHONIOENCODING": "utf-8:strict",
    }
    code = "import sys; from aiportal.cli import main; sys.exit(main(['db-backup']))"

    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=30, check=False)

    assert result.returncode == 0, result.stderr
    [copy] = folder.iterdir()
    assert result.stdout == b"backed up to " + os.fsencode(copy) + b"\n"


@pytest.mark.parametrize("error", [sqlite3.IntegrityError, sqlite3.ProgrammingError])
def test_a_fault_of_this_program_keeps_its_traceback(monkeypatch, tmp_path, error):
    path = tmp_path / "other.db"
    open_db(path).close()
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))

    def fail(*args):
        raise error("a fault")

    monkeypatch.setattr(cli.backup, "run", fail)

    with pytest.raises(error, match="a fault"):
        cli.main(["db-backup"])


def test_an_error_that_escapes_the_application_is_logged_without_its_text(capfd, caplog):
    caplog.set_level(logging.DEBUG)

    def failing(environ, start_response):
        raise RuntimeError("zq9marker")

    server = make_server("127.0.0.1", 0, failing, request_handler=SilentRequestHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        answer = send(server.server_port, b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    assert b" 500 " in answer
    streams = capfd.readouterr()
    assert "zq9marker" not in streams.out + streams.err + caplog.text
    assert [(r.name, r.getMessage(), r.exc_info) for r in caplog.records] == [
        ("aiportal.frontdesk", "request failed outside the application: RuntimeError", None)
    ]


# The portraits' commands. NOW is 2026-12-25 08:00 UTC.
PORTRAIT_MODEL = "glm-5.3"
WORDS = "I am sixty-one. " + " ".join(["word"] * 60)
DEFAULT_PAINTER = "@cf/black-forest-labs/flux-2-klein-9b"
LUCID = "@cf/leonardo/lucid-origin"
NO_PAINTER_X = (
    "no painter 'x'; choose from: flux-2-klein-9b, flux-2-klein-4b, flux-2-dev, flux-1-schnell,"
    " lucid-origin, phoenix-1.0"
)
PORTRAIT_COMMANDS = [
    ["portraits"],
    ["portrait-remake", PORTRAIT_MODEL],
    ["portrait-repaint", PORTRAIT_MODEL],
    ["portrait-withdraw", PORTRAIT_MODEL],
    ["portrait-restore", "1"],
]


@pytest.fixture
def portraits_cli(monkeypatch, newsroom_cli, roster, tmp_path):
    """A model and two painters that answer as they should, and an empty database."""
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", PORTRAITS_ON)
    answers(newsroom_cli, roster, PORTRAIT_MODEL, WORDS)
    for painter_id in (DEFAULT_PAINTER, LUCID):
        newsroom_cli.paint(painter_id, PICTURE)
    open_db(tmp_path / "data" / "aiportal.db").close()
    return newsroom_cli


@pytest.fixture
def portrait_db(portraits_cli, tmp_path):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        yield db


def run(capsys, *argv):
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    assert KEY not in captured.out + captured.err
    assert TOKEN not in captured.out + captured.err
    return code, captured.out, captured.err


def portrait_states(db):
    return [tuple(row) for row in db.execute("SELECT id, state FROM portrait ORDER BY id")]


def painters_asked(g):
    bodies = [json.loads(request.content) for request in g.requests if request.url.path == "/v1/images/generations"]
    return [body["model"] for body in bodies]


def test_portrait_remake_and_repaint_make_a_public_portrait(portraits_cli, portrait_db, capsys):
    public = f"of {PORTRAIT_MODEL} is public, painted by"
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL) == (0, f"portrait 1 {public} flux-2-klein-9b\n", "")
    assert run(capsys, "portrait-repaint", PORTRAIT_MODEL, "--painter", "lucid-origin") == (
        0, f"portrait 2 {public} lucid-origin\n", ""
    )

    assert painters_asked(portraits_cli) == [DEFAULT_PAINTER, LUCID]
    assert portrait_states(portrait_db) == [(1, "replaced"), (2, "public")]
    assert {row[0] for row in portrait_db.execute("SELECT made_by FROM portrait")} == {"command"}


def test_newsroom_run_makes_a_portrait_when_nothing_else_is_due(portraits_cli, portrait_db, roster, capsys):
    full_edition(portraits_cli, roster)
    assert cli.main(["newsroom-run"]) == 0
    assert capsys.readouterr().out.endswith(" portrait=none translation=none painting=none\n")  # the edition comes first
    for id in (CHIEF, *WRITERS):
        answers(portraits_cli, roster, id, WORDS)

    assert cli.main(["newsroom-run"]) == 0

    assert capsys.readouterr().out.endswith(" portrait=made translation=none painting=none\n")
    assert portrait_states(portrait_db) == [(1, "public")]
    assert portrait_db.execute("SELECT made_by FROM portrait").fetchone()[0] == "timer"


def test_the_list_of_portraits_is_of_one_moment(portraits_cli, portrait_db, monkeypatch, capsys):
    run(capsys, "portrait-remake", PORTRAIT_MODEL)
    before = run(capsys, "portraits")
    load_roster = cli.load_roster

    def changed_meanwhile(path):
        portrait_db.execute("UPDATE portrait SET state = 'withdrawn'")
        return load_roster(path)

    monkeypatch.setattr(cli, "load_roster", changed_meanwhile)
    assert run(capsys, "portraits") == before
    assert run(capsys, "portraits") != before  # the change was a real one


def test_the_portraits_commands_list_withdraw_and_restore(portraits_cli, portrait_db, capsys):
    add_portrait(portrait_db, PORTRAIT_MODEL, "public", at=NOW)

    code, out, err = run(capsys, "portraits")
    lines = out.splitlines()
    assert (code, err, lines[0]) == (0, "", f"1  2026-12-25  {PORTRAIT_MODEL}  flux-2-klein-9b  public")
    assert lines[-1].startswith("painters: flux-2-klein-9b (default), ")
    assert run(capsys, "portrait-withdraw", PORTRAIT_MODEL) == (0, f"portrait 1 of {PORTRAIT_MODEL} withdrawn\n", "")
    assert run(capsys, "portrait-restore", "1") == (0, f"portrait 1 of {PORTRAIT_MODEL} is public\n", "")
    assert portraits_cli.requests == []


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["portrait-remake", "no-such\x1b[31m"], "no-such[31m is not on the roster"),
        (["portrait-repaint", "glm\x1b-5.3"], f"{PORTRAIT_MODEL} has no words to paint; use portrait-remake"),
        (["portrait-withdraw", "glm\x1b-5.3"], f"{PORTRAIT_MODEL} has no public portrait"),
        (["portrait-restore", "1"], "no portrait 1"),
        (["portrait-restore", str(2**63)], f"no portrait {2**63}"),
        (
            ["portrait-remake", PORTRAIT_MODEL, "--painter", "x"],
            NO_PAINTER_X,
        ),
        (
            ["portrait-repaint", PORTRAIT_MODEL, "--painter", "x"],
            NO_PAINTER_X,
        ),
    ],
)
def test_portrait_command_refusals(portraits_cli, portrait_db, capsys, argv, message):
    # An id with a control character names nothing in the database: it is only echoed without it.
    assert run(capsys, *argv) == (1, "", message + "\n")
    assert portraits_cli.requests == []
    assert portrait_states(portrait_db) == []


def test_portrait_restore_of_the_public_one_is_refused(portrait_db, capsys):
    add_portrait(portrait_db, PORTRAIT_MODEL, "public")
    assert run(capsys, "portrait-restore", "1") == (1, "", "portrait 1 is already public\n")


def test_a_failed_portrait_command_says_what_stays(portraits_cli, portrait_db, roster, capsys):
    answers(portraits_cli, roster, PORTRAIT_MODEL, "I am sixty-one. Short.")
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL) == (1, "", "no portrait made: words: too_short\n")

    add_portrait(portrait_db, PORTRAIT_MODEL, "public")
    answers(portraits_cli, roster, PORTRAIT_MODEL, WORDS)
    portraits_cli._behaviours[DEFAULT_PAINTER] = lambda request: httpx.Response(502, text="private gateway text")
    stays = "no portrait made: picture: error 502; the present one stays"
    assert run(capsys, "portrait-repaint", PORTRAIT_MODEL) == (1, "", stays + "\n")
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL) == (
        1, "", stays + "; the words are kept: portrait-repaint paints them\n"
    )
    assert (1, "public") in portrait_states(portrait_db)


def test_a_portrait_command_that_does_not_reach_the_gateway(portraits_cli, portrait_db, capsys):
    portraits_cli.disconnect(PORTRAIT_MODEL)
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL) == (
        1, "", "no portrait made: the gateway was not reached\n"
    )


def test_a_portrait_changed_while_it_was_painted_is_not_made_public(portraits_cli, portrait_db, capsys):
    portraits_cli.on_request(DEFAULT_PAINTER, lambda request: add_portrait(portrait_db, PORTRAIT_MODEL, "public"))

    code, out, err = run(capsys, "portrait-remake", PORTRAIT_MODEL)

    # The words were kept as 1 before the painter was asked; the row added meanwhile is 2.
    assert (code, out) == (1, "")
    assert err == (
        f"portrait 1 of {PORTRAIT_MODEL} is kept but not public: the portrait was changed while it was"
        " painted; portrait-restore 1 shows it\n"
    )
    assert portrait_states(portrait_db) == [(1, "replaced"), (2, "public")]


def test_the_newsroom_lock_stops_painting_but_not_withdrawal(portraits_cli, portrait_db, tmp_path, capsys):
    add_portrait(portrait_db, PORTRAIT_MODEL, "public")
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for command in ("portrait-remake", "portrait-repaint"):
            assert run(capsys, command, PORTRAIT_MODEL) == (
                1, "", "a newsroom run is in progress; try again when it has finished\n"
            )
        assert run(capsys, "portrait-withdraw", PORTRAIT_MODEL)[0] == 0
        assert run(capsys, "portrait-restore", "1")[0] == 0
    assert portraits_cli.requests == []


@pytest.mark.parametrize("command", ["portrait-remake", "portrait-repaint"])
def test_painting_holds_the_newsroom_lock(portraits_cli, portrait_db, tmp_path, capsys, command):
    add_portrait(portrait_db, PORTRAIT_MODEL, "public")
    held = []

    def look(request):
        with cli._newsroom_lock(tmp_path / "data") as locked:
            held.append(not locked)

    portraits_cli.on_request(DEFAULT_PAINTER, look)

    assert run(capsys, command, PORTRAIT_MODEL)[0] == 0

    assert held == [True]


def test_withdraw_and_restore_need_neither_the_portrait_settings_nor_a_key(
    monkeypatch, portrait_db, tmp_path, capsys
):
    add_portrait(portrait_db, PORTRAIT_MODEL, "public")
    bad = tmp_path / "bad-portraits.toml"
    bad.write_text("painters = ")
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", str(bad))
    monkeypatch.setattr(cli, "make_client", REAL_MAKE_CLIENT)
    assert not (tmp_path / "gateway.key").exists()

    assert run(capsys, "portrait-withdraw", PORTRAIT_MODEL)[0] == 0
    assert run(capsys, "portrait-restore", "1")[0] == 0

    code, out, err = run(capsys, "portraits")
    assert (code, out.splitlines()[0].endswith("  public"), str(bad) in err) == (0, True, True)
    assert "painters:" not in out
    for command in ("portrait-remake", "portrait-repaint"):
        code, out, err = run(capsys, command, PORTRAIT_MODEL)
        assert (code, out, str(bad) in err) == (1, "", True)


def test_painting_works_while_the_timer_is_switched_off(monkeypatch, portraits_cli, capsys):
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", PORTRAITS_OFF)
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL)[0] == 0


@pytest.mark.parametrize("argv", PORTRAIT_COMMANDS)
def test_portrait_commands_without_a_database(monkeypatch, newsroom_cli, tmp_path, capsys, argv):
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", PORTRAITS_ON)
    listing = argv == ["portraits"]
    expected = (0, "no newsroom data yet\n", "") if listing else (1, "", "no newsroom data yet\n")

    assert run(capsys, *argv) == expected
    assert not (tmp_path / "data").exists()
    assert newsroom_cli.requests == []


def test_status_names_the_portraits_after_the_suggestions(monkeypatch, portrait_db, tmp_path, capsys):
    add_portrait(portrait_db, "gpt-oss-120b", "public", at=NOW)
    add_failure(portrait_db, PORTRAIT_MODEL, NOW)
    bad = tmp_path / "bad-portraits.toml"
    bad.write_text("painters = ")
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", str(bad))

    lines = status(capsys)

    start = next(number for number, line in enumerate(lines) if line.startswith("new suggestions: ")) + 1
    at = "2026-12-25T08:00:00.000000Z"
    assert lines[start : start + 2] == [
        f"portrait made: gpt-oss-120b at {at} by timer, painter flux-2-klein-9b",
        f"portrait failed: {PORTRAIT_MODEL} at {at} by timer: picture: error 502",
    ]
    assert lines[start + 2].startswith(f"portrait settings: cannot load {bad}:")
    assert lines[start + 3].startswith("roster on duty")


def test_a_portrait_call_is_not_a_writers_delivery_or_request(portrait_db, capsys):
    add_answer(portrait_db, PORTRAIT_MODEL, 1)
    portrait_db.execute("UPDATE attempt SET routed_via = 'host/writer'")
    for purpose in ("portrait", "painting"):
        portrait_db.execute(
            "INSERT INTO attempt (editor_id, purpose, started_at, outcome, accepted, routed_via)"
            " VALUES ('gpt-oss-120b', ?, ?, 'answered', 1, 'host/painter')",
            (purpose, to_db(NOW)),
        )

    lines = status(capsys)

    assert "last routed via: host/writer" in lines
    assert "roster answered in the last 24 hours: 1" in lines


def test_repaint_without_words_is_refused_even_without_pillow(monkeypatch, portraits_cli, portrait_db, capsys):
    def missing():
        raise pictures.PictureToolMissing

    monkeypatch.setattr("aiportal.pictures.load", missing)

    assert run(capsys, "portrait-repaint", PORTRAIT_MODEL) == (
        1, "", f"{PORTRAIT_MODEL} has no words to paint; use portrait-remake\n"
    )
    assert portrait_db.execute("SELECT count(*) FROM portrait_failure").fetchone()[0] == 0


@pytest.mark.parametrize("command", ["portrait-remake", "portrait-repaint"])
def test_painting_never_upgrades_a_database(portraits_cli, tmp_path, capsys, command):
    path = tmp_path / "data" / "aiportal.db"
    path.unlink()
    version_4_file(path)

    code, out, err = run(capsys, command, PORTRAIT_MODEL)

    assert (code, out) == (1, "")
    assert "has schema version 4" in err and "Traceback" not in err
    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 4
        assert raw.execute("SELECT count(*) FROM sqlite_master WHERE name = 'portrait'").fetchone()[0] == 0
    assert portraits_cli.requests == []


@pytest.mark.parametrize("command", ["portrait-remake", "portrait-repaint"])
def test_painting_never_creates_a_database(portraits_cli, tmp_path, capsys, command):
    path = tmp_path / "data" / "aiportal.db"
    path.write_bytes(b"")

    code, out, err = run(capsys, command, PORTRAIT_MODEL)

    assert (code, out) == (1, "")
    assert "has schema version 0" in err and "Traceback" not in err
    assert path.read_bytes() == b""
    assert portraits_cli.requests == []


UNKNOWN_UPSTREAM = "minimax-m3.1-flash"  # in the frozen roster with no upstream id


def test_remake_of_a_model_that_cannot_be_asked_is_refused_at_once(portraits_cli, portrait_db, roster, capsys):
    assert roster.get(UNKNOWN_UPSTREAM).upstream_ids == ()

    assert run(capsys, "portrait-remake", UNKNOWN_UPSTREAM) == (
        1, "", f"{UNKNOWN_UPSTREAM} cannot be asked: the roster gives no upstream id for it\n"
    )

    assert portraits_cli.requests == []
    assert portrait_db.execute("SELECT count(*) FROM portrait_failure").fetchone()[0] == 0


def test_stored_words_of_a_model_that_cannot_be_asked_are_repainted(portraits_cli, portrait_db, capsys):
    add_portrait(portrait_db, UNKNOWN_UPSTREAM, "words")

    assert run(capsys, "portrait-repaint", UNKNOWN_UPSTREAM) == (
        0, f"portrait 1 of {UNKNOWN_UPSTREAM} is public, painted by flux-2-klein-9b\n", ""
    )


# A painter on the owner's Space, by command.

SPACE_PAINTERS = SPACE_PAINTER + """
[[painters]]
name = "space-z-image-turbo"
id = "z-image-turbo"
space = "ckir/portrait-painter"
credit = "z-image-turbo"
"""
ON_THE_SPACE = ("--painter", "space-flux-2-klein-4b")
PAINT_COMMANDS = ["portrait-remake", "portrait-repaint"]
WAKING = "waking the painter, this takes about two minutes\n"
NOT_READ = "cannot read Hugging Face token file {}: No such file or directory"
OPEN_TO_OTHERS = "Hugging Face token file {} is readable or writable by group or others; run chmod 600"


@pytest.fixture
def space_cli(monkeypatch, portraits_cli, tmp_path):
    """The two painters on a Space in the portraits' file, a good token file, and a Space that is awake
    and paints. The waiting passes on a false clock."""
    portraits = tmp_path / "portraits.toml"
    portraits.write_text(Path(PORTRAITS_ON).read_text(encoding="utf-8") + SPACE_PAINTERS, encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_PORTRAIT_FILE", str(portraits))
    token_file = tmp_path / "hf.token"
    token_file.write_text(TOKEN + "\n", encoding="utf-8")
    token_file.chmod(0o600)
    monkeypatch.setenv("AIPORTAL_SPACE_TOKEN_FILE", str(token_file))
    standin = StandInSpace()
    standin.paint(PICTURE)
    standin.token_file = token_file

    def make_space_client(settings, space):
        # The token file is read as the real one reads it; only the way to the Space is the stand-in's.
        token = read_gateway_key(settings.space_token_file, kind="Hugging Face token file")
        return SpaceClient(space, token, transport=standin.transport, call_log=settings.data_dir / "calls.jsonl")

    monkeypatch.setattr(cli, "make_space_client", make_space_client)
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(gateway, "_monotonic", lambda: clock.now)
    monkeypatch.setattr("aiportal.space._sleep", lambda seconds: setattr(clock, "now", clock.now + seconds))
    return standin


def rows(db, table):
    return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def space_painters_asked(standin):
    return [json.loads(request.content)["data"][1] for request in standin.requests if _is_call(request)]


def _is_call(request):
    return request.method == "POST" and json.loads(request.content) != {"data": []}


def lost(request):
    raise httpx.ConnectError("no route", request=request)


def test_a_space_painter_by_command(portraits_cli, space_cli, portrait_db, tmp_path, capsys):
    public = f"of {PORTRAIT_MODEL} is public, painted by"
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE) == (
        0, f"portrait 1 {public} flux-2-klein-4b\n", ""
    )
    assert run(capsys, "portrait-repaint", PORTRAIT_MODEL, "--painter", "space-z-image-turbo") == (
        0, f"portrait 2 {public} z-image-turbo\n", ""
    )

    assert painters_asked(portraits_cli) == []
    assert space_painters_asked(space_cli) == ["flux-2-klein-4b", "z-image-turbo"]
    assert [tuple(row) for row in portrait_db.execute("SELECT state, painter, made_by FROM portrait ORDER BY id")] == [
        ("replaced", "flux-2-klein-4b", "command"),
        ("public", "z-image-turbo", "command"),
    ]
    assert TOKEN not in (tmp_path / "data" / "calls.jsonl").read_text(encoding="utf-8")


def test_a_repaint_on_a_space_needs_no_key_of_the_gateway(monkeypatch, space_cli, portrait_db, tmp_path, capsys):
    add_portrait(portrait_db, PORTRAIT_MODEL, "words")
    monkeypatch.setattr(cli, "make_client", REAL_MAKE_CLIENT)
    assert not (tmp_path / "gateway.key").exists()

    assert run(capsys, "portrait-repaint", PORTRAIT_MODEL, *ON_THE_SPACE) == (
        0, f"portrait 1 of {PORTRAIT_MODEL} is public, painted by flux-2-klein-4b\n", ""
    )


def test_the_space_is_woken_before_the_lock_and_the_model(portraits_cli, space_cli, portrait_db, tmp_path, capsys):
    seen = []

    def stage(name):
        def behave(request):
            with cli._newsroom_lock(tmp_path / "data") as free:
                seen.append((name, free, len(portraits_cli.requests)))
            return httpx.Response(200, json={"stage": name})

        return behave

    space_cli.stages = [stage("SLEEPING"), stage("APP_STARTING"), stage("RUNNING")]
    held = []
    space_cli.on("events", lambda request: lock_is_held(tmp_path, held)() or httpx.Response(200, text=EVENTS))

    code, out, err = run(capsys, "portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE)

    assert (code, err) == (0, "")
    assert out == WAKING + f"portrait 1 of {PORTRAIT_MODEL} is public, painted by flux-2-klein-4b\n"
    assert seen == [("SLEEPING", True, 0), ("APP_STARTING", True, 0), ("RUNNING", True, 0)]
    assert space_cli.asked() == ["stage", "wake", "stage", "stage", "call", "events", "picture"]
    assert held == [True]  # the painting itself is under the lock, as the usual painter's is


@pytest.mark.parametrize("command", PAINT_COMMANDS)
@pytest.mark.parametrize(
    ("stages", "message", "said"),
    [
        (["PAUSED"], "the painter is not running (PAUSED)", ""),
        (["SLEEPING", "RUNTIME_ERROR"], "the painter is not running (RUNTIME_ERROR)", WAKING),
        ([lambda request: httpx.Response(200, json={})], "the painter's answer was not understood", ""),
        (
            [lambda request: httpx.Response(404)],
            "the painter refused the question (status 404); check the token file",
            "",
        ),
        ([lambda request: httpx.Response(503)], "the painter cannot be reached", ""),
        ([lost], "the painter cannot be reached", ""),
        (["APP_STARTING"], "the painter did not wake (APP_STARTING)", WAKING),
    ],
    ids=["paused", "broke", "no-stage", "refused", "503", "lost", "never-awake"],
)
def test_a_space_that_cannot_paint_stops_the_command(
    portraits_cli, space_cli, portrait_db, capsys, command, stages, message, said
):
    add_portrait(portrait_db, PORTRAIT_MODEL, "words")
    space_cli.stages = stages

    assert run(capsys, command, PORTRAIT_MODEL, *ON_THE_SPACE) == (1, said, f"no portrait made: {message}\n")

    assert portrait_states(portrait_db) == [(1, "words")]
    assert (rows(portrait_db, "portrait_failure"), rows(portrait_db, "attempt")) == (0, 0)
    assert portraits_cli.requests == []
    assert set(space_cli.asked()) <= {"stage", "wake"}


@pytest.mark.parametrize(
    ("case", "command", "message"),
    [
        ("model", "portrait-remake", "no-such is not on the roster"),
        ("painter", "portrait-remake", NO_PAINTER_X + ", space-flux-2-klein-4b, space-z-image-turbo"),
        ("painter", "portrait-repaint", NO_PAINTER_X + ", space-flux-2-klein-4b, space-z-image-turbo"),
        ("words", "portrait-repaint", f"{PORTRAIT_MODEL} has no words to paint; use portrait-remake"),
        ("pillow", "portrait-remake", "no portrait made: Pillow is missing"),
        ("pillow", "portrait-repaint", "no portrait made: Pillow is missing"),
        ("no-token", "portrait-remake", NOT_READ),
        ("no-token", "portrait-repaint", NOT_READ),
        ("open-token", "portrait-remake", OPEN_TO_OTHERS),
        ("open-token", "portrait-repaint", OPEN_TO_OTHERS),
        ("empty-database", "portrait-remake", "has schema version 0; this program knows"),
        ("empty-database", "portrait-repaint", "has schema version 0; this program knows"),
        ("no-key", "portrait-remake", "cannot read key file {}: No such file or directory"),
        ("no-token-no-key", "portrait-remake", NOT_READ),
    ],
)
def test_what_costs_nothing_is_checked_first(
    monkeypatch, portraits_cli, space_cli, tmp_path, capsys, case, command, message
):
    database = tmp_path / "data" / "aiportal.db"
    argv = [command, PORTRAIT_MODEL, *ON_THE_SPACE]
    if case == "model":
        argv[1] = "no-such"
    elif case == "painter":
        argv[3] = "x"
    if case not in ("words", "empty-database"):
        with closing(open_db(database)) as db:
            add_portrait(db, PORTRAIT_MODEL, "words")
    if case in ("words", "pillow"):
        # What comes later in the order is wrong too, and is not what is said.
        def missing():
            raise pictures.PictureToolMissing

        monkeypatch.setattr("aiportal.pictures.load", missing)
        space_cli.token_file.unlink()
    elif case in ("no-token", "no-token-no-key"):
        # Without a key file too, the token file is the one named.
        if case == "no-token-no-key":
            monkeypatch.setattr(cli, "make_client", REAL_MAKE_CLIENT)
        space_cli.token_file.unlink()
        message = message.format(space_cli.token_file)
    elif case == "open-token":
        space_cli.token_file.chmod(0o644)
        message = message.format(space_cli.token_file)
    elif case == "empty-database":
        database.write_bytes(b"")
        message = f"database {database} {message} {SCHEMA_VERSION}"
    elif case == "no-key":
        monkeypatch.setattr(cli, "make_client", REAL_MAKE_CLIENT)
        message = message.format(tmp_path / "gateway.key")

    assert run(capsys, *argv) == (1, "", message + "\n")

    assert space_cli.requests == [] and portraits_cli.requests == []
    if case != "empty-database":
        assert stored(tmp_path, "SELECT count(*) FROM portrait_failure") == [(0,)]


@pytest.mark.parametrize("command", PAINT_COMMANDS)
def test_a_run_in_progress_after_the_wake(portraits_cli, space_cli, portrait_db, tmp_path, capsys, command):
    add_portrait(portrait_db, PORTRAIT_MODEL, "words")
    space_cli.stages = ["SLEEPING", "RUNNING"]
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        assert run(capsys, command, PORTRAIT_MODEL, *ON_THE_SPACE) == (
            1, WAKING, "a newsroom run is in progress; try again when it has finished\n"
        )

    # The painter is awake for the next try, and nothing else was asked or stored.
    assert space_cli.asked() == ["stage", "wake", "stage"]
    assert portraits_cli.requests == []
    assert portrait_states(portrait_db) == [(1, "words")]
    assert (rows(portrait_db, "portrait_failure"), rows(portrait_db, "attempt")) == (0, 0)


def keep_the_clients(monkeypatch, name):
    """The list of the clients that `cli.<name>` makes from now on."""
    made, make = [], getattr(cli, name)

    def keeping(*args):
        made.append(make(*args))
        return made[-1]

    monkeypatch.setattr(cli, name, keeping)
    return made


@pytest.mark.parametrize("case", ["made", "paused", "locked"])
def test_the_clients_of_the_waiting_are_closed(monkeypatch, space_cli, portrait_db, tmp_path, capsys, case):
    of_the_space = keep_the_clients(monkeypatch, "make_space_client")
    of_the_gateway = keep_the_clients(monkeypatch, "make_client")
    if case == "paused":
        space_cli.stages = ["PAUSED"]
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        if case == "locked":
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        code, _, _ = run(capsys, "portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE)

    assert code == (0 if case == "made" else 1)
    assert [client._http.is_closed for client in of_the_space + of_the_gateway] == [True, True]


def test_a_remake_on_a_space_makes_one_client_of_the_gateway(monkeypatch, space_cli, portrait_db, capsys):
    of_the_gateway = keep_the_clients(monkeypatch, "make_client")

    assert run(capsys, "portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE)[0] == 0

    assert len(of_the_gateway) == 1


def test_the_waking_is_said_at_once_into_a_pipe(monkeypatch, space_cli, portrait_db):
    class Piped(io.StringIO):
        """As a pipe: what is written is seen only when it is flushed."""

        seen = ""

        def flush(self):
            self.seen = self.getvalue()

    piped = Piped()
    seen = []

    def awake(request):
        seen.append(piped.seen)
        return httpx.Response(200, json={"stage": "RUNNING"})

    space_cli.stages = ["SLEEPING", awake]
    monkeypatch.setattr(sys, "stdout", piped)

    assert cli.main(["portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE]) == 0

    assert seen == [WAKING]


def test_who_was_not_reached_is_named(portraits_cli, space_cli, portrait_db, roster, capsys):
    portraits_cli.disconnect(PORTRAIT_MODEL)
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE) == (
        1, "", "no portrait made: the gateway was not reached\n"
    )

    answers(portraits_cli, roster, PORTRAIT_MODEL, WORDS)
    space_cli.on("call", lost)
    assert run(capsys, "portrait-remake", PORTRAIT_MODEL, *ON_THE_SPACE) == (
        1, "", "no portrait made: the painter was not reached\n"
    )
    assert rows(portrait_db, "portrait_failure") == 0


def test_no_command_uses_the_backup_by_itself(portraits_cli, space_cli, portrait_db, capsys):
    portraits_cli._behaviours[DEFAULT_PAINTER] = lambda request: httpx.Response(502, text="private gateway text")
    kept = "no portrait made: picture: error 502; the words are kept: portrait-repaint paints them\n"

    assert run(capsys, "portrait-remake", PORTRAIT_MODEL) == (1, "", kept)
    assert run(capsys, "portrait-repaint", PORTRAIT_MODEL) == (1, "", kept)

    assert space_cli.requests == []


SPACE_PAINTERS_LINE = (
    "painters: flux-2-klein-9b (default), flux-2-klein-4b, flux-2-dev, flux-1-schnell, lucid-origin,"
    " phoenix-1.0, space-flux-2-klein-4b (backup), space-z-image-turbo"
)
CANNOT_BE_USED = "the painters on a Space cannot be used: "


def test_the_list_marks_the_backup_and_says_when_its_token_file_cannot_be_used(space_cli, capsys):
    code, out, err = run(capsys, "portraits")
    assert (code, out.splitlines()[-1], err) == (0, SPACE_PAINTERS_LINE, "")

    space_cli.token_file.chmod(0o644)
    code, out, err = run(capsys, "portraits")
    assert (code, err) == (0, "")
    assert out.splitlines()[-2:] == [SPACE_PAINTERS_LINE, CANNOT_BE_USED + OPEN_TO_OTHERS.format(space_cli.token_file)]

    space_cli.token_file.unlink()
    code, out, err = run(capsys, "portraits")
    assert (code, err) == (0, "")
    assert out.splitlines()[-2:] == [SPACE_PAINTERS_LINE, CANNOT_BE_USED + NOT_READ.format(space_cli.token_file)]
    assert space_cli.requests == []


def test_the_list_without_a_painter_on_a_space_does_not_read_the_token_file(
    monkeypatch, portraits_cli, tmp_path, capsys
):
    token_file = tmp_path / "hf.token"
    token_file.write_text(TOKEN, encoding="utf-8")
    token_file.chmod(0o644)
    monkeypatch.setenv("AIPORTAL_SPACE_TOKEN_FILE", str(token_file))

    code, out, err = run(capsys, "portraits")

    assert (code, err) == (0, "")
    assert out.splitlines()[-1].startswith("painters: flux-2-klein-9b (default), ")
    assert CANNOT_BE_USED not in out


# The translations' commands.

PORTAL_ON = str(Path(__file__).parent / "data" / "portal.toml")
NEON = "Gemini Neon"


@pytest.fixture
def translations_cli(monkeypatch, standin_cli, tmp_path):
    """A database with an open duel, an interview and a portrait, none translated."""
    monkeypatch.setattr(cli, "_now", lambda: START)
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        store = SimpleNamespace(db=db, clock=Clock())
        add_duel(store)
        add_translated_interview(store, age=1)
        add_translated_portrait(store, age=2)
    standin_cli._behaviours[ONE] = translated(UP[ONE])
    return standin_cli


def lock_is_held(tmp_path, held):
    """For a stand-in to call: notes whether the newsroom's lock is held at that moment."""

    def look(*_):
        with cli._newsroom_lock(tmp_path / "data") as locked:
            held.append(not locked)

    return look


def stored(tmp_path, sql):
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        return db.execute(sql).fetchall()


def test_translation_commands_from_the_remake_to_the_restore(translations_cli, tmp_path, capsys):
    assert run(capsys, "translations")[:2] == (0, "duel  1  waiting\ninterview  1  waiting\nportrait  1  waiting\n")
    assert run(capsys, "translations", "duel", "1") == (1, "", "duel 1 has no translation\n")

    assert run(capsys, "translation-remake", "duel", "1") == (0, f"translation of duel 1 is public, translated by {FIRST}\n", "")
    code, out, _ = run(capsys, "translations", "duel", "1")
    assert code == 0 and out.startswith(f"duel 1: public, translated by {FIRST}\n\ntext 1: What is the sea?\n")
    assert run(capsys, "translations")[1].startswith(f"duel  1  public  {FIRST}  2026-12-25\n")

    # Withdrawing and restoring do not wait for a run.
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run(capsys, "translation-withdraw", "duel", "1") == (0, "translation of duel 1 withdrawn\n", "")
        assert run(capsys, "translation-restore", "duel", "1") == (0, "translation of duel 1 is public\n", "")
        for command in (["translation-remake", "duel", "1"], ["translation-import", "duel", "1", "f", "--translator", "N"]):
            assert run(capsys, *command) == (1, "", "a newsroom run is in progress; try again when it has finished\n")
    assert run(capsys, "translation-restore", "duel", "1")[::2] == (1, "duel 1 already has a public translation\n")
    assert run(capsys, "translation-withdraw", "interview", "1")[::2] == (1, "interview 1 has no public translation\n")


@pytest.mark.parametrize(
    "command",
    [
        ["translations"], ["translation-remake"], ["translation-withdraw"], ["translation-restore"],
        ["translation-sheet"], ["translation-import", "--translator", "N"],
    ],
    ids=lambda command: command[0],
)
def test_a_translation_command_for_what_is_not_there(translations_cli, capsys, command):
    name, *options = command
    files = ["f"] if name == "translation-import" else []
    assert run(capsys, name, "duel", "99", *files, *options) == (1, "", "there is no published duel 99\n")
    big = str(2**70)
    assert run(capsys, name, "portrait", big, *files, *options)[2] == f"there is no painted portrait {big}\n"
    assert translations_cli.requests == []


def test_a_translation_is_made_under_the_newsrooms_lock(translations_cli, tmp_path, capsys):
    held = []
    translations_cli.on_request(ONE, lock_is_held(tmp_path, held))
    assert run(capsys, "translation-remake", "duel", "1")[0] == 0
    assert held == [True, True]  # a call for each text


def test_a_translation_is_imported_under_the_newsrooms_lock(translations_cli, monkeypatch, tmp_path, capsys):
    held = []
    look = lock_is_held(tmp_path, held)
    monkeypatch.setattr(cli, "import_translation", lambda *_: look() or "imported")
    file = tmp_path / "greek.txt"
    file.write_text("x")
    assert run(capsys, "translation-import", "duel", "1", str(file), "--translator", NEON) == (0, "imported\n", "")
    assert held == [True]


def test_a_remake_that_was_overtaken_is_said_on_stderr_and_exits_1(translations_cli, tmp_path, capsys):
    def withdrawn_meanwhile(request):
        with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
            db.execute("UPDATE interview SET withdrawn_at = published_at")
            db.commit()

    translations_cli.on_request(ONE, withdrawn_meanwhile)
    code, out, err = run(capsys, "translation-remake", "interview", "1")
    assert (code, out) == (1, "")
    assert err.startswith("translation of interview 1 is kept but not public")


def test_translations_takes_a_kind_with_its_number_only(capsys):
    with pytest.raises(SystemExit):
        cli.main(["translations", "duel"])
    with pytest.raises(SystemExit):
        cli.main(["translations", "painting", "1"])
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "command, code", [(["translations"], 0), (["translation-withdraw", "duel", "1"], 1),
                      (["translation-sheet", "duel", "1"], 1), (["translation-remake", "duel", "1"], 1),
                      (["translation-import", "duel", "1", "f", "--translator", "N"], 1)]
)
def test_a_translation_command_without_a_database(standin_cli, tmp_path, capsys, command, code):
    assert cli.main(command) == code
    captured = capsys.readouterr()
    assert (captured.out if code == 0 else captured.err) == "no newsroom data yet\n"
    assert not (tmp_path / "data").exists()


def test_the_sheet_of_an_empty_database_is_no_success(monkeypatch, tmp_path, capsys):
    path = tmp_path / "empty.db"
    path.touch()
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(path))
    assert run(capsys, "translation-sheet", "duel", "1") == (1, "", "no newsroom data yet\n")
    assert path.stat().st_size == 0


@pytest.mark.parametrize(
    "command",
    [
        ["translations"], ["translation-sheet", "duel", "1"], ["translation-withdraw", "duel", "1"],
        ["translation-remake", "duel", "1"], ["translation-restore", "duel", "1"], ["translations", "duel", "1"],
        ["translation-import", "duel", "1", "f", "--translator", "N"],
    ],
    ids=lambda command: " ".join(command[:2]),
)
def test_a_translation_command_refuses_an_older_database(standin_cli, tmp_path, capsys, command):
    path = tmp_path / "data" / "aiportal.db"
    path.parent.mkdir()
    version_6_file(path)
    code, out, err = run(capsys, *command)
    assert (code, out) == (1, "") and "db-upgrade" in err and err.count("\n") == 1
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'translation'").fetchone()
    assert standin_cli.requests == []


def test_translation_remake_with_an_unknown_translator_names_the_known_ones(translations_cli, capsys):
    assert run(capsys, "translation-remake", "duel", "1", "--translator", "No\x1bne") == (
        1, "", f"no translator 'None'; choose from: {FIRST}, {SECOND}\n"
    )
    assert translations_cli.requests == []


def test_translation_remake_with_another_translator(translations_cli, capsys):
    translations_cli._behaviours[TWO] = translated(UP[TWO])
    assert run(capsys, "translation-remake", "interview", "1", "--translator", SECOND)[:2] == (
        0, f"translation of interview 1 is public, translated by {SECOND}\n"
    )


def test_translation_remake_of_a_hidden_piece_makes_no_call(translations_cli, tmp_path, capsys):
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        db.execute("UPDATE interview SET withdrawn_at = ?", (to_db(START),))
        db.commit()
    assert run(capsys, "translation-remake", "interview", "1") == (
        1, "", "no visitor can see interview 1: nothing done\n"
    )
    # Before the file is looked at.
    assert run(capsys, "translation-import", "interview", "1", str(tmp_path / "none"), "--translator", "N")[2] == (
        "no visitor can see interview 1: nothing done\n"
    )
    assert translations_cli.requests == []


def test_a_failed_translation_remake_says_what_stays(translations_cli, capsys):
    assert run(capsys, "translation-remake", "interview", "1")[0] == 0
    translations_cli._behaviours[ONE] = translated(UP[ONE], str)
    code, out, err = run(capsys, "translation-remake", "interview", "1")
    assert (code, out) == (1, "")
    assert err.startswith("no translation made: not_greek") and err.endswith("; the present one stays\n")


def test_translation_remake_with_unusable_settings(translations_cli, monkeypatch, tmp_path, capsys):
    path = tmp_path / "no-portal.toml"
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", str(path))
    for command in (
        ["translation-remake", "duel", "1", "--translator", FIRST],
        ["translation-import", "duel", "1", "f", "--translator", "N"],
    ):
        code, out, err = run(capsys, *command)
        assert (code, out) == (1, "") and str(path) in err
    assert translations_cli.requests == []

    # The list still shows what is stored, and a withdrawal needs no settings.
    code, out, err = run(capsys, "translations")
    assert (code, out) == (1, "no translations yet\n") and str(path) in err
    assert run(capsys, "translation-withdraw", "duel", "1")[2] == "duel 1 has no public translation\n"


def test_translation_sheet_and_import(translations_cli, tmp_path, monkeypatch, capsys):
    # No key file and no gateway.
    monkeypatch.setattr(cli, "make_client", REAL_MAKE_CLIENT)
    code, sheet, err = run(capsys, "translation-sheet", "interview", "1")
    assert (code, err) == (0, "") and sheet.startswith("== interview 1 text 1 ==\nTranslate the numbered")
    path = tmp_path / "answer.txt"
    path.write_text("\ufeff== interview 1 text 1 ==\n[1] λέξη λέξη λέξη λέξη\n[2] λέξη λέξη λέξη λέξη\n", "utf-8")

    command = ["translation-import", "interview", "1", str(path), "--translator", NEON]
    assert run(capsys, *command) == (0, f"translation of interview 1 is public, translated by {NEON}\n", "")
    assert run(capsys, "translations", "interview", "1")[1].startswith(f"interview 1: public, translated by {NEON}")
    assert translations_cli.requests == []


@pytest.mark.parametrize("content", [None, b"\xff\xfe\x00", b"x" * 1_000_001, b"nothing", "directory"])
def test_a_bad_translation_file(translations_cli, tmp_path, capsys, content):
    path = tmp_path / "answer.txt"
    if content == "directory":
        path.mkdir()
    elif content is not None:
        path.write_bytes(content)
    code, out, err = run(capsys, "translation-import", "interview", "1", str(path), "--translator", NEON)
    assert (code, out) == (1, "") and err.count("\n") == 1 and "Traceback" not in err
    assert stored(tmp_path, "SELECT count(*) FROM translation") == [(0,)]


def test_newsroom_status_says_how_the_translations_stand(translations_cli, monkeypatch, capsys):
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", PORTAL_ON)
    lines = status(capsys)
    assert "translations: 0 public, 0 unfinished, 3 waiting" in lines
    assert "open duel 1 has no Greek translation" in lines


def test_newsroom_status_with_unusable_portal_settings(translations_cli, monkeypatch, tmp_path, capsys):
    path = tmp_path / "no-portal.toml"
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", str(path))
    lines = status(capsys)
    assert [line for line in lines if line.startswith("portal settings: ") and str(path) in line]
    assert not [line for line in lines if line.startswith("translations:")]


def test_newsroom_status_passes_over_the_translators_route(translations_cli, tmp_path, capsys):
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        for purpose, via in (("answer", "host/writer"), ("translation", "host/translator")):
            db.execute(
                "INSERT INTO attempt (editor_id, purpose, started_at, routed_via) VALUES ('e', ?, ?, ?)",
                (purpose, to_db(START), via),
            )
        db.commit()
    assert status(capsys)[-1] == "last routed via: host/writer"


# The faces: the owner's two commands.


@pytest.fixture
def faces_cli(monkeypatch, standin_cli, tmp_path):
    """A database with one public portrait and a stand-in for the engine. No key and no gateway."""
    monkeypatch.setattr(cli, "_now", lambda: START)
    monkeypatch.setattr(cli, "make_client", REAL_MAKE_CLIENT)
    engine = Engine()
    monkeypatch.setattr(paintings, "run_engine", engine)
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_translated_portrait(SimpleNamespace(db=db, clock=Clock()))
    return engine


def test_faces_repaint_paints_every_face_and_one_models(faces_cli, tmp_path, capsys):
    assert run(capsys, "faces-repaint") == (0, "face e en: painted\nface e el: nothing to paint\n", "")
    assert run(capsys, "faces-repaint", "e")[0] == 0
    assert len(faces_cli.calls) == 2
    assert stored(tmp_path, "SELECT editor_id, language FROM painting") == [("e", "en")]


def test_faces_repaint_that_fails_exits_1(faces_cli, capsys):
    faces_cli.fails = "too slow"
    assert run(capsys, "faces-repaint") == (1, "face e el: nothing to paint\n", "face e en: failed: too slow\n")


def test_faces_repaint_says_each_face_as_it_is_done(faces_cli, tmp_path, capsys):
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        add_translated_portrait(SimpleNamespace(db=db, clock=Clock()), editor="f")

    def stops_at_the_second():
        if len(faces_cli.calls) == 2:
            raise KeyboardInterrupt

    faces_cli.during = stops_at_the_second
    with pytest.raises(KeyboardInterrupt):
        cli.main(["faces-repaint"])
    assert capsys.readouterr().out == "face e en: painted\nface e el: nothing to paint\n"


def test_faces_repaint_for_a_model_without_a_portrait(faces_cli, capsys):
    assert run(capsys, "faces-repaint", "no\x1bne") == (1, "", "none has no public portrait\n")
    assert faces_cli.calls == []


def test_faces_repaint_with_no_portrait_at_all(faces_cli, tmp_path, capsys):
    with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db")) as db:
        db.execute("UPDATE portrait SET state = 'withdrawn'")
        db.commit()
    assert run(capsys, "faces-repaint") == (0, "no public portrait to paint from\n", "")


def test_faces_repaint_takes_the_newsrooms_lock(faces_cli, tmp_path, capsys):
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run(capsys, "faces-repaint") == (
            1, "", "a newsroom run is in progress; try again when it has finished\n"
        )
    assert faces_cli.calls == []


def test_faces_are_painted_under_the_newsrooms_lock(faces_cli, tmp_path, capsys):
    held = []
    faces_cli.during = lock_is_held(tmp_path, held)
    assert run(capsys, "faces-repaint")[0] == 0
    assert held == [True]


def test_faces_repaint_with_unusable_portal_settings_and_export_without_them(faces_cli, monkeypatch, tmp_path, capsys):
    assert run(capsys, "faces-repaint")[0] == 0
    path = tmp_path / "no-portal.toml"
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", str(path))
    code, out, err = run(capsys, "faces-repaint")
    assert (code, out) == (1, "") and str(path) in err
    assert run(capsys, "faces-export", str(tmp_path / "out"))[0] == 0


def test_faces_export_writes_and_takes_no_lock(faces_cli, tmp_path, capsys):
    assert run(capsys, "faces-repaint")[0] == 0
    folder = tmp_path / "out"
    with (tmp_path / "data" / "newsroom.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run(capsys, "faces-export", str(folder)) == (
            0, f"face e en: e-en.webp and e-en-near.webp\n1 face written to {folder}\n", ""
        )
    assert (folder / "e-en.webp").read_bytes() == b"large" and (folder / "e-en-near.webp").read_bytes() == b"near"

    code, out, err = run(capsys, "faces-export", str(folder))
    assert (code, out, err) == (1, "", f"the folder {folder} is not empty: nothing written\n")


@pytest.mark.parametrize("command", [["faces-repaint"], ["faces-export", "out"]], ids=lambda command: command[0])
@pytest.mark.parametrize("there", ["missing", "empty", "older"])
def test_a_faces_command_without_a_usable_database(standin_cli, monkeypatch, tmp_path, capsys, command, there):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "data" / "aiportal.db"
    path.parent.mkdir()
    if there == "empty":
        path.touch()
    elif there == "older":
        version_6_file(path)
    code, out, err = run(capsys, *command)
    assert (code, out) == (1, "") and err.count("\n") == 1
    said = {"missing": "no newsroom data yet", "older": "db-upgrade", "empty": "no newsroom data yet"}[there]
    assert said in err and not (tmp_path / "out").exists()
    if there == "older":
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 6
    else:
        assert path.exists() == (there == "empty") and (there == "missing" or path.stat().st_size == 0)


def test_newsroom_status_says_how_the_paintings_stand_after_the_translations(
    faces_cli, monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(cli, "_gateway_version", lambda: "9.9.9")
    monkeypatch.setattr(cli, "make_client", lambda settings: GatewayClient(
        settings.gateway_url, KEY, transport=StandInGateway().transport, call_log=tmp_path / "calls.jsonl"
    ))
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", PORTAL_ON)
    assert run(capsys, "faces-repaint")[0] == 0
    faces_cli.fails = "too slow"
    assert run(capsys, "faces-repaint")[0] == 1

    lines = status(capsys)
    first = lines.index("faces (en): 1 of 1")
    assert lines[first - 1].startswith("translations: ")
    assert lines[first:first + 4] == [
        "faces (en): 1 of 1", "faces (el): 0 of 1", "a face (en) painted today", "a face (en) failed today: too slow"
    ]

    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", str(tmp_path / "no-portal.toml"))
    lines = status(capsys)
    failed = lines.index("a face (en) failed today: too slow")
    assert lines[failed + 1].startswith("portal settings: ")
    assert not [line for line in lines if line.startswith("faces (") or " painted " in line]


def test_newsroom_run_gives_the_portals_settings_to_the_firing(newsroom_cli, roster, monkeypatch, tmp_path, capsys):
    # Both switches are on in this file: the paintings' part is replaced, so that no engine runs.
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", PORTAL_ON)
    given = []
    monkeypatch.setattr(paintings, "work_paintings", lambda newsroom: given.append(newsroom.portal) or "made")
    full_edition(newsroom_cli, roster)
    for id, upstream in (("translator-one", "Translator-One"), ("gemini-3.6-flash", "gemini-3.6-flash")):
        newsroom_cli._behaviours[id] = translated(upstream)

    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out.endswith(" portrait=none translation=made painting=made\n")
    assert captured.err == ""
    assert [one.translations_enabled for one in given] == [True]


def test_unusable_portal_settings_stop_only_the_translations_and_paintings(
    newsroom_cli, roster, monkeypatch, tmp_path, capsys
):
    """As for a bad portraits file: one line on standard error, and nothing of either part is stored."""
    monkeypatch.setenv("AIPORTAL_PORTAL_FILE", str(tmp_path / "no-portal.toml"))
    given = []
    monkeypatch.setattr(paintings, "work_paintings", lambda newsroom: given.append(newsroom))
    full_edition(newsroom_cli, roster)

    assert cli.main(["newsroom-run"]) == 0

    captured = capsys.readouterr()
    assert captured.out == (
        "edition=1 matchup=published calls=5 note=none interview=none portrait=none translation=none painting=none\n"
    )
    assert "no-portal.toml" in captured.err
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err
    assert given == []
    for table in ("translation", "translation_failure", "painting", "painting_failure"):
        assert stored(tmp_path, f"SELECT count(*) FROM {table}") == [(0,)], table
    assert stored(tmp_path, "SELECT count(*) FROM attempt WHERE purpose = 'translation'") == [(0,)]
    assert stored(tmp_path, "SELECT count(*) FROM note WHERE kind IN ('translation_error', 'painting_error')") == [(0,)]
