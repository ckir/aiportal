"""The front desk as gunicorn serves it: real processes, on Unix sockets only."""

import os
import re
import runpy
import shutil
import signal
from collections import Counter
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import gunicorn.config
import httpx
import pytest
from conftest import FROZEN_ENV
from frontdesk_app import CONFIG, OPERATOR, OPERATOR_TOML
from frontdesk_data import add_interview, add_matchup
from served import (
    CONFIGURATION,
    FRONTDESK,
    command,
    end,
    environment,
    serve,
    socket_folder,
    start,
    wait_until_up,
    with_setting,
)
from test_db import schema_not_utf_8, stored_text_not_utf_8

from aiportal.db import open_db, open_db_readonly
from aiportal.frontdesk import wsgi
from aiportal.frontdesk.identity import range_digest
from aiportal.frontdesk.store import load_matchup
from aiportal.newsroom_config import ConfigError
from aiportal.page_totals import read_totals
from aiportal.settings import load_settings

HEADER = "X-Aiportal-Client-Address"
ORIGIN = "https://kirgoussios.com"
MARK = "zq9marker"
H = b" HTTP/1.1\r\nHost: frontdesk\r\nConnection: close\r\n"


def make_database(folder):
    with closing(open_db(folder / "a.db")) as db:
        # The server's clock is real.
        add_matchup(db, published_at=datetime.now(UTC) - timedelta(hours=1))
        add_interview(db)


@pytest.fixture
def served(tmp_path):
    make_database(tmp_path)
    with serve(tmp_path) as server:
        yield server


@pytest.fixture(scope="module")
def shared_server(tmp_path_factory):
    """One server for the tests that only read."""
    folder = tmp_path_factory.mktemp("shared")
    make_database(folder)
    with serve(folder) as server:
        yield server


@pytest.mark.parametrize("path", ["/", "/arena", "/matchup/1", "/interviews", "/interviews/1", "/questions/q01",
                                  "/models", "/models/alpha-1", "/about", "/privacy", "/feed.xml",
                                  "/static/site.css"])
def test_every_page_is_served(shared_server, path):
    kept = path.startswith("/static/")
    if kept:  # its address holds a hash, which a page says
        about = shared_server.client.get("/about").text
        path = re.search(r'href="(/static/[0-9a-f]{12}/site\.css)"', about).group(1)
    answer = shared_server.client.get(path)
    assert answer.status_code == 200
    assert answer.headers["Cache-Control"] == ("public, max-age=31536000, immutable" if kept else "no-store")


def test_a_vote_with_the_production_origin_and_header(served, tmp_path):
    headers = {HEADER: "203.0.113.7", "Origin": ORIGIN}
    text = served.client.get("/matchup/1", headers=headers).text
    token = re.search(r'name="token" value="([^"]+)"', text).group(1)
    answer = served.client.post("/matchup/1/react", data={"token": token, "choice": "1"}, headers=headers)
    assert answer.status_code == 303 and "Secure" in answer.headers["Set-Cookie"]
    with closing(open_db_readonly(tmp_path / "a.db")) as db:
        view = load_matchup(db, 1, None, datetime.now(UTC))
        assert [row["range_digest"] for row in db.execute("SELECT range_digest FROM reaction")] == [
            range_digest("203.0.113.7", view.range_salt, view.range_v4_bits)]


@pytest.mark.parametrize("lines", [b"", 2 * b"X-Aiportal-Client-Address: 203.0.113.7\r\n",
                                   b"X_Aiportal_Client_Address: 203.0.113.7\r\n", b"X-Forwarded-For: 203.0.113.7\r\n"])
def test_no_usable_address_no_voting(shared_server, lines):
    answer = shared_server.raw(b"GET /matchup/1" + H + lines + b"\r\n")
    assert b"Voting is unavailable on your connection." in answer


def test_a_request_cannot_move_the_application_under_a_prefix(shared_server):
    # Trusted from the peer, the header would take "/x" off the path and put it into every link.
    answer = shared_server.raw(b"GET /x/matchup/1" + H + b"SCRIPT_NAME: /x\r\n\r\n")
    assert answer.split()[1] == b"404"


def test_a_socket_connection_has_no_address(tmp_path):
    make_database(tmp_path)
    with serve(tmp_path, frontdesk=with_setting(FRONTDESK, "client_address_header", '""')) as server:
        assert "Voting is unavailable on your connection." in server.client.get("/matchup/1").text


VOTE = b"POST /matchup/1/react" + H + b"X-Aiportal-Client-Address: 203.0.113.7\r\n"
FORM = b"Content-Type: application/x-www-form-urlencoded\r\n"
BAD = {
    "no length": (VOTE + b"\r\n", 411),
    "chunked": (VOTE + FORM + b"Transfer-Encoding: chunked\r\n\r\n9\r\nzq9marker\r\n0\r\n\r\n", 411),
    "body over the limit": (VOTE + FORM + b"Content-Length: 20000\r\n\r\n" + b"zq9marker=" + b"a" * 19990, 413),
    "body cut short": (VOTE + FORM + b"Content-Length: 500\r\n\r\nchoice=zq9marker", 400),
    "long line": (b"GET /zq9marker" + b"a" * 3000 + H + b"\r\n", 414),
    "long header": (b"GET /" + H + b"X-Big: zq9marker" + b"a" * 5000 + b"\r\n\r\n", 431),
    "many headers": (b"GET /" + H + b"X-A: zq9marker\r\n" * 60 + b"\r\n", 431),
    "not a request": (b"NOT zq9marker REQUEST\r\n\r\n", 400),
    "header without a colon": (b"GET /" + H + b"Cookie zq9marker\r\n\r\n", 400),
    "unknown expectation": (b"GET /" + H + b"Expect: zq9marker\r\n\r\n", 417),
}


@pytest.mark.parametrize("name", BAD)
def test_bad_requests_are_refused_and_not_quoted_in_the_log(served, name):
    data, status = BAD[name]
    assert served.raw(data, close=name == "body cut short").split()[1] == str(status).encode()
    served.stop()
    assert MARK not in served.output() and "203.0.113.7" not in served.output()


FAILING = """\
from aiportal.frontdesk.wsgi import build_app


def build():
    app = build_app()

    @app.get("/boom/<text>")
    def boom(text):
        raise RuntimeError(text)

    return app
"""


def test_nothing_an_ordinary_request_carries_reaches_the_log(tmp_path):
    make_database(tmp_path)
    (tmp_path / "failing.py").write_text(FAILING, encoding="utf-8")
    headers = {"Cookie": f"aiportal_vote={MARK}; aiportal_reader={MARK}", "User-Agent": MARK,
               "Referer": f"https://{MARK}/", HEADER: "203.0.113.7"}
    query = {"q": MARK}
    form = {"token": MARK, "choice": "1"}
    with serve(tmp_path, app="failing:build()") as server:
        def get(path):
            return server.client.get(path, params=query, headers=headers).status_code

        def post(**more):
            return server.client.post("/matchup/1/react", params=query, data=form,
                                      headers=headers | more).status_code

        assert get("/matchup/1") == 200
        assert get(f"/{MARK}") == 404
        assert get(f"/models/{MARK}") == 404
        assert get(f"/boom/{MARK}") == 500
        assert post(Origin=ORIGIN) == 400
        (tmp_path / "a.db").unlink()
        assert get(f"/models/{MARK}") == 503
        assert post() == 503
        server.stop()
        output = server.output()
    assert MARK not in output and "203.0.113.7" not in output
    assert "RuntimeError" in output and "DatabaseError" in output


@pytest.mark.parametrize("env, said", [
    ({"AIPORTAL_SOCKET": ""}, "no socket passed by systemd"),
    ({"AIPORTAL_SOCKET": "relative.sock"}, "no socket passed by systemd"),
    ({"AIPORTAL_SOCKET": "", "LISTEN_FDS": "1", "LISTEN_PID": "1"}, "no socket passed by systemd"),
    ({"PORT": "8765"}, "PORT is set"),
    ({"GUNICORN_CMD_ARGS": "--log-level info"}, "GUNICORN_CMD_ARGS is set"),
])
def test_it_refuses_to_start_without_a_socket_of_its_own(tmp_path, env, said):
    with serve(tmp_path, env=env) as server:
        assert server.process.wait(10) == 1
        assert said in server.output() and "Listening at" not in server.output()


def test_a_missing_database_stops_the_server_once(tmp_path):
    with serve(tmp_path) as server:
        assert server.process.wait(15) != 0
        assert server.output().count("does not exist; the newsroom creates it") == 1


def test_a_file_that_is_not_a_database_is_named(tmp_path):
    (tmp_path / "a.db").write_bytes(b"this is not a database\n" * 100)
    with serve(tmp_path) as server:
        assert server.process.wait(15) != 0
        output = server.output()
    assert output.count(f"cannot use database {tmp_path / 'a.db'}: file is not a database\n") == 1
    assert "Traceback" not in output


def test_a_database_that_cannot_be_written_stops_the_server(tmp_path):
    make_database(tmp_path)
    path = tmp_path / "a.db"
    mode = path.stat().st_mode
    try:
        path.chmod(0o440)
        with serve(tmp_path) as server:
            assert server.process.wait(15) == 3
            assert server.output().count(f"no permission to write {path}") == 1
    finally:
        path.chmod(mode)


def test_a_folder_that_cannot_be_written_stops_the_server(tmp_path):
    folder = tmp_path / "own"  # not `tmp_path` itself, where the server's output goes
    make_database(folder)
    mode = folder.stat().st_mode
    try:
        folder.chmod(0o500)
        with serve(tmp_path, env={"AIPORTAL_DB_FILE": str(folder / "a.db")}) as server:
            assert server.process.wait(15) == 3
            # To the end of the line: the database's own path begins with the folder's.
            assert server.output().count(f"no permission to write {folder}\n") == 1
    finally:
        folder.chmod(mode)


@pytest.mark.skipif(shutil.which("systemd-socket-activate") is None, reason="needs systemd")
def test_it_serves_on_a_socket_passed_by_systemd(tmp_path):
    make_database(tmp_path)
    with socket_folder() as sockets:
        socket_path = sockets / "s.sock"
        env = environment(tmp_path, socket_path)
        del env["AIPORTAL_SOCKET"]
        arguments = ["systemd-socket-activate", "-l", str(socket_path),
                     *(f"--setenv={name}={value}" for name, value in env.items()), *command()]
        process = start(arguments, env, tmp_path)
        try:
            wait_until_up(process, socket_path)
            transport = httpx.HTTPTransport(uds=str(socket_path))
            with httpx.Client(transport=transport, base_url="http://frontdesk") as client:
                # The first connection is what starts gunicorn.
                assert client.get("/", timeout=15).status_code == 200
            process.send_signal(signal.SIGTERM)
            process.wait(40)
            assert socket_path.exists()
        finally:
            end(process)


@pytest.mark.parametrize("count", ["0", "2"])
def test_one_passed_socket_and_no_other_number_counts(monkeypatch, count):
    monkeypatch.setenv("LISTEN_PID", str(os.getpid()))
    monkeypatch.setenv("LISTEN_FDS", count)
    monkeypatch.setenv("AIPORTAL_SOCKET", "")
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("GUNICORN_CMD_ARGS", raising=False)
    with pytest.raises(SystemExit, match="no socket passed by systemd"):
        runpy.run_path(str(CONFIGURATION))


def test_every_name_in_the_configuration_is_gunicorn_s(monkeypatch):
    monkeypatch.setenv("AIPORTAL_SOCKET", "/nowhere/s.sock")
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("GUNICORN_CMD_ARGS", raising=False)
    names = {name for name in runpy.run_path(str(CONFIGURATION)) if not name.startswith("_") and name != "os"}
    assert names - set(gunicorn.config.Config().settings) == set()


def test_the_totals_are_written_when_the_server_stops(served, tmp_path):
    for path in ("/", "/about", "/about"):
        assert served.client.get(path).status_code == 200
    served.stop()
    days = read_totals(tmp_path / "page-totals.json")
    counted = Counter()
    for kinds in days.values():  # two days, should midnight fall between the requests
        counted.update(kinds)
    assert counted == {"home": 1, "about": 2}


@pytest.mark.parametrize("end", ["-wal", "-shm"])
def test_a_companion_that_cannot_be_written_is_said_in_one_line(tmp_path, monkeypatch, capsys, end):
    for name, value in environment(tmp_path, tmp_path / "s.sock").items():
        if name.startswith("AIPORTAL_"):
            monkeypatch.setenv(name, value)
    companion = tmp_path / f"a.db{end}"
    with closing(open_db(tmp_path / "a.db")):  # the companions go with the last connection
        mode = companion.stat().st_mode
        try:
            companion.chmod(0o440)
            with pytest.raises(SystemExit) as stopped:
                wsgi.build_app()
        finally:
            companion.chmod(mode)
    captured = capsys.readouterr()
    assert stopped.value.code == 3 and captured.out == ""
    assert captured.err.count("\n") == 1 and captured.err.endswith(f"no permission to write {companion}\n")


@pytest.mark.parametrize("wrong", ["settings", "front desk", "roster", "newsroom", "operator", "system"])
def test_what_cannot_be_used_is_said_in_one_line(tmp_path, monkeypatch, capsys, wrong):
    for name, value in environment(tmp_path, tmp_path / "s.sock").items():
        if name.startswith("AIPORTAL_"):
            monkeypatch.setenv(name, value)
    with closing(open_db(tmp_path / "a.db")):
        pass
    if wrong == "system":
        def refused(path):
            raise PermissionError(13, "Permission denied", str(path))

        monkeypatch.setattr(wsgi, "load_or_create_secret", refused)
        named = tmp_path / "cookie.secret"
    else:
        named = tmp_path / {"settings": "settings.toml", "front desk": "frontdesk.toml", "roster": "roster.toml",
                            "newsroom": "newsroom.toml", "operator": "operator.toml"}[wrong]
        named.write_text("nonsense = 1\n", encoding="utf-8")
        if wrong in ("roster", "newsroom"):
            monkeypatch.setenv(f"AIPORTAL_{wrong.upper()}_FILE", str(named))
    with pytest.raises(SystemExit) as stopped:
        wsgi.build_app()
    captured = capsys.readouterr()
    assert stopped.value.code == 3 and captured.out == ""
    assert captured.err.count("\n") == 1 and str(named) in captured.err


@pytest.mark.parametrize("content, problem", [
    (None, "cannot read {}: No such file or directory"),
    (OPERATOR_TOML.partition("\n")[2], "{}: name is missing"),
    (OPERATOR_TOML.replace(OPERATOR.host, "Example Hosting"), "{}: host is still an example"),
    (f"{OPERATOR_TOML}{MARK}", "{} is not valid TOML in UTF-8"),
], ids=["missing", "incomplete", "example", "broken"])
def test_the_public_site_does_not_start_without_the_operator_s_details(tmp_path, content, problem):
    make_database(tmp_path)
    path = tmp_path / "operator.toml"
    with socket_folder() as sockets:
        env = environment(tmp_path, sockets / "s.sock")
        path.unlink()
        if content is not None:
            path.write_text(content, encoding="utf-8")
        process = start(command(), env, tmp_path)
        try:
            assert process.wait(15) == 3
        finally:
            end(process)
    output = (tmp_path / "output.log").read_text(encoding="utf-8")
    assert [line for line in output.splitlines() if str(path) in line] == [problem.format(path)]
    assert "Traceback" not in output and MARK not in output and "Example" not in output
    assert OPERATOR.name not in output and OPERATOR.email not in output


@pytest.mark.parametrize("site_url, taken", [("http://127.0.0.1:31420", True), ("https://dokimi.test", False)])
def test_only_a_site_on_https_refuses_the_example(tmp_path, site_url, taken):
    env = environment(tmp_path, tmp_path / "s.sock")
    open_db(tmp_path / "a.db").close()
    shutil.copy(Path(__file__).resolve().parents[1] / "config" / "operator.toml", tmp_path / "operator.toml")
    config = replace(CONFIG, site_url=site_url)
    if taken:
        assert wsgi.make_app(load_settings(env), config).config["OPERATOR"].name == "Example Operator"
    else:
        with pytest.raises(ConfigError, match="name is still an example"):
            wsgi.make_app(load_settings(env), config)
        assert not (tmp_path / "cookie.secret").exists()


def test_the_details_stand_beside_the_front_desk_s_settings(tmp_path):
    env = environment(tmp_path, tmp_path / "s.sock")
    open_db(tmp_path / "a.db").close()
    assert wsgi.make_app(load_settings(env), CONFIG).config["OPERATOR"] == OPERATOR


def test_a_damaged_schema_stops_the_server_in_one_line(tmp_path, monkeypatch, capsys):
    for name, value in environment(tmp_path, tmp_path / "s.sock").items():
        if name.startswith("AIPORTAL_"):
            monkeypatch.setenv(name, value)
    schema_not_utf_8(tmp_path / "a.db")
    with pytest.raises(SystemExit) as stopped:
        wsgi.build_app()
    captured = capsys.readouterr()
    assert stopped.value.code == 3 and captured.out == ""
    assert captured.err == f"database {tmp_path / 'a.db'} is damaged: its schema holds text that is not UTF-8\n"


def test_a_start_stopped_by_a_stored_text_does_not_quote_it(tmp_path, monkeypatch, capsys):
    for name, value in environment(tmp_path, tmp_path / "s.sock").items():
        if name.startswith("AIPORTAL_"):
            monkeypatch.setenv(name, value)
    monkeypatch.setattr(wsgi, "make_app", stored_text_not_utf_8)
    with pytest.raises(SystemExit) as stopped:
        wsgi.build_app()
    captured = capsys.readouterr()
    assert stopped.value.code == 3 and captured.out == ""
    assert captured.err == f"cannot use database {tmp_path / 'a.db'}: a stored text is not UTF-8\n"


def test_the_pages_are_dated_in_the_newsroom_s_zone(tmp_path):
    # Not the shipped zone, so that one written into the front desk would show.
    newsroom = tmp_path / "newsroom.toml"
    shipped = Path(FROZEN_ENV["AIPORTAL_NEWSROOM_FILE"]).read_text(encoding="utf-8")
    newsroom.write_text(shipped.replace('"Europe/Athens"', '"Pacific/Kiritimati"'), encoding="utf-8")
    env = environment(tmp_path, tmp_path / "s.sock") | {"AIPORTAL_NEWSROOM_FILE": str(newsroom)}
    with closing(open_db(tmp_path / "a.db")) as db:
        add_matchup(db, published_at=datetime(2026, 12, 24, 11, 0, tzinfo=UTC))  # the 25th at UTC+14
    client = wsgi.make_app(load_settings(env), CONFIG).test_client()
    assert '<time datetime="2026-12-25">2026-12-25</time>' in client.get("/arena").text


SOURCE = """\
import aiportal


def app(environ, start_response):
    body = aiportal.__file__.encode()
    start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", str(len(body)))])
    return [body]
"""


def test_the_served_process_runs_this_tree_s_source(tmp_path):
    (tmp_path / "source.py").write_text(SOURCE, encoding="utf-8")
    with serve(tmp_path, app="source:app") as server:
        served_from = Path(server.client.get("/").text)
    assert served_from.is_relative_to(Path(__file__).resolve().parents[1] / "src"), served_from
