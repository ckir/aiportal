"""What the front desk sends, made from the stores without Flask's request."""

import json
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime

from aiportal.frontdesk import face_store
from aiportal.frontdesk.face_store import FaceView
from aiportal.frontdesk.feed import display_name
from aiportal.frontdesk.interview_store import (
    InterviewLine,
    answers_to,
    interviews_of,
    load_interview,
    stored_names,
)
from aiportal.frontdesk.portrait_store import PortraitView, public_portraits
from aiportal.frontdesk.reading import (
    Reading,
    duel_readings,
    interview_readings,
    opening,
    original,
    portrait_reading,
)
from aiportal.frontdesk.store import (
    ClosedEntry,
    EntryView,
    MatchupView,
    closed_entries_of,
)
from aiportal.frontdesk.texts import named, text, translated_by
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
_FACE_WORDS_ENGLISH = named("face_words_english")
_PORTRAIT_CREDIT = named("portrait_credit")
_REPAINTED = named("repainted")
_CLOSES_IN = named("closes_in")
_OPEN = named("open")
_CLOSED = named("closed")
_RECENT_RESULTS = 10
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


def too_few(view: MatchupView, now: datetime, min_votes: int) -> bool:
    """Whether a closed duel has too few counted votes to count."""
    return visible(view, now)[1] and sum(entry.votes for entry in view.entries) < min_votes


def in_order(view: MatchupView, now: datetime, shuffle: Callable[[list[int]], None]) -> list[EntryView]:
    entries = {entry.id: entry for entry in view.entries}
    if view.reaction is not None:
        return [entries[entry_id] for entry_id in view.reaction.order]
    order = list(entries)
    if not view.closed(now):
        shuffle(order)
    return [entries[entry_id] for entry_id in order]


def _names(portraits: dict[str, PortraitView], interviewed: dict[str, str]) -> dict[str, str]:
    """An interview's name goes before a portrait's."""
    return {editor_id: portrait.display_name for editor_id, portrait in portraits.items()} | interviewed


def names(db: sqlite3.Connection) -> dict[str, str]:
    """The stored names, for models that have left the roster."""
    return _names(public_portraits(db), stored_names(db))


def _answers(editor_id: str, roster: Roster, entries: Callable[[], Sequence[ClosedEntry]],
             interviews: Callable[[], Sequence[InterviewLine]],
             portraits: Callable[[], dict[str, PortraitView]]) -> bool:
    """The rule of `has_profile`. Each of the three is asked for only when those before it say nothing."""
    return (roster.get(editor_id) is not None  # first: a roster model needs no read
            or bool(entries()) or bool(interviews()) or editor_id in portraits())


def has_profile(db: sqlite3.Connection, editor_id: str, now: datetime, roster: Roster) -> bool:
    """Whether the model's profile answers: the one rule for the page itself and for a link to it."""
    return _answers(editor_id, roster, lambda: closed_entries_of(db, editor_id, now),
                    lambda: interviews_of(db, editor_id), lambda: public_portraits(db))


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
    large: str | None = None  # a face's address at 1120 pixels
    strokes: str | None = None  # the address of a "canvas" painting's strokes
    language: str | None = None  # of the words in a face on its model's page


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
        middle, small = (_face_address(face, size, address) for size in ("middle", "small"))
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


def small_picture(editor_id: str, name: str, faces: dict[str, FaceView], portraits: dict[str, PortraitView],
                  words: Callable[..., str], address: Callable[..., str]) -> Picture | None:
    """For a list of models: the small face, else the small plain portrait, else none."""
    face, portrait = faces.get(editor_id), portraits.get(editor_id)
    if face is not None:
        return Picture("face", _face_address(face, "small", address), 240, words(_FACE_ALT, name=name))
    if portrait is not None:
        return Picture("portrait", address("portrait", portrait_id=portrait.id, small=True), 192,
                       words(_PORTRAIT_ALT, model=name, painter=portrait.painter))
    return None


@dataclass(frozen=True)
class Line:
    """A duel or an interview in a list."""
    link: str
    title: str
    title_language: str
    published_at: datetime
    note: str | None  # what stands after the date


@dataclass(frozen=True)
class Opening:
    """The beginning of an answer. It holds nothing else, so that nothing about an author can be sent."""
    heading: str  # "Editor n"; the author's name once the duel is closed
    text: str
    share: str | None


@dataclass(frozen=True)
class FrontDuel:
    line: Line
    open: bool
    openings: tuple[Opening, ...]
    openings_language: str  # of all alike
    too_few: bool
    credit: str | None  # one for all: a duel is translated whole
    original: str | None  # the address of the English duel, for translated openings


@dataclass(frozen=True)
class LargeFace:
    name: str
    link: str
    place: int | None  # of the close detail
    picture: Picture
    near: Picture | None  # None with `place`
    credit: str | None


@dataclass(frozen=True)
class SmallFace:
    name: str
    link: str
    picture: Picture


@dataclass(frozen=True)
class FrontPage:
    published: bool
    duel: FrontDuel | None
    others: tuple[Line, ...]  # the other open duels
    large: LargeFace | None
    faces: tuple[SmallFace, ...]  # of the other models
    latest: Line | None
    recent: tuple[Line, ...]


def _duel_line(view: MatchupView, note: str, address: Callable[..., str], language: str) -> Line:
    return Line(address("matchup", matchup_id=view.id, language=language),
                *said(view.prompt_text, view.prompt_text_el, language), view.published_at, note)


def arena_lines(views: Sequence[MatchupView], *, now: datetime, words: Callable[..., str],
                address: Callable[..., str], language: str) -> list[Line]:
    return [_duel_line(view, words(_CLOSED if visible(view, now)[1] else _OPEN), address, language) for view in views]


def _front_duel(db: sqlite3.Connection, view: MatchupView, line: Line, *, now: datetime, min_votes: int,
                shuffle: Callable[[list[int]], None], name_of: Callable[[str], str], words: Callable[..., str],
                address: Callable[..., str], language: str) -> FrontDuel:
    """`view` without a reader's reaction: a voter sees what everyone sees."""
    closed = visible(view, now)[1]
    readings = duel_readings(db, view.id, language)
    total = sum(entry.votes for entry in view.entries)
    entries = in_order(view, now, shuffle)
    openings = tuple(
        Opening(name_of(entry.editor_id) if closed else words(_EDITOR, position=position),
                opening(readings[entry.id]), _share(entry.votes, total, words) if closed else None)
        for position, entry in enumerate(entries, 1)
    )
    first = readings[entries[0].id]
    translated = first.credit is not None
    return FrontDuel(line, not closed, openings, first.language, too_few(view, now, min_votes),
                     translated_by((first.credit,), language) if translated else None,
                     address("matchup", matchup_id=view.id, language="en") if translated else None)


def _face_address(face: FaceView, size: str, address: Callable[..., str]) -> str:
    # The painting's own language: it may be the English one on a Greek page.
    return address("face_picture", editor_id=face.editor_id, shown=face.language, size=size)


def _whose_words(face: FaceView, words: Callable[..., str], language: str) -> str | None:
    """What a Greek page says of the words in a face; an English page has nothing to say."""
    if language == "en":
        return None
    return words(_FACE_WORDS_ENGLISH) if face.language == "en" else translated_by(face.credits, language)


def _large_face(face: FaceView, name: str, words: Callable[..., str], address: Callable[..., str],
                language: str) -> LargeFace:
    return LargeFace(name, address("profile", editor_id=face.editor_id, language=language), face.near_place,
                     Picture("face", _face_address(face, "middle", address), 640, words(_FACE_ALT, name=name),
                             large=_face_address(face, "large", address)),
                     # Without a text: the same face is not announced twice.
                     None if face.near_place is None
                     else Picture("near", _face_address(face, "near", address), 720, ""),
                     _whose_words(face, words, language))


def front_page(db: sqlite3.Connection, views: Sequence[MatchupView], latest: InterviewLine | None, *, now: datetime,
               day: date, roster: Roster, min_votes: int, shuffle: Callable[[list[int]], None],
               words: Callable[..., str], address: Callable[..., str], language: str) -> FrontPage:
    """Inside the snapshot in which `views`, newest first, and `latest` were read. `day`: the site's."""
    stored = names(db)
    faces = face_store.faces(db, language, now)

    def name_of(editor_id: str) -> str:
        return display_name(roster, editor_id, stored)

    def authors(view: MatchupView) -> str:
        return ", ".join(name_of(entry.editor_id) for entry in view.entries)

    opened = [view for view in views if not visible(view, now)[1]]
    closed = [view for view in views if visible(view, now)[1]]
    closed.sort(key=lambda view: view.voting_closes_at, reverse=True)
    open_lines = [_duel_line(view, words(_CLOSES_IN, time=time_left(view, now, words)), address, language)
                  for view in opened]
    closed_lines = [_duel_line(view, authors(view), address, language) for view in closed[:_RECENT_RESULTS]]
    duel = None
    if views:
        # The open one published last; with none open, the one that closed last.
        duel = _front_duel(db, (opened or closed)[0], (open_lines or closed_lines)[0], now=now, min_votes=min_votes,
                           shuffle=shuffle, name_of=name_of, words=words, address=address, language=language)
    # By the day alone, never by who writes in the open duel.
    large = face_store.face_of_day(faces, day)
    others = sorted((name_of(face.editor_id).casefold(), face.editor_id) for face in faces.values() if face != large)
    return FrontPage(
        published=bool(views or latest or faces),
        duel=duel,
        others=tuple(open_lines[1:]),
        large=None if large is None else _large_face(large, name_of(large.editor_id), words, address, language),
        faces=tuple(
            # Without a text: the name stands beside it.
            SmallFace(name_of(editor_id), address("profile", editor_id=editor_id, language=language),
                      Picture("face", _face_address(faces[editor_id], "small", address), 240, ""))
            for _, editor_id in others
        ),
        latest=None if latest is None else _interview_line(latest, address, language),
        # The one shown above is not repeated.
        recent=tuple(closed_lines if opened else closed_lines[1:]),
    )


def _interview_line(interview: InterviewLine, address: Callable[..., str], language: str, *,
                    with_name: bool = True) -> Line:
    title, title_language = said(interview.group_title, interview.group_title_el, language)
    return Line(address("interview", interview_id=interview.id, language=language),
                f"{interview.display_name}: {title}" if with_name else title, title_language,
                interview.published_at, None)


def interview_lines(interviews: Sequence[InterviewLine], *, address: Callable[..., str], language: str) -> list[Line]:
    return [_interview_line(interview, address, language) for interview in interviews]


@dataclass(frozen=True)
class Wording:
    """A question or a title. Two are equal when a reader of the page sees the same."""
    text: str
    language: str
    beneath: str | None  # on an English page the Greek, which its author wrote


def _wording(en: str, el: str, language: str) -> Wording:
    return Wording(*said(en, el, language), (el or None) if language == "en" else None)


@dataclass(frozen=True)
class Portrait:
    picture: Picture  # the painting, else the plain portrait
    credit: str
    plain: str | None  # the plain portrait's address, when the painting is shown
    reading: Reading


@dataclass(frozen=True)
class ClosedAnswer:
    line: Line
    prefix: str  # of its sentences' ids, as `stroke_data` names them
    reading: Reading


@dataclass(frozen=True)
class ModelPage:
    name: str
    maker: str | None
    family: str | None
    portrait: Portrait | None
    interviews: tuple[Line, ...]
    answers: tuple[ClosedAnswer, ...]


def _portrait(db: sqlite3.Connection, portrait: PortraitView, face: FaceView | None, name: str, *,
              words: Callable[..., str], address: Callable[..., str], language: str) -> Portrait:
    plain = address("portrait", portrait_id=portrait.id, small=False)
    credit = words(_PORTRAIT_CREDIT, name=name, painter=portrait.painter)
    reading = portrait_reading(db, portrait.id, language)
    if face is None:
        picture = Picture("portrait", plain, 1024, words(_PORTRAIT_ALT, model=name, painter=portrait.painter))
        return Portrait(picture, credit, None, reading)
    picture = Picture("canvas", _face_address(face, "middle", address), 640, words(_FACE_ALT, name=name),
                      large=_face_address(face, "large", address),
                      strokes=address("face_strokes", editor_id=face.editor_id, shown=face.language,
                                      language=language),
                      language=face.language)
    sentences = (credit, words(_REPAINTED), _whose_words(face, words, language))
    return Portrait(picture, " ".join(filter(None, sentences)), plain, reading)


def _closed_answer(db: sqlite3.Connection, entry: ClosedEntry, address: Callable[..., str],
                   language: str) -> ClosedAnswer:
    # On an English page the text is at hand: nothing more is read.
    reading = (original(entry.text) if language == "en"
               else duel_readings(db, entry.matchup_id, language)[entry.entry_id])
    line = Line(address("matchup", matchup_id=entry.matchup_id, language=language),
                *said(entry.prompt_text, entry.prompt_text_el, language), entry.published_at, None)
    return ClosedAnswer(line, f"d{entry.matchup_id}-", reading)


def model_page(db: sqlite3.Connection, editor_id: str, *, now: datetime, roster: Roster, words: Callable[..., str],
               address: Callable[..., str], language: str) -> ModelPage | None:
    """Inside a snapshot. None for a model that has no page."""
    entries, interviews = closed_entries_of(db, editor_id, now), interviews_of(db, editor_id)
    portraits = public_portraits(db)
    if not _answers(editor_id, roster, lambda: entries, lambda: interviews, lambda: portraits):
        return None
    # The newest interview comes first, and its name is the one kept.
    name = display_name(roster, editor_id,
                        _names(portraits, {editor_id: interviews[0].display_name} if interviews else {}))
    portrait = portraits.get(editor_id)
    # All three carry a maker and a family.
    maker = roster.get(editor_id) or (interviews[0] if interviews else portrait)
    # A face is shown only while its portrait is public.
    face = face_store.faces(db, language, now).get(editor_id)
    return ModelPage(
        name,
        None if maker is None else maker.maker,
        None if maker is None else maker.family,
        None if portrait is None else _portrait(db, portrait, face, name, words=words, address=address,
                                                language=language),
        tuple(_interview_line(interview, address, language, with_name=False) for interview in interviews),
        # Of closed duels only: an open one's author is nobody's to know.
        tuple(_closed_answer(db, entry, address, language) for entry in entries),
    )


@dataclass(frozen=True)
class InterviewAnswer:
    position: int
    link: str  # to the question
    question: Wording
    reading: Reading


@dataclass(frozen=True)
class InterviewPage:
    line: InterviewLine
    title: Wording
    picture: Picture | None
    answers: tuple[InterviewAnswer, ...]
    answers_language: str  # of all alike: an interview is translated whole or not at all
    others: tuple[InterviewLine, ...]


def interview_page(db: sqlite3.Connection, interview_id: int, *, now: datetime, words: Callable[..., str],
                   address: Callable[..., str], language: str) -> InterviewPage | None:
    """Inside a snapshot. None for an interview that no visitor may see."""
    view = load_interview(db, interview_id)
    if view is None:
        return None
    line = view.line
    readings = interview_readings(db, interview_id, language)
    answers = tuple(
        InterviewAnswer(answer.position, address("question", question_id=answer.question_id, language=language),
                        _wording(answer.question, answer.question_el, language), readings[answer.position])
        for answer in view.answers
    )
    return InterviewPage(
        line,
        _wording(line.group_title, line.group_title_el, language),
        small_picture(line.editor_id, line.display_name, face_store.faces(db, language, now), public_portraits(db),
                      words, address),
        answers,
        answers[0].reading.language if answers else language,
        view.others,
    )


@dataclass(frozen=True)
class AnswerToQuestion:
    line: InterviewLine
    title: Wording
    reworded: Wording | None  # the question as this model was asked it, where the page's heading differs
    reading: Reading


@dataclass(frozen=True)
class QuestionPage:
    question: Wording  # the newest
    answers: tuple[AnswerToQuestion, ...]


def question_page(db: sqlite3.Connection, question_id: str, *, language: str) -> QuestionPage | None:
    """Inside a snapshot. None for a question without an answer that a visitor may see."""
    answers = answers_to(db, question_id)
    if not answers:
        return None
    wordings = [_wording(answer.question, answer.question_el, language) for answer in answers]
    return QuestionPage(wordings[0], tuple(
        AnswerToQuestion(
            answer.line,
            _wording(answer.line.group_title, answer.line.group_title_el, language),
            None if wording == wordings[0] else wording,
            # On an English page the text is at hand: the rest of the interview is not read.
            original(answer.text) if language == "en"
            else interview_readings(db, answer.line.id, language)[answer.position],
        )
        for answer, wording in zip(answers, wordings, strict=True)
    ))


def _label(db: sqlite3.Connection, kind: str, number: int, words: Callable[..., str],
           language: str) -> tuple[str, str] | None:
    """What a piece is called on a page in `language`, and the language the whole label is in: English where the
    title is stored in no other. None when no visitor can see the piece."""
    if not shown(db, Piece(kind, number)):
        return None
    if kind == "portrait":
        return words(_PORTRAIT_LABEL), language
    if kind == "duel":
        sql, name = "SELECT prompt_text, prompt_text_el FROM matchup WHERE id = ?", _DUEL_LABEL
    else:
        sql, name = "SELECT group_title, group_title_el FROM interview WHERE id = ?", _INTERVIEW_LABEL
    english, greek = db.execute(sql, (number,)).fetchone()
    title, title_language = said(english, greek, language)
    return text(name, title_language, title=title), title_language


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
        words_of_label, label_language = label
        pieces.append([without_controls(words_of_label), href, label_language])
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
