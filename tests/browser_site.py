"""The real site on a port of its own, with invented models, texts and paintings, for the tests in a real browser."""

import io
import json
import math
import random
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import cache
from itertools import count, cycle, islice
from pathlib import Path
from zoneinfo import ZoneInfo

from frontdesk_app import CONFIG, OPERATOR, SECRET, Clock
from frontdesk_data import (
    T0,
    add_interview,
    add_matchup,
    add_painting,
    add_portrait,
    add_translation,
    add_votes,
    entry_ids,
)
from PIL import Image, ImageDraw, ImageFont
from werkzeug.serving import WSGIRequestHandler, make_server

from aiportal import brushwork
from aiportal.brushwork import NEAR_SIDE, NEAR_X, NEAR_Y, SIZE
from aiportal.db import open_db, to_db, transaction
from aiportal.frontdesk.app import create_app
from aiportal.roster import Editor, Roster

NOW = T0 + timedelta(hours=30)
PROMPT = "What would you keep, if the whole town had to move to the other shore?"
PROMPT_EL = "Τι θα κρατούσατε, αν ολόκληρη η πόλη έπρεπε να μετακομίσει στην απέναντι ακτή;"
# As long as a word gets when a model forgets its spaces: no page may be widened by it.
LONG_WORD = "clang" * 16
LONG_WORD_EL = "ντανγκ" * 14
# With what a browser would read as markup, were it not told that these are letters: in a title, and in a sentence.
CLOSED_PROMPT = f'Which <b>sound</b> &amp; "silence" would you miss first, {LONG_WORD}?'
CLOSED_PROMPT_EL = f'Ποιος <b>ήχος</b> &amp; ποια "σιωπή" θα σας έλειπε πρώτα, {LONG_WORD_EL};'
PLAIN = 'The harbour says <b>&amp;"so"</b> to the boats.'
PLAIN_EL = 'Το λιμάνι λέει <b>&amp;"ναι"</b> στις βάρκες.'


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    thing: str  # stands in each of its sentences and in no other model's, so that a text tells its author
    thing_el: str


PAINTED = (
    Model("alpha-1", "Alpha One", "lantern", "φανάρι"),
    Model("beta-2", "Beta Two", "harbour", "λιμάνι"),
    Model("gamma-3", "Gamma Three", "orchard", "περιβόλι"),
)
UNPAINTED = Model("delta-4", "Delta Four", "belfry", "καμπαναριό")
MODELS = (*PAINTED, UNPAINTED)

_BEGINNINGS = (
    ("Each morning the", "Κάθε πρωί το"),
    ("After the rain the", "Μετά τη βροχή το"),
    ("In the long winter the", "Στον μακρύ χειμώνα το"),
    ("Before the bells the", "Πριν από τις καμπάνες το"),
    ("Without a word the", "Χωρίς μια λέξη το"),
    ("At the edge of the town the", "Στην άκρη της πόλης το"),
    ("Between two ferries the", "Ανάμεσα σε δύο πλοία το"),
    ("On the last page the", "Στην τελευταία σελίδα το"),
    ("Under a low moon the", "Κάτω από ένα χαμηλό φεγγάρι το"),
    ("For a whole summer the", "Για ένα ολόκληρο καλοκαίρι το"),
    ("Behind the white wall the", "Πίσω από τον άσπρο τοίχο το"),
    ("Long before the first visitor the", "Πολύ πριν από τον πρώτο επισκέπτη το"),
)
# Thirteen to twelve beginnings: no sentence comes twice in a model's first 156.
_ENDINGS = (
    ("keeps a light for whoever comes late, and asks for nothing in return.",
     "κρατά ένα φως για όποιον αργήσει και δεν ζητά αντάλλαγμα."),
    ("remembers every name that was ever called across the water.",
     "θυμάται κάθε όνομα που φώναξε ποτέ κανείς πάνω από το νερό."),
    ("counts the boats twice, because the first count is always hope.",
     "μετρά τις βάρκες δύο φορές, γιατί η πρώτη είναι πάντα ελπίδα."),
    ("waits until the wind has said all that it came to say.",
     "περιμένει ώσπου ο αέρας να πει όλα όσα ήρθε να πει."),
    ("grows quiet, and the quiet is the part that stays with you.",
     "σωπαίνει, και η σιωπή είναι αυτό που μένει μαζί σου."),
    ("learns again how slowly a stone becomes a road.",
     "μαθαίνει ξανά πόσο αργά γίνεται δρόμος μια πέτρα."),
    ("gives back the colours that the day had only borrowed.",
     "δίνει πίσω τα χρώματα που η μέρα είχε μόνο δανειστεί."),
    ("holds the smell of bread and salt in the same room.",
     "κρατά στο ίδιο δωμάτιο τη μυρωδιά του ψωμιού και του αλατιού."),
    ("tells the truth once, and then lets it find its own way home.",
     "λέει μια φορά την αλήθεια και την αφήνει να βρει μόνη της τον δρόμο."),
    ("looks smaller from far away and much older from nearby.",
     "φαίνεται πιο μικρό από μακριά και πολύ πιο παλιό από κοντά."),
    ("forgives the storm, though it keeps a list of the broken windows.",
     "συγχωρεί την καταιγίδα, αλλά κρατά λίστα με τα σπασμένα παράθυρα."),
    ("listens to the stairs and knows who is climbing them.",
     "ακούει τις σκάλες και ξέρει ποιος τις ανεβαίνει."),
    ("leaves the door open, so that the evening can walk in.",
     "αφήνει την πόρτα ανοιχτή, για να μπει μέσα το βράδυ."),
)
_GREEK: dict[str, str] = {}  # each English sentence made here -> its translation


def _text(model: Model, first: int, paragraphs: int) -> str:
    """Six sentences to a paragraph, the model's `first` one and those after it. One line breaks inside a sentence,
    as models write them."""
    numbers = count(first)
    made = []
    for _ in range(paragraphs):
        sentences = []
        for number in islice(numbers, 6):
            beginning, ending = _BEGINNINGS[number % 12], _ENDINGS[number % 13]
            english = f"{beginning[0]} {model.thing} {ending[0]}"
            _GREEK[english] = f"{beginning[1]} {model.thing_el} {ending[1]}"
            sentences.append(english)
        made.append(" ".join(sentences))
    return "\n\n".join(made).replace(f" {model.thing} ", f"\n{model.thing} ", 1)


def _portrait_words(model: Model) -> str:
    return _text(model, 0, 1)


def _closed_answer(model: Model) -> str:
    text = _text(model, 6, 3)
    if model is UNPAINTED:  # the strokes of the others have no room for such a word
        last = f"The {model.thing} says {LONG_WORD}."
        _GREEK[last] = f"Το {model.thing_el} λέει {LONG_WORD_EL}."
        text += f"\n\n{last}"
    if model is PAINTED[1]:  # no glass but its own is led over this one
        _GREEK[PLAIN] = PLAIN_EL
        text += f"\n\n{PLAIN}"
    return text


def _open_answer(model: Model) -> str:
    return _text(model, 24, 3)


def _interview_answers(model: Model) -> list[str]:
    return [_text(model, 42, 2), _text(model, 54, 2)]


# The paintings: strokes in rows that never touch each other, so that a place on one of them belongs to it alone.

_ROWS, _COLUMNS = 40, 8
_BAND, _LETTERS = 40.0, 26.0
_SIDE = 1120  # pixels of the largest picture
_LONGEST_RUN = 17  # characters that fit on a stroke


def _runs(sentence: str) -> list[str]:
    """The sentence in pieces that a stroke can carry."""
    runs = [""]
    for word in sentence.split():
        if runs[-1] and len(runs[-1]) + 1 + len(word) > _LONGEST_RUN:
            runs.append("")
        runs[-1] = f"{runs[-1]} {word}".strip()
    return runs


def _strokes_of(sentences: Sequence[str]) -> list[list]:
    """320 strokes in the form that `aiportal.paintings` stores.

    The glass begins on the longest sentence, so that one lies at two places where it may begin, at two on the edge
    where the glass finds no room, and with its other strokes in the middle, over the face. In the list the two
    good places stand between all others: neither the first nor the last to be found is right by chance."""
    longest = max(range(len(sentences)), key=lambda number: len(sentences[number]))
    runs = [(number, run) for number, sentence in enumerate(sentences) for run in _runs(sentence)]
    runs = list(islice(cycle(runs), _ROWS * _COLUMNS))
    random.Random(1).shuffle(runs)
    wide, high = SIZE / _COLUMNS, SIZE / _ROWS
    middles = [((column + 0.5) * wide, (row + 0.5) * high) for row in range(_ROWS) for column in range(_COLUMNS)]

    def nearest(x: float, y: float) -> list[tuple[float, float]]:
        return sorted(middles, key=lambda middle: math.dist(middle, (x, y)))

    edge, first, second, other_edge = (nearest(*at)[0] for at in ((128, 1024), (640, 590), (1408, 1460), (1920, 1024)))
    inner = [middle for middle in nearest(SIZE / 2, SIZE / 2) if middle not in (edge, first, second, other_edge)]
    of_longest = [run for run in runs if run[0] == longest]
    of_others = [run for run in runs if run[0] != longest]
    over_face = len(of_longest) - 4
    places = [edge, inner[0], first, second, *inner[1:over_face], other_edge]
    laid = list(zip(of_others, inner[over_face:], strict=True))
    laid[len(laid) // 2:len(laid) // 2] = zip(of_longest, places, strict=True)
    strokes = []
    for number, ((sentence, run), (x, y)) in enumerate(laid):
        points = [value for step in range(-3, 4) for value in (round(x + 34 * step), round(y + 4 - step * step))]
        strokes.append([_BAND, _LETTERS, 0.5, number % 2, sentence, run, points])
    return strokes


def _drawn(strokes: Sequence[list], tint: int) -> Image.Image:
    """An ellipse for a face, on a gradient, and the strokes with their words over both."""
    part = _SIDE / SIZE
    ground = Image.merge("RGB", [Image.linear_gradient("L").rotate(turn) for turn in (0, 90, 180)])
    picture = Image.blend(ground, Image.new("RGB", ground.size, (120, 60 + tint, 40)), 0.6).resize((_SIDE, _SIDE))
    draw = ImageDraw.Draw(picture)
    draw.ellipse([part * edge for edge in (620, 380, 1430, 1560)], fill=(214, 160 + tint // 2, 130))
    font = ImageFont.truetype(Path(brushwork.__file__).parent / "fonts" / "stroke.ttf", _LETTERS * part,
                              layout_engine=ImageFont.Layout.BASIC)
    shades = random.Random(tint)
    for band, _, _, dark, _, run, points in strokes:
        line = [part * value for value in points]
        middle = tuple(line[6:8])
        shade = shades.randrange(-30, 30)
        paint = tuple(max(0, min(255, colour + shade)) for colour in picture.getpixel(middle))
        draw.line(line, fill=paint, width=round(part * band), joint="curve")
        ink = tuple(colour * 2 // 3 if dark else 255 - (255 - colour) * 2 // 3 for colour in paint)
        draw.text(middle, run, fill=ink, font=font, anchor="mm")
    return picture


def _file(picture: Image.Image, side: int, kind: str = "WEBP", quality: int = 60) -> bytes:
    data = io.BytesIO()
    picture.resize((side, side)).save(data, kind, quality=quality, method=2)
    return data.getvalue()


@cache
def _painted(sentences: tuple[str, ...], tint: int, *, answer: bool) -> tuple[list[list], dict[str, bytes | None]]:
    """The strokes and the pictures by their columns. Cached: the texts of every fresh duel are the same."""
    strokes = _strokes_of(sentences)
    picture = _drawn(strokes, tint)
    if answer:
        return strokes, {"small": None, "middle": None, "large": _file(picture, 720), "near": None}
    # Of the place that `add_painting` names, the middle one of nine.
    near = [_SIDE / SIZE * edge for edge in (NEAR_X[1], NEAR_Y[1], NEAR_X[1] + NEAR_SIDE, NEAR_Y[1] + NEAR_SIDE)]
    return strokes, {
        "small": _file(picture, 240),
        "middle": _file(picture, 640),
        "large": _file(picture, 1120),
        "near": _file(picture.crop([round(edge) for edge in near]), 720, quality=95),
    }


@cache
def _engines(sentences: tuple[str, ...], tint: int) -> tuple[list[list], dict[str, bytes | None]]:
    """A face as the engine itself paints it, over the picture made here: some hundred strokes of many widths and
    sizes, bent as the picture's edges lead them. It takes some seconds."""
    painted = brushwork.paint(_painted(sentences, tint, answer=False)[1]["large"], sentences, seed=1, answer=False)
    strokes = [[one.band, one.size, one.gap, int(one.dark), one.sentence, one.text, list(one.points)]
               for one in painted.strokes]
    sides = {"small": 240, "middle": 640, "large": 1120}
    return strokes, {**{name: painted.pictures[side] for name, side in sides.items()}, "near": painted.near}


def _add_painting(db: sqlite3.Connection, model: Model, language: str, sources: Sequence[tuple[str, int]],
                  entry_id: int | None = None, *, of_face: tuple[str, ...] | None = None) -> tuple[str, ...]:
    """`add_painting` with real strokes and pictures in place of its stand-ins; the painting's sentences.

    `of_face`: the sentences of a face whose last ones are this painting's. Then the strokes are the engine's own:
    all of them for the face itself, and for an answer those of its sentences, on the same picture."""
    number = add_painting(db, editor_id=model.id, language=language, entry_id=entry_id, sources=sources)
    stored = json.loads(db.execute("SELECT strokes FROM painting WHERE id = ?", (number,)).fetchone()[0])
    sentences = tuple(text for _, _, _, text, _ in stored["sentences"])
    tint = 30 * MODELS.index(model)
    if of_face is None:
        stored["strokes"], pictures = _painted(sentences, tint, answer=entry_id is not None)
    else:
        before = len(of_face) - len(sentences)
        assert of_face[before:] == sentences
        strokes, pictures = _engines(of_face, tint)
        stored["strokes"] = [[*stroke[:4], stroke[4] - before, *stroke[5:]] for stroke in strokes
                             if stroke[4] >= before]
        if entry_id is not None:
            with Image.open(io.BytesIO(pictures["large"])) as large:
                pictures = {"small": None, "middle": None, "large": _file(large, 720), "near": None}
    with transaction(db):
        db.execute(
            "UPDATE painting SET strokes = :strokes, small = :small, middle = :middle, large = :large, near = :near"
            " WHERE id = :id",
            {"id": number, "strokes": json.dumps(stored, ensure_ascii=False, separators=(",", ":")), **pictures},
        )
    return sentences


def _translate(db: sqlite3.Connection, kind: str, number: int) -> int:
    return add_translation(db, kind, number, line=_GREEK.__getitem__)


# The site.


class Site:
    """A running site: one open and one closed duel, one interview, three painted models and one without a portrait."""

    def __init__(self, url: str, db: sqlite3.Connection) -> None:
        self.url = url
        self.db = db
        portraits, translated = {}, {}
        for model in PAINTED:
            portraits[model.id] = add_portrait(db, editor_id=model.id, display_name=model.name,
                                               words=_portrait_words(model))
            translated[model.id] = _translate(db, "portrait", portraits[model.id])
        self.closed_duel = self._add_duel(T0, [_closed_answer(model) for model in MODELS], MODELS,
                                          CLOSED_PROMPT, CLOSED_PROMPT_EL)
        add_votes(db, self.closed_duel, {"alpha-1": 4, "beta-2": 2, "gamma-3": 1})
        duel_translated = _translate(db, "duel", self.closed_duel)
        self.interview = add_interview(db, texts=_interview_answers(PAINTED[0]))
        interview_translated = _translate(db, "interview", self.interview)
        with transaction(db):
            for model in PAINTED:
                plain = Image.new("RGB", (1024, 1024), (150, 110, 90))
                db.execute("UPDATE portrait SET picture = ?, small = ? WHERE id = ?",
                           (_file(plain, 1024, "JPEG"), _file(plain, 192, "JPEG"), portraits[model.id]))
        entries = entry_ids(db, self.closed_duel)
        for model in PAINTED:
            english = [("entry", entries[model.id])]
            greek = [("translation", translated[model.id]), *english, ("translation", duel_translated)]
            if model is PAINTED[0]:  # the one who was interviewed
                english.append(("interview", self.interview))
                greek += [("interview", self.interview), ("translation", interview_translated)]
            _add_painting(db, model, "en", english)
            _add_painting(db, model, "el", greek)
        self.duel = self._add_open_duel(translated=True)

    def _add_duel(self, published_at: datetime, texts: Sequence[str], models: Sequence[Model], prompt: str,
                  prompt_el: str) -> int:
        return add_matchup(self.db, editors=[model.id for model in models], texts=texts, published_at=published_at,
                           prompt=prompt, prompt_el=prompt_el)

    def _add_open_duel(self, *, translated: bool) -> int:
        number = self._add_duel(T0 + timedelta(hours=24), [_open_answer(model) for model in PAINTED], PAINTED,
                                PROMPT, PROMPT_EL)
        entries = entry_ids(self.db, number)
        for model in PAINTED:
            _add_painting(self.db, model, "en", [("entry", entries[model.id])], entries[model.id])
        if translated:
            self.translate(number)
        return number

    @contextmanager
    def open_duel(self, translated: bool = True) -> Iterator[int]:
        """A fresh open duel for one test alone; at the end it is taken off every page again."""
        number = self._add_open_duel(translated=translated)
        try:
            yield number
        finally:
            with transaction(self.db):
                self.db.execute("UPDATE matchup SET state = 'returned' WHERE id = ?", (number,))

    @contextmanager
    def engines_duel(self) -> Iterator[int]:
        """A fresh open duel in English, in which the last painted model answers as it did in the closed one. For
        the time of the test its face and its answer here are painted by the engine itself, in one painting."""
        model = PAINTED[-1]
        texts = [*(_open_answer(other) for other in PAINTED[:-1]), _closed_answer(model)]
        number = self._add_duel(T0 + timedelta(hours=24), texts, PAINTED, PROMPT, PROMPT_EL)
        entries = entry_ids(self.db, number)
        for other in PAINTED[:-1]:
            _add_painting(self.db, other, "en", [("entry", entries[other.id])], entries[other.id])
        closed = [("entry", entry_ids(self.db, self.closed_duel)[model.id])]
        face = _add_painting(self.db, model, "en", closed)
        _add_painting(self.db, model, "en", closed, of_face=face)
        _add_painting(self.db, model, "en", [("entry", entries[model.id])], entries[model.id], of_face=face)
        try:
            yield number
        finally:
            _add_painting(self.db, model, "en", closed)
            with transaction(self.db):
                self.db.execute("UPDATE matchup SET state = 'returned' WHERE id = ?", (number,))

    def translate(self, matchup_id: int) -> None:
        """The Greek of an open duel, and its paintings made of it."""
        translated = _translate(self.db, "duel", matchup_id)
        entries = entry_ids(self.db, matchup_id)
        for model in PAINTED:
            sources = [("entry", entries[model.id]), ("translation", translated)]
            _add_painting(self.db, model, "el", sources, entries[model.id])

    def close_voting(self, matchup_id: int) -> None:
        with transaction(self.db):
            self.db.execute("UPDATE matchup SET voting_closes_at = ? WHERE id = ?", (to_db(NOW), matchup_id))


class _Quiet(WSGIRequestHandler):
    def log(self, type: str, message: str, *args: object) -> None:
        """No line for each request."""


def _roster() -> Roster:
    return Roster(tuple(Editor(model.id, model.name, model.name.split()[0], "A maker", ()) for model in MODELS))


@contextmanager
def browser_site(folder: Path) -> Iterator[Site]:
    """The site on 127.0.0.1, its database in `folder`, until the end of the `with`."""
    clock = Clock()
    clock.now = NOW  # it stands still: the face of the day and the time left are the same in every run
    db_file = folder / "site.db"
    # A vote is taken only from the site's own address, so the port has to be known before the application.
    server = make_server("127.0.0.1", 0, lambda environ, start: [], threaded=True, request_handler=_Quiet)
    with closing(server.socket), closing(open_db(db_file)) as db:
        url = f"http://127.0.0.1:{server.port}"
        site = Site(url, db)
        server.app = create_app(
            db_file=db_file,
            # The shipped ten a minute would refuse the module's eleventh vote.
            config=replace(CONFIG, port=server.port, site_url=url, reactions_per_minute=1000),
            roster=_roster(),
            secret=SECRET,
            clock=clock,
            timezone=ZoneInfo("Europe/Athens"),
            operator=OPERATOR,
        )
        serving = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        serving.start()
        try:
            yield site
        finally:
            server.shutdown()
            serving.join()
