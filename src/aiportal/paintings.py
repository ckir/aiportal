"""The paintings: a face painted out of a model's own words, an answer painting out of one entry of an open duel.

`VISIBLE` is the one rule of who may see a painting; every page and address asks it at each request.
A painting is stored with the sources it was made from, so that withdrawing one of them hides it at once.
The engine runs in a child process, so that a hang or a crash of it ends with it.
No note and no log line is written here: an author of an open duel must not be read anywhere.
"""

import hashlib
import json
import multiprocessing
import os
import signal
import sqlite3
import threading
import zlib
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from datetime import datetime, timedelta

from aiportal import brushwork
from aiportal.brushwork import WAY, Painted
from aiportal.db import to_db, transaction
from aiportal.newsroom import Newsroom
from aiportal.portal_config import PortalConfig
from aiportal.portrait_admin import one_line
from aiportal.sentences import split
from aiportal.translations import (
    TRANSLATED_LANGUAGES,
    Piece,
    piece_of,
    public_translation,
)

# A condition on a row of `painting`, so named, with the one parameter `:now`. It asks for a good row
# of everything the painting stands on: what is missing or unknown hides it.
VISIBLE = """(
    EXISTS (SELECT 1 FROM portrait WHERE portrait.id = painting.portrait_id
        AND portrait.editor_id = painting.editor_id AND portrait.state = 'public')
    AND CASE painting.kind
        WHEN 'face' THEN painting.entry_id IS NULL
        WHEN 'answer' THEN EXISTS (SELECT 1 FROM entry JOIN matchup ON matchup.id = entry.matchup_id
            WHERE entry.id = painting.entry_id AND entry.editor_id = painting.editor_id
            AND matchup.state = 'published' AND matchup.voting_closes_at > :now)
        ELSE 0
    END
    AND (painting.language = 'en' OR EXISTS (SELECT 1 FROM painting_source AS source
        WHERE source.painting_id = painting.id AND source.kind = 'translation'))
    AND NOT EXISTS (SELECT 1 FROM painting_source AS source WHERE source.painting_id = painting.id AND (
        CASE source.kind
            WHEN 'entry' THEN CASE painting.kind
                WHEN 'face' THEN EXISTS (SELECT 1 FROM entry JOIN matchup ON matchup.id = entry.matchup_id
                    WHERE entry.id = source.source_id AND entry.editor_id = painting.editor_id
                    AND matchup.state = 'published' AND matchup.voting_closes_at <= :now)
                ELSE source.source_id = painting.entry_id
            END
            WHEN 'interview' THEN EXISTS (SELECT 1 FROM interview WHERE interview.id = source.source_id
                AND interview.editor_id = painting.editor_id AND interview.state = 'published'
                AND interview.withdrawn_at IS NULL)
            WHEN 'translation' THEN EXISTS (SELECT 1 FROM translation WHERE translation.id = source.source_id
                AND translation.language = painting.language AND translation.state = 'public')
        END
    ) IS NOT 1)
)"""

_LANGUAGES = ("en", *TRANSLATED_LANGUAGES)
_NICE = 15
_GRACE_S = 10  # how long after its time limit the child ends by itself


class EngineFailed(Exception):
    """The engine gave no painting. The message is a fixed word or a class name, never model text."""


@dataclass(frozen=True)
class Line:
    piece: int  # index into the material's pieces
    answer: int | None  # `interview_answer.position`
    place: int  # from 0 in its own text
    text: str  # what is painted
    original: str | None  # the English of a translated line


@dataclass(frozen=True)
class Material:
    portrait_id: int
    picture: bytes
    sentences: tuple[Line, ...]
    pieces: tuple[tuple, ...]  # ("portrait", id), ("duel", matchup, entry), ("interview", id)
    sources: tuple[tuple[str, int], ...]  # kind and id, as in `painting_source`
    digest: str


@dataclass(frozen=True)
class _Due:
    """One painting: a face of an editor, or of one entry (`entry_id`), in one language."""

    editor_id: str
    entry_id: int | None
    language: str

    @property
    def kind(self) -> str:
        return "face" if self.entry_id is None else "answer"


def visible_face(db: sqlite3.Connection, editor_id: str, language: str, now: datetime) -> sqlite3.Row | None:
    return db.execute(
        "SELECT * FROM painting WHERE kind = 'face' AND editor_id = :editor AND language = :language"
        f" AND {VISIBLE}",
        {"editor": editor_id, "language": language, "now": to_db(now)},
    ).fetchone()


def visible_answer(db: sqlite3.Connection, entry_id: int, language: str, now: datetime) -> sqlite3.Row | None:
    """Without the check that this reader has voted, which is the front desk's."""
    return db.execute(
        "SELECT * FROM painting WHERE kind = 'answer' AND entry_id = :entry AND language = :language"
        f" AND {VISIBLE}",
        {"entry": entry_id, "language": language, "now": to_db(now)},
    ).fetchone()


# What a painting is made of.


@dataclass(frozen=True)
class _Text:
    """One piece that may be painted: its sentences and what it was taken from."""

    piece: tuple
    lines: tuple[tuple[int | None, int, str, str | None], ...]  # answer, place, text, original
    sources: tuple[tuple[str, int], ...]


def _taken(
    db: sqlite3.Connection,
    piece: tuple,
    stored: Piece,
    texts: list[tuple[int | None, int, str]],  # answer, id of the translated text, English
    language: str,
) -> _Text | None:
    """`texts` of one piece in `language`; None for another language than English without a public translation."""
    sources = [] if piece[0] == "portrait" else [("entry" if piece[0] == "duel" else "interview", piece[-1])]
    lines = []
    if language != "en":
        translated = public_translation(db, stored, language)
        if translated is None:
            return None
        sources.append(("translation", translated.id))
        for answer, text_id, _ in texts:
            pairs = translated.lines[text_id]
            lines += [(answer, place, line, original) for place, (_, original, line) in enumerate(pairs)]
    else:
        for answer, _, text in texts:
            lines += [(answer, place, sentence.text, None) for place, sentence in enumerate(split(text))]
    return _Text(piece, tuple(lines), tuple(sources))


def _public_portrait(db: sqlite3.Connection, editor_id: str) -> sqlite3.Row | None:
    return db.execute(
        "SELECT id, words, picture FROM portrait WHERE editor_id = ? AND state = 'public'", (editor_id,)
    ).fetchone()


def _material(portrait: sqlite3.Row, language: str, taken: list[_Text]) -> Material | None:
    sentences = tuple(Line(number, *line) for number, text in enumerate(taken) for line in text.lines)
    if not sentences:
        return None
    sources = tuple(source for text in taken for source in text.sources)
    made_from = json.dumps([WAY, portrait["id"], language, sorted(sources)])
    return Material(
        portrait["id"],
        portrait["picture"],
        sentences,
        tuple(text.piece for text in taken),
        sources,
        hashlib.sha256(made_from.encode()).hexdigest(),
    )


def _own_texts(db: sqlite3.Connection, editor_id: str, language: str, now: datetime) -> Iterator[_Text | None]:
    """Visible interviews and entries of closed duels, newest first."""
    dated = [
        (row["published_at"], "duel", row["matchup_id"], row["id"], row["text"])
        for row in db.execute(
            "SELECT matchup.published_at, matchup.id AS matchup_id, entry.id, entry.text FROM entry"
            " JOIN matchup ON matchup.id = entry.matchup_id WHERE entry.editor_id = ?"
            " AND matchup.state = 'published' AND matchup.voting_closes_at <= ?",
            (editor_id, to_db(now)),
        )
    ]
    dated += [
        (row["published_at"], "interview", row["id"], None, None)
        for row in db.execute(
            "SELECT id, published_at FROM interview WHERE editor_id = ? AND state = 'published'"
            " AND withdrawn_at IS NULL",
            (editor_id,),
        )
    ]
    for _, kind, number, entry_id, text in sorted(dated, key=lambda one: (one[0] or "", one[2]), reverse=True):
        if kind == "duel":
            yield _taken(db, (kind, number, entry_id), Piece(kind, number), [(None, entry_id, text)], language)
        else:
            answers = db.execute(
                "SELECT position, id, text FROM interview_answer WHERE interview_id = ? AND text IS NOT NULL"
                " ORDER BY position",
                (number,),
            ).fetchall()
            yield _taken(db, (kind, number), Piece(kind, number), [tuple(row) for row in answers], language)


def material(
    db: sqlite3.Connection, editor_id: str, language: str, config: PortalConfig, now: datetime
) -> Material | None:
    """What a face is painted from; None without a public portrait or without a sentence in `language`."""
    portrait = _public_portrait(db, editor_id)
    if portrait is None:
        return None
    stored = piece_of(db, "portrait", portrait["id"])
    own = [(None, stored.id, portrait["words"])]
    taken: list[_Text] = []
    words = 0

    def texts():
        yield _taken(db, ("portrait", portrait["id"]), stored, own, language)
        yield from _own_texts(db, editor_id, language, now)

    for text in texts():
        if text is None:
            continue
        words += sum(len(line[2].split()) for line in text.lines)
        if words > config.painting_words:
            break
        taken.append(text)
    return _material(portrait, language, taken)


def answer_material(
    db: sqlite3.Connection, entry_id: int, language: str, config: PortalConfig, now: datetime
) -> Material | None:
    """One entry of an open duel, on its author's public portrait."""
    entry = db.execute(
        "SELECT entry.editor_id, entry.text, matchup.id AS matchup_id FROM entry"
        " JOIN matchup ON matchup.id = entry.matchup_id"
        " WHERE entry.id = ? AND matchup.state = 'published' AND matchup.voting_closes_at > ?",
        (entry_id, to_db(now)),
    ).fetchone()
    portrait = None if entry is None else _public_portrait(db, entry["editor_id"])
    if portrait is None:
        return None
    piece = ("duel", entry["matchup_id"], entry_id)
    text = _taken(db, piece, Piece("duel", entry["matchup_id"]), [(None, entry_id, entry["text"])], language)
    return None if text is None else _material(portrait, language, [text])


# The child process.


def _end_with_parent() -> None:
    multiprocessing.parent_process().join()
    os._exit(1)


def _in_child(nice: int, life_s: float) -> None:
    """Low priority, and an end that does not depend on the parent being there to give it."""
    os.nice(nice)
    # The signal's default action: the kernel ends the process, also in a busy call that holds off every thread.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.setitimer(signal.ITIMER_REAL, life_s)
    # A parent that was killed leaves a child that nothing else would end before then.
    threading.Thread(target=_end_with_parent, daemon=True).start()


def run_engine(
    picture: bytes, sentences: list[str], *, seed: int, answer: bool, timeout_s: float
) -> Painted | None:
    """`brushwork.paint` in one child process of low priority, ended when the time is up.

    Whatever goes wrong here is `EngineFailed`. The child also ends with its parent, and by itself
    `_GRACE_S` after the time limit, so that no wait for it is without end.
    """
    others = set(multiprocessing.active_children())
    pool, children, done = None, set(), False
    try:
        pool = ProcessPoolExecutor(
            1,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=_in_child,
            initargs=(_NICE, timeout_s + _GRACE_S),
        )
        future = pool.submit(brushwork.paint, picture, sentences, seed=seed, answer=answer)
        children = set(multiprocessing.active_children()) - others
        # Not `result(timeout)`: a `TimeoutError` of the engine itself is not the time being up.
        done = bool(wait([future], timeout_s).done)
        if not done:
            raise EngineFailed("too slow")
        return future.result()
    except EngineFailed:
        raise
    except BrokenProcessPool:
        raise EngineFailed("stopped") from None
    except Exception as error:  # noqa: BLE001 - whatever it is, this painting alone fails
        raise EngineFailed(type(error).__name__) from None
    finally:
        if done:
            pool.shutdown()
        elif pool is not None:
            # A polite signal may be ignored.
            pool.kill_workers()
            for child in children:
                child.join()


Engine = Callable[..., Painted | None]


# The firing and the owner's command.


def delete_closed_answers(db: sqlite3.Connection, now: datetime) -> None:
    db.execute(
        "DELETE FROM painting WHERE kind = 'answer' AND entry_id IN (SELECT entry.id FROM entry"
        " JOIN matchup ON matchup.id = entry.matchup_id WHERE matchup.voting_closes_at <= ?)",
        (to_db(now),),
    )


def _material_of(newsroom: Newsroom, due: _Due) -> Material | None:
    db, config, now = newsroom.db, newsroom.portal, newsroom.clock()
    if due.entry_id is None:
        return material(db, due.editor_id, due.language, config, now)
    return answer_material(db, due.entry_id, due.language, config, now)


def _stored(db: sqlite3.Connection, due: _Due) -> sqlite3.Row | None:
    return db.execute(
        "SELECT id, made_from, painted_at FROM painting WHERE kind = ? AND editor_id = ? AND entry_id IS ?"
        " AND language = ?",
        (due.kind, due.editor_id, due.entry_id, due.language),
    ).fetchone()


def _day(newsroom: Newsroom, moment: datetime) -> str:
    return moment.astimezone(newsroom.config.timezone).date().isoformat()


def _wanted(newsroom: Newsroom, due: _Due) -> bool:
    """The timer's to paint now: not failed today, and made of something else than what is stored."""
    failed = newsroom.db.execute(
        "SELECT 1 FROM painting_failure WHERE kind = ? AND editor_id = ? AND entry_id IS ? AND language = ?"
        " AND day = ?",
        (due.kind, due.editor_id, due.entry_id, due.language, _day(newsroom, newsroom.clock())),
    ).fetchone()
    if failed is not None:
        return False
    found = _material_of(newsroom, due)
    if found is None:
        return False
    stored = _stored(newsroom.db, due)
    return stored is None or stored["made_from"] != found.digest


def _strokes(found: Material, painted: Painted) -> str:
    """The stored JSON, which the site's script reads."""
    return json.dumps(
        {
            "way": WAY,
            "strokes": [
                [one.band, one.size, one.gap, int(one.dark), one.sentence, one.text, list(one.points)]
                for one in painted.strokes
            ],
            "sentences": [
                [line.piece, line.answer, line.place, line.text, line.original] for line in found.sentences
            ],
            "pieces": [list(piece) for piece in found.pieces],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _store(newsroom: Newsroom, due: _Due, found: Material, painted: Painted) -> bool:
    """The painting whole, in place of the one before. False for an entry whose voting has closed meanwhile."""
    db = newsroom.db
    strokes = _strokes(found, painted)
    large = painted.pictures[1120 if due.entry_id is None else 720]
    with transaction(db):
        now = newsroom.clock()
        if due.entry_id is not None and not db.execute(
            "SELECT 1 FROM entry JOIN matchup ON matchup.id = entry.matchup_id"
            " WHERE entry.id = ? AND matchup.state = 'published' AND matchup.voting_closes_at > ?",
            (due.entry_id, to_db(now)),
        ).fetchone():
            return False
        before = _stored(db, due)
        if before is not None:
            db.execute("DELETE FROM painting WHERE id = ?", (before["id"],))
        painting_id = db.execute(
            "INSERT INTO painting (kind, language, editor_id, portrait_id, entry_id, way, made_from, small, middle,"
            " large, near, near_place, strokes, painted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                due.kind,
                due.language,
                due.editor_id,
                found.portrait_id,
                due.entry_id,
                WAY,
                found.digest,
                painted.pictures.get(240),
                painted.pictures.get(640),
                large,
                painted.near,
                painted.near_place,
                strokes,
                to_db(now),
            ),
        ).lastrowid
        db.executemany(
            "INSERT INTO painting_source (painting_id, kind, source_id) VALUES (?, ?, ?)",
            [(painting_id, *source) for source in found.sources],
        )
    return True


def _paint(newsroom: Newsroom, due: _Due, found: Material, engine: Engine) -> str | None:
    """One painting: "" when stored, the reason of a failure, or None when it was no longer to be stored."""
    began = newsroom.clock()
    try:
        painted = engine(
            found.picture,
            [line.text for line in found.sentences],
            seed=zlib.crc32(due.editor_id.encode()),
            answer=due.entry_id is not None,
            timeout_s=newsroom.portal.painting_timeout_s,
        )
        reason = "too_few_words" if painted is None else ""
    except EngineFailed as failed:
        reason = str(failed)
    if not reason:
        return "" if _store(newsroom, due, found, painted) else None
    # The day on which it was begun, so that a try across midnight does not use up the next day too.
    newsroom.db.execute(
        "INSERT INTO painting_failure (kind, language, editor_id, entry_id, day, at, reason)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (due.kind, due.language, due.editor_id, due.entry_id, _day(newsroom, began), to_db(newsroom.clock()), reason),
    )
    return reason


def _open_answers(newsroom: Newsroom) -> list[_Due]:
    """The entries of open duels, newest duel first, in each language."""
    return [
        _Due(row["editor_id"], row["id"], language)
        for row in newsroom.db.execute(
            "SELECT entry.id, entry.editor_id FROM entry JOIN matchup ON matchup.id = entry.matchup_id"
            " WHERE matchup.state = 'published' AND matchup.voting_closes_at > ?"
            " ORDER BY matchup.published_at DESC, matchup.id DESC, entry.id",
            (to_db(newsroom.clock()),),
        ).fetchall()
        for language in _LANGUAGES
    ]


def _faces(db: sqlite3.Connection) -> list[_Due]:
    """Every face there could be: of each public portrait, in each language."""
    return [
        _Due(row["editor_id"], None, language)
        for row in db.execute("SELECT editor_id FROM portrait WHERE state = 'public' ORDER BY id").fetchall()
        for language in _LANGUAGES
    ]


def work_paintings(newsroom: Newsroom, engine: Engine = run_engine) -> str | None:
    """The timer's part of one firing: the answers of open duels, then a few faces.

    "made" when a painting was stored, else "failed", else "waiting" when something due is left for later;
    None when nothing was done or due.
    """
    delete_closed_answers(newsroom.db, newsroom.clock())
    config = newsroom.portal
    if config is None or not config.paintings_enabled:
        return None
    deadline = newsroom.clock() + timedelta(minutes=config.painting_minutes)
    answers = [due for due in _open_answers(newsroom) if _wanted(newsroom, due)]

    def age(due: _Due) -> tuple[bool, str]:
        stored = _stored(newsroom.db, due)
        return (False, "") if stored is None else (True, stored["painted_at"])

    faces = sorted((due for due in _faces(newsroom.db) if _wanted(newsroom, due)), key=age)
    made = failed = False
    waiting = len(faces) > config.painting_faces
    for due in answers + faces[: config.painting_faces]:
        if newsroom.clock() + timedelta(seconds=config.painting_timeout_s) > deadline:
            waiting = True
            break
        # Read afresh: the paintings before this one took their time.
        found = _material_of(newsroom, due)
        if found is None:
            continue
        reason = _paint(newsroom, due, found, engine)
        made = made or reason == ""
        failed = failed or bool(reason)
    if made:
        return "made"
    if failed:
        return "failed"
    return "waiting" if waiting else None


def said_reason(reason: str) -> str:
    """The stored reason of a failure in the owner's words; any other than these is a class name."""
    if reason == "too_few_words":
        return "too few words to paint with"
    return reason if reason in ("too slow", "stopped") else f"the painting program failed ({reason})"


def paint_faces(
    newsroom: Newsroom,
    editor_id: str | None,
    engine: Engine = run_engine,
    say: Callable[[str], None] | None = None,
) -> list[str]:
    """The owner's command: the faces of one model, or of all, anew. One line for each face and language.

    A failed one's line holds ": failed: ". The switch and the timer's limits are not the command's. `say` is given
    each line as soon as its face is done, so that an interrupt or an error loses none.
    """
    if newsroom.portal is None:
        raise ValueError("the settings of the paintings cannot be used")
    faces = [due for due in _faces(newsroom.db) if editor_id is None or due.editor_id == editor_id]
    if editor_id is not None and not faces:
        raise ValueError(f"{one_line(editor_id)} has no public portrait")
    lines = []
    for due in faces:
        found = _material_of(newsroom, due)
        reason = None if found is None else _paint(newsroom, due, found, engine)
        said = "nothing to paint" if reason is None else f"failed: {said_reason(reason)}" if reason else "painted"
        lines.append(f"face {one_line(due.editor_id)} {due.language}: {said}")
        if say is not None:
            say(lines[-1])
    return lines
