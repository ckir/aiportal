"""Tests for the brushwork painting engine."""

import io
import json
import random
import subprocess
import sys

from PIL import Image, ImageDraw

from aiportal.brushwork import SIZE, WAY, Painted, Stroke, near_place, paint
from aiportal.pictures import prepare

_ENGLISH = [
    "The morning light settles across the table where an open notebook waits for the next line.",
    "Every brushstroke carries a thought that began as ink and ended as colour on linen.",
    "A portrait made of sentences does not hide its author; it lets the reader step closer.",
    "Quiet habits shape a voice long before anyone notices the cadence of the prose.",
    "What remains after the conversation ends is only the trace of what was actually said.",
]

_GREEK = [
    "Άνεμος και φως αγγίζουν το πρόσωπο· τι απομένει όταν τελειώσει η συζήτηση;",
    "Ένας πίνακας από προτάσεις δείχνει τη φωνή του συγγραφέα με κάθε πινελιά.",
    "Όταν πλησιάσεις το βλέμμα, οι λέξεις στέκονται καθαρά επάνω στο χρώμα.",
    "Ήσυχα μοτίβα σχηματίζουν το περίγραμμα, χωρίς να κρύβουν καμία συλλαβή.",
    "Ώρα με την ώρα, το κείμενο γίνεται μορφή και η μορφή ξαναγίνεται λόγος.",
]


def _make_picture(side: int = 512) -> bytes:
    """A synthetic square portrait-like picture passed through pictures.prepare."""
    img = Image.new("RGB", (side, side), (48, 56, 74))
    draw = ImageDraw.Draw(img)
    # Softly varied background and a lighter face oval with distinct eyes/mouth features.
    for y in range(0, side, 8):
        tone = 40 + int(60 * y / side)
        draw.rectangle((0, y, side, y + 8), fill=(tone, tone + 8, tone + 22))
    draw.ellipse((side // 4, side // 6, 3 * side // 4, 5 * side // 6), fill=(212, 174, 142))
    draw.ellipse((int(side * 0.36), int(side * 0.38), int(side * 0.45), int(side * 0.44)), fill=(35, 28, 24))
    draw.ellipse((int(side * 0.55), int(side * 0.38), int(side * 0.64), int(side * 0.44)), fill=(35, 28, 24))
    draw.arc(
        (int(side * 0.40), int(side * 0.52), int(side * 0.60), int(side * 0.64)),
        start=10,
        end=170,
        fill=(120, 48, 42),
        width=max(2, side // 80),
    )
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return prepare(buf.getvalue()).full


def _make_detail_in_one_place(place_col: int, place_row: int, side: int = 512) -> bytes:
    """A smooth picture with sharp high-contrast stripes only inside one of the nine places."""
    img = Image.new("RGB", (side, side), (120, 124, 130))
    draw = ImageDraw.Draw(img)
    # Mild global gradient so prepare() does not reject it as one_colour.
    for y in range(0, side, 16):
        v = 95 + int(50 * y / side)
        draw.rectangle((0, y, side, y + 16), fill=(v, v, v))
    # Target place in SIZE=2048 coordinates, scaled to `side`.
    left = (504, 704, 904)[place_col]
    top = (280, 480, 680)[place_row]
    # Put dense checkerboard detail in the non-overlapping corner of that place.
    cx = (left + 120 if place_col == 0 else left + 520 if place_col == 2 else left + 320) * side // SIZE
    cy = (top + 120 if place_row == 0 else top + 520 if place_row == 2 else top + 320) * side // SIZE
    half = 48 * side // 512
    step = 4
    for y in range(cy - half, cy + half, step):
        for x in range(cx - half, cx + half, step):
            col = (245, 245, 245) if ((x // step) + (y // step)) % 2 == 0 else (15, 15, 15)
            draw.rectangle((x, y, x + step - 1, y + step - 1), fill=col)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return prepare(buf.getvalue()).full


def _webp_size(data: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(data)) as im:
        assert im.format == "WEBP"
        return im.size


def test_the_same_input_gives_the_same_painting():
    assert WAY == 1
    assert SIZE == 2048
    pic = _make_picture()
    first = paint(pic, _ENGLISH, seed=42, answer=False)
    second = paint(pic, _ENGLISH, seed=42, answer=False)
    assert isinstance(first, Painted)
    assert first == second

    # Run once in a fresh child process and confirm identical output.
    script = """
import base64, hashlib, json, sys
from aiportal.brushwork import paint
payload = json.loads(sys.stdin.read())
pic = base64.b64decode(payload["pic"])
res = paint(pic, payload["sentences"], seed=42, answer=False)
out = {
    "pictures": {str(k): hashlib.sha256(v).hexdigest() for k, v in res.pictures.items()},
    "near": hashlib.sha256(res.near).hexdigest(),
    "near_place": res.near_place,
    "strokes": [
        [s.band, s.size, s.gap, s.dark, s.sentence, s.text, list(s.points)]
        for s in res.strokes
    ],
}
print(json.dumps(out))
"""
    import base64
    import hashlib

    proc = subprocess.run(
        [sys.executable, "-c", script],
        input=json.dumps({"pic": base64.b64encode(pic).decode(), "sentences": _ENGLISH}),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    child = json.loads(proc.stdout)
    assert child["near_place"] == first.near_place
    assert child["near"] == hashlib.sha256(first.near).hexdigest()
    assert child["pictures"] == {
        str(k): hashlib.sha256(v).hexdigest() for k, v in first.pictures.items()
    }
    assert child["strokes"] == [
        [s.band, s.size, s.gap, s.dark, s.sentence, s.text, list(s.points)]
        for s in first.strokes
    ]


def test_each_strokes_words_stand_in_its_sentence():
    pic = _make_picture()
    painted = paint(pic, _ENGLISH, seed=7, answer=False)
    assert painted is not None
    assert len(painted.strokes) > 0
    for stroke in painted.strokes:
        assert 0 <= stroke.sentence < len(_ENGLISH)
        assert stroke.text
        assert stroke.text in _ENGLISH[stroke.sentence]


def test_points_lie_in_the_square_and_come_in_pairs():
    pic = _make_picture()
    painted = paint(pic, _ENGLISH, seed=11, answer=False)
    assert painted is not None
    assert len(painted.strokes) > 0
    for stroke in painted.strokes:
        assert len(stroke.points) >= 4
        assert len(stroke.points) % 2 == 0
        for coord in stroke.points:
            assert isinstance(coord, int)
            assert 0 <= coord <= SIZE


def test_a_face_has_its_sizes_and_an_answer_only_one():
    pic = _make_picture()
    face = paint(pic, _ENGLISH, seed=19, answer=False)
    ans = paint(pic, _ENGLISH, seed=19, answer=True)
    assert face is not None and ans is not None

    assert set(face.pictures) == {240, 640, 1120}
    for side, blob in face.pictures.items():
        assert _webp_size(blob) == (side, side)
    assert face.near is not None
    assert _webp_size(face.near) == (720, 720)
    assert face.near_place in range(9)

    assert set(ans.pictures) == {720}
    assert _webp_size(ans.pictures[720]) == (720, 720)
    assert ans.near is None
    assert ans.near_place is None
    assert ans.strokes == face.strokes


def test_the_close_detail_is_the_finest_place():
    # Put sharp detail only in the bottom-right corner of place 8 (col=2, row=2).
    pic = _make_detail_in_one_place(place_col=2, place_row=2)
    painted = paint(pic, _ENGLISH, seed=23, answer=False)
    assert painted is not None
    assert painted.near_place == 8


def test_the_place_is_chosen_by_the_length_inside():
    def mk(band: float, points: tuple[int, ...]) -> Stroke:
        return Stroke(band=band, size=band, gap=0.0, dark=True, sentence=0, text="word", points=points)

    # Empty list -> middle place 4.
    assert near_place([]) == 4

    # Strokes outside all nine places -> middle place 4.
    assert near_place([mk(5.0, (10, 10, 100, 10))]) == 4

    # One stroke crossing place 0 (x in [504, 1144]) and place 2 (x in [904, 1544]),
    # plus a fine stroke exclusively in place 0 (x in [520, 680]) and a coarse stroke
    # exclusively in place 2 (x in [1360, 1520]).
    # At y=300 (only row 0: y in [280, 920]):
    # - Crossing stroke: x=604..1444 (band=20.0):
    #     inside place 0 [504..1144]: length 540
    #     inside place 1 [704..1344]: length 640
    #     inside place 2 [904..1544]: length 540
    # - Fine stroke only in place 0: x=520..620 (length 100, band=5.0)
    #     place 0 weighted mean = (540*20 + 100*5) / 640 = 17.65625
    #     place 1 weighted mean = 20.0
    #     place 2 weighted mean = 20.0
    assert near_place([mk(20.0, (604, 300, 1444, 300)), mk(5.0, (520, 300, 620, 300))]) == 0

    # Two equal places (place 0 and place 8, with places 1..7 empty) -> first in reading order (0).
    s_top_left = mk(10.0, (510, 290, 610, 290))  # only in place 0
    s_bot_right = mk(10.0, (1400, 1300, 1500, 1300))  # only in place 8
    assert near_place([s_bot_right, s_top_left]) == 0

    # Empty places are passed over even when the only populated place is 8.
    assert near_place([s_bot_right]) == 8


def test_too_few_words_give_no_painting():
    pic = _make_picture()
    words = [f"word{i}" for i in range(40)]
    short_sentences = [" ".join(words[:39])]
    enough_sentences = [" ".join(words[:40])]

    assert paint(pic, short_sentences, seed=3, answer=False) is None
    painted = paint(pic, enough_sentences, seed=3, answer=False)
    assert painted is not None
    assert len(painted.strokes) > 0


def test_letters_the_font_lacks_are_left_out():
    pic = _make_picture()
    # 38 supported words plus "日本" (2 CJK chars = 1 word if not stripped, so 39 total if kept -> still < 40).
    # Here we test both: (a) unsupported-only words don't count toward the 40-word minimum, and
    # (b) when >= 40 supported words are present, no stroke holds "日" or "本".
    base = [f"alpha{i}" for i in range(39)]
    assert paint(pic, ["日本 " + " ".join(base)], seed=5, answer=False) is None

    sentences = [
        "日本 and more words settle across the bright table in quiet morning light.",
        "Another 日本 phrase arrives here, carried along the curve of the painted linen.",
        *_ENGLISH,
    ]
    painted = paint(pic, sentences, seed=5, answer=False)
    assert painted is not None
    for stroke in painted.strokes:
        assert "日" not in stroke.text
        assert "本" not in stroke.text
        assert stroke.text in sentences[stroke.sentence]


def test_greek_is_drawn():
    pic = _make_picture()
    painted = paint(pic, _GREEK, seed=13, answer=False)
    assert painted is not None
    assert len(painted.strokes) > 0
    all_text = " ".join(s.text for s in painted.strokes)
    assert any(ch in all_text for ch in ("Ά", "Έ", "Ό", "Ή", "Ώ"))
    assert ";" in all_text or "·" in all_text
    for stroke in painted.strokes:
        assert stroke.text in _GREEK[stroke.sentence]


def test_another_seed_gives_another_painting():
    pic = _make_picture()
    rng = random.Random(0)
    s1 = rng.randrange(1, 1000)
    s2 = s1 + 1
    first = paint(pic, _ENGLISH, seed=s1, answer=False)
    second = paint(pic, _ENGLISH, seed=s2, answer=False)
    assert first is not None and second is not None
    assert first.strokes != second.strokes
    assert first.pictures[240] != second.pictures[240]
