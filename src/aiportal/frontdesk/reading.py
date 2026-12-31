"""A published text as numbered sentences, in the original or in Greek. Reads only.

The sentences are those of `aiportal.sentences`: a painting and a translation count the same ones.
Which pieces a visitor may see is not decided here: the callers have asked before.
"""

import re
import sqlite3
from dataclasses import dataclass
from itertools import groupby

from aiportal.sentences import split
from aiportal.translations import (
    Piece,
    Translated,
    piece_of,
    public_translation,
    texts_of,
)

_WORD = re.compile(r"\S+")


@dataclass(frozen=True)
class Part:
    place: int  # from 0 in its text: the `place` of a painting's sentence
    text: str  # as it stands in the original, its line breaks kept; or the Greek line
    space: str  # what stands after it, as in the original; one blank after a Greek line


@dataclass(frozen=True)
class Reading:
    language: str  # of `paragraphs`
    paragraphs: tuple[tuple[Part, ...], ...]
    credit: str | None  # the stored translator, None for an original
    original: Reading | None  # the English of a translated text


def original(text: str) -> Reading:
    """The English as its author laid it out."""
    text = text.replace("\r\n", "\n")
    words = _WORD.finditer(text)
    spans = []  # paragraph, start, end
    # `split` joins white space, so each sentence is found again by counting its words.
    for sentence in split(text):
        found = [next(words) for _ in sentence.text.split()]
        spans.append((sentence.paragraph, found[0].start(), found[-1].end()))
    paragraphs = []
    for _, group in groupby(enumerate(spans), key=lambda one: one[1][0]):
        sentences = list(group)
        paragraphs.append(tuple(
            # The last of a paragraph has nothing after it: a blank line belongs to none.
            Part(place, text[start:end], text[end:spans[place + 1][1]] if place < sentences[-1][0] else "")
            for place, (_, start, end) in sentences
        ))
    return Reading("en", tuple(paragraphs), None, None)


def _greek(english: Reading, translation: Translated, text_id: int, language: str) -> Reading:
    """The Greek lines in the shape of the English: the same places and paragraphs."""
    lines = iter([line for _, _, line in translation.lines[text_id]])
    paragraphs = tuple(
        tuple(Part(part.place, next(lines), " ") for part in paragraph) for paragraph in english.paragraphs
    )
    return Reading(language, paragraphs, translation.translator, english)


def _readings(db: sqlite3.Connection, piece: Piece, texts: dict[int, tuple[int, str]],
              language: str) -> dict[int, Reading]:
    """`texts`: by the caller's key, the text's id in a translation and the English. All Greek or all English."""
    translation = None if language == "en" else public_translation(db, piece, language)
    readings = {}
    for key, (text_id, text) in texts.items():
        english = original(text)
        readings[key] = english if translation is None else _greek(english, translation, text_id, language)
    return readings


def duel_readings(db: sqlite3.Connection, matchup_id: int, language: str) -> dict[int, Reading]:
    """The answers of a duel by entry id."""
    piece = Piece("duel", matchup_id)
    try:
        texts = {text.id: (text.id, text.text) for text in texts_of(db, piece)}
    except OverflowError:  # a number that SQLite cannot hold
        return {}
    return _readings(db, piece, texts, language)


def interview_readings(db: sqlite3.Connection, interview_id: int, language: str) -> dict[int, Reading]:
    """The answers of an interview by position."""
    try:
        rows = db.execute(
            "SELECT position, id, text FROM interview_answer WHERE interview_id = ? AND text IS NOT NULL"
            " ORDER BY position",
            (interview_id,),
        )
    except OverflowError:  # a number that SQLite cannot hold
        return {}
    texts = {position: (answer_id, text) for position, answer_id, text in rows}
    return _readings(db, Piece("interview", interview_id), texts, language)


def portrait_reading(db: sqlite3.Connection, portrait_id: int, language: str) -> Reading | None:
    """The words of a painted portrait. A translation belongs to the first portrait with the same words."""
    try:
        piece = piece_of(db, "portrait", portrait_id)
    except ValueError:  # unknown, or not yet painted
        return None
    texts = {text.id: (text.id, text.text) for text in texts_of(db, piece)}
    return _readings(db, piece, texts, language).get(piece.id)


def opening(reading: Reading, words: int = 28) -> str:
    """The first words on one line, with "…" when there are more."""
    found = [word for paragraph in reading.paragraphs for part in paragraph for word in part.text.split()]
    return " ".join(found[:words]) + ("…" if len(found) > words else "")
