"""A painter's picture checked and made into the two JPEGs the site stores. The only code that touches Pillow.

Pillow is imported inside the functions: without it, everything but a portrait must still run.
"""

import io
import warnings
from dataclasses import dataclass

SMALL_SIDE = 192
_MIN_SIDE = 512
_MAX_SIDE = 2048
_MIN_GREY_STDDEV = 10  # a black frame with a little noise stays below it
_QUALITY = 85


class PictureToolMissing(Exception):
    """Pillow cannot be imported, or cannot make a JPEG."""


class PictureRefused(Exception):
    """Not a usable picture; the text is why."""


@dataclass(frozen=True)
class Pictures:
    full: bytes
    small: bytes


def load() -> None:
    """Prove that Pillow works, so that no painter is asked for a picture that could not be kept."""
    try:
        from PIL import Image

        out = io.BytesIO()
        Image.new("RGB", (8, 8)).save(out, "JPEG")
        with Image.open(out, formats=("JPEG",)) as image:
            image.load()
    except Exception as error:
        raise PictureToolMissing from error


def prepare(data: bytes) -> Pictures:
    """The picture checked and re-encoded; nothing but its pixels is kept."""
    try:
        from PIL import Image, ImageStat
    except Exception as error:
        raise PictureToolMissing from error
    try:
        # Pillow warns about some hostile files; the refusal says all there is to say.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
                # the size the file claims, read before any pixel is unpacked
                width, height = source.size
                if width != height:
                    raise PictureRefused("not_square")
                if not _MIN_SIDE <= width <= _MAX_SIDE:
                    raise PictureRefused("wrong_size")
                image = source.convert("RGB")
            image.info.clear()  # prompts, EXIF and profiles must not be copied into the JPEGs
            if ImageStat.Stat(image.convert("L")).stddev[0] < _MIN_GREY_STDDEV:
                raise PictureRefused("one_colour")
            small = image.resize((SMALL_SIDE, SMALL_SIDE), Image.Resampling.LANCZOS)
            return Pictures(full=_jpeg(image), small=_jpeg(small))
    except PictureRefused:
        raise
    except Image.DecompressionBombError as error:
        raise PictureRefused("wrong_size") from error
    except Exception as error:  # hostile bytes can raise nearly anything inside Pillow
        raise PictureRefused("not_a_picture") from error


def _jpeg(image) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=_QUALITY)
    return out.getvalue()
