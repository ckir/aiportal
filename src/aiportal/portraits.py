"""The portraits: a model describes itself as a human, a painter paints the words, the site shows both.

No gateway call is made inside a transaction.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from aiportal import pictures
from aiportal.db import to_db, transaction
from aiportal.gateway import Attempt, GatewayUnreachable
from aiportal.newsroom import Newsroom, _clean, _close_attempt, _on_duty, _open_attempt
from aiportal.portrait_config import Painter
from aiportal.portrait_words import (
    SHORT_QUESTION,
    check_words,
    painter_prompt,
    question,
)
from aiportal.roster import Editor, authorship_ok

# Kept words that a painter has failed this often are given up, so that they cannot hold a model for good.
_PICTURE_TRIES = 3
# After this many refused descriptions in a row a model is asked the short question.
_REFUSED_WORDS = 2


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
    """The gateway was not reached: nothing is noted, so the next try need not wait."""


def remake(newsroom: Newsroom, editor: Editor, painter: Painter, made_by: str) -> Made | Failed | Unreached:
    """New words and a new picture."""
    began = newsroom.clock()
    if not _pictures_work():
        return _pillow_missing(newsroom, editor.id, made_by, began)
    seen = _states(newsroom, editor.id)
    words_id = _ask_for_words(newsroom, editor, made_by, began)
    if not isinstance(words_id, int):
        return words_id
    return _paint(newsroom, words_id, painter, made_by, seen, began)


def repaint(newsroom: Newsroom, editor_id: str, painter: Painter, made_by: str) -> Made | Failed | Unreached:
    """A new picture of words that have passed: kept ones, else the public portrait's, else the last changed."""
    began = newsroom.clock()
    seen = _states(newsroom, editor_id)  # before the words are chosen: a change in between must show
    source = newsroom.db.execute(
        "SELECT id FROM portrait WHERE editor_id = ?"
        " ORDER BY state = 'words' DESC, state = 'public' DESC, changed_at DESC, id DESC LIMIT 1",
        (editor_id,),
    ).fetchone()
    if source is None:
        raise ValueError(f"{editor_id} has no words to paint; use portrait-remake")
    if not _pictures_work():
        return _pillow_missing(newsroom, editor_id, made_by, began)
    return _paint(newsroom, source["id"], painter, made_by, seen, began)


def work_portrait(newsroom: Newsroom) -> str | None:
    """The timer's part: at most one missing portrait. "made", "failed", "unreached", or None if none is due."""
    config = newsroom.portraits
    if config is None or not config.portraits_enabled:
        return None
    local = newsroom.clock().astimezone(newsroom.config.timezone)
    if local.time() < newsroom.config.not_before:
        return None
    if newsroom.db.execute("SELECT 1 FROM edition WHERE closed_at IS NULL").fetchone() is not None:
        return None
    painter = config.painter(None)
    on_duty = None  # the model list is asked for only when new words are needed
    for editor in _due(newsroom, local.date().isoformat()):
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
    if isinstance(outcome, Made):
        return "made"
    return "failed" if isinstance(outcome, Failed) else "unreached"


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
    """Kept words that the timer has not yet given up; a day without Pillow says nothing against them."""
    return (
        newsroom.db.execute(
            "SELECT 1 FROM portrait AS kept WHERE kept.editor_id = ? AND kept.state = 'words'"
            " AND (SELECT count(*) FROM portrait_failure AS failure WHERE failure.editor_id = kept.editor_id"
            " AND failure.step = 'picture' AND failure.made_by = 'timer' AND failure.reason != 'pillow_missing'"
            " AND failure.at >= kept.words_at) < ?",
            (editor_id, _PICTURE_TRIES),
        ).fetchone()
        is not None
    )


def _pictures_work() -> bool:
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


def _note_failure(
    newsroom: Newsroom, editor_id: str, step: str, reason: str, made_by: str, began: datetime
) -> Failed:
    """One statement, so it may be used inside a transaction or on its own.

    The day is the one on which the try began, so that a try across midnight does not use up the next day too.
    """
    now = newsroom.clock()
    day = began.astimezone(newsroom.config.timezone).date().isoformat()
    newsroom.db.execute(
        "INSERT INTO portrait_failure (editor_id, day, at, step, reason, made_by) VALUES (?, ?, ?, ?, ?, ?)",
        (editor_id, day, to_db(now), step, reason, made_by),
    )
    return Failed(step, reason)


def _pillow_missing(newsroom: Newsroom, editor_id: str, made_by: str, began: datetime) -> Failed:
    return _note_failure(newsroom, editor_id, "picture", "pillow_missing", made_by, began)


def _take_no_reply(
    newsroom: Newsroom, attempt_id: int, editor_id: str, step: str, reply: Attempt, made_by: str, began: datetime
) -> Failed | Unreached:
    """A closed gateway, a refusal, a timeout or an error."""
    reason = reply.outcome
    if reason == "error" and reply.status_code is not None:
        reason = f"error {reply.status_code}"
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, accepted=False)
        if reply.outcome == "unreachable":
            return Unreached()
        return _note_failure(newsroom, editor_id, step, reason, made_by, began)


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
    newsroom: Newsroom, source_id: int, painter: Painter, made_by: str, seen: list[tuple], began: datetime
) -> Made | Failed | Unreached:
    """Paint the words of one row and publish the portrait; `seen` is the model's portraits at the start."""
    source = newsroom.db.execute("SELECT * FROM portrait WHERE id = ?", (source_id,)).fetchone()
    editor_id = source["editor_id"]
    attempt_id = _open_attempt(newsroom, editor_id, "painting")
    painting = newsroom.client.paint(
        painter.id,
        painter_prompt(source["words"]),
        purpose="painting",
        timeout_s=newsroom.portraits.painter_timeout_s,
    )
    reply = painting.attempt
    if reply.outcome != "answered":
        return _take_no_reply(newsroom, attempt_id, editor_id, "picture", reply, made_by, began)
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
            return _note_failure(newsroom, editor_id, "picture", ",".join(codes), made_by, began)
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
    painted = ("public" if public else "replaced", painter.name, made.full, made.small, at, made_by, at)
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
