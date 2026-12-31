"""Tests for the brushwork painting engine."""

import base64
import hashlib
import io
import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from aiportal.brushwork import SIZE, WAY, Painted, Stroke, near_place, paint
from aiportal.pictures import prepare

# Exactly 40 supported words (12 + 11 + 10 + 7) plus two unsupported CJK characters ("日本"),
# so one shared painting tests the 40-word threshold, .notdef omission, and all stroke invariants.
_ENGLISH = [
    "日本 and more words settle across the bright table in quiet morning light.",
    "Every brushstroke carries a thought that began as ink on linen.",
    "A portrait made of sentences lets the reader step closer.",
    "Quiet habits shape a clear voice now.",
]

_GREEK = [
    "Άνεμος και φως αγγίζουν το πρόσωπο· τι απομένει όταν τελειώσει η συζήτηση;",
    "Ένας πίνακας από προτάσεις δείχνει τη φωνή του συγγραφέα με κάθε πινελιά.",
    "Όταν πλησιάσεις το βλέμμα, οι λέξεις στέκονται καθαρά επάνω στο χρώμα.",
    "Ήσυχα μοτίβα σχηματίζουν το περίγραμμα, χωρίς να κρύβουν καμία συλλαβή.",
    "Ώρα με την ώρα, το κείμενο γίνεται μορφή και η μορφή ξαναγίνεται λόγος.",
]

_FONT_PATH = Path(__file__).resolve().parent.parent / "src" / "aiportal" / "fonts" / "stroke.ttf"


def _make_picture(side: int = 512) -> bytes:
    """A synthetic square portrait-like picture passed through pictures.prepare."""
    img = Image.new("RGB", (side, side), (48, 56, 74))
    draw = ImageDraw.Draw(img)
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
    for y in range(0, side, 16):
        v = 95 + int(50 * y / side)
        draw.rectangle((0, y, side, y + 16), fill=(v, v, v))
    left = (604, 704, 804)[place_col]
    top = (200, 250, 300)[place_row]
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


@pytest.fixture(scope="module")
def sample_picture() -> bytes:
    return _make_picture()


@pytest.fixture(scope="module")
def english_painting(sample_picture: bytes) -> Painted:
    painted = paint(sample_picture, _ENGLISH, seed=42, answer=False)
    assert painted is not None
    return painted


@pytest.fixture(scope="module")
def english_answer(sample_picture: bytes) -> Painted:
    painted = paint(sample_picture, _ENGLISH, seed=42, answer=True)
    assert painted is not None
    return painted


@pytest.fixture(scope="module")
def second_seed_answer(sample_picture: bytes) -> Painted:
    painted = paint(sample_picture, _ENGLISH, seed=43, answer=True)
    assert painted is not None
    return painted


@pytest.fixture(scope="module")
def greek_painting(sample_picture: bytes) -> Painted:
    painted = paint(sample_picture, _GREEK, seed=13, answer=True)
    assert painted is not None
    return painted


def test_the_same_input_gives_the_same_painting(
    sample_picture: bytes,
    english_painting: Painted,
    english_answer: Painted,
):
    assert WAY == 1
    assert SIZE == 2048
    assert isinstance(english_painting, Painted)

    # Start the child-process verification first so it overlaps with the in-process repeat.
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
    payload = json.dumps({"pic": base64.b64encode(sample_picture).decode(), "sentences": _ENGLISH})
    with subprocess.Popen(
        [sys.executable, "-c", script],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        assert proc.stdin is not None
        proc.stdin.write(payload)
        proc.stdin.close()

        # In-process repeat on the faster answer path.
        repeat = paint(sample_picture, _ENGLISH, seed=42, answer=True)
        assert repeat == english_answer

        stdout, stderr = proc.communicate(timeout=60)
        assert proc.returncode == 0, stderr

    child = json.loads(stdout)
    assert child["near_place"] == english_painting.near_place
    assert english_painting.near is not None
    assert child["near"] == hashlib.sha256(english_painting.near).hexdigest()
    assert child["pictures"] == {
        str(k): hashlib.sha256(v).hexdigest() for k, v in english_painting.pictures.items()
    }
    assert child["strokes"] == [
        [s.band, s.size, s.gap, s.dark, s.sentence, s.text, list(s.points)]
        for s in english_painting.strokes
    ]


def test_each_strokes_words_stand_in_its_sentence(english_painting: Painted):
    assert len(english_painting.strokes) > 0
    for stroke in english_painting.strokes:
        assert 0 <= stroke.sentence < len(_ENGLISH)
        assert stroke.text
        assert stroke.text in _ENGLISH[stroke.sentence]


def test_points_lie_in_the_square_and_come_in_pairs(english_painting: Painted):
    assert len(english_painting.strokes) > 0
    for stroke in english_painting.strokes:
        assert len(stroke.points) >= 4
        assert len(stroke.points) % 2 == 0
        for coord in stroke.points:
            assert isinstance(coord, int)
            assert 0 <= coord <= SIZE


def test_a_face_has_its_sizes_and_an_answer_only_one(
    english_painting: Painted,
    english_answer: Painted,
):
    assert set(english_painting.pictures) == {240, 640, 1120}
    for side, blob in english_painting.pictures.items():
        assert _webp_size(blob) == (side, side)
    assert english_painting.near is not None
    assert _webp_size(english_painting.near) == (720, 720)
    assert english_painting.near_place in range(9)

    assert set(english_answer.pictures) == {720}
    assert _webp_size(english_answer.pictures[720]) == (720, 720)
    assert english_answer.near is None
    assert english_answer.near_place is None
    assert english_answer.strokes == english_painting.strokes


@pytest.mark.parametrize(("col", "row", "place"), [(0, 0, 0), (2, 2, 8)])
def test_the_close_detail_is_the_finest_place(col: int, row: int, place: int):
    pic = _make_detail_in_one_place(place_col=col, place_row=row)
    painted = paint(pic, _ENGLISH, seed=23, answer=False)
    assert painted is not None
    assert painted.near_place == place


def test_the_place_is_chosen_by_the_length_inside():
    def mk(band: float, points: tuple[int, ...]) -> Stroke:
        return Stroke(band=band, size=band, gap=0.0, dark=True, sentence=0, text="word", points=points)

    # Empty list -> middle place 4.
    assert near_place([]) == 4

    # Strokes outside all nine places -> middle place 4.
    assert near_place([mk(5.0, (10, 10, 100, 10))]) == 4

    # All nine places overlap. A corner place alone holds what lies left of 704 or right of 1344 and, at once,
    # above 250 or below 890.
    top_left = mk(10.0, (610, 225, 690, 225))
    top_right = mk(10.0, (1360, 225, 1440, 225))
    bot_left = mk(10.0, (610, 915, 690, 915))
    bot_right = mk(10.0, (1360, 915, 1440, 915))
    assert [near_place([s]) for s in (top_left, top_right, bot_left, bot_right)] == [0, 2, 6, 8]

    # Two equal places (0 and 8) -> first in reading order (0).
    assert near_place([bot_right, top_left]) == 0

    # A crossing stroke is counted in each place by its inside length; the finer stroke beside it decides.
    crossing = mk(20.0, (604, 225, 1444, 225))
    assert near_place([crossing, mk(5.0, (610, 225, 690, 225))]) == 0
    assert near_place([crossing, mk(5.0, (1360, 225, 1440, 225))]) == 2
    # Coarse strokes left and right leave the middle place the finest: they lie outside it.
    left, right = mk(20.0, (610, 225, 690, 225)), mk(20.0, (1360, 225, 1440, 225))
    assert near_place([left, right, mk(5.0, (900, 225, 1000, 225))]) == 1


def test_too_few_words_give_no_painting(sample_picture: bytes, english_painting: Painted):
    short_plain = [" ".join(f"word{i}" for i in range(39))]
    assert paint(sample_picture, short_plain, seed=3, answer=False) is None
    # _ENGLISH holds exactly 40 supported words and produces a painting.
    assert len(english_painting.strokes) > 0


def test_letters_the_font_lacks_are_left_out(sample_picture: bytes, english_painting: Painted):
    # 39 supported words plus "日本" still falls below 40 after unsupported letters are removed.
    short_with_cjk = ["日本 " + " ".join(f"alpha{i}" for i in range(39))]
    assert paint(sample_picture, short_with_cjk, seed=5, answer=False) is None

    # _ENGLISH starts with "日本 and more words...", and no stroke may hold those letters.
    for stroke in english_painting.strokes:
        assert "日" not in stroke.text
        assert "本" not in stroke.text
        assert stroke.text in _ENGLISH[stroke.sentence]


def test_greek_is_drawn(greek_painting: Painted):
    assert len(greek_painting.strokes) > 0
    all_text = " ".join(s.text for s in greek_painting.strokes)
    assert any(ch in all_text for ch in ("Ά", "Έ", "Ό", "Ή", "Ώ"))
    assert ";" in all_text or "·" in all_text
    for stroke in greek_painting.strokes:
        assert stroke.text in _GREEK[stroke.sentence]


def _sharpness(blob: bytes) -> float:
    """How far the picture is from its own blur: letters have edges, and all beneath them is soft."""
    with Image.open(io.BytesIO(blob)) as image:
        grey = image.convert("L")
    soft = grey.filter(ImageFilter.GaussianBlur(4))
    return ImageStat.Stat(ImageChops.difference(grey, soft)).mean[0]


def test_the_words_are_on_the_pictures(english_painting: Painted, greek_painting: Painted):
    """Measured: under 3 everywhere without the letters; with them over 7, and 18 in the close detail."""
    assert english_painting.near is not None
    for blob in (english_painting.pictures[640], english_painting.pictures[1120], greek_painting.pictures[720]):
        assert _sharpness(blob) > 5
    assert _sharpness(english_painting.near) > 12


def test_another_seed_gives_another_painting(
    english_answer: Painted,
    second_seed_answer: Painted,
):
    assert english_answer.strokes != second_seed_answer.strokes
    assert english_answer.pictures[720] != second_seed_answer.pictures[720]


def test_font_name_table_omits_reserved_name_and_keeps_notice():
    data = _FONT_PATH.read_bytes()
    num_tables = struct.unpack_from(">H", data, 4)[0]
    name_off = None
    for i in range(num_tables):
        off = 12 + i * 16
        if data[off : off + 4] == b"name":
            name_off = struct.unpack_from(">I", data, off + 8)[0]
            break
    assert name_off is not None

    _fmt, count, str_off = struct.unpack_from(">HHH", data, name_off)
    records: dict[int, list[str]] = {}
    for i in range(count):
        pid, _eid, _lid, nid, slen, soff = struct.unpack_from(">HHHHHH", data, name_off + 6 + i * 12)
        raw = data[name_off + str_off + soff : name_off + str_off + soff + slen]
        text = raw.decode("utf-16-be" if pid in (0, 3) else "latin-1", errors="replace")
        records.setdefault(nid, []).append(text)

    for nid in (1, 3, 4, 6):
        assert records.get(nid), f"missing name record {nid}"
        for value in records[nid]:
            assert "source" not in value.lower(), f"name record {nid} still mentions Source: {value!r}"

    assert any("Adobe Systems Incorporated" in v for v in records.get(0, []))
    assert any("SIL Open Font License" in v for v in records.get(13, []))
