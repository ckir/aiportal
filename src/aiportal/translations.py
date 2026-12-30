"""The translations into Greek: a model that never writes for the site translates what is published.

A piece (a duel, an interview, a portrait) is public in Greek whole or not at all, and of one translator.
Each row of a translation or of a failure names its language; a translator's rest is for all of them.
A translator is stored under its name; its id stands only in the `attempt` rows.
No gateway call is made inside a transaction.
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from aiportal.db import from_db, to_db, transaction
from aiportal.gateway import Attempt
from aiportal.newsroom import Newsroom, _clean, _close_attempt, _open_attempt
from aiportal.portal_config import Translator
from aiportal.roster import authorship_ok
from aiportal.sentences import Sentence, split
from aiportal.translation_text import check, parts, read, request

# Greek alone is made and shown: the request and the checks are for Greek.
GREEK = "el"  # the one language of the timer's work
TRANSLATED_LANGUAGES = (GREEK,)
# A portrait's words answer no stored question: what the translators were tried with.
PORTRAIT_TITLE = "Who would you be as a human being?"
# A translator that refuses an older piece for this long gives way to the next.
_GIVE_WAY_AFTER = timedelta(hours=24)

_Pairs = list[list]  # [[paragraph, original sentence, Greek line], ...]


@dataclass(frozen=True)
class Piece:
    kind: Literal["duel", "interview", "portrait"]
    id: int  # a matchup, an interview, or the first painted portrait with these words


@dataclass(frozen=True)
class Text:
    id: int  # an entry, an interview answer, or the piece's portrait
    title: str
    text: str


@dataclass(frozen=True)
class Translated:
    id: int
    translator: str
    lines: dict[int, tuple[tuple[int, str, str], ...]]  # by text id: paragraph, original sentence, Greek line


@dataclass(frozen=True)
class TranslationMade:
    translation_id: int
    public: bool  # False when the owner's later word, or a hidden piece, stands in its way


@dataclass(frozen=True)
class TranslationFailed:
    reason: str  # this program's own words


@dataclass(frozen=True)
class TranslationUnreached:
    """The gateway was not reached: nothing is noted."""


class _Unreached(Exception):
    pass


class _OutOfTime(Exception):
    """No further call could end within the firing's minutes for translating."""


def piece_of(db: sqlite3.Connection, kind: str, number: int) -> Piece:
    """The piece that the owner names by a kind and a number; `ValueError` where there is none."""
    if kind == "duel":
        sql, what = "SELECT id FROM matchup WHERE id = ? AND state = 'published'", "published duel"
    elif kind == "interview":
        sql, what = "SELECT id FROM interview WHERE id = ? AND state = 'published'", "published interview"
    elif kind == "portrait":
        sql = (
            "SELECT min(first.id) FROM portrait AS named JOIN portrait AS first"
            " ON first.editor_id = named.editor_id AND first.words = named.words AND first.state != 'words'"
            " WHERE named.id = ? AND named.state != 'words'"
        )
        what = "painted portrait"
    else:
        raise ValueError(f"there is no kind of piece {kind!r}")
    try:
        found = db.execute(sql, (number,)).fetchone()
    except OverflowError:  # a number that SQLite cannot hold
        found = None
    if found is None or found[0] is None:
        raise ValueError(f"there is no {what} {number}")
    return Piece(kind, found[0])


def texts_of(db: sqlite3.Connection, piece: Piece) -> list[Text]:
    """The texts of a piece in stored order."""
    if piece.kind == "duel":
        sql = (
            "SELECT entry.id, matchup.prompt_text, entry.text FROM entry"
            " JOIN matchup ON matchup.id = entry.matchup_id WHERE matchup.id = ? ORDER BY entry.id"
        )
    elif piece.kind == "interview":
        sql = (
            "SELECT id, question, text FROM interview_answer WHERE interview_id = ? AND text IS NOT NULL"
            " ORDER BY position"
        )
    else:
        row = db.execute("SELECT words FROM portrait WHERE id = ?", (piece.id,)).fetchone()
        return [] if row is None else [Text(piece.id, PORTRAIT_TITLE, row[0])]
    return [Text(*row) for row in db.execute(sql, (piece.id,))]


def public_translation(db: sqlite3.Connection, piece: Piece, language: str = GREEK) -> Translated | None:
    """The piece's public translation into one language, whole or not at all."""
    row = db.execute(
        "SELECT id, translator FROM translation WHERE kind = ? AND piece_id = ? AND language = ? AND state = 'public'",
        (piece.kind, piece.id, language),
    ).fetchone()
    texts = texts_of(db, piece)
    if row is None or not texts:
        return None
    translation_id, translator = row
    lines = {}
    for text in texts:
        stored = db.execute(
            "SELECT pairs FROM translation_part WHERE translation_id = ? AND text_id = ? ORDER BY part",
            (translation_id, text.id),
        ).fetchall()
        pairs = tuple(tuple(pair) for part in stored for pair in json.loads(part[0]))
        if [pair[1] for pair in pairs] != [sentence.text for sentence in split(text.text)]:
            return None
        lines[text.id] = pairs
    return Translated(translation_id, translator, lines)


def shown(db: sqlite3.Connection, piece: Piece) -> bool:
    """Whether a visitor can see the piece now."""
    if piece.kind == "duel":
        sql = "SELECT 1 FROM matchup WHERE id = ? AND state = 'published'"
    elif piece.kind == "interview":
        sql = "SELECT 1 FROM interview WHERE id = ? AND state = 'published' AND withdrawn_at IS NULL"
    else:
        # The piece's own row may have been replaced by a new painting of the same words.
        sql = (
            "SELECT 1 FROM portrait AS first JOIN portrait AS public ON public.editor_id = first.editor_id"
            " AND public.words = first.words AND public.state = 'public' WHERE first.id = ?"
        )
    return db.execute(sql, (piece.id,)).fetchone() is not None


def _open_duels(newsroom: Newsroom) -> list[Piece]:
    """Those whose voting is still on, newest first."""
    return [
        Piece("duel", row[0])
        for row in newsroom.db.execute(
            "SELECT id FROM matchup WHERE state = 'published' AND voting_closes_at > ?"
            " ORDER BY published_at DESC, id DESC",
            (to_db(newsroom.clock()),),
        )
    ]


def _older_pieces(newsroom: Newsroom) -> list[Piece]:
    """Closed duels, visible interviews and public portraits, newest first."""
    db = newsroom.db
    dated = [
        (row[1] or "", Piece("duel", row[0]))
        for row in db.execute(
            "SELECT id, published_at FROM matchup WHERE state = 'published'"
            " AND (voting_closes_at IS NULL OR voting_closes_at <= ?)",
            (to_db(newsroom.clock()),),
        )
    ]
    dated += [
        (row[1], Piece("interview", row[0]))
        for row in db.execute(
            "SELECT id, published_at FROM interview WHERE state = 'published' AND withdrawn_at IS NULL"
        )
    ]
    # By the age of the words: painting them again does not make a portrait new.
    dated += [
        (row[1], piece_of(db, "portrait", row[0]))
        for row in db.execute("SELECT id, words_at FROM portrait WHERE state = 'public'")
    ]
    return [piece for _, piece in sorted(dated, key=lambda one: (one[0], one[1].id), reverse=True)]


def _wanted(db: sqlite3.Connection, piece: Piece, language: str) -> bool:
    """The timer's to translate: no public translation, and none that the owner has withdrawn."""
    return (
        db.execute(
            "SELECT 1 FROM translation WHERE kind = ? AND piece_id = ? AND language = ?"
            " AND state IN ('public', 'withdrawn')",
            (piece.kind, piece.id, language),
        ).fetchone()
        is None
    )


def _making(db: sqlite3.Connection, piece: Piece, language: str) -> sqlite3.Row | None:
    return db.execute(
        "SELECT * FROM translation WHERE kind = ? AND piece_id = ? AND language = ? AND state = 'making'",
        (piece.kind, piece.id, language),
    ).fetchone()


def used_up(
    db: sqlite3.Connection, piece: Piece, language: str, translator: Translator, tries: int
) -> bool:
    """Whether the timer has no try left with this translator. A command's failures cost it none."""
    failures = db.execute(
        "SELECT count(*) FROM translation_failure WHERE kind = ? AND piece_id = ? AND language = ?"
        " AND translator = ? AND refusal = 0 AND made_by = 'timer'",
        (piece.kind, piece.id, language, translator.name),
    ).fetchone()[0]
    return failures >= tries


def _resting_until(newsroom: Newsroom, translator: Translator) -> datetime | None:
    """The time the translator named, while it has not come."""
    row = newsroom.db.execute("SELECT until FROM translator_rest WHERE translator = ?", (translator.name,)).fetchone()
    until = None if row is None else from_db(row[0])
    return until if until is not None and until > newsroom.clock() else None


def _ask(newsroom: Newsroom, translator: Translator, kind: str, title: str, numbered: list) -> tuple[int, Attempt]:
    """One streamed call with its `attempt` row, which the caller closes."""
    attempt_id = _open_attempt(newsroom, translator.id, "translation")
    reply = newsroom.client.complete(
        translator.id,
        [{"role": "user", "content": request(kind, title, numbered)}],
        purpose="translation",
        max_tokens=newsroom.portal.translation_max_tokens,
        timeout_s=newsroom.portal.translation_timeout_s,
        stream=True,
        temperature=0.3,
    )
    return attempt_id, reply


def _judge(
    newsroom: Newsroom,
    translator: Translator,
    kind: str,
    sentences: tuple[Sentence, ...],
    numbers: range,
    reply: Attempt,
    before: _Pairs,
) -> tuple[_Pairs, list[str]]:
    """The pairs of an answered call and its failure codes. `before` are the pairs of the text's earlier parts."""
    if not authorship_ok(translator, reply.routed_via):
        return [], ["wrong_translator"]
    lines, codes = read(_clean(reply.text or ""), reply.finish_reason, numbers)
    if codes:
        return [], codes
    pairs = [
        [sentences[number - 1].paragraph, sentences[number - 1].text, line] for number, line in zip(numbers, lines)
    ]
    whole = before + pairs
    if len(whole) == len(sentences):
        names = (*newsroom.roster.names(), *newsroom.portal.greek_names) if kind == "duel" else None
        codes = check([sentence.text for sentence in sentences], [pair[2] for pair in whole], names)
    return pairs, codes


def _reason(reply: Attempt) -> str:
    if reply.outcome == "error" and reply.status_code is not None:
        return f"error {reply.status_code}"
    return reply.outcome


def _note_failure(
    newsroom: Newsroom,
    piece: Piece,
    language: str,
    translator: Translator,
    reason: str,
    made_by: str,
    *,
    refusal: bool = False,
) -> None:
    newsroom.db.execute(
        "INSERT INTO translation_failure (kind, piece_id, language, translator, at, reason, refusal, made_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (piece.kind, piece.id, language, translator.name, to_db(newsroom.clock()), reason, refusal, made_by),
    )


def _take_reply(
    newsroom: Newsroom,
    attempt_id: int,
    reply: Attempt,
    piece: Piece,
    language: str,
    translator: Translator,
    made_by: str,
    sentences: tuple[Sentence, ...],
    numbers: range,
    before: _Pairs,
) -> tuple[_Pairs, str]:
    """Close the attempt of a call that was not refused, and note its failure; inside the caller's transaction.

    The reason is empty for a part that passed. Pairs beside a reason: the check of the whole text failed.
    """
    pairs, codes = [], None
    if reply.outcome == "answered":
        pairs, codes = _judge(newsroom, translator, piece.kind, sentences, numbers, reply, before)
        reason = ",".join(codes)
    else:
        reason = _reason(reply)
    _close_attempt(newsroom, attempt_id, reply, codes, codes == [])
    if reason:
        _note_failure(newsroom, piece, language, translator, reason, made_by)
    return pairs, reason


def _note_refusal(
    newsroom: Newsroom,
    attempt_id: int,
    piece: Piece,
    language: str,
    translator: Translator,
    reply: Attempt,
    made_by: str,
) -> None:
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, accepted=False)
        _note_failure(newsroom, piece, language, translator, "refused", made_by, refusal=True)
        if reply.retry_at is not None:
            newsroom.db.execute(
                "INSERT INTO translator_rest (translator, until) VALUES (?, ?)"
                " ON CONFLICT (translator) DO UPDATE SET until = excluded.until",
                (translator.name, to_db(reply.retry_at)),
            )


def _close_unreached(newsroom: Newsroom, attempt_id: int, reply: Attempt) -> None:
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, accepted=False)


def _insert_translation(
    newsroom: Newsroom, piece: Piece, language: str, translator: str, state: str, made_by: str, started_at: str
) -> int:
    """Inside the caller's transaction, or one statement on its own."""
    now = to_db(newsroom.clock())
    finished_at = None if state == "making" else now
    return newsroom.db.execute(
        "INSERT INTO translation"
        " (kind, piece_id, language, translator, state, made_by, started_at, finished_at, changed_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (piece.kind, piece.id, language, translator, state, made_by, started_at, finished_at, now),
    ).lastrowid


def _insert_part(
    newsroom: Newsroom,
    translation_id: int,
    text_id: int,
    part: int,
    count: int,
    pairs: _Pairs,
    routed_via: str,
) -> None:
    newsroom.db.execute(
        "INSERT INTO translation_part (translation_id, text_id, part, parts, pairs, routed_via, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            translation_id,
            text_id,
            part,
            count,
            json.dumps(pairs, ensure_ascii=False),
            routed_via,
            to_db(newsroom.clock()),
        ),
    )


def _drop_making(newsroom: Newsroom, piece: Piece, language: str) -> None:
    newsroom.db.execute(
        "DELETE FROM translation WHERE kind = ? AND piece_id = ? AND language = ? AND state = 'making'",
        (piece.kind, piece.id, language),
    )


def _replace_public(newsroom: Newsroom, piece: Piece, language: str) -> None:
    newsroom.db.execute(
        "UPDATE translation SET state = 'replaced', changed_at = ? WHERE kind = ? AND piece_id = ?"
        " AND language = ? AND state = 'public'",
        (to_db(newsroom.clock()), piece.kind, piece.id, language),
    )


def _kept_parts(newsroom: Newsroom, translation_id: int, text_id: int, sentences, ranges) -> dict[int, _Pairs]:
    """The finished parts of one text, by number. All are dropped if the text would now be cut otherwise."""
    kept = {}
    for part, count, pairs in newsroom.db.execute(
        "SELECT part, parts, pairs FROM translation_part WHERE translation_id = ? AND text_id = ? ORDER BY part",
        (translation_id, text_id),
    ):
        pairs = json.loads(pairs)
        if count != len(ranges) or [pair[1] for pair in pairs] != [sentences[n - 1].text for n in ranges[part - 1]]:
            newsroom.db.execute(
                "DELETE FROM translation_part WHERE translation_id = ? AND text_id = ?", (translation_id, text_id)
            )
            return {}
        kept[part] = pairs
    return kept


class _Firing:
    """What one firing's work has done and may still do."""

    def __init__(self, newsroom: Newsroom) -> None:
        self.newsroom = newsroom
        self.config = newsroom.portal
        self.deadline = newsroom.clock() + timedelta(minutes=self.config.translation_minutes)
        self.older_left = self.config.translation_older_calls
        self.calls = 0
        self.has_waited = False
        self.stopped: set[str] = set()  # translators that have refused an older piece
        self.made = self.failed = self.waiting = False

    def outcome(self) -> str | None:
        if self.made:
            return "made"
        if self.failed:
            return "failed"
        return "waiting" if self.waiting else None

    def _used_up(self, piece: Piece, translator: Translator) -> bool:
        return used_up(self.newsroom.db, piece, GREEK, translator, self.config.translation_tries)

    def _with_a_try_left(self, piece: Piece, translators: tuple[Translator, ...]) -> list[Translator]:
        return [one for one in translators if not self._used_up(piece, one)]

    def open_duel(self, piece: Piece) -> None:
        """The translator of the unfinished one first, then the others, each once, until one succeeds."""
        making = _making(self.newsroom.db, piece, GREEK)
        left = self._with_a_try_left(piece, self.config.translators)
        if making is not None:
            left.sort(key=lambda one: one.name != making["translator"])
        for translator in left:
            if self._translate(piece, translator, older=False):
                return

    def older(self, piece: Piece) -> None:
        """One translator: that of the unfinished one, else the first with a try left."""
        making = _making(self.newsroom.db, piece, GREEK)
        translator = None if making is None else self.config.translator(making["translator"])
        if translator is None or self._used_up(piece, translator):
            translator = next(iter(self._with_a_try_left(piece, self.config.translators)), None)
        if translator is None:
            return
        if translator.name in self.stopped:
            self.waiting = True
            return
        self._translate(piece, translator, older=True)

    def _translate(self, piece: Piece, translator: Translator, *, older: bool) -> bool:
        """Every missing part of the piece by one translator; True when the translation is finished."""
        newsroom = self.newsroom
        making = _making(newsroom.db, piece, GREEK)
        if making is not None and making["translator"] != translator.name:
            making = None
        translation_id = None if making is None else making["id"]
        # Before the first call: whatever the owner does from here on counts as later.
        started_at = to_db(newsroom.clock()) if making is None else making["started_at"]
        for text in texts_of(newsroom.db, piece):
            sentences = split(text.text)
            ranges = parts(sentences, self.config.translation_sentences)
            kept = {}
            if translation_id is not None:
                kept = _kept_parts(newsroom, translation_id, text.id, sentences, ranges)
            for part, numbers in enumerate(ranges, 1):
                if part in kept:
                    continue
                before = [pair for number in sorted(kept) for pair in kept[number]]
                numbered = [(number, sentences[number - 1].text) for number in numbers]
                answer = self._answer(piece, translator, text.title, numbered, older=older)
                if answer is None:
                    return False
                attempt_id, reply = answer
                with transaction(newsroom.db):
                    pairs, reason = _take_reply(
                        newsroom, attempt_id, reply, piece, GREEK, translator, "timer", sentences, numbers, before
                    )
                    if reason:
                        # An older piece keeps its translator while that one has a try left, and its finished
                        # parts too, unless its whole text failed the check.
                        if not older or self._used_up(piece, translator):
                            newsroom.db.execute(
                                "DELETE FROM translation WHERE kind = ? AND piece_id = ? AND language = ?"
                                " AND state = 'making' AND translator = ?",
                                (piece.kind, piece.id, GREEK, translator.name),
                            )
                        elif pairs:
                            # The row stays, or the next firing would ask the translator that handed it on.
                            newsroom.db.execute(
                                "DELETE FROM translation_part WHERE translation_id = ?", (translation_id,)
                            )
                        self.failed = True
                        return False
                    if translation_id is None:
                        # Only now does another translator's unfinished one give its place.
                        _drop_making(newsroom, piece, GREEK)
                        translation_id = _insert_translation(
                            newsroom, piece, GREEK, translator.name, "making", "timer", started_at
                        )
                    _insert_part(
                        newsroom, translation_id, text.id, part, len(ranges), pairs, reply.routed_via_raw
                    )
                    # A part finished: the refusals so far no longer count towards giving way.
                    newsroom.db.execute(
                        "DELETE FROM translation_failure WHERE kind = ? AND piece_id = ? AND language = ?"
                        " AND translator = ? AND refusal = 1 AND made_by = 'timer'",
                        (piece.kind, piece.id, GREEK, translator.name),
                    )
                kept[part] = pairs
        if translation_id is None:
            return False
        self._finish(piece, translation_id, started_at)
        return True

    def _answer(
        self, piece: Piece, translator: Translator, title: str, numbered: list, *, older: bool
    ) -> tuple[int, Attempt] | None:
        """A call that was not refused; None when none may be made now, or it was refused."""
        newsroom = self.newsroom
        timeout = timedelta(seconds=self.config.translation_timeout_s)
        waited_now = False
        while True:
            if older and self.older_left == 0 or not waited_now and _resting_until(newsroom, translator):
                self.waiting = True
                return None
            if newsroom.clock() + timeout > self.deadline:
                raise _OutOfTime
            if older:
                self.older_left -= 1
            self.calls += 1
            attempt_id, reply = _ask(newsroom, translator, piece.kind, title, numbered)
            if reply.outcome == "unreachable":
                _close_unreached(newsroom, attempt_id, reply)
                raise _Unreached
            if reply.outcome != "refused":
                return attempt_id, reply
            _note_refusal(newsroom, attempt_id, piece, GREEK, translator, reply, "timer")
            self.waiting = True
            if older:
                self.stopped.add(translator.name)
                self._give_way(piece, translator)
                return None
            if self.has_waited or reply.retry_at is None:
                return None
            now = newsroom.clock()
            wait = max(reply.retry_at - now, timedelta())
            if wait > timedelta(seconds=self.config.translation_wait_s) or now + wait + timeout > self.deadline:
                return None
            self.has_waited = waited_now = True
            newsroom.pause(wait.total_seconds())

    def _give_way(self, piece: Piece, translator: Translator) -> None:
        """After a day of refusals the piece gets an empty unfinished translation of the next translator."""
        newsroom = self.newsroom
        long_ago = newsroom.db.execute(
            "SELECT 1 FROM translation_failure WHERE kind = ? AND piece_id = ? AND language = ? AND translator = ?"
            " AND refusal = 1 AND made_by = 'timer' AND at <= ?",
            (piece.kind, piece.id, GREEK, translator.name, to_db(newsroom.clock() - _GIVE_WAY_AFTER)),
        ).fetchone()
        if long_ago is None:
            return
        after = self.config.translators[self.config.translators.index(translator) + 1 :]
        heir = next(iter(self._with_a_try_left(piece, after)), None)
        if heir is None:
            return
        with transaction(newsroom.db):
            _drop_making(newsroom, piece, GREEK)
            _insert_translation(newsroom, piece, GREEK, heir.name, "making", "timer", to_db(newsroom.clock()))

    def _finish(self, piece: Piece, translation_id: int, started_at: str) -> None:
        """Make a whole translation public, unless the owner's later word stands."""
        newsroom = self.newsroom
        with transaction(newsroom.db):
            changed = newsroom.db.execute(
                "SELECT 1 FROM translation WHERE kind = ? AND piece_id = ? AND language = ? AND id != ?"
                " AND state != 'making' AND changed_at >= ?",
                (piece.kind, piece.id, GREEK, translation_id, started_at),
            ).fetchone()
            public = changed is None and shown(newsroom.db, piece)
            if public:
                _replace_public(newsroom, piece, GREEK)
            now = to_db(newsroom.clock())
            newsroom.db.execute(
                "UPDATE translation SET state = ?, finished_at = ?, changed_at = ? WHERE id = ?",
                ("public" if public else "replaced", now, now, translation_id),
            )
        self.made = self.made or public


def work_translations(newsroom: Newsroom, *, quiet: bool) -> str | None:
    """The timer's part of one firing: open duels, then, if `quiet`, a few calls for older pieces.

    "unreached" when the gateway was not reached; else "made" when a translation became public, else "failed",
    else "waiting" when something that was due is left for later; None when nothing was done or due.
    """
    config = newsroom.portal
    if config is None or not config.translations_enabled:
        return None
    firing = _Firing(newsroom)
    try:
        for piece in _open_duels(newsroom):
            if _wanted(newsroom.db, piece, GREEK):
                firing.open_duel(piece)
        # Older pieces only in a firing that has called no model, the open duels' translators included.
        if quiet and firing.calls == 0:
            for piece in _older_pieces(newsroom):
                if _wanted(newsroom.db, piece, GREEK):
                    firing.older(piece)
    except _Unreached:
        return "unreached"
    except _OutOfTime:
        firing.waiting = True
    return firing.outcome()


def _states(db: sqlite3.Connection, piece: Piece, language: str) -> list[tuple]:
    """What the owner can change of a piece's translations, to see whether that happened meanwhile."""
    return [
        tuple(row)
        for row in db.execute(
            "SELECT id, state, changed_at FROM translation WHERE kind = ? AND piece_id = ? AND language = ?"
            " AND state != 'making' ORDER BY id",
            (piece.kind, piece.id, language),
        )
    ]


def remake_translation(
    newsroom: Newsroom, piece: Piece, translator: Translator | None, language: str = GREEK
) -> TranslationMade | TranslationFailed | TranslationUnreached:
    """The owner's command: the whole piece anew, by `translator` or else the first of the settings.

    Nothing of the stored translations changes before every part has passed. The switch and the timer's
    limits on calls and tries are not the command's. `ValueError` for a language that is not made.
    """
    if language not in TRANSLATED_LANGUAGES:
        # The request and the checks are for Greek.
        raise ValueError(f"translations are made into Greek (el) only, not {language!r}")
    translator = translator or newsroom.portal.translators[0]
    seen = _states(newsroom.db, piece, language)
    started_at = to_db(newsroom.clock())
    made = []  # of each part: text id, part, parts, pairs, routed via
    for text in texts_of(newsroom.db, piece):
        sentences = split(text.text)
        ranges = parts(sentences, newsroom.portal.translation_sentences)
        before: _Pairs = []
        for part, numbers in enumerate(ranges, 1):
            numbered = [(number, sentences[number - 1].text) for number in numbers]
            answer = _answer_command(newsroom, piece, language, translator, text.title, numbered)
            if not isinstance(answer, tuple):
                return answer
            attempt_id, reply = answer
            with transaction(newsroom.db):
                pairs, reason = _take_reply(
                    newsroom, attempt_id, reply, piece, language, translator, "command", sentences, numbers, before
                )
            if reason:
                return TranslationFailed(reason)
            made.append((text.id, part, len(ranges), pairs, reply.routed_via_raw))
            before = before + pairs
    with transaction(newsroom.db):
        public = _states(newsroom.db, piece, language) == seen and shown(newsroom.db, piece)
        _drop_making(newsroom, piece, language)
        if public:
            _replace_public(newsroom, piece, language)
        state = "public" if public else "replaced"
        translation_id = _insert_translation(newsroom, piece, language, translator.name, state, "command", started_at)
        for one in made:
            _insert_part(newsroom, translation_id, *one)
    return TranslationMade(translation_id, public)


def import_translation(newsroom: Newsroom, piece: Piece, translator: str, content: str) -> str:
    """The owner's command: a whole translation from a file, made outside the gateway. No call is made.

    The file holds the `==` lines of the piece's sheet, each with the numbered Greek lines of its text.
    `ValueError` refuses the whole file; nothing is written then.
    """
    name = f"{piece.kind} {piece.id}"
    hidden = f"no visitor can see {name}: nothing done"
    if not shown(newsroom.db, piece):
        raise ValueError(hidden)
    if not (1 <= len(translator) <= 60 and translator.isprintable() and translator == translator.strip()):
        raise ValueError("the translator's name must be 1 to 60 printable characters, with no blanks around it")
    writers = {
        known.casefold()
        for editor in newsroom.roster.editors
        for known in (editor.id, editor.display_name, *editor.upstream_ids, *editor.other_names)
    }
    if translator.casefold() in writers:
        raise ValueError(f"{translator} writes for the site: no writer may be named as the translator")
    texts = texts_of(newsroom.db, piece)
    headers = {f"== {name} text {text.id} ==": text.id for text in texts}
    blocks: dict[int, list[str]] = {}
    block = None
    for line in _clean(content).split("\n"):
        line = line.strip()
        if line.startswith("=="):
            # Not echoed: the line is from the file.
            if line not in headers:
                raise ValueError(f"the file has a == line that is not a line of this piece, {name}")
            if headers[line] in blocks:
                raise ValueError(f"the file has the line {line} twice")
            block = blocks[headers[line]] = []
        elif line:
            if block is None:
                raise ValueError("the file has text before the first == line")
            block.append(line)
    for header, text_id in headers.items():
        if text_id not in blocks:
            raise ValueError(f"the file has no line {header}")
    names = (*newsroom.roster.names(), *newsroom.portal.greek_names) if piece.kind == "duel" else None
    made = []  # of each text: its id and its pairs
    for text in texts:
        sentences = split(text.text)
        lines, codes = read("\n".join(blocks[text.id]), "stop", range(1, len(sentences) + 1))
        codes = codes or check([sentence.text for sentence in sentences], lines, names)
        if codes:
            raise ValueError(f"{name}, text {text.id}: {', '.join(codes)}")
        pairs = [[sentence.paragraph, sentence.text, line] for sentence, line in zip(sentences, lines)]
        made.append((text.id, pairs))
    with transaction(newsroom.db):
        # Again: a withdrawal of the piece does not wait for this command.
        if not shown(newsroom.db, piece):
            raise ValueError(hidden)
        _drop_making(newsroom, piece, GREEK)
        _replace_public(newsroom, piece, GREEK)
        now = to_db(newsroom.clock())
        translation_id = _insert_translation(newsroom, piece, GREEK, translator, "public", "command", now)
        for text_id, pairs in made:
            _insert_part(newsroom, translation_id, text_id, 1, 1, pairs, "file")
    return f"translation of {name} is public, translated by {translator}"


def _answer_command(
    newsroom: Newsroom, piece: Piece, language: str, translator: Translator, title: str, numbered: list
) -> tuple[int, Attempt] | TranslationFailed | TranslationUnreached:
    """A call that was not refused. A wait that the settings allow is waited out, once after a refusal."""
    longest = timedelta(seconds=newsroom.portal.translation_wait_s)
    refused = False
    while True:
        until = _resting_until(newsroom, translator)
        if until is not None:
            if until - newsroom.clock() > longest:
                return TranslationFailed("refused" if refused else f"resting until {to_db(until)}")
            newsroom.pause((until - newsroom.clock()).total_seconds())
        attempt_id, reply = _ask(newsroom, translator, piece.kind, title, numbered)
        if reply.outcome == "unreachable":
            _close_unreached(newsroom, attempt_id, reply)
            return TranslationUnreached()
        if reply.outcome != "refused":
            return attempt_id, reply
        _note_refusal(newsroom, attempt_id, piece, language, translator, reply, "command")
        if refused or reply.retry_at is None or reply.retry_at - newsroom.clock() > longest:
            return TranslationFailed("refused")
        refused = True  # the time it named is waited for above
