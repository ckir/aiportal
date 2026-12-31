import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from conftest import FROZEN_ENV
from frontdesk_app import OPERATOR
from frontdesk_data import T0, add_interview, add_matchup
from test_frontdesk_matchup import CONFIG, SECRET, form

from aiportal.db import open_db
from aiportal.frontdesk import wsgi
from aiportal.frontdesk.app import create_app
from aiportal.page_totals import KINDS, PageTotals, read_totals
from aiportal.settings import load_settings

DAY = "2026-12-25"
ASIDE = "page-totals.json.unreadable-20261225T183000Z"


class Clock:
    def __init__(self, now=datetime(2026, 12, 25, 18, 30, tzinfo=UTC)):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "page-totals.json"


def names(path):
    return sorted(entry.name for entry in path.parent.iterdir() if entry.name.startswith("page-totals"))


@pytest.mark.parametrize("zone", [UTC, timezone(timedelta(hours=2))])
def test_counts_by_utc_day_and_kind(path, zone):
    clock = Clock(datetime(2026, 12, 24, 23, 59, 59, tzinfo=UTC).astimezone(zone))
    totals = PageTotals(path, clock)
    totals.count("home")
    totals.count("matchup")
    totals.count("home")
    clock.advance(1)
    totals.count("home")
    assert totals.snapshot() == {"2026-12-24": {"home": 2, "matchup": 1}, DAY: {"home": 1}}


def test_it_adds_to_the_file_it_finds(path):
    path.write_text(json.dumps({"2026-12-24": {"feed": 7}, DAY: {"home": 3}}), encoding="utf-8")
    totals = PageTotals(path, Clock())
    totals.count("home")
    totals.flush()
    assert read_totals(path) == {"2026-12-24": {"feed": 7}, DAY: {"home": 4}}


def test_writes_are_an_interval_apart(path):
    clock = Clock()
    totals = PageTotals(path, clock)
    clock.advance(59)
    totals.count("home")
    assert not path.exists()
    clock.advance(1)
    totals.count("home")
    assert read_totals(path) == {DAY: {"home": 2}}


def test_flush_writes_only_what_is_new(path):
    totals = PageTotals(path, Clock())
    totals.count("home")
    totals.flush()
    first = path.stat().st_ino
    totals.flush()
    assert path.stat().st_ino == first


@pytest.mark.parametrize("text", [
    "[",
    "[]",
    '{"2026-13-01": {}}',
    '{"20261225": {}}',
    '{"2026-W52-5": {}}',
    '{"2026-12-25": []}',
    '{"2026-12-25": {"nope": 1}}',
    '{"2026-12-25": {"home": -1}}',
    '{"2026-12-25": {"home": true}}',
    '{"2026-12-25": {"home": 1.5}}',
])
def test_a_file_of_the_wrong_shape_is_moved_aside(path, text, caplog):
    path.write_text(text, encoding="utf-8")
    totals = PageTotals(path, Clock())
    assert [record.getMessage() for record in caplog.records] == [f"{path}: TotalsError"]
    assert names(path) == [ASIDE] and path.with_name(ASIDE).read_bytes() == text.encode()
    assert totals.snapshot() == {}
    totals.count("home")
    totals.flush()
    assert read_totals(path) == {DAY: {"home": 1}}
    assert path.with_name(ASIDE).read_bytes() == text.encode()


def test_a_file_that_cannot_be_opened_is_left_alone(path, caplog):
    text = b'{"2026-12-24": {"home": 9}}'
    path.write_bytes(text)
    path.chmod(0)
    before = names(path)
    totals = PageTotals(path, Clock())
    assert [record.getMessage() for record in caplog.records] == [f"{path}: PermissionError"]
    totals.count("home")
    assert totals.snapshot() == {DAY: {"home": 1}}
    totals.flush()
    assert names(path) == before
    path.chmod(0o600)
    assert path.read_bytes() == text


@pytest.mark.parametrize("why", ["the rename is refused", "the name is taken"])
def test_a_bad_file_that_cannot_be_moved_is_left_alone(path, monkeypatch, caplog, why):
    path.write_bytes(b"[")
    if why == "the name is taken":
        path.with_name(ASIDE).write_bytes(b"kept before")
    else:
        def rename(source, target):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(Path, "rename", rename)

    def contents():
        return {name: path.with_name(name).read_bytes() for name in names(path)}

    before = contents()
    totals = PageTotals(path, Clock())
    error = "FileExistsError" if why == "the name is taken" else "PermissionError"
    assert [record.getMessage() for record in caplog.records] == [f"{path}: {error}"]
    totals.count("home")
    assert totals.snapshot() == {DAY: {"home": 1}}
    totals.flush()
    assert contents() == before


class YieldingKind(str):
    """A kind that hands over to another thread each time it is looked up: between reading a count and
    storing the next one, where the switch interval or a yield in the clock only sometimes does."""

    def __hash__(self):
        time.sleep(0)
        return super().__hash__()


def test_counts_from_several_threads_add_up(path):
    totals = PageTotals(path, Clock())
    home = YieldingKind("home")

    def count():
        for _ in range(500):
            totals.count(home)

    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        with ThreadPoolExecutor(4) as pool:
            for counter in [pool.submit(count) for _ in range(4)]:
                counter.result()
    finally:
        sys.setswitchinterval(interval)
    assert totals.snapshot() == {DAY: {"home": 2000}}


def test_a_failed_write_is_tried_again(path, monkeypatch, caplog):
    real, failures = os.replace, [OSError(28, "No space left on device")]

    def replace(source, target):
        if failures:
            raise failures.pop()
        real(source, target)

    monkeypatch.setattr(os, "replace", replace)
    clock = Clock()
    totals = PageTotals(path, clock)
    clock.advance(60)
    totals.count("home")
    assert names(path) == []
    [record] = caplog.records
    assert record.name == "aiportal.frontdesk" and record.levelname == "WARNING" and record.exc_info is None
    assert record.getMessage() == f"{path}: OSError"
    clock.advance(59)
    totals.count("home")
    assert names(path) == []
    clock.advance(1)
    totals.count("home")
    assert read_totals(path) == {DAY: {"home": 3}}


def test_a_reader_never_sees_half_a_file(path):
    totals = PageTotals(path, Clock(), interval=timedelta(0))

    def count():
        for _ in range(2000):
            totals.count("home")

    with ThreadPoolExecutor(1) as pool:
        writer = pool.submit(count)
        for _ in range(500):
            read_totals(path)
        writer.result()
    assert read_totals(path) == {DAY: {"home": 2000}}


@pytest.mark.parametrize("umask", [0o007, 0o077])
def test_the_file_is_mode_640(path, umask):
    old = os.umask(umask)
    try:
        totals = PageTotals(path, Clock())
        totals.count("home")
        totals.flush()
    finally:
        os.umask(old)
    assert path.stat().st_mode & 0o777 == 0o640


def application(tmp_path, roster, count_page):
    with closing(open_db(tmp_path / "a.db")) as db:
        add_matchup(db)
        add_interview(db)
    return create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET,
                      clock=Clock(T0 + timedelta(hours=1)), timezone=ZoneInfo("Europe/Athens"),
                      operator=OPERATOR, count_page=count_page)


def test_only_whole_pages_are_counted(tmp_path, roster):
    seen = []
    client = application(tmp_path, roster, seen.append).test_client()
    addresses = ["/", "/arena", "/matchup/1", "/interviews", "/interviews/1", "/questions/q01", "/models",
                 "/models/alpha-1", "/about", "/feed.xml"]
    pages = [client.get(address) for address in addresses]
    assert [page.status_code for page in pages] == [200] * 10
    assert tuple(seen) == KINDS

    seen.clear()
    assert client.head("/").status_code == 200
    assert client.get("/matchup/999").status_code == 404
    assert client.get("/nowhere").status_code == 404
    token, _ = form(pages[2])
    vote = {"token": token, "choice": "1"}
    assert client.post("/matchup/1/react", data=vote, headers={"Origin": "https://elsewhere"}).status_code == 403
    assert client.post("/matchup/1/react", data=vote).status_code == 303
    assert client.get(f"{client.application.static_url_path}/site.css").status_code == 200
    assert client.get("/privacy").status_code == 200  # no kind of the totals: the former program may read them again
    assert seen == []


def test_the_frontdesk_command_counts_nothing(tmp_path, monkeypatch):
    with closing(open_db(tmp_path / "a.db")) as db:
        add_matchup(db)
    settings = load_settings({**FROZEN_ENV, "AIPORTAL_DB_FILE": str(tmp_path / "a.db"),
                              "AIPORTAL_DATA_DIR": str(tmp_path / "data"),
                              "AIPORTAL_COOKIE_SECRET_FILE": str(tmp_path / "cookie.secret")})
    clock = Clock()
    # A counter writes only when an interval has passed, so without this no file would show either way.
    monkeypatch.setattr(wsgi, "_now", clock)
    client = wsgi.make_app(settings, CONFIG).test_client()
    for _ in range(2):
        clock.advance(3600)
        assert client.get("/about").status_code == 200
    assert list(tmp_path.glob("page-totals*")) == []


def test_a_failure_to_count_does_not_fail_the_page(tmp_path, roster, caplog):
    def count_page(kind):
        raise RuntimeError("private text")

    client = application(tmp_path, roster, count_page).test_client()
    assert client.get("/about").status_code == 200
    [record] = caplog.records
    assert record.name == "aiportal.frontdesk" and record.exc_info is None
    assert "RuntimeError" in record.getMessage() and "private text" not in record.getMessage()
