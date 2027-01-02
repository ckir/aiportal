"""The portraits: a model describes itself as a human, a painter paints the words, the site shows both.

No call to the gateway or to a Space is made inside a transaction.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from aiportal import pictures
from aiportal.db import to_db, transaction
from aiportal.gateway import Attempt, GatewayUnreachable
from aiportal.newsroom import (
    Newsroom,
    _clean,
    _close_attempt,
    _on_duty,
    _open_attempt,
    _write_note,
)
from aiportal.portrait_config import Painter
from aiportal.portrait_words import (
    SHORT_QUESTION,
    check_words,
    painter_prompt,
    question,
)
from aiportal.roster import Editor, authorship_ok
from aiportal.settings import SettingsError
from aiportal.space import (
    ASLEEP,
    PAINTS,
    STARTING,
    SpaceClient,
    SpaceRefused,
    SpaceUnreached,
)

# Kept words that a painter has failed this often are given up, so that they cannot hold a model for good.
_PICTURE_TRIES = 3
# After this many refused descriptions in a row a model is asked the short question.
_REFUSED_WORDS = 2
# A failed picture that counts against the usual painter, in a query that names the row `failure`. A painter
# on a Space has failures of its own, and a day without Pillow says nothing of any painter.
_USUAL_FAILED = (
    "failure.step = 'picture' AND failure.made_by = 'timer'"
    " AND failure.reason NOT LIKE 'backup: %' AND failure.reason != 'pillow_missing'"
)


@dataclass(frozen=True)
class Made:
    portrait_id: int
    public: bool  # False when the portraits changed while this one was being painted


@dataclass(frozen=True)
class Failed:
    step: str  # "words" or "picture"
    reason: str  # this program's own words


@dataclass(frozen=True)
class Unreached:
    """The gateway, or a painter on a Space, was not reached: nothing is noted, so the next try need not wait."""

    who: str = "gateway"  # or "painter", for one on a Space


def remake(
    newsroom: Newsroom, editor: Editor, painter: Painter, made_by: str, space: SpaceClient | None = None
) -> Made | Failed | Unreached:
    """New words and a new picture. `space` is the open client of the painter's Space, if it is on one."""
    began = newsroom.clock()
    if not pictures_work():
        return _pillow_missing(newsroom, editor.id, painter, made_by, began)
    seen = _states(newsroom, editor.id)
    words_id = _ask_for_words(newsroom, editor, made_by, began)
    if not isinstance(words_id, int):
        return words_id
    return _paint(newsroom, words_id, painter, made_by, seen, began, space)


def repaint(
    newsroom: Newsroom,
    editor_id: str,
    painter: Painter,
    made_by: str,
    space: SpaceClient | None = None,
    began: datetime | None = None,
) -> Made | Failed | Unreached:
    """A new picture of words that have passed: kept ones, else the public portrait's, else the last changed.

    `space` is the open client of the painter's Space, if it is on one. `began` is when the try began,
    for a caller that had work before this; its day is the one a failure is noted for.
    """
    if began is None:
        began = newsroom.clock()
    seen = _states(newsroom, editor_id)  # before the words are chosen: a change in between must show
    source_id = words_to_paint(newsroom.db, editor_id)
    if source_id is None:
        raise ValueError(f"{editor_id} has no words to paint; use portrait-remake")
    if not pictures_work():
        return _pillow_missing(newsroom, editor_id, painter, made_by, began)
    return _paint(newsroom, source_id, painter, made_by, seen, began, space)


def words_to_paint(db: sqlite3.Connection, editor_id: str) -> int | None:
    """The portrait whose words a repaint would paint; None when the model has none."""
    source = db.execute(
        "SELECT id FROM portrait WHERE editor_id = ?"
        " ORDER BY state = 'words' DESC, state = 'public' DESC, changed_at DESC, id DESC LIMIT 1",
        (editor_id,),
    ).fetchone()
    return None if source is None else source["id"]


def _day_to_work(newsroom: Newsroom, now: datetime) -> str | None:
    """The local day, if the timer may make a portrait at `now`: switched on, the hour come, no edition open."""
    config = newsroom.portraits
    if config is None or not config.portraits_enabled:
        return None
    local = now.astimezone(newsroom.config.timezone)
    if local.time() < newsroom.config.not_before:
        return None
    if newsroom.db.execute("SELECT 1 FROM edition WHERE closed_at IS NULL").fetchone() is not None:
        return None
    return local.date().isoformat()


def _in_a_word(outcome: Made | Failed | Unreached) -> str:
    if isinstance(outcome, Made):
        return "made"
    return "failed" if isinstance(outcome, Failed) else "unreached"


def work_portrait(newsroom: Newsroom) -> str | None:
    """The timer's part: at most one missing portrait. "made", "failed", "unreached", or None if none is due."""
    day = _day_to_work(newsroom, newsroom.clock())
    if day is None:
        return None
    painter = newsroom.portraits.painter(None)
    on_duty = None  # the model list is asked for only when new words are needed
    for editor in _due(newsroom, day):
        if _has_words_to_paint(newsroom, editor.id):
            outcome = repaint(newsroom, editor.id, painter, "timer")
            break
        if not editor.upstream_ids:
            continue  # no answer could be proved its own
        if on_duty is None:
            try:
                on_duty = {ready.id for ready in _on_duty(newsroom)}
            except GatewayUnreachable:
                return "unreached"
        if editor.id in on_duty:
            outcome = remake(newsroom, editor, painter, "timer")
            break
    else:
        return None
    return _in_a_word(outcome)


def work_backup(newsroom: Newsroom) -> str | None:
    """The timer's second part, for a firing in which the first found nothing due: the painter on the Space
    paints one model's kept words. "made", "failed", "waking", "unreached", or None if none is due.
    """
    # Read once: a try that crosses midnight is of the day on which it began, in the query and in a failure.
    began = newsroom.clock()
    day = _day_to_work(newsroom, began)
    if day is None or newsroom.open_space is None:
        return None
    painter = newsroom.portraits.backup
    if painter is None:
        return None
    editor_id = _due_for_the_backup(newsroom, day)
    if editor_id is None:
        return None
    # Before anything of the Space: a picture that could not be kept must not cost its GPU.
    if not pictures_work():
        _pillow_missing(newsroom, editor_id, painter, "timer", began)
        return "failed"
    try:
        space = newsroom.open_space(painter.space)
    except SettingsError as error:
        # The firing goes on as if nothing were due. The text names the file and never what is in it.
        _write_note(newsroom, "backup_token", str(error))
        return None
    with space:
        fault = None
        try:
            stage = space.stage()
        except SpaceUnreached:
            return "unreached"
        except SpaceRefused as refused:
            fault = "stage unreadable" if refused.status_code is None else f"stage error {refused.status_code}"
        else:
            if stage in STARTING:
                return "waking"
            if stage in ASLEEP:
                # Not waited for: a later firing finds it awake and paints.
                try:
                    space.wake()
                except SpaceUnreached:
                    return "unreached"
                return "waking"
            if stage not in PAINTS:
                fault = f"stage {stage}"
        # Noted, so that a Space that is paused for days is asked once a day and not at every firing.
        if fault is not None:
            _note_failure(newsroom, editor_id, "picture", fault, "timer", began, painter)
            return "failed"
        return _in_a_word(repaint(newsroom, editor_id, painter, "timer", space, began))


def _due(newsroom: Newsroom, day: str) -> list[Editor]:
    """Roster order: never had a portrait, and the timer has not failed it today."""
    passed_over = {
        row[0]
        for row in newsroom.db.execute(
            "SELECT editor_id FROM portrait WHERE state != 'words'"
            " UNION SELECT editor_id FROM portrait_failure WHERE day = ? AND made_by = 'timer'",
            (day,),
        )
    }
    return [editor for editor in newsroom.roster.editors if editor.id not in passed_over]


def _has_words_to_paint(newsroom: Newsroom, editor_id: str) -> bool:
    """Kept words that the timer has not yet given up: only the usual painter's failures count against them."""
    return (
        newsroom.db.execute(
            "SELECT 1 FROM portrait AS kept WHERE kept.editor_id = ? AND kept.state = 'words'"
            " AND (SELECT count(*) FROM portrait_failure AS failure WHERE failure.editor_id = kept.editor_id"
            f" AND {_USUAL_FAILED} AND failure.at >= kept.words_at) < ?",
            (editor_id, _PICTURE_TRIES),
        ).fetchone()
        is not None
    )


def _due_for_the_backup(newsroom: Newsroom, day: str) -> str | None:
    """The first model of the roster that has never had a portrait and whose kept words the usual painter failed
    today, after failing a picture of the model on an earlier day too; not one the backup failed today.

    Kept words that have had their three tries are still the backup's to paint.
    """
    failed = "SELECT 1 FROM portrait_failure AS failure WHERE failure.editor_id = kept.editor_id"
    due = {
        row[0]
        for row in newsroom.db.execute(
            "SELECT kept.editor_id FROM portrait AS kept WHERE kept.state = 'words'"
            " AND NOT EXISTS (SELECT 1 FROM portrait AS other"
            " WHERE other.editor_id = kept.editor_id AND other.state != 'words')"
            f" AND EXISTS ({failed} AND {_USUAL_FAILED} AND failure.day = :day AND failure.at >= kept.words_at)"
            # With these words or with older ones.
            f" AND EXISTS ({failed} AND {_USUAL_FAILED} AND failure.day < :day)"
            # A command's failure is the owner's own try and does not stop the timer.
            f" AND NOT EXISTS ({failed} AND failure.made_by = 'timer' AND failure.reason LIKE 'backup: %'"
            " AND failure.day = :day)",
            {"day": day},
        )
    }
    return next((editor.id for editor in newsroom.roster.editors if editor.id in due), None)


def pictures_work() -> bool:
    """Asked before any call: a picture that could not be kept must not be paid for."""
    try:
        pictures.load()
    except pictures.PictureToolMissing:
        return False
    return True


def _states(newsroom: Newsroom, editor_id: str) -> list[tuple]:
    """What the owner can change of a model's portraits, to see whether that happened meanwhile."""
    return [
        tuple(row)
        for row in newsroom.db.execute(
            "SELECT id, state, changed_at FROM portrait WHERE editor_id = ? AND state != 'words' ORDER BY id",
            (editor_id,),
        )
    ]


def _on_a_space(painter: Painter | None) -> bool:
    return painter is not None and painter.space is not None


def _note_failure(
    newsroom: Newsroom,
    editor_id: str,
    step: str,
    reason: str,
    made_by: str,
    began: datetime,
    painter: Painter | None = None,
) -> Failed:
    """One statement, so it may be used inside a transaction or on its own.

    The day is the one on which the try began, so that a try across midnight does not use up the next day too.
    `painter` is the one of a failed picture, and None for failed words.
    """
    # Here and nowhere else: by this beginning the failures of a painter on a Space are told from the usual one's.
    if _on_a_space(painter):
        reason = f"backup: {reason}"
    now = newsroom.clock()
    day = began.astimezone(newsroom.config.timezone).date().isoformat()
    newsroom.db.execute(
        "INSERT INTO portrait_failure (editor_id, day, at, step, reason, made_by) VALUES (?, ?, ?, ?, ?, ?)",
        (editor_id, day, to_db(now), step, reason, made_by),
    )
    return Failed(step, reason)


def _pillow_missing(newsroom: Newsroom, editor_id: str, painter: Painter, made_by: str, began: datetime) -> Failed:
    return _note_failure(newsroom, editor_id, "picture", "pillow_missing", made_by, began, painter)


def _take_no_reply(
    newsroom: Newsroom,
    attempt_id: int,
    editor_id: str,
    step: str,
    reply: Attempt,
    made_by: str,
    began: datetime,
    painter: Painter | None = None,
) -> Failed | Unreached:
    """A closed gateway, a Space that is away, a refusal, a timeout or an error."""
    reason = reply.outcome
    if reason == "error" and reply.status_code is not None:
        reason = f"error {reply.status_code}"
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, accepted=False)
        if reply.outcome == "unreachable":
            return Unreached("painter" if _on_a_space(painter) else "gateway")
        return _note_failure(newsroom, editor_id, step, reason, made_by, began, painter)


def _refused_lately(newsroom: Newsroom, editor_id: str) -> bool:
    """True when the model's last descriptions were all refused for what they say. A call that brought no answer, or
    the answer of another model, tells nothing about this one and does not count."""
    last = newsroom.db.execute(
        "SELECT accepted FROM attempt WHERE editor_id = ? AND purpose = 'portrait' AND outcome = 'answered'"
        " AND (accepted = 1 OR check_codes != '[\"wrong_author\"]') ORDER BY id DESC LIMIT ?",
        (editor_id, _REFUSED_WORDS),
    ).fetchall()
    return len(last) == _REFUSED_WORDS and not any(row["accepted"] for row in last)


def _ask_for_words(newsroom: Newsroom, editor: Editor, made_by: str, began: datetime) -> int | Failed | Unreached:
    """Ask the model who it would be; the id of the row that keeps words that passed."""
    config = newsroom.portraits
    others = [
        row["words"]
        for row in newsroom.db.execute(
            "SELECT words FROM portrait WHERE state = 'public' AND editor_id != ? ORDER BY id", (editor.id,)
        )
    ]
    asked = SHORT_QUESTION if _refused_lately(newsroom, editor.id) else question(others)
    attempt_id = _open_attempt(newsroom, editor.id, "portrait")
    reply = newsroom.client.complete(
        editor.id,
        [{"role": "user", "content": asked}],
        purpose="portrait",
        max_tokens=config.portrait_max_tokens,
        timeout_s=config.portrait_timeout_s,
    )
    if reply.outcome != "answered":
        return _take_no_reply(newsroom, attempt_id, editor.id, "words", reply, made_by, began)
    text = _clean(reply.text or "").strip()
    if authorship_ok(editor, reply.routed_via):
        codes = check_words(
            text,
            reply.finish_reason,
            newsroom.roster.names(),
            min_words=config.portrait_min_words,
            max_words=config.portrait_max_words,
            others=others,
        )
    else:
        codes = ["wrong_author"]
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, codes, not codes)
        if codes:
            return _note_failure(newsroom, editor.id, "words", ",".join(codes), made_by, began)
        at = to_db(newsroom.clock())
        newsroom.db.execute("DELETE FROM portrait WHERE editor_id = ? AND state = 'words'", (editor.id,))
        return newsroom.db.execute(
            "INSERT INTO portrait (editor_id, display_name, maker, family, state, words, routed_via, words_at,"
            " made_by, changed_at) VALUES (?, ?, ?, ?, 'words', ?, ?, ?, ?, ?)",
            (editor.id, editor.display_name, editor.maker, editor.family, text, reply.routed_via_raw, at, made_by, at),
        ).lastrowid


def _paint(
    newsroom: Newsroom,
    source_id: int,
    painter: Painter,
    made_by: str,
    seen: list[tuple],
    began: datetime,
    space: SpaceClient | None,
) -> Made | Failed | Unreached:
    """Paint the words of one row and publish the portrait; `seen` is the model's portraits at the start."""
    source = newsroom.db.execute("SELECT * FROM portrait WHERE id = ?", (source_id,)).fetchone()
    editor_id = source["editor_id"]
    # A painter on a Space is not behind the gateway. Both give the same painting, so the rest is one road.
    client = space if _on_a_space(painter) else newsroom.client
    attempt_id = _open_attempt(newsroom, editor_id, "painting")
    painting = client.paint(
        painter.id,
        painter_prompt(source["words"]),
        purpose="painting",
        timeout_s=newsroom.portraits.painter_timeout_s,
    )
    reply = painting.attempt
    if reply.outcome != "answered":
        return _take_no_reply(newsroom, attempt_id, editor_id, "picture", reply, made_by, began, painter)
    made, codes = None, []
    if painting.painted_by != painter.id:
        codes = ["wrong_painter"]
    else:
        try:
            made = pictures.prepare(painting.picture)
        except pictures.PictureRefused as refused:
            codes = [str(refused)]
        except pictures.PictureToolMissing:
            codes = ["pillow_missing"]
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, codes, not codes)
        if codes:
            return _note_failure(newsroom, editor_id, "picture", ",".join(codes), made_by, began, painter)
        return _publish(newsroom, source, painter, made, made_by, seen)


def _publish(
    newsroom: Newsroom,
    source: sqlite3.Row,
    painter: Painter,
    made: pictures.Pictures,
    made_by: str,
    seen: list[tuple],
) -> Made:
    """Store the portrait, inside the caller's transaction. The owner's later word stands."""
    editor_id = source["editor_id"]
    at = to_db(newsroom.clock())
    public = _states(newsroom, editor_id) == seen
    if public:
        newsroom.db.execute(
            "UPDATE portrait SET state = 'replaced', changed_at = ? WHERE editor_id = ? AND state = 'public'",
            (at, editor_id),
        )
    # The credit and not the name: the site names the model that painted, whichever road led to it.
    painted = ("public" if public else "replaced", painter.credited, made.full, made.small, at, made_by, at)
    if source["state"] == "words":
        newsroom.db.execute(
            "UPDATE portrait SET state = ?, painter = ?, picture = ?, small = ?, painted_at = ?, made_by = ?,"
            " changed_at = ? WHERE id = ?",
            (*painted, source["id"]),
        )
        return Made(source["id"], public)
    portrait_id = newsroom.db.execute(
        "INSERT INTO portrait (state, painter, picture, small, painted_at, made_by, changed_at,"
        " editor_id, display_name, maker, family, words, routed_via, words_at)"
        " SELECT ?, ?, ?, ?, ?, ?, ?, editor_id, display_name, maker, family, words, routed_via, words_at"
        " FROM portrait WHERE id = ?",
        (*painted, source["id"]),
    ).lastrowid
    return Made(portrait_id, public)
