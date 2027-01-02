"""The `aiportal` command."""

import argparse
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aiportal import backup, paintings, wording
from aiportal.db import (
    SCHEMA_VERSION,
    DatabaseError,
    error_text,
    open_db,
    open_db_frontdesk,
    open_db_readonly,
    to_db,
)
from aiportal.erasure import Due, erase, overdue
from aiportal.gateway import GatewayClient, GatewayUnreachable
from aiportal.interview import _eligible, _longest_ago, current_group, owing, week_of
from aiportal.interview_admin import (
    list_interviews,
    list_suggestions,
    mark_suggestions_done,
    printable,
    restore,
    show_interview,
    withdraw,
)
from aiportal.interview_config import InterviewConfig, load_interview_config
from aiportal.newsroom import Newsroom, run_once
from aiportal.newsroom_config import (
    ConfigError,
    NewsroomConfig,
    load_newsroom_config,
    load_prompts,
)
from aiportal.page_totals import KINDS, Totals, TotalsError, read_totals, totals_file
from aiportal.painting_admin import export
from aiportal.painting_admin import status_lines as painting_status_lines
from aiportal.poll import authorship_or_none, poll_once, poll_report
from aiportal.portal_config import PortalConfig, Translator, load_portal_config
from aiportal.portrait_admin import (
    ListingConfig,
    list_portraits,
    one_line,
    status_lines,
)
from aiportal.portrait_admin import restore as restore_portrait
from aiportal.portrait_admin import withdraw as withdraw_portrait
from aiportal.portrait_config import (
    Painter,
    PortraitConfig,
    backup_of,
    load_portrait_config,
)
from aiportal.portraits import (
    Failed,
    Made,
    Unreached,
    pictures_work,
    remake,
    repaint,
    words_to_paint,
)
from aiportal.readers import agreed, by_day, by_language, votes_by_language
from aiportal.roster import Roster, RosterError, load_roster
from aiportal.settings import Settings, SettingsError, load_settings, read_gateway_key
from aiportal.space import SpaceClient, wait_until_awake
from aiportal.translation_admin import (
    list_translations,
    show_translation,
    translation_sheet,
)
from aiportal.translation_admin import restore as restore_translation
from aiportal.translation_admin import status_lines as translation_status_lines
from aiportal.translation_admin import withdraw as withdraw_translation
from aiportal.translations import (
    Piece,
    TranslationFailed,
    TranslationMade,
    TranslationUnreached,
    import_translation,
    piece_of,
    public_translation,
    remake_translation,
    shown,
)

# A file with a translation is read no further than this.
_TRANSLATION_FILE_BYTES = 1_000_000

# The database of the settings last loaded: SQLite's errors do not say which file they are about.
_database: Path | None = None


def _settings() -> Settings:
    global _database
    settings = load_settings()
    _database = settings.db_file
    return settings


def make_client(settings: Settings) -> GatewayClient:
    return GatewayClient(
        settings.gateway_url,
        read_gateway_key(settings.gateway_key_file),
        call_log=settings.data_dir / "calls.jsonl",
    )


def _space_token(settings: Settings) -> str:
    return read_gateway_key(settings.space_token_file, kind="Hugging Face token file")


def make_space_client(settings: Settings, space: str) -> SpaceClient:
    """The client of a painter's Space; SettingsError when the token file cannot be used."""
    return SpaceClient(space, _space_token(settings), call_log=settings.data_dir / "calls.jsonl")


def _now() -> datetime:
    return datetime.now(UTC)


def _models(settings: Settings, roster: Roster) -> int:
    with make_client(settings) as client:
        models = client.list_models()
    print(f"entries={len(models)}")
    print(f"ready={sum(model.is_ready for model in models)}")
    print(f"on-duty={', '.join(editor.id for editor in roster.on_duty(models)) or 'none'}")
    return 0


def _probe(settings: Settings, roster: Roster, model_id: str) -> int:
    editor = roster.get(model_id)
    if editor is None:
        print(f"{model_id} is not on the roster {settings.roster_file}", file=sys.stderr)
        return 1
    with make_client(settings) as client:
        try:
            attempt = client.complete(
                model_id,
                [{"role": "user", "content": "Reply with the single word: ready"}],
                purpose="probe",
                max_tokens=512,
                timeout_s=60,
            )
        except OSError as error:  # only the call log touches the file system here
            path = error.filename or settings.data_dir / "calls.jsonl"
            print(f"cannot write the call log at {path}: {error.strerror}", file=sys.stderr)
            return 1
    authorship = authorship_or_none(editor, attempt)
    items = {
        "outcome": attempt.outcome,
        "status": attempt.status_code,
        "routed-via": attempt.routed_via_raw,
        "fallback-trail": attempt.fallback_trail,
        "retry-at": attempt.retry_at.isoformat() if attempt.retry_at else None,
        "duration": f"{attempt.duration_s:.2f}s",
        "authorship": None if authorship is None else "ok" if authorship else "fail",
    }
    for name, value in items.items():
        print(f"{name}={'none' if value is None else value}")
    return 0


def _gateway_version() -> str | None:
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", "freellmapi-desktop"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return (result.stdout.strip() or None) if result.returncode == 0 else None


def _cannot_use(error: OSError, fallback: Path) -> int:
    print(f"cannot use {error.filename or fallback}: {error.strerror}", file=sys.stderr)
    return 1


def _poll_once() -> int:
    value = os.environ.get("AIPORTAL_POLL_UNTIL")
    until = None
    if value is not None:
        try:
            until = datetime.fromisoformat(value)
        except ValueError:
            pass
        if until is None or until.utcoffset() is None:
            print(
                "AIPORTAL_POLL_UNTIL must be a date-time with an offset, such as 2026-12-30T12:00:00+00:00",
                file=sys.stderr,
            )
            return 1
    # An expired timer keeps firing: leave before the key file or the data directory is touched.
    if until is not None and datetime.now(UTC) >= until:
        print("poll expired: nothing done")
        return 0
    settings = _settings()
    roster = load_roster(settings.roster_file)
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with (settings.data_dir / "poll.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("another tick holds the lock: nothing done")
                return 0
            with make_client(settings) as client:
                line = poll_once(
                    client,
                    roster,
                    state_path=settings.data_dir / "poll-state.json",
                    out_path=settings.data_dir / "availability.jsonl",
                    now=datetime.now(UTC),
                    until=until,
                    gateway_version=_gateway_version(),
                )
    except OSError as error:
        return _cannot_use(error, settings.data_dir)
    if "skipped" in line:
        print("poll expired: nothing done")
    else:
        print(f"gateway={line['gateway']} probed={line['probed'] or 'none'} outcome={line['outcome'] or 'none'}")
    return 0


def _poll_report() -> int:
    settings = _settings()
    roster = load_roster(settings.roster_file)
    out_path = settings.data_dir / "availability.jsonl"
    try:
        print(poll_report(out_path, roster))
    except OSError as error:
        return _cannot_use(error, out_path)
    return 0


@contextmanager
def _newsroom_lock(data_dir: Path) -> Iterator[bool]:
    """The lock a firing of the newsroom holds. False, without waiting, when another process has it."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with (data_dir / "newsroom.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def _load_interview(settings: Settings) -> tuple[InterviewConfig | None, ConfigError | None]:
    """The interview settings, or why they cannot be used: that must not stop the daily matchup."""
    try:
        return load_interview_config(settings.interview_file), None
    except ConfigError as error:
        return None, error


def _load_portraits(settings: Settings) -> tuple[PortraitConfig | None, ConfigError | None]:
    """The portrait settings, or why they cannot be used: that stops the portraits only."""
    try:
        return load_portrait_config(settings.portrait_file), None
    except ConfigError as error:
        return None, error


def _load_portal(settings: Settings, roster: Roster) -> tuple[PortalConfig | None, ConfigError | None]:
    """The settings of the translations and paintings, or why they cannot be used: that stops these two only."""
    try:
        return load_portal_config(settings.portal_file, roster), None
    except ConfigError as error:
        return None, error


def _erase_due(settings: Settings) -> Due:
    # As the front desk opens it: erasing never creates or upgrades a database. No lock: it is one short transaction.
    with closing(open_db_frontdesk(settings.db_file)) as db:
        return erase(db, _now())


def _newsroom_run() -> int:
    settings = _settings()
    try:
        # First, so that no fault in the files read below, the gateway's key or the gateway delays it.
        # An empty file is passed over like a missing one: this firing creates the database.
        if settings.db_file.stat().st_size:
            _erase_due(settings)
    except FileNotFoundError:
        pass
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    roster = load_roster(settings.roster_file)
    config = load_newsroom_config(settings.newsroom_file, roster)
    prompts = load_prompts(settings.prompts_file)
    interview, interview_error = _load_interview(settings)
    if interview_error is not None:
        print(interview_error, file=sys.stderr)
    portraits, portraits_error = _load_portraits(settings)
    if portraits_error is not None:
        print(portraits_error, file=sys.stderr)
    portal, portal_error = _load_portal(settings, roster)
    if portal_error is not None:
        print(portal_error, file=sys.stderr)
    try:
        with _newsroom_lock(settings.data_dir) as locked:
            if not locked:
                print("another run holds the lock: nothing done")
                return 0
            with closing(open_db(settings.db_file)) as db, make_client(settings) as client:
                newsroom = Newsroom(
                    db,
                    client,
                    roster,
                    prompts,
                    config,
                    clock=_now,
                    interview=interview,
                    portraits=portraits,
                    portal=portal,
                    open_space=lambda space: make_space_client(settings, space),
                )
                result = run_once(newsroom)
    except OSError as error:
        return _cannot_use(error, settings.data_dir)
    print(" ".join(f"{name}={'none' if value is None else value}" for name, value in result.items()))
    return 0


def _db_upgrade() -> int:
    settings = _settings()
    try:
        # `open_db` would create it: after a wrong path that is an empty database nobody asked for.
        settings.db_file.stat()
    except FileNotFoundError:
        print(f"there is no database at {settings.db_file}; the newsroom's first run creates it", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    try:
        # A run of older code that is still going would write rows without what the new version needs.
        with _newsroom_lock(settings.data_dir) as locked:
            if not locked:
                print("a newsroom run is in progress; try again when it has finished", file=sys.stderr)
                return 1
            open_db(settings.db_file, upgrade=True).close()
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    print(f"database {settings.db_file} is at schema version {SCHEMA_VERSION}")
    return 0


def _wording_update() -> int:
    """No lock: it is one short transaction."""
    settings = _settings()
    prompts = load_prompts(settings.prompts_file)
    interview = load_interview_config(settings.interview_file)
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    with closing(open_db_frontdesk(settings.db_file)) as db:
        lines = wording.update(db, prompts, interview)
    print("\n".join(lines))
    return 0


def _db_backup() -> int:
    settings = _settings()
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        # The path, because this runs from a timer, where a wrong one must be seen.
        print(f"there is no database at {settings.db_file}: nothing to back up", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    try:
        path = backup.run(settings.db_file, settings.backup_dir, _now())
    except OSError as error:
        return _cannot_use(error, settings.backup_dir)
    print(f"backed up to {path}")
    return 0


def _erase_expired() -> int:
    settings = _settings()
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
        due = _erase_due(settings)
    except FileNotFoundError:
        print(f"there is no database at {settings.db_file}: nothing to erase", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    print(f"erased the numbers of {_number_of(due.duels, 'closed matchup')}"
          f" and {_number_of(due.readers, 'counting number')}")
    return 0


def _frontdesk() -> int:
    # Here, not at the top: the other commands must run where Flask is not installed.
    from aiportal.frontdesk.config import load_frontdesk_config
    from aiportal.frontdesk.server import SilentRequestHandler
    from aiportal.frontdesk.wsgi import make_app

    settings = _settings()
    config = load_frontdesk_config(settings.frontdesk_file)
    try:
        app = make_app(settings, config)  # a missing or old database ends the command here
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    host = f"[{config.host}]" if ":" in config.host else config.host  # an IPv6 address, in a URL
    print(f"front desk at http://{host}:{config.port}", flush=True)
    # Not left to FLASK_DEBUG: the debugger would run whatever code a page's visitor typed.
    app.run(host=config.host, port=config.port, threaded=True, debug=False,
            request_handler=SilentRequestHandler)
    return 0


def _counts(values: list[str]) -> str:
    return ", ".join(f"{value}={number}" for value, number in sorted(Counter(values).items())) or "none"


def _last_interview_line(db: sqlite3.Connection, interview: InterviewConfig | None) -> str:
    row = db.execute(
        "SELECT *,"
        " (SELECT count(text) FROM interview_answer WHERE interview_id = interview.id) AS accepted,"
        " (SELECT count(*) FROM interview_answer WHERE interview_id = interview.id) AS questions"
        " FROM interview ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return "last interview: none"
    line = (
        f"last interview: id={row['id']} week={row['week']} model={row['editor_id']} group={row['group_id']}"
        f" state={row['state']} answers={row['accepted']}/{row['questions']}"
        f" calls={row['calls_used']}/{'?' if interview is None else interview.interview_max_calls}"
    )
    if row["state"] == "failed":
        line += f" reason={row['failed_reason']}"
    if row["withdrawn_at"] is not None:
        line += " withdrawn"
    return line


def _next_interview_line(
    db: sqlite3.Connection, roster: Roster, interview: InterviewConfig, config: NewsroomConfig, now: datetime
) -> str:
    """What the start rule would choose, readiness not asked. Reads only."""
    if not interview.interviews_enabled:
        return "next interview: none (interviews are switched off)"
    week = week_of(now, config.timezone, interview.interview_weekday)
    if db.execute("SELECT 1 FROM interview WHERE week = ?", (week,)).fetchone() is not None:
        return "next interview: this week's is made"
    # Left open by an earlier week: nothing starts until it has ended.
    still_open = db.execute("SELECT id FROM interview WHERE state = 'open'").fetchone()
    if still_open is not None:
        return f"next interview: none while interview {still_open['id']} is open"
    group = current_group(db, roster, interview, week)
    if group is None:
        why = "the questions are used up" if _eligible(roster) else "no roster model may be interviewed"
        return f"next interview: none ({why})"
    editor = _longest_ago(db, owing(db, roster, interview, group, week))
    return f"next interview: model={editor.id} group={group.id}"


def _status_of_database(
    db: sqlite3.Connection,
    config: NewsroomConfig,
    now: datetime,
    roster: Roster,
    interview: InterviewConfig | None,
    *,
    interview_error: ConfigError | None = None,
    portraits_error: ConfigError | None = None,
    portal: PortalConfig | None = None,
    portal_error: ConfigError | None = None,
) -> list[str]:
    """The lines of `newsroom-status` that come before the count of roster members on duty."""
    last_run = db.execute("SELECT max(at) FROM note WHERE kind = 'last_run'").fetchone()[0]
    lines = [f"last run: {last_run or 'never'}"]

    today = now.astimezone(config.timezone).date()
    for note in db.execute(
        "SELECT at, kind, detail FROM note WHERE kind != 'last_run' AND day IN (?, ?) ORDER BY at, id",
        (today.isoformat(), (today - timedelta(days=1)).isoformat()),
    ):
        detail = json.loads(note["detail"])
        first = "" if detail["first_at"] == note["at"] else f", first {detail['first_at']}"
        lines.append(f"note: {note['kind']} at {note['at']}{first}: {detail['text']}")

    edition = db.execute(
        "SELECT edition.*, matchup.state AS matchup_state FROM edition"
        " JOIN matchup ON matchup.edition_id = edition.id ORDER BY edition.id DESC LIMIT 1"
    ).fetchone()
    lines.append(
        "last edition: none"
        if edition is None
        else f"last edition: day={edition['day']} state={'open' if edition['closed_at'] is None else 'closed'}"
        f" matchup={edition['matchup_state']} planned_by={edition['planned_by']}"
        f" calls={edition['calls_used']}/{config.max_calls_per_edition}"
    )

    published = db.execute(
        "SELECT prompt_id, published_at, voting_closes_at,"
        " (SELECT count(*) FROM entry WHERE matchup_id = matchup.id) AS entries"
        " FROM matchup WHERE state = 'published' ORDER BY published_at DESC LIMIT 1"
    ).fetchone()
    lines.append(
        "last published matchup: none"
        if published is None
        else f"last published matchup: prompt={published['prompt_id']} entries={published['entries']}"
        f" voting_closes_at={published['voting_closes_at']} published_at={published['published_at']}"
    )
    # With nothing ever published, the wait is counted from the first edition. No edition gives null: no warning.
    waited_long = db.execute(
        "SELECT coalesce((SELECT max(published_at) FROM matchup), (SELECT min(started_at) FROM edition)) < ?",
        (to_db(now - timedelta(hours=48)),),
    ).fetchone()[0]
    if waited_long:
        lines.append("WARNING: no matchup published in the last 48 hours")
    late = overdue(db, now)
    if late.duels:
        lines.append(f"WARNING: the numbers of {_number_of(late.duels, 'closed matchup')} are not erased")
    if late.readers:
        end = "is past its end" if late.readers == 1 else "are past their end"
        lines.append(f"WARNING: {_number_of(late.readers, 'counting number')} {end}")

    attempts = db.execute(
        "SELECT outcome, check_codes FROM attempt WHERE edition_id = ?", (None if edition is None else edition["id"],)
    ).fetchall()
    # A null outcome is a call that has not come back.
    lines.append(f"attempts in the last edition: {_counts([a['outcome'] or 'in progress' for a in attempts])}")
    codes = [code for a in attempts if a["check_codes"] is not None for code in json.loads(a["check_codes"])]
    lines.append(f"check codes: {_counts(codes)}")

    lines.append(_last_interview_line(db, interview))
    lines.append(
        f"interview settings: {interview_error}"
        if interview is None
        else _next_interview_line(db, roster, interview, config, now)
    )
    for_editions, for_interviews = db.execute(
        "SELECT (SELECT count(*) FROM suggestion WHERE handled_at IS NULL),"
        " (SELECT count(*) FROM question_suggestion WHERE handled_at IS NULL)"
    ).fetchone()
    lines.append(f"new suggestions: {for_editions} for the daily edition, {for_interviews} for interviews")
    lines += status_lines(db, config.timezone, now)
    if portraits_error is not None:
        lines.append(f"portrait settings: {portraits_error}")
    lines += translation_status_lines(db, config.timezone, now, portal)
    lines += painting_status_lines(db, config.timezone, now, portal)
    if portal_error is not None:
        lines.append(f"portal settings: {portal_error}")
    return lines


def _newsroom_status() -> int:
    settings = _settings()
    roster = load_roster(settings.roster_file)
    config = load_newsroom_config(settings.newsroom_file, roster)
    interview, interview_error = _load_interview(settings)
    _, portraits_error = _load_portraits(settings)
    portal, portal_error = _load_portal(settings, roster)
    now = _now()
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet")
        return 0
    except OSError as error:
        return _cannot_use(error, settings.db_file)

    # Not `open_db`, which writes: it lays the schema into an empty file and sets the journal mode.
    with closing(open_db_readonly(settings.db_file)) as db:
        db.execute("BEGIN")  # one snapshot, though a run may be writing
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            print("no newsroom data yet")
            return 0
        lines = _status_of_database(
            db, config, now, roster, interview, interview_error=interview_error, portraits_error=portraits_error,
            portal=portal, portal_error=portal_error,
        )
        marks = ", ".join("?" * len(roster.editors))
        answering = db.execute(
            "SELECT count(DISTINCT editor_id) FROM attempt WHERE purpose = 'answer' AND accepted = 1"
            f" AND started_at >= ? AND editor_id IN ({marks})",
            (to_db(now - timedelta(hours=24)), *(editor.id for editor in roster.editors)),
        ).fetchone()[0]
        routed = db.execute(
            "SELECT routed_via FROM attempt WHERE routed_via IS NOT NULL"
            " AND purpose NOT IN ('portrait', 'painting', 'translation') ORDER BY id DESC LIMIT 1"
        ).fetchone()

    on_duty = key_error = None
    silence = "the gateway did not answer"
    answer = "did not answer"
    try:
        with make_client(settings) as client:
            on_duty = len(roster.on_duty(client.list_models()))
            answer = "answered"
    except SettingsError as error:
        key_error = error
        silence = "not asked: no usable key"
        answer = "not asked (no usable key)"
    except GatewayUnreachable as error:
        # It did respond, though not with a list: say what it answered.
        if error.reason in ("status", "malformed"):
            silence = answer = str(error)
    lines.append(f"roster on duty by the ready flag: {f'unknown ({silence})' if on_duty is None else on_duty}")
    lines.append(f"roster answered in the last 24 hours: {answering}")
    lines.append(f"gateway: {answer}")
    lines.append(f"gateway version: {_gateway_version() or 'unknown'}")
    # The value is the gateway's header: nothing in it may move the cursor or forge a line.
    via = "none" if routed is None else "".join(filter(str.isprintable, routed["routed_via"]))
    lines.append(f"last routed via: {via}")
    print("\n".join(lines))
    if key_error is not None:
        print(key_error, file=sys.stderr)
        return 1
    return 0


def _number_of(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def _readers() -> int:
    # Not at the top of the module: the newsroom must not depend on the front desk. Neither needs Flask.
    from aiportal.frontdesk.pages import names

    settings = _settings()
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet")
        return 0
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    with closing(open_db_readonly(settings.db_file)) as db:
        db.execute("BEGIN")  # one snapshot: the days and the count belong together
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            print("no newsroom data yet")
            return 0
        reactions, (numbers, returned) = by_day(db), agreed(db)
        languages, duels, stored = votes_by_language(db), by_language(db, _now()), names(db)

    path = totals_file(settings.db_file)
    totals: Totals = {}
    code = 0
    try:
        path.stat()  # `read_totals` gives nothing both for no file and for an empty object
        totals = read_totals(path)
    except FileNotFoundError:
        print(f"no page totals yet: {path}")
    except (TotalsError, OSError) as error:
        print(f"cannot read page totals: {error}", file=sys.stderr)
        code = 1
    for day in sorted(totals.keys() | reactions.keys(), reverse=True):
        counts = totals.get(day, {})
        line = f"{day}  {_number_of(sum(counts.values()), 'page')}"
        kinds = ", ".join(f"{kind} {counts[kind]}" for kind in KINDS if counts.get(kind))
        if kinds:
            line += f" ({kinds})"
        votes, skips = reactions.get(day, (0, 0))
        print(f"{line}  {_number_of(votes, 'vote')}, {_number_of(skips, 'skip')}")
    print(f"{_number_of(numbers, 'reader')} agreed to be counted,"
          f" {returned} of them acted on more than one day (a lower bound)")
    _print_languages(languages, duels, stored, settings)
    return code


def _print_languages(languages: dict[str, int], duels: list[tuple[int, dict[str, dict[str, int]]]],
                     stored: dict[str, str], settings: Settings) -> None:
    """Whether those who read in one language judge as those who read in the other."""
    from aiportal.frontdesk.feed import display_name

    def english_first(votes: dict) -> list:
        return sorted(votes.items(), key=lambda item: (item[0] != "en", item[0]))

    counted = ", ".join(f"{language} {number}" for language, number in english_first(languages))
    print(f"Counted votes by language: {counted or 'none yet'}")
    if not duels:
        return  # no name is needed, so the roster is not read
    roster = load_roster(settings.roster_file)
    for matchup_id, by_reading in duels:
        parts = []
        for language, votes in english_first(by_reading):
            most = max(votes.values())
            top = sorted(printable(display_name(roster, editor_id, stored))
                         for editor_id, number in votes.items() if number == most)
            chosen = ", ".join(f"{name} {most}" for name in top)
            parts.append(f"{language} {sum(votes.values())} ({chosen})")
        print(f"duel {matchup_id}: {', '.join(parts)}")


def _interview_command(args: argparse.Namespace) -> int:
    """The six commands about interviews and suggested questions. None takes the newsroom lock."""
    settings = _settings()
    writes = args.command in ("interview-withdraw", "interview-restore") or (
        args.command == "suggestions" and args.done is not None
    )
    # A writing command that finds no data has not done what was asked.
    no_data = ("no newsroom data yet", sys.stderr, 1) if writes else ("no newsroom data yet", sys.stdout, 0)
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        message, stream, code = no_data
        print(message, file=stream)
        return code
    except OSError as error:
        return _cannot_use(error, settings.db_file)

    open_it = open_db_frontdesk if writes else open_db_readonly
    with closing(open_it(settings.db_file)) as db:
        if not writes:
            db.execute("BEGIN")  # one snapshot, though a run may be writing
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                print("no newsroom data yet")
                return 0
        try:
            if args.command == "interviews":
                lines = list_interviews(db)
            elif args.command == "interview-show":
                lines = show_interview(db, args.interview_id)
            elif args.command == "interview-withdraw":
                lines = [withdraw(db, args.interview_id, _now())]
            elif args.command == "interview-restore":
                lines = [restore(db, args.interview_id)]
            elif writes:
                lines = mark_suggestions_done(db, args.done, _now())
            else:
                lines = list_suggestions(db, with_done=args.all)
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
    print("\n".join(lines))
    return 0


def _portrait_command(args: argparse.Namespace) -> int:
    """List, withdraw and restore. None takes the newsroom lock: a withdrawal must not wait for a firing."""
    settings = _settings()
    writes = args.command != "portraits"
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet", file=sys.stderr if writes else sys.stdout)
        return 1 if writes else 0
    except OSError as error:
        return _cannot_use(error, settings.db_file)

    open_it = open_db_frontdesk if writes else open_db_readonly
    with closing(open_it(settings.db_file)) as db:
        if not writes:
            db.execute("BEGIN")  # one snapshot, though a run may be writing
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                print("no newsroom data yet")
                return 0
        try:
            if args.command == "portrait-withdraw":
                lines = [withdraw_portrait(db, args.model_id, _now())]
            elif args.command == "portrait-restore":
                lines = [restore_portrait(db, args.portrait_id, _now())]
            else:
                # Only the list needs settings: a slip in them must not hinder a withdrawal.
                roster = load_roster(settings.roster_file)
                config = load_newsroom_config(settings.newsroom_file, roster)
                portraits, portraits_error = _load_portraits(settings)
                if portraits_error is not None:
                    print(portraits_error, file=sys.stderr)
                painters = () if portraits is None else portraits.painters
                space_fault = None
                # Without a painter on a Space the token file is nobody's business.
                if backup_of(painters) is not None:
                    try:
                        _space_token(settings)
                    except SettingsError as error:
                        space_fault = str(error)
                lines = list_portraits(db, roster, ListingConfig(config.timezone, painters, space_fault))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
    print("\n".join(lines))
    return 0


def _paint_command(args: argparse.Namespace) -> int:
    """Remake and repaint, under the newsroom's lock: two at once would write the same row."""
    settings = _settings()
    portraits, portraits_error = _load_portraits(settings)
    if portraits_error is not None:
        print(portraits_error, file=sys.stderr)
        return 1
    try:
        # Before the lock, which would create the data directory, and for a message of its own.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    roster = load_roster(settings.roster_file)
    editor = roster.get(args.model_id)
    if args.command == "portrait-remake" and editor is None:
        print(f"{one_line(args.model_id)} is not on the roster", file=sys.stderr)
        return 1
    # No answer could be proved its own. A repaint asks the model nothing, so it goes on.
    if args.command == "portrait-remake" and not editor.upstream_ids:
        print(f"{one_line(args.model_id)} cannot be asked: the roster gives no upstream id for it", file=sys.stderr)
        return 1
    painter = portraits.painter(args.painter)
    if painter is None:
        names = ", ".join(choice.name for choice in portraits.painters)
        print(f"no painter {one_line(args.painter)!r}; choose from: {names}", file=sys.stderr)
        return 1
    config = load_newsroom_config(settings.newsroom_file, roster)
    # Every client that the waiting for a Space opens is closed on each way out of here.
    with ExitStack() as clients:
        space = waited_with = None
        if painter.space is not None:
            ready = _space_ready(args, settings, painter, clients)
            if ready is None:
                return 1
            space, waited_with = ready
        try:
            with _newsroom_lock(settings.data_dir) as locked:
                if not locked:
                    print("a newsroom run is in progress; try again when it has finished", file=sys.stderr)
                    return 1
                # As the front desk opens it: a command about a portrait never creates or upgrades a database.
                with (
                    closing(open_db_frontdesk(settings.db_file)) as db,
                    # After a wait the gateway's client is open already, or for a repaint not needed.
                    (make_client(settings) if space is None else nullcontext(waited_with)) as client,
                ):
                    # No prompts: a portrait uses none, and a bad prompts file must not stop one.
                    newsroom = Newsroom(db, client, roster, (), config, clock=_now, portraits=portraits)
                    if args.command == "portrait-remake":
                        outcome = remake(newsroom, editor, painter, "command", space)
                    else:
                        try:
                            outcome = repaint(newsroom, args.model_id, painter, "command", space)
                        except ValueError as error:  # there are no words to paint
                            print(one_line(str(error)), file=sys.stderr)
                            return 1
                    line = _portrait_outcome(db, args.model_id, painter, outcome)
        except OSError as error:
            return _cannot_use(error, settings.data_dir)
    made = isinstance(outcome, Made) and outcome.public
    print(line, file=sys.stdout if made else sys.stderr)
    return 0 if made else 1


def _space_ready(
    args: argparse.Namespace, settings: Settings, painter: Painter, clients: ExitStack
) -> tuple[SpaceClient, GatewayClient | None] | None:
    """The open client of an awake Space, and for a remake the gateway's; None when it has said why not.

    All of this is before the newsroom's lock, so that no firing is lost to the waiting. What costs
    nothing comes first: a Space is not woken for a command that could not use it.
    """
    remakes = args.command == "portrait-remake"
    # Opened as the command opens it under the lock, so that a database it cannot use is said now.
    with closing(open_db_frontdesk(settings.db_file)) as db:
        has_words = words_to_paint(db, args.model_id) is not None
    fault = None
    if not remakes and not has_words:
        fault = f"{one_line(args.model_id)} has no words to paint; use portrait-remake"
    elif not pictures_work():
        fault = "no portrait made: Pillow is missing"
    if fault is None:
        space = clients.enter_context(make_space_client(settings, painter.space))
        # A repaint asks the gateway nothing: it needs neither the gateway nor its key.
        client = clients.enter_context(make_client(settings)) if remakes else None
        fault = wait_until_awake(space, lambda text: print(text, flush=True))
        if fault is None:
            return space, client
        fault = f"no portrait made: {fault}"
    print(fault, file=sys.stderr)
    return None


def _portrait_outcome(
    db: sqlite3.Connection, model_id: str, painter: Painter, outcome: Made | Failed | Unreached
) -> str:
    """What a remake or a repaint came to, and after a failure what is still there."""
    name = one_line(model_id)
    if isinstance(outcome, Made):
        number = outcome.portrait_id
        if outcome.public:
            return f"portrait {number} of {name} is public, painted by {painter.credited}"
        return (
            f"portrait {number} of {name} is kept but not public: the portrait was changed while it was painted;"
            f" portrait-restore {number} shows it"
        )
    if isinstance(outcome, Unreached):
        return f"no portrait made: the {outcome.who} was not reached"
    line = f"no portrait made: {outcome.step}: {one_line(outcome.reason)}"
    states = {row["state"] for row in db.execute("SELECT state FROM portrait WHERE editor_id = ?", (model_id,))}
    if "public" in states:
        line += "; the present one stays"
    # Not after failed words: any kept ones are then from an earlier try.
    if outcome.step == "picture" and "words" in states:
        line += "; the words are kept: portrait-repaint paints them"
    return line


def _translation_command(args: argparse.Namespace) -> int:
    """List, show, sheet, withdraw and restore. None takes the newsroom lock: a withdrawal must not wait."""
    settings = _settings()
    writes = args.command in ("translation-withdraw", "translation-restore")
    listing = args.command == "translations" and args.kind is None
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        # Only a list or a page that was asked for and is empty has done what was asked.
        reads = args.command == "translations"
        print("no newsroom data yet", file=sys.stdout if reads else sys.stderr)
        return 0 if reads else 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)

    portal_error = None
    open_it = open_db_frontdesk if writes else open_db_readonly
    with closing(open_it(settings.db_file)) as db:
        if not writes:
            db.execute("BEGIN")  # one snapshot, though a run may be writing
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                # As for a missing file: a sheet that was not written is not what was asked.
                sheet = args.command == "translation-sheet"
                print("no newsroom data yet", file=sys.stderr if sheet else sys.stdout)
                return 1 if sheet else 0
        try:
            if listing:
                # Only the list needs settings: a slip in them must not hinder a withdrawal.
                roster = load_roster(settings.roster_file)
                config = load_newsroom_config(settings.newsroom_file, roster)
                portal, portal_error = _load_portal(settings, roster)
                lines = list_translations(db, portal, config.timezone)
            else:
                piece = piece_of(db, args.kind, args.number)
                if args.command == "translations":
                    lines = show_translation(db, piece)
                elif args.command == "translation-sheet":
                    lines = [translation_sheet(db, piece)]
                elif args.command == "translation-withdraw":
                    lines = [withdraw_translation(db, piece, _now())]
                else:
                    lines = [restore_translation(db, piece, _now())]
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
    print("\n".join(lines))
    if portal_error is not None:
        print(portal_error, file=sys.stderr)
        return 1
    return 0


def _translate_command(args: argparse.Namespace) -> int:
    """Remake and import, under the newsroom's lock: a firing must not translate the same piece meanwhile."""
    settings = _settings()
    roster = load_roster(settings.roster_file)
    portal, portal_error = _load_portal(settings, roster)
    if portal_error is not None:
        print(portal_error, file=sys.stderr)
        return 1
    try:
        # Before the lock, which would create the data directory, and for a message of its own.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    remakes = args.command == "translation-remake"
    translator = None
    if remakes and args.translator is not None:
        translator = portal.translator(args.translator)
        if translator is None:
            names = ", ".join(choice.name for choice in portal.translators)
            print(f"no translator {one_line(args.translator)!r}; choose from: {names}", file=sys.stderr)
            return 1
    config = load_newsroom_config(settings.newsroom_file, roster)
    try:
        with _newsroom_lock(settings.data_dir) as locked:
            if not locked:
                print("a newsroom run is in progress; try again when it has finished", file=sys.stderr)
                return 1
            # An import makes no call: it needs no gateway and no key.
            gateway = make_client(settings) if remakes else nullcontext()
            with closing(open_db_frontdesk(settings.db_file)) as db, gateway as client:
                newsroom = Newsroom(db, client, roster, (), config, clock=_now, portal=portal)
                try:
                    piece = piece_of(db, args.kind, args.number)
                    # Before any call, and before the file is looked at.
                    if not shown(db, piece):
                        raise ValueError(f"no visitor can see {piece.kind} {piece.id}: nothing done")
                    if not remakes:
                        print(import_translation(newsroom, piece, args.translator, _translation_file(args.file)))
                        return 0
                except ValueError as error:
                    print(one_line(str(error)), file=sys.stderr)
                    return 1
                translator = translator or portal.translators[0]
                outcome = remake_translation(newsroom, piece, translator)
                line = _translation_outcome(db, piece, translator, outcome)
    except OSError as error:
        return _cannot_use(error, settings.data_dir)
    made = isinstance(outcome, TranslationMade) and outcome.public
    print(line, file=sys.stdout if made else sys.stderr)
    return 0 if made else 1


def _translation_file(path: str) -> str:
    """The text of a file with a translation; `ValueError` with the message where it cannot be taken."""
    name = one_line(path)
    try:
        with open(path, "rb") as file:
            data = file.read(_TRANSLATION_FILE_BYTES + 1)
    except OSError as error:
        raise ValueError(f"cannot read {name}: {error.strerror}") from None
    if len(data) > _TRANSLATION_FILE_BYTES:
        raise ValueError(f"{name} is larger than 1 MB")
    try:
        return data.decode("utf-8-sig")  # an editor may have put a mark at the start
    except UnicodeDecodeError:
        raise ValueError(f"{name} is not UTF-8 text") from None


def _translation_outcome(
    db: sqlite3.Connection,
    piece: Piece,
    translator: Translator,
    outcome: TranslationMade | TranslationFailed | TranslationUnreached,
) -> str:
    """What a remake came to, and after a failure what is still there."""
    name = f"{piece.kind} {piece.id}"
    if isinstance(outcome, TranslationMade):
        if outcome.public:
            return f"translation of {name} is public, translated by {translator.name}"
        return f"translation of {name} is kept but not public: the piece or its translation was changed meanwhile"
    if isinstance(outcome, TranslationUnreached):
        return "no translation made: the gateway was not reached"
    line = f"no translation made: {outcome.reason}"
    if public_translation(db, piece) is not None:
        line += "; the present one stays"
    return line


def _faces_repaint(args: argparse.Namespace) -> int:
    """Under the newsroom's lock: a firing must not paint the same faces meanwhile. No model is called."""
    settings = _settings()
    roster = load_roster(settings.roster_file)
    portal, portal_error = _load_portal(settings, roster)
    if portal_error is not None:
        print(portal_error, file=sys.stderr)
        return 1
    try:
        # Before the lock, which would create the data directory, and for a message of its own.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    with closing(open_db_readonly(settings.db_file)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            print("no newsroom data yet", file=sys.stderr)
            return 1
    config = load_newsroom_config(settings.newsroom_file, roster)
    try:
        with _newsroom_lock(settings.data_dir) as locked:
            if not locked:
                print("a newsroom run is in progress; try again when it has finished", file=sys.stderr)
                return 1
            with closing(open_db_frontdesk(settings.db_file)) as db:
                newsroom = Newsroom(db, None, roster, (), config, clock=_now, portal=portal)
                def say(line: str) -> None:
                    print(line, file=sys.stderr if ": failed: " in line else sys.stdout, flush=True)

                try:
                    # Named here, so that it is looked up at each call.
                    lines = paintings.paint_faces(newsroom, args.model_id, engine=paintings.run_engine, say=say)
                except ValueError as error:
                    print(error, file=sys.stderr)
                    return 1
    except OSError as error:
        return _cannot_use(error, settings.data_dir)
    if not lines:
        print("no public portrait to paint from")
    return 1 if any(": failed: " in line for line in lines) else 0


def _faces_export(args: argparse.Namespace) -> int:
    """Reads the database only, and takes no lock."""
    settings = _settings()
    try:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        settings.db_file.stat()
    except FileNotFoundError:
        print("no newsroom data yet", file=sys.stderr)
        return 1
    except OSError as error:
        return _cannot_use(error, settings.db_file)
    with closing(open_db_readonly(settings.db_file)) as db:
        db.execute("BEGIN")  # one snapshot, though a run may be writing
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            print("no newsroom data yet", file=sys.stderr)
            return 1
        try:
            lines = export(db, Path(args.folder), _now())
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
    print("\n".join(lines))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        # A path whose name is not UTF-8 is printed with the bytes it has, not a traceback after the work is done.
        sys.stdout.reconfigure(errors="surrogateescape")
    parser = argparse.ArgumentParser(prog="aiportal")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("models", help="count the gateway's models and name the roster members on duty")
    probe = commands.add_parser("probe", help="make one call to a roster member")
    probe.add_argument("model_id")
    commands.add_parser("poll-once", help="run one tick of the availability poll")
    commands.add_parser("poll-report", help="summarise what the availability poll has recorded")
    commands.add_parser("newsroom-run", help="run one firing of the newsroom")
    commands.add_parser("newsroom-status", help="say what the newsroom has done; no model is called")
    commands.add_parser("db-upgrade", help="move the database to this program's schema version")
    commands.add_parser("wording-update",
                        help="give stored prompts and interview titles the repository's Greek")
    commands.add_parser("db-backup", help="copy the database into the backups folder and check the copy")
    commands.add_parser("erase-expired", help="erase the voters' numbers of closed matchups and expired counting numbers")
    commands.add_parser("frontdesk", help="serve the site on this machine")
    commands.add_parser("readers",
                        help="say each day's pages, votes and skips, how many readers agreed to be counted,"
                             " and the votes by language")
    commands.add_parser("interviews", help="list the interviews, newest first")
    for name, text in (
        ("interview-show", "print one interview"),
        ("interview-withdraw", "take a published interview down"),
        ("interview-restore", "put a withdrawn interview back"),
    ):
        commands.add_parser(name, help=text).add_argument("interview_id", type=int)
    suggestions = commands.add_parser("suggestions", help="list the questions the models suggested")
    which = suggestions.add_mutually_exclusive_group()
    which.add_argument("--done", action="extend", nargs="+", metavar="ID",
                       help="mark suggestions as handled: p7, i2 or p1-p7")
    which.add_argument("--all", action="store_true", help="list the handled ones too")
    commands.add_parser("portraits", help="list the portraits and the painters")
    for name, text in (
        ("portrait-remake", "new words and a new picture of a model"),
        ("portrait-repaint", "a new picture of the words a model has"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("model_id")
        command.add_argument("--painter", metavar="NAME", help="instead of the default painter")
    commands.add_parser("portrait-withdraw", help="take a model's portrait down").add_argument("model_id")
    commands.add_parser("portrait-restore", help="make that portrait the public one again").add_argument(
        "portrait_id", type=int
    )
    kinds = ("duel", "interview", "portrait")
    listing = commands.add_parser("translations", help="list the translations, or show one beside its original")
    listing.add_argument("kind", nargs="?", choices=kinds)
    listing.add_argument("number", nargs="?", type=int)
    for name, text in (
        ("translation-remake", "translate a piece anew"),
        ("translation-withdraw", "take a piece's translation down"),
        ("translation-restore", "put a withdrawn translation back"),
        ("translation-sheet", "write out what is to be translated, for a translator outside the gateway"),
        ("translation-import", "take in a translation from a file"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("kind", choices=kinds)
        command.add_argument("number", type=int)
        if name == "translation-remake":
            command.add_argument("--translator", metavar="NAME", help="instead of the first of the settings")
        if name == "translation-import":
            command.add_argument("file", metavar="FILE")
            command.add_argument("--translator", metavar="NAME", required=True, help="the model that translated")
    repaint_faces = commands.add_parser("faces-repaint", help="paint the faces anew: all, or one model's")
    repaint_faces.add_argument("model_id", nargs="?", metavar="MODEL")
    commands.add_parser("faces-export", help="write the faces into a new or empty folder").add_argument(
        "folder", metavar="FOLDER"
    )
    args = parser.parse_args(argv)
    if args.command == "translations" and args.kind is not None and args.number is None:
        parser.error("say the number of the " + args.kind)
    try:
        if args.command == "poll-once":
            return _poll_once()
        if args.command == "poll-report":
            return _poll_report()
        if args.command == "newsroom-run":
            return _newsroom_run()
        if args.command == "newsroom-status":
            return _newsroom_status()
        if args.command == "db-upgrade":
            return _db_upgrade()
        if args.command == "wording-update":
            return _wording_update()
        if args.command == "db-backup":
            return _db_backup()
        if args.command == "erase-expired":
            return _erase_expired()
        if args.command == "frontdesk":
            return _frontdesk()
        if args.command == "readers":
            return _readers()
        if args.command == "suggestions" or args.command.startswith("interview"):
            return _interview_command(args)
        if args.command in ("portrait-remake", "portrait-repaint"):
            return _paint_command(args)
        if args.command.startswith("portrait"):
            return _portrait_command(args)
        if args.command in ("translation-remake", "translation-import"):
            return _translate_command(args)
        if args.command.startswith("translation"):
            return _translation_command(args)
        if args.command == "faces-repaint":
            return _faces_repaint(args)
        if args.command == "faces-export":
            return _faces_export(args)
        settings = _settings()
        roster = load_roster(settings.roster_file)
        if args.command == "models":
            return _models(settings, roster)
        return _probe(settings, roster, args.model_id)
    except (
        SettingsError,
        RosterError,
        GatewayUnreachable,
        ConfigError,
        DatabaseError,
        backup.BackupError,
    ) as error:
        print(error, file=sys.stderr)
        return 1
    except (sqlite3.IntegrityError, sqlite3.ProgrammingError):
        raise  # faults of this program, not of the file: the traceback is wanted
    except sqlite3.DatabaseError as error:  # a file that is not a database, and `OperationalError`
        print(f"cannot use database {_database}: {error_text(error)}", file=sys.stderr)
        return 1
