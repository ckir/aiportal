"""The check of a painter's picture, and the two JPEGs made of it."""

import io
import random
import struct
import subprocess
import sys
import warnings
import zlib

import pytest
from PIL import Image, ImageCms, ImageDraw
from PIL.PngImagePlugin import PngInfo

from aiportal.pictures import (
    SMALL_SIDE,
    PictureRefused,
    PictureToolMissing,
    load,
    prepare,
)


def saved(image, format="JPEG", **options):
    out = io.BytesIO()
    image.save(out, format, **options)
    return out.getvalue()


def opened(data):
    return Image.open(io.BytesIO(data))


def blocks(width, height):
    """Random coloured blocks, 16 a side: far from one colour."""
    rng = random.Random(1)
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for x in range(16):
        for y in range(16):
            box = (x * width // 16, y * height // 16, (x + 1) * width // 16, (y + 1) * height // 16)
            draw.rectangle(box, fill=(rng.randrange(256), rng.randrange(256), rng.randrange(256)))
    return image


def painted(side=1024, format="JPEG"):
    return saved(blocks(side, side), format)


def sized(width, height):
    return saved(blocks(width, height))


def plain(colour):
    return saved(Image.new("RGB", (1024, 1024), colour))


def noisy_black():
    rng = random.Random(1)
    grey = Image.frombytes("L", (1024, 1024), bytes(rng.randrange(21) for _ in range(1024 * 1024)))
    return saved(grey.convert("RGB"), "PNG")


def png_header(width, height):
    """A PNG signature, an IHDR that claims this size and an empty IDAT chunk; no picture behind it."""

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", b"")


def test_a_picture_becomes_two_jpegs():
    made = prepare(painted())
    assert opened(made.full).format == opened(made.small).format == "JPEG"
    assert opened(made.full).size == (1024, 1024) and opened(made.small).size == (192, 192)
    assert SMALL_SIDE == 192


@pytest.mark.parametrize("format", ["PNG", "WEBP"])
def test_other_kinds_become_jpeg(format):
    made = prepare(painted(format=format))
    assert opened(made.full).format == opened(made.small).format == "JPEG"
    assert opened(made.full).size == (1024, 1024) and opened(made.small).size == (192, 192)


@pytest.mark.parametrize(("data", "why"), [
    (b"", "not_a_picture"), (b"<svg/>", "not_a_picture"), (painted()[:5000], "not_a_picture"),
    (painted(format="GIF"), "not_a_picture"),
    (sized(1024, 768), "not_square"), (painted(511), "wrong_size"), (painted(2049), "wrong_size"),
    (plain("black"), "one_colour"), (plain("white"), "one_colour"), (noisy_black(), "one_colour"),
], ids=["empty", "svg", "cut_off", "gif", "not_square", "511", "2049", "black", "white", "noisy_black"])
def test_a_bad_picture_is_refused(data, why):
    with pytest.raises(PictureRefused) as caught:
        prepare(data)
    assert str(caught.value) == why


def test_512_and_2048_are_allowed():
    for side in (512, 2048):
        made = prepare(painted(side))
        assert opened(made.full).size == (side, side) and opened(made.small).size == (192, 192)


def test_the_size_is_read_before_the_picture_is_unpacked():
    # PNG signature, an IHDR that claims 40000x40000 and an empty IDAT chunk (without one, Pillow 13 sees no PNG)
    with pytest.raises(PictureRefused, match="wrong_size"):
        prepare(png_header(40000, 40000))
    with pytest.raises(PictureRefused, match="wrong_size"):
        prepare(png_header(3000, 3000))


def test_what_painters_hide_in_a_file_is_gone():
    exif = Image.Exif()
    exif[0x010E] = "hidden-prompt"  # ImageDescription
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes() + b"hidden-prompt"
    text = PngInfo()
    text.add_text("prompt", "hidden-prompt")
    jpeg = saved(blocks(1024, 1024), exif=exif, comment=b"hidden-prompt", icc_profile=profile)
    png = saved(blocks(1024, 1024), "PNG", pnginfo=text)
    assert jpeg.count(b"hidden-prompt") == 3 and b"hidden-prompt" in png
    for data in (jpeg, png):
        made = prepare(data)
        assert b"hidden-prompt" not in made.full and b"hidden-prompt" not in made.small


def test_pillow_is_not_loaded_until_a_picture_is_made():
    code = """
import sys
sys.modules["PIL"] = None
import aiportal.cli
import aiportal.newsroom
import aiportal.portraits
import aiportal.frontdesk.app
import aiportal.pictures
try:
    aiportal.pictures.load()
except aiportal.pictures.PictureToolMissing:
    print("missing")
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "missing\n"


def test_a_pillow_that_cannot_make_a_jpeg_is_missing(monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("encoder jpeg not available")

    monkeypatch.setattr("PIL.Image.Image.save", broken)
    with pytest.raises(PictureToolMissing):
        load()


def test_pillow_works_here():
    load()


def test_a_huge_claimed_size_is_refused_without_a_warning():
    # 10000 a side is over Pillow's own limit for a warning, and under the one for its error.
    with warnings.catch_warnings(record=True) as leaked:
        warnings.simplefilter("always")
        with pytest.raises(PictureRefused, match="wrong_size"):
            prepare(png_header(10000, 10000))
    assert leaked == []


def test_prepare_without_pillow_says_the_tool_is_missing(monkeypatch):
    data = painted()
    monkeypatch.setitem(sys.modules, "PIL", None)
    with pytest.raises(PictureToolMissing):
        prepare(data)
