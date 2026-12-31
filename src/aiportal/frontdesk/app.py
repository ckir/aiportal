"""The front desk's web application: requests wired to the rules and to the store."""

import ipaddress
import logging
import random
import re
import sqlite3
import threading
import traceback
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import (
    Flask,
    abort,
    g,
    has_request_context,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.exceptions import HTTPException
from werkzeug.routing import IntegerConverter

from aiportal import counting
from aiportal.counting import Consent
from aiportal.db import DatabaseError, error_text, open_db_frontdesk
from aiportal.frontdesk import face_store, feed
from aiportal.frontdesk.config import FrontDeskConfig
from aiportal.frontdesk.feed import display_name
from aiportal.frontdesk.identity import FormToken, Signer, new_reader_id, range_digest
from aiportal.frontdesk.interview_store import (
    answers_to,
    interviews_of,
    list_interviews,
    load_interview,
    stored_names,
)
from aiportal.frontdesk.operator import Operator
from aiportal.frontdesk.pages import snapshot, stroke_data, without_controls
from aiportal.frontdesk.portrait_store import picture, public_portraits
from aiportal.frontdesk.rating import Standing, standings
from aiportal.frontdesk.server import printable
from aiportal.frontdesk.store import (
    EntryView,
    MatchupView,
    attempts_by_editor,
    closed_entries_of,
    list_matchups,
    load_matchup,
    open_until,
    reactions_in_open,
    record_reaction,
)
from aiportal.frontdesk.texts import LANGUAGES, language_of, named, text
from aiportal.page_totals import KINDS
from aiportal.roster import Roster

_VOTE_COOKIE = "aiportal_vote"
_OLD_COOKIE = "aiportal_reader"  # one number for a year, of the former releases: only read and removed
_COUNT_COOKIE = "aiportal_count"  # set only by a tick in the box beside the vote
_MOST_DUELS = 16  # in one voting cookie: `Signer.read_votes` refuses a fuller one
_LARGEST_ID = 2**63 - 1  # SQLite's largest integer; a larger one cannot even be asked for
_WINDOW = timedelta(seconds=60)
_RECENT_RESULTS = 10
_KIND_OF = {"profile": "model", "rss": "feed"}  # where a page's kind is not its endpoint's name
_LARGEST_REQUEST = 16 * 1024  # bytes; a vote's form is a few hundred
_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self';"
    " frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
_NOT_FOUND = named("not_found")
_UNAVAILABLE = named("unavailable")
_CLOSED = named("voting_closed")
_FOREIGN = named("foreign_request")
_TOO_MANY = named("too_many")
_OUT_OF_DATE = named("out_of_date")
# Reloading the refused stop form would only send it again.
_STOP_OUT_OF_DATE = named("stop_out_of_date")
_CANNOT_READ = named("cannot_read")
_CANNOT_SAVE = named("cannot_save")
_CANNOT_DO = named("cannot_do")
_WENT_WRONG = named("went_wrong")
_REFUSED = named("refused")
_HTTP_MESSAGES = {
    404: _NOT_FOUND,
    405: named("method_not_allowed"),
    411: named("length_required"),
    413: named("too_large"),
    500: _WENT_WRONG,
}
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"})
_LONGEST_DESCRIPTION = 160  # characters
_LONGEST_ERROR_TEXT = 300  # characters of a database's or a file's own error


class RateLimiter:
    """At most `per_minute` allowed calls for a key in any 60 seconds; kept in memory.

    No more than `max_keys` keys are remembered: a forgotten one starts afresh."""

    def __init__(self, per_minute: int, clock: Callable[[], datetime], max_keys: int = 10_000) -> None:
        self._per_minute = per_minute
        self._clock = clock
        self._max_keys = max_keys
        # Allowed calls only, oldest first. The keys are in the order of their newest one, so the
        # idle and the surplus are all at the front and no call has to look at every key.
        # Ordered, because the first key of a plain dict is found by stepping over all those removed before it.
        self._calls: OrderedDict[str, deque[datetime]] = OrderedDict()
        self._lock = threading.Lock()
        self._last = datetime.min.replace(tzinfo=UTC)  # the last time read from the clock

    def _now(self) -> datetime:
        """The clock's time; the lock is held. After a step back the order of the keys and of their calls says
        nothing, so all are dropped and the limit starts afresh."""
        now = self._clock()
        if now < self._last:
            self._calls.clear()
        self._last = now
        return now

    def _forget(self, horizon: datetime) -> None:
        """Every key whose newest call is older than `horizon`; the lock is held."""
        while self._calls:
            oldest = next(iter(self._calls))
            if self._calls[oldest][-1] >= horizon:
                break
            del self._calls[oldest]

    def forget(self) -> None:
        """Run at every request: a key is an address, and is not kept past its window."""
        with self._lock:
            self._forget(self._now() - _WINDOW)

    def allow(self, key: str) -> bool:
        with self._lock:
            now = self._now()
            horizon = now - _WINDOW
            self._forget(horizon)
            calls = self._calls.get(key, deque())
            while calls and calls[0] < horizon:
                calls.popleft()
            if len(calls) >= self._per_minute:
                return False
            calls.append(now)
            self._calls.pop(key, None)  # put back at the end
            self._calls[key] = calls
            while len(self._calls) > self._max_keys:
                del self._calls[next(iter(self._calls))]
            return True


class _AsciiInteger(IntegerConverter):
    regex = "[0-9]+"  # Werkzeug's own also takes the digits of other scripts


@dataclass(frozen=True)
class _Column:
    heading: str
    link: str | None  # to the author's profile, once the author is shown
    text: str
    share: str | None
    chosen: bool


def _rate_key(address: str) -> str:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    bits = 24
    if isinstance(parsed, ipaddress.IPv6Address):
        # A mapped address is IPv4 to `range_digest`, so it shares that range's limit.
        if parsed.ipv4_mapped is None:
            bits = 64  # one network has all of these: it is one key, and no whole address is kept
        else:
            parsed = parsed.ipv4_mapped
    return str(ipaddress.ip_network((parsed, bits), strict=False).network_address)


def _paragraphs(text: str) -> list[str]:
    return [part for part in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()) if part]


def _short(value: str) -> str:
    """A description on one line, cut at a word."""
    line = " ".join(value.split())
    if len(line) <= _LONGEST_DESCRIPTION:
        return line
    cut = line[:_LONGEST_DESCRIPTION + 1]  # one more: a word may end just at the limit
    return cut.rsplit(" ", 1)[0] if " " in cut else cut[:_LONGEST_DESCRIPTION]


def _t(name: str, /, **values: object) -> str:
    """A text of the catalogue in the language of the address asked for."""
    return text(name, language_of(request.path), **values)


def _other_language() -> str:
    return "en" if language_of(request.path) == "el" else "el"


def _visible(view: MatchupView, now: datetime) -> tuple[bool, bool]:
    """(authors shown, shares shown): the reveal rule."""
    closed = view.closed(now)
    return closed or view.reaction is not None, closed


def _in_order(view: MatchupView, now: datetime, shuffle: Callable[[list[int]], None]) -> list[EntryView]:
    entries = {entry.id: entry for entry in view.entries}
    if view.reaction is not None:
        return [entries[entry_id] for entry_id in view.reaction.order]
    order = list(entries)
    if not view.closed(now):
        shuffle(order)
    return [entries[entry_id] for entry_id in order]


def _names(db: sqlite3.Connection) -> dict[str, str]:
    """The stored names, for models that have left the roster: an interview's goes before a portrait's."""
    return {editor_id: portrait.display_name for editor_id, portrait in public_portraits(db).items()} | stored_names(db)


def _has_profile(db: sqlite3.Connection, editor_id: str, now: datetime, roster: Roster) -> bool:
    """Whether the model's profile answers: the one rule for the page itself and for a link to it."""
    return (roster.get(editor_id) is not None  # first: a roster model needs no read
            or bool(closed_entries_of(db, editor_id, now)) or bool(interviews_of(db, editor_id))
            or editor_id in public_portraits(db))


def _share(votes: int, total: int) -> str:
    if total == 1:
        return _t("share_one", votes=votes, total=total)
    return _t("share_many", votes=votes, total=total)


def _columns(db: sqlite3.Connection, view: MatchupView, entries: list[EntryView], now: datetime, roster: Roster,
             stored: dict[str, str]) -> list[_Column]:
    authors, shares = _visible(view, now)
    total = sum(entry.votes for entry in view.entries)
    chosen = None if view.reaction is None else view.reaction.entry_id
    return [
        _Column(
            heading=display_name(roster, entry.editor_id, stored) if authors else _t("editor", position=position),
            link=url_for("profile", editor_id=entry.editor_id)
            if authors and _has_profile(db, entry.editor_id, now, roster) else None,
            text=entry.text,
            share=_share(entry.votes, total) if shares else None,
            chosen=entry.id == chosen,
        )
        for position, entry in enumerate(entries, 1)
    ]


def _reaction_line(view: MatchupView) -> str | None:
    if view.reaction is None:
        return None
    if view.reaction.kind == "skip":
        return _t("skipped")  # counted or not: a skip is not a vote that was lost
    if not view.reaction.counted:
        return _t("already_voted")
    return _t("vote_counted")


def _time_left(view: MatchupView, now: datetime) -> str:
    minutes = max(0, int((view.voting_closes_at - now).total_seconds() // 60))
    return _t("duration", hours=minutes // 60, minutes=minutes % 60)


def _standings(views: list[MatchupView], now: datetime, config: FrontDeskConfig) -> list[Standing]:
    """From the closed matchups only: an open one moves nothing."""
    results = [{entry.editor_id: entry.votes for entry in view.entries} for view in views if _visible(view, now)[1]]
    return standings(
        results,
        min_votes=config.min_votes_per_matchup,
        min_matchups=config.min_matchups_for_rating,
        prior=config.rating_prior,
    )


def _page(template: str, **values):
    """A page answered 200: it names itself in both languages."""
    addresses = {language: url_for(request.endpoint, language=language, **request.view_args)
                 for language in LANGUAGES}
    page = render_template(template, addresses=addresses, other_address=addresses[_other_language()], **values)
    # What a page shows changes when voting closes.
    return page, {"Cache-Control": "no-store"}


def _message(status: int, message: str, matchup_id: int | None = None, *, to_privacy: bool = False):
    """A refusal or an error. Its switch leads to the other language's front page: nothing of the address
    asked for may stand in it."""
    page = render_template("message.html", message=message, matchup_id=matchup_id, to_privacy=to_privacy,
                           error=True, other_address=url_for("home", language=_other_language()))
    return page, status, {"Cache-Control": "no-store"}


def _asked() -> str:
    """The method and route of this request, for the log: nothing in it is the reader's own text."""
    if not has_request_context():
        return "- -"
    method = request.method if request.method in _METHODS else "OTHER"
    return f"{method} {request.endpoint or '-'}"


def _raised_at(error: BaseException) -> str:
    """The error's type and where it was raised, by file name alone; never its text."""
    frames = traceback.extract_tb(error.__traceback__)
    where = f" (at {Path(frames[-1].filename).name}:{frames[-1].lineno})" if frames else ""
    return type(error).__name__ + where


class _NoTraceback(logging.Filter):
    """Rewrites every line that carries a traceback: Flask writes some of its own, which quote the path,
    and a traceback holds the error's text."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            error = record.exc_info[1]  # None when logged with no error being handled
            record.msg = f"{_asked()}: {'-' if error is None else _raised_at(error)}"
            record.args = ()
            record.exc_info = record.exc_text = None
        return True


_NO_TRACEBACK = _NoTraceback()


def create_app(*, db_file: Path, config: FrontDeskConfig, roster: Roster, secret: str,
               clock: Callable[[], datetime], timezone: ZoneInfo, operator: Operator,
               shuffle: Callable[[list[int]], None] = random.shuffle,
               count_page: Callable[[str], None] | None = None) -> Flask:
    app = Flask(__name__)
    app.url_map.converters["int"] = _AsciiInteger  # before the routes that use it
    app.jinja_env.finalize = without_controls
    app.logger.addFilter(_NO_TRACEBACK)  # every app shares the logger; one instance is added once
    app.config["MAX_CONTENT_LENGTH"] = _LARGEST_REQUEST
    app.config["OPERATOR"] = operator
    app.add_template_filter(_paragraphs, "paragraphs")
    app.add_template_filter(_short, "short")
    app.add_template_global(_t, "t")
    translated: set[str] = set()  # the endpoints that have an address in each language

    def page(rule: str, *, method: str = "GET"):
        """One view at `rule` in English and under /el in Greek."""
        def add(view):
            translated.add(view.__name__)
            for language, prefix in (("en", ""), ("el", "/el")):
                app.add_url_rule(prefix + rule, view.__name__, view, methods=[method],
                                 defaults={"language": language})
            return view
        return add

    @app.url_value_preprocessor
    def drop_language(endpoint: str | None, values: dict | None) -> None:
        if values:
            values.pop("language", None)  # the address itself says it, also where no view is reached

    @app.url_defaults
    def keep_language(endpoint: str, values: dict) -> None:
        if endpoint in translated:
            values.setdefault("language", language_of(request.path))

    @app.context_processor
    def of_every_page() -> dict[str, str]:
        return {"language": language_of(request.path), "site_url": config.site_url}

    def day(moment: datetime) -> str:
        """The day of publication, as the site's zone has it."""
        return moment.astimezone(timezone).date().isoformat()

    app.add_template_filter(day, "day")
    signer = Signer(secret)
    limiter = RateLimiter(config.reactions_per_minute, clock)

    def database() -> sqlite3.Connection:
        g.used_database = True
        if "db" not in g:
            g.db = open_db_frontdesk(db_file)
        return g.db

    def cookie_votes() -> dict[int, str]:
        return signer.read_votes(request.cookies.get(_VOTE_COOKIE))

    def old_number() -> str | None:
        return signer.read_reader(request.cookies.get(_OLD_COOKIE))

    def old_votes(now: datetime) -> dict[int, str]:
        """The old cookie's number, for each open duel in which it reacted."""
        number = old_number()
        return {} if number is None else dict.fromkeys(reactions_in_open(database(), number, now), number)

    def set_cookie(response, name: str, value: str, max_age: int) -> None:
        response.set_cookie(name, value, max_age=max_age, path="/", secure=config.cookie_secure, httponly=True,
                            samesite="Lax")

    def remove_cookie(response, name: str) -> None:
        """Nothing for a browser that did not send it."""
        if name in request.cookies:
            response.delete_cookie(name, path="/", secure=config.cookie_secure, httponly=True, samesite="Lax")

    def keep_votes(response, numbers: dict[int, str], now: datetime) -> None:
        """Puts the numbers of the duels still open into the voting cookie, which ends with the last of them."""
        ends = open_until(database(), numbers, now)
        if not ends:
            remove_cookie(response, _VOTE_COOKIE)
            return
        kept = sorted(ends, key=lambda matchup_id: (ends[matchup_id], matchup_id))[-_MOST_DUELS:]
        # Rounded up, so at least 1 for an open duel: 0 would remove the cookie.
        seconds = -((now - ends[kept[-1]]) // timedelta(seconds=1))
        set_cookie(response, _VOTE_COOKIE, signer.vote_cookie({key: numbers[key] for key in kept}), seconds)

    def cookie_consent(now: datetime) -> Consent | None:
        """What the counting cookie says, before the database is asked."""
        return signer.read_count(request.cookies.get(_COUNT_COOKIE), now)

    def consent(now: datetime) -> Consent | None:
        """The counting cookie's consent, when its number is also stored. Only reads."""
        stated = cookie_consent(now)
        return stated if stated is not None and counting.is_counted(database(), stated, now) else None

    def shown_as_counted(now: datetime) -> bool:
        """A reader whose consent cannot be read is asked again, and can still vote."""
        try:
            return consent(now) is not None
        except (DatabaseError, sqlite3.Error, OSError) as error:
            logging.getLogger("aiportal.frontdesk").warning("could not read a consent: %s", type(error).__name__)
            return False

    def count_reader(response, ticked: bool, now: datetime) -> None:
        """For a form the site has accepted: notes today for a counted reader, else counts one who ticked."""
        try:
            stated = cookie_consent(now)
            if stated is not None and counting.act(database(), stated, now):
                return  # a tick changes neither the number nor its end
            if not ticked:
                return
            agreed = counting.agree(database(), now)
            left = datetime.combine(agreed.end_day, time.min, UTC) - now
            set_cookie(response, _COUNT_COOKIE, signer.count_cookie(agreed), left // timedelta(seconds=1))
        except (DatabaseError, sqlite3.Error, OSError) as error:  # the vote is saved and stands
            logging.getLogger("aiportal.frontdesk").warning("could not count a reader: %s", type(error).__name__)

    def _address() -> str:
        """The reader's address, or "" when there is no usable one."""
        if not config.client_address_header:
            return request.remote_addr or ""
        # The named header or nothing: any other source could be the reader's own choice.
        value = request.headers.get(config.client_address_header, "")
        # ip_address takes anything after "%", even a comma and a second value, as part of one address.
        if "%" in value:
            return ""
        try:
            ipaddress.ip_address(value)
        except ValueError:
            return ""
        return value

    @app.teardown_request
    def close_database(error: BaseException | None) -> None:
        if "db" in g:
            g.pop("db").close()

    @app.before_request  # the first of them: a request refused by a later one drops the old keys too
    def forget_addresses() -> None:
        limiter.forget()

    @app.before_request
    def require_length() -> None:
        # A body of unstated length is cut at MAX_CONTENT_LENGTH, not refused, and what is left
        # of it can still be a whole vote.
        if request.method == "POST" and request.content_length is None:
            abort(411)

    @app.before_request
    def greek_without_slash():
        # Werkzeug's own redirect is absolute, with the scheme the proxy used: one more step for the reader.
        if request.path == "/el" and request.method in ("GET", "HEAD"):
            return redirect(url_for("home", language="el"), 308)
        return None

    @app.after_request
    def add_headers(response):
        response.headers.update(_HEADERS)
        return response

    @app.after_request
    def count_answered_page(response):
        # Not HEAD, which runs the same view and is answered 200 too.
        if count_page is not None and request.method == "GET" and response.status_code == 200:
            kind = _KIND_OF.get(request.endpoint, request.endpoint)
            if kind in KINDS:
                try:
                    count_page(kind)
                except Exception as error:  # noqa: BLE001 - the page is made: counting must not lose it
                    logging.getLogger("aiportal.frontdesk").warning("could not count a page: %s", type(error).__name__)
        return response

    @app.after_request
    def change_old_cookie(response):
        # HTML only: a browser asks for pictures and the feed by itself.
        if (_OLD_COOKIE not in request.cookies or request.method != "GET" or response.status_code != 200
                or response.mimetype != "text/html"):
            return response
        try:
            now = clock()
            votes = cookie_votes()
            moved = old_votes(now)
            if moved.keys() - votes.keys():
                keep_votes(response, moved | votes, now)
        except (DatabaseError, sqlite3.Error, OSError) as error:  # no error handler covers this function
            # The page is made. The old cookie stays, for the next page to try again.
            logging.getLogger("aiportal.frontdesk").warning("could not change a cookie: %s", type(error).__name__)
            return response
        remove_cookie(response, _OLD_COOKIE)
        return response

    def posted_matchup() -> int | None:
        """The matchup a refused vote links back to."""
        return (request.view_args or {}).get("matchup_id") if request.method == "POST" else None

    @app.errorhandler(HTTPException)
    def http_error(error):
        name = _HTTP_MESSAGES.get(error.code)
        if name is not None:
            said = _t(name)
        elif language_of(request.path) == "en":  # Werkzeug's own name of the status is English only
            said = error.name
        else:
            said = _t(_REFUSED) if error.code < 500 else _t(_CANNOT_DO)
        page, status, headers = _message(error.code, said, posted_matchup())
        # The error's own headers, such as the methods a 405 allows.
        headers.update((name, value) for name, value in error.get_headers() if name != "Content-Type")
        return page, status, headers

    @app.errorhandler(Exception)
    def failed(error):
        # Nobody expected this one, so its text may quote what the reader sent.
        app.logger.error("%s: %s", _asked(), _raised_at(error))
        return _message(500, _t(_WENT_WRONG), posted_matchup())

    @app.errorhandler(DatabaseError)
    @app.errorhandler(sqlite3.Error)
    def database_failed(error):
        # The database or the system wrote this text, not the reader.
        text = printable(error_text(error))[:_LONGEST_ERROR_TEXT]
        app.logger.error("%s: %s: %s", _asked(), type(error).__name__, text)
        if request.endpoint == "stop_counting":
            message = _CANNOT_DO  # no vote was sent
        else:
            message = _CANNOT_SAVE if request.method == "POST" else _CANNOT_READ
        return _message(503, _t(message), posted_matchup())

    @app.errorhandler(OSError)
    def file_system_failed(error):
        # The database's file can fail as a file (an unsearchable directory); other files are not it.
        return database_failed(error) if g.get("used_database") else failed(error)

    @page("/")
    def home():
        now = clock()
        views = list_matchups(database())
        closed = [view for view in views if _visible(view, now)[1]]
        closed.sort(key=lambda view: view.voting_closes_at, reverse=True)
        latest = next(iter(list_interviews(database(), 1)), None)
        stored = _names(database())
        return _page(
            "home.html",
            published=bool(views) or latest is not None,
            latest=latest,
            open_matchups=[(view, _time_left(view, now)) for view in views if not _visible(view, now)[1]],
            recent=[
                (view, [display_name(roster, entry.editor_id, stored) for entry in view.entries])
                for view in closed[:_RECENT_RESULTS]
            ],
        )

    @page("/arena")
    def arena():
        now = clock()
        views = list_matchups(database())
        return _page("arena.html", matchups=[(view, _visible(view, now)[1]) for view in views])

    @page("/models")
    def models():
        now = clock()
        table = _standings(list_matchups(database()), now, config)
        stored = _names(database())
        rows = [(standing, display_name(roster, standing.editor_id, stored)) for standing in table]
        return _page("models.html", rows=rows, portraits=public_portraits(database()))

    @page("/models/<editor_id>")
    def profile(editor_id: str):
        now = clock()
        views = list_matchups(database())
        if not _has_profile(database(), editor_id, now, roster):
            abort(404)
        editor = roster.get(editor_id)
        lines = interviews_of(database(), editor_id)
        newest = lines[0] if lines else None
        portrait = public_portraits(database()).get(editor_id)
        standing = next(
            (standing for standing in _standings(views, now, config) if standing.editor_id == editor_id),
            Standing(editor_id, None, 0, 0, 0, 0),
        )
        return _page(
            "model.html",
            name=display_name(roster, editor_id, _names(database())),
            editor=editor or newest or portrait,  # all three carry a maker and a family
            portrait=portrait,
            interviews=lines,
            standing=standing,
            reliability=attempts_by_editor(database(), now).get(editor_id),
            entries=closed_entries_of(database(), editor_id, now),
        )

    @page("/about")
    def about():
        return _page(f"about_{language_of(request.path)}.html", config=config)

    @page("/privacy")
    def privacy():
        # Not `shown_as_counted`: a reader whose consent cannot be read must not be told that there is none.
        counted, unknown = None, False
        try:
            counted = consent(clock())
        except (DatabaseError, sqlite3.Error, OSError) as error:  # the notice is read all the same
            logging.getLogger("aiportal.frontdesk").warning("could not read a consent: %s", type(error).__name__)
            unknown = True
        return _page(f"privacy_{language_of(request.path)}.html", operator=operator, unknown=unknown,
                     stop_value=None if counted is None else signer.stop_value(counted.number))

    @page("/privacy/stop", method="POST")
    def stop_counting():
        origin = request.headers.get("Origin")
        if origin is not None and origin != config.site_url:
            return _message(403, _t(_FOREIGN))
        # Who has no usable address may stop all the same: those share one limit.
        if not limiter.allow(_rate_key(_address())):
            return _message(429, _t(_TOO_MANY))
        stated = cookie_consent(clock())
        if stated is None or not signer.is_stop_value(request.form.get("value"), stated.number):
            return _message(400, _t(_STOP_OUT_OF_DATE), to_privacy=True)
        counting.stop(database(), stated.number)
        response = redirect(url_for("privacy"), 303)
        remove_cookie(response, _COUNT_COOKIE)
        return response

    @page("/interviews")
    def interviews():
        return _page("interviews.html", lines=list_interviews(database()))

    @page("/interviews/<int:interview_id>")
    def interview(interview_id: int):
        if interview_id > _LARGEST_ID:
            abort(404)
        view = load_interview(database(), interview_id)
        if view is None:
            abort(404)
        return _page("interview.html", view=view, portrait=public_portraits(database()).get(view.line.editor_id))

    def picture_answer(data: bytes | None):
        if data is None:
            abort(404)
        # Never kept, as with the portraits: a painting must be gone at the next request.
        return data, {"Content-Type": "image/webp", "Cache-Control": "no-store"}

    def strokes_answer(stored: dict | None, editor_id: str, position: int | None = None):
        """Inside the snapshot in which `stored` was read."""
        sent = None if stored is None else stroke_data(
            database(), stored, editor_id=editor_id, words=_t, address=url_for,
            language=language_of(request.path), position=position)
        if sent is None:
            abort(404)
        return sent, {"Content-Type": "application/json", "Cache-Control": "no-store"}

    @app.get("/portraits/<int:portrait_id>", defaults={"small": False})
    @app.get("/portraits/<int:portrait_id>/small", defaults={"small": True})
    def portrait(portrait_id: int, small: bool):
        data = None if portrait_id > _LARGEST_ID else picture(database(), portrait_id, small=small)
        if data is None:
            abort(404)
        # Never kept: a withdrawn portrait must be gone at the next request.
        return data, {"Content-Type": "image/jpeg", "Cache-Control": "no-store"}

    @app.get("/paintings/<editor_id>/<any(en, el):shown>/<any(small, middle, large, near):size>.webp")
    def face_picture(editor_id: str, shown: str, size: str):
        return picture_answer(face_store.face_picture(database(), editor_id, shown, size, clock()))

    @page("/paintings/<editor_id>/<any(en, el):shown>/strokes.json")
    def face_strokes(editor_id: str, shown: str):
        with snapshot(database()):
            stored = face_store.face_strokes(database(), editor_id, shown, clock())
            return strokes_answer(stored, editor_id)

    def own_answer(matchup_id: int, position: int, now: datetime) -> EntryView:
        """The answer at this position in the order this reader voted in. Everyone else, and every other position
        and duel, gets the one 404 of a duel that does not exist: no refusal may tell anything."""
        number = cookie_votes().get(matchup_id) or old_number()
        view = None if matchup_id > _LARGEST_ID else load_matchup(database(), matchup_id, number, now)
        # A closed duel's view has no reaction.
        if view is None or view.reaction is None or not 1 <= position <= len(view.reaction.order):
            abort(404)
        return _in_order(view, now, shuffle)[position - 1]

    @app.get("/matchup/<int:matchup_id>/answers/<int:position>/<any(en, el):shown>.webp")
    def answer_picture(matchup_id: int, position: int, shown: str):
        now = clock()
        entry = own_answer(matchup_id, position, now)
        return picture_answer(face_store.answer_picture(database(), entry.id, shown, now))

    @page("/matchup/<int:matchup_id>/answers/<int:position>/<any(en, el):shown>.json")
    def answer_strokes(matchup_id: int, position: int, shown: str):
        now = clock()
        with snapshot(database()):
            entry = own_answer(matchup_id, position, now)
            stored = face_store.answer_strokes(database(), entry.id, shown, now)
            return strokes_answer(stored, entry.editor_id, position)

    @page("/questions/<question_id>")
    def question(question_id: str):
        answers = answers_to(database(), question_id)
        if not answers:
            abort(404)
        newest = answers[0]
        wording = (newest.question, newest.question_el)
        return _page(
            "question.html",
            newest=newest,
            answers=[(answer, (answer.question, answer.question_el) != wording) for answer in answers],
        )

    @page("/feed.xml")
    def rss():
        now = clock()
        document = feed.build(list_matchups(database()), config=config, roster=roster, now=now,
                              stored=_names(database()),
                              interviews=list_interviews(database(), feed.INTERVIEWS))
        headers = {"Content-Type": "application/rss+xml; charset=utf-8", "Cache-Control": "no-store"}
        return document, headers

    @page("/matchup/<int:matchup_id>")
    def matchup(matchup_id: int):
        if matchup_id > _LARGEST_ID:
            abort(404)
        now = clock()
        number = cookie_votes().get(matchup_id)
        view = load_matchup(database(), matchup_id, number or old_number(), now)
        if view is None:
            abort(404)
        entries = _in_order(view, now, shuffle)
        open_to_reader = not view.closed(now) and view.reaction is None
        token = None
        if open_to_reader:
            digest = range_digest(_address(), view.range_salt, view.range_v4_bits)
            if digest is not None:
                order = tuple(entry.id for entry in entries)
                # Never the old cookie's number: a new vote gets one of its own.
                token = signer.form_token(FormToken(view.id, order, digest, number or new_reader_id()), now)
        return _page(
            "matchup.html",
            view=view,
            date=day(view.published_at),
            columns=_columns(database(), view, entries, now, roster, _names(database())),
            token=token,
            counted=token is not None and shown_as_counted(now),
            time_left=_time_left(view, now) if open_to_reader else None,
            unavailable=_t(_UNAVAILABLE) if open_to_reader and token is None else None,
            reaction_line=_reaction_line(view),
            too_few=_visible(view, now)[1]
            and sum(entry.votes for entry in view.entries) < config.min_votes_per_matchup,
        )

    @page("/matchup/<int:matchup_id>/react", method="POST")
    def react(matchup_id: int):
        def refuse(status: int, message: str):
            return _message(status, _t(message), matchup_id)

        # Enter on the box sends the form by its first button, which is this one: the page stays as it is.
        if request.form.get("choice") == "stay":
            return "", 204

        origin = request.headers.get("Origin")
        if origin is not None and origin != config.site_url:
            return refuse(403, _FOREIGN)
        address = _address()
        if not address:  # before the limiter: these requests would all share one bucket
            return refuse(403, _UNAVAILABLE)
        if not limiter.allow(_rate_key(address)):
            return refuse(429, _TOO_MANY)
        now = clock()
        view = None if matchup_id > _LARGEST_ID else load_matchup(database(), matchup_id, None, now)
        if view is None:
            return refuse(404, _NOT_FOUND)
        if view.closed(now):  # before the digest: an erased duel has no salt
            return refuse(409, _CLOSED)
        digest = range_digest(address, view.range_salt, view.range_v4_bits)
        if digest is None:
            return refuse(403, _UNAVAILABLE)
        max_age = timedelta(hours=config.form_token_hours)
        entry_ids = [entry.id for entry in view.entries]
        token = signer.read_form_token(request.form.get("token"), now, max_age, entry_ids)
        if token is None or token.matchup_id != view.id or token.digest != digest:
            return refuse(400, _OUT_OF_DATE)
        # Looked up as text: only the exact positions the page offers are accepted.
        choices = {str(position): entry_id for position, entry_id in enumerate(token.order, 1)}
        choices["skip"] = None
        choice = request.form.get("choice")
        if choice not in choices:
            return refuse(400, _OUT_OF_DATE)
        votes = cookie_votes()
        reader = votes.get(view.id) or old_number() or token.reader
        # The answer is made before the vote is saved: were its cookies to fail after that, the reader would be told
        # that nothing was saved, and could vote again under another number.
        response = redirect(url_for("matchup", matchup_id=view.id), 303)
        keep_votes(response, old_votes(now) | votes | {view.id: reader}, now)
        remove_cookie(response, _OLD_COOKIE)
        outcome = record_reaction(
            database(),
            matchup_id=view.id,
            reader_id=reader,
            kind="skip" if choice == "skip" else "vote",
            entry_id=choices[choice],
            range_digest=digest,
            entry_order=token.order,
            now=now,
        )
        if outcome == "closed":
            return refuse(409, _CLOSED)
        if outcome == "unknown":
            return refuse(404, _NOT_FOUND)
        count_reader(response, request.form.get("count") == "yes", now)  # only now is the form accepted
        return response

    return app
