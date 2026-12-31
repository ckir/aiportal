"""What the front desk sends, made from the stores without Flask's request."""

import json
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from aiportal.frontdesk import face_store
from aiportal.frontdesk.face_store import FaceView
from aiportal.frontdesk.feed import display_name
from aiportal.frontdesk.interview_store import interviews_of, stored_names
from aiportal.frontdesk.portrait_store import PortraitView, public_portraits
from aiportal.frontdesk.reading import Reading, duel_readings
from aiportal.frontdesk.store import EntryView, MatchupView, closed_entries_of
from aiportal.frontdesk.texts import named
from aiportal.roster import Roster
from aiportal.translations import Piece, shown

_PORTRAIT_LABEL = named("piece_portrait")
_DUEL_LABEL = named("piece_duel")
_INTERVIEW_LABEL = named("piece_interview")
_EDITOR = named("editor")
_SHARE_ONE = named("share_one")
_SHARE_MANY = named("share_many")
_SKIPPED = named("skipped")
_ALREADY_VOTED = named("already_voted")
_VOTE_COUNTED = named("vote_counted")
_DURATION = named("duration")
_ANSWER_PAINTING_ALT = named("answer_painting_alt")
_FACE_ALT = named("face_alt")
_PORTRAIT_ALT = named("portrait_alt")
# Control characters but for tab, newline and carriage return.
_CONTROLS = dict.fromkeys((*range(0x09), 0x0B, 0x0C, *range(0x0E, 0x20), *range(0x7F, 0xA0)))


def without_controls(value: object) -> object:
    """Applied to everything a template prints and to every text in the stroke data.
    `translate` keeps escaped text marked as escaped."""
    return value.translate(_CONTROLS) if isinstance(value, str) else value


@contextmanager
def snapshot(db: sqlite3.Connection) -> Iterator[None]:
    """All reads inside see the database as it was at the first of them."""
    db.execute("BEGIN")
    try:
        yield
    finally:
        if db.in_transaction:  # SQLite has already rolled back after some errors
            db.execute("ROLLBACK")


def said(en: str, el: str | None, language: str) -> tuple[str, str]:
    """A stored wording for a page in `language`, and the language it is in: English where no Greek is stored."""
    return (el, "el") if language == "el" and el else (en, "en")


def visible(view: MatchupView, now: datetime) -> tuple[bool, bool]:
    """(authors shown, shares shown): the reveal rule."""
    closed = view.closed(now)
    return closed or view.reaction is not None, closed


def in_order(view: MatchupView, now: datetime, shuffle: Callable[[list[int]], None]) -> list[EntryView]:
    entries = {entry.id: entry for entry in view.entries}
    if view.reaction is not None:
        return [entries[entry_id] for entry_id in view.reaction.order]
    order = list(entries)
    if not view.closed(now):
        shuffle(order)
    return [entries[entry_id] for entry_id in order]


def names(db: sqlite3.Connection) -> dict[str, str]:
    """The stored names, for models that have left the roster: an interview's goes before a portrait's."""
    return {editor_id: portrait.display_name for editor_id, portrait in public_portraits(db).items()} | stored_names(db)


def has_profile(db: sqlite3.Connection, editor_id: str, now: datetime, roster: Roster) -> bool:
    """Whether the model's profile answers: the one rule for the page itself and for a link to it."""
    return (roster.get(editor_id) is not None  # first: a roster model needs no read
            or bool(closed_entries_of(db, editor_id, now)) or bool(interviews_of(db, editor_id))
            or editor_id in public_portraits(db))


def time_left(view: MatchupView, now: datetime, words: Callable[..., str]) -> str:
    minutes = max(0, int((view.voting_closes_at - now).total_seconds() // 60))
    return words(_DURATION, hours=minutes // 60, minutes=minutes % 60)


@dataclass(frozen=True)
class Picture:
    kind: str  # the class around it: "canvas" for an answer painting, "face", or "portrait" for a plain one
    source: str
    side: int  # its real width and height
    alt: str
    small: str | None = None  # a face's address at 240 pixels
    strokes: str | None = None  # the address of an answer painting's strokes


@dataclass(frozen=True)
class Card:
    heading: str
    link: str | None  # to the author's profile, once the author is shown
    reading: Reading
    picture: Picture | None  # as the link: nothing of it before the author is shown
    share: str | None
    chosen: bool


@dataclass(frozen=True)
class DuelPage:
    prompt: str
    prompt_language: str
    answers_language: str  # of every card alike: a duel is translated whole or not at all
    cards: tuple[Card, ...]
    reaction_line: str | None


def _share(votes: int, total: int, words: Callable[..., str]) -> str:
    return words(_SHARE_ONE if total == 1 else _SHARE_MANY, votes=votes, total=total)


def _reaction_line(view: MatchupView, words: Callable[..., str]) -> str | None:
    if view.reaction is None:
        return None
    if view.reaction.kind == "skip":
        return words(_SKIPPED)  # counted or not: a skip is not a vote that was lost
    return words(_VOTE_COUNTED if view.reaction.counted else _ALREADY_VOTED)


def _answer_painting(matchup_id: int, position: int, painted: str, name: str, *, words: Callable[..., str],
                     address: Callable[..., str], language: str) -> Picture:
    """`painted`: the language of the painting, `language` that of the page."""
    where = {"matchup_id": matchup_id, "position": position, "shown": painted}
    return Picture("canvas", address("answer_picture", **where), 720, words(_ANSWER_PAINTING_ALT, name=name),
                   strokes=address("answer_strokes", **where, language=language))


def _author_picture(editor_id: str, name: str, faces: dict[str, FaceView], portraits: dict[str, PortraitView],
                    words: Callable[..., str], address: Callable[..., str]) -> Picture | None:
    """The face, else the plain portrait, else none."""
    face, portrait = faces.get(editor_id), portraits.get(editor_id)
    if face is not None:
        middle, small = (address("face_picture", editor_id=editor_id, shown=face.language, size=size)
                         for size in ("middle", "small"))
        return Picture("face", middle, 640, words(_FACE_ALT, name=name), small=small)
    if portrait is not None:
        return Picture("portrait", address("portrait", portrait_id=portrait.id, small=False), 1024,
                       words(_PORTRAIT_ALT, model=name, painter=portrait.painter))
    return None


def duel_page(db: sqlite3.Connection, view: MatchupView, entries: Sequence[EntryView], *, now: datetime,
              roster: Roster, words: Callable[..., str], address: Callable[..., str], language: str) -> DuelPage:
    """Inside the snapshot in which `view` was read. `entries`: the view's, in this reader's order."""
    readings = duel_readings(db, view.id, language)
    answers_language = readings[entries[0].id].language
    authors, shares = visible(view, now)
    if authors:  # before that nothing about them is even looked up
        stored, portraits, faces = names(db), public_portraits(db), face_store.faces(db, language, now)
        # Never on a closed duel, though its paintings are deleted only later.
        painted = set() if shares else face_store.answer_views(db, view.id, answers_language, now)
    total = sum(entry.votes for entry in view.entries)
    chosen = None if view.reaction is None else view.reaction.entry_id
    cards = []
    for position, entry in enumerate(entries, 1):
        heading, link, picture = words(_EDITOR, position=position), None, None
        if authors:
            heading = display_name(roster, entry.editor_id, stored)
            if has_profile(db, entry.editor_id, now, roster):
                link = address("profile", editor_id=entry.editor_id, language=language)
            if entry.id in painted:
                picture = _answer_painting(view.id, position, answers_language, heading, words=words, address=address,
                                           language=language)
            else:
                picture = _author_picture(entry.editor_id, heading, faces, portraits, words, address)
        cards.append(Card(heading, link, readings[entry.id], picture,
                          _share(entry.votes, total, words) if shares else None, entry.id == chosen))
    return DuelPage(*said(view.prompt_text, view.prompt_text_el, language), answers_language, tuple(cards),
                    _reaction_line(view, words))


def _label(db: sqlite3.Connection, kind: str, number: int, words: Callable[..., str], language: str) -> str | None:
    """What a piece is called on a page in `language`; None when no visitor can see the piece."""
    if not shown(db, Piece(kind, number)):
        return None
    if kind == "portrait":
        return words(_PORTRAIT_LABEL)
    if kind == "duel":
        sql, name = "SELECT prompt_text, prompt_text_el FROM matchup WHERE id = ?", _DUEL_LABEL
    else:
        sql, name = "SELECT group_title, group_title_el FROM interview WHERE id = ?", _INTERVIEW_LABEL
    english, greek = db.execute(sql, (number,)).fetchone()
    return words(name, title=said(english, greek, language)[0])


def stroke_data(db: sqlite3.Connection, stored: dict, *, editor_id: str, words: Callable[..., str],
                address: Callable[..., str], language: str, position: int | None = None) -> str | None:
    """The JSON for the site's script, from the stored strokes of a painting; None when one of its pieces can no
    longer be seen. `position` is the answer's in this reader's order, for an answer painting only.

    No entry's number is sent: it would be the same for every reader."""
    pieces, marks = [], []  # marks: how the ids of a piece's sentences begin, None for an interview's
    for kind, number, *_ in stored["pieces"]:
        label = _label(db, kind, number, words, language)
        if label is None:
            return None
        if position is not None:
            href, mark = address("matchup", matchup_id=number, language=language), f"a{position}"
        elif kind == "interview":
            href, mark = address("interview", interview_id=number, language=language), None
        else:
            href = address("profile", editor_id=editor_id, language=language)
            mark = "w" if kind == "portrait" else f"d{number}"
        pieces.append([without_controls(label), href])
        marks.append(mark)
    return json.dumps(
        {
            "strokes": [
                [band, size, gap, dark, sentence, without_controls(text), points]
                for band, size, gap, dark, sentence, text, points in stored["strokes"]
            ],
            "sentences": [
                [without_controls(text), without_controls(original), piece, f"{marks[piece] or f'a{answer}'}-{place}"]
                for piece, answer, place, text, original in stored["sentences"]
            ],
            "pieces": pieces,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
