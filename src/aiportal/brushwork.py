"""A face painted out of its own sentences: oil strokes laid along the picture's contours,
each carrying a run of words from one of the sentences given.

Pure Pillow and the standard library; no numpy, no clock, no global state.
"""

import array
import io
import math
import random
import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

WAY = 1  # raised whenever the same input would give another painting
SIZE = 2048  # the side of the square in which strokes are measured

_MIN_WORDS = 40
_FIELD_SIDE = SIZE // 4  # 512
_STEP = 5.0
_PLACE_X = (504, 704, 904)
_PLACE_Y = (280, 480, 680)
_PLACE_SIDE = 640
_FONT_PATH = Path(__file__).resolve().parent / "fonts" / "stroke.ttf"

_CLAUSE_SPLIT = re.compile(r"(?<=[,;·:—–.!?])\s+")
_WORD_SPAN = re.compile(r"\S+")


@dataclass(frozen=True)
class Stroke:
    band: float  # its width
    size: float  # of its letters
    gap: float  # added after each letter
    dark: bool  # dark letters on light paint
    sentence: int  # index into the sentences given
    text: str  # the words it carries, a piece of that sentence as it stands there
    points: tuple[int, ...]  # x, y, x, y, ...


@dataclass(frozen=True)
class Painted:
    pictures: dict[int, bytes]  # WebP by side: 240, 640, 1120; for an answer only 720
    near: bytes | None  # WebP, 720 pixels: the close detail; None for an answer
    near_place: int | None  # row * 3 + column
    strokes: tuple[Stroke, ...]


def near_place(strokes: Sequence[Stroke]) -> int:
    """Choose the finest of the nine 640x640 detail places by length-weighted mean band."""
    weights = [0.0] * 9
    band_sums = [0.0] * 9

    for stroke in strokes:
        pts = stroke.points
        n_coords = len(pts)
        if n_coords < 4:
            continue
        band = stroke.band
        for place_idx in range(9):
            x0 = _PLACE_X[place_idx % 3]
            y0 = _PLACE_Y[place_idx // 3]
            x1 = x0 + _PLACE_SIDE
            y1 = y0 + _PLACE_SIDE
            inside = 0.0
            for i in range(0, n_coords - 2, 2):
                inside += _clipped_length(pts[i], pts[i + 1], pts[i + 2], pts[i + 3], x0, y0, x1, y1)
            if inside > 0.0:
                weights[place_idx] += inside
                band_sums[place_idx] += inside * band

    best_place = 4
    best_mean = math.inf
    for place_idx in range(9):
        w = weights[place_idx]
        if w > 0.0:
            mean = band_sums[place_idx] / w
            if mean < best_mean:
                best_mean = mean
                best_place = place_idx
    return best_place


def _clipped_length(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> float:
    """Exact length of segment (ax, ay)-(bx, by) inside [x0, x1] x [y0, y1] via Liang-Barsky."""
    dx = bx - ax
    dy = by - ay
    seg_len = math.hypot(dx, dy)
    if seg_len == 0.0:
        return 0.0
    t0 = 0.0
    t1 = 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0.0:
            if q < 0.0:
                return 0.0
        else:
            r = q / p
            if p < 0.0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 >= t1:
                return 0.0
    return (t1 - t0) * seg_len


def _supported_codepoints(font_path: Path) -> set[int]:
    """Read the TrueType cmap table to find code points the font actually defines."""
    data = font_path.read_bytes()
    num_tables = struct.unpack_from(">H", data, 4)[0]
    cmap_off = None
    for i in range(num_tables):
        off = 12 + i * 16
        if data[off : off + 4] == b"cmap":
            cmap_off = struct.unpack_from(">I", data, off + 8)[0]
            break
    if cmap_off is None:
        return set()

    num_subtables = struct.unpack_from(">H", data, cmap_off + 2)[0]
    fmt12_off = None
    fmt4_off = None
    for i in range(num_subtables):
        pid, eid, sub_off = struct.unpack_from(">HHI", data, cmap_off + 4 + i * 8)
        abs_off = cmap_off + sub_off
        fmt = struct.unpack_from(">H", data, abs_off)[0]
        if fmt == 12 and (pid, eid) in ((3, 10), (0, 4)):
            fmt12_off = abs_off
        elif fmt == 4 and (pid, eid) in ((3, 1), (0, 3)):
            fmt4_off = abs_off

    supported: set[int] = set()
    if fmt12_off is not None:
        num_groups = struct.unpack_from(">I", data, fmt12_off + 12)[0]
        pos = fmt12_off + 16
        for _ in range(num_groups):
            start_cp, end_cp, start_gid = struct.unpack_from(">III", data, pos)
            pos += 12
            if start_gid != 0:
                supported.update(range(start_cp, end_cp + 1))
            elif end_cp > start_cp:
                supported.update(range(start_cp + 1, end_cp + 1))
    elif fmt4_off is not None:
        seg_count = struct.unpack_from(">H", data, fmt4_off + 6)[0] // 2
        end_codes = struct.unpack_from(f">{seg_count}H", data, fmt4_off + 14)
        start_codes = struct.unpack_from(f">{seg_count}H", data, fmt4_off + 16 + 2 * seg_count)
        id_deltas = struct.unpack_from(f">{seg_count}h", data, fmt4_off + 16 + 4 * seg_count)
        id_range_offsets = struct.unpack_from(f">{seg_count}H", data, fmt4_off + 16 + 6 * seg_count)
        for i in range(seg_count):
            start_cp = start_codes[i]
            end_cp = end_codes[i]
            if start_cp == 0xFFFF:
                break
            delta = id_deltas[i]
            ro = id_range_offsets[i]
            if ro == 0:
                for cp in range(start_cp, end_cp + 1):
                    if (cp + delta) & 0xFFFF:
                        supported.add(cp)
            else:
                ro_pos = fmt4_off + 16 + 6 * seg_count + 2 * i
                for cp in range(start_cp, end_cp + 1):
                    g_off = ro_pos + ro + 2 * (cp - start_cp)
                    gid = struct.unpack_from(">H", data, g_off)[0]
                    if gid != 0 and ((gid + delta) & 0xFFFF):
                        supported.add(cp)

    # Control characters are never drawn inside a stroke.
    return {cp for cp in supported if cp >= 32 and not (0x7F <= cp <= 0x9F)}


def _extract_runs(sentence: str, supported: set[int]) -> list[str]:
    """Split a sentence into trimmed runs of supported characters (verbatim substrings)."""
    runs: list[str] = []
    start: int | None = None
    for idx, ch in enumerate(sentence):
        if ord(ch) in supported:
            if start is None:
                start = idx
        elif start is not None:
            piece = sentence[start:idx].strip()
            if piece:
                runs.append(piece)
            start = None
    if start is not None:
        piece = sentence[start:].strip()
        if piece:
            runs.append(piece)
    return runs


def _build_units(sentences: Sequence[str], supported: set[int]) -> list[tuple[str, int, int]] | None:
    """Build candidate text runs (text, sentence_idx, kind) or None if fewer than 40 words."""
    units: list[tuple[str, int, int]] = []
    fallback: list[tuple[str, int, int]] = []
    total_words = 0

    for si, sentence in enumerate(sentences):
        for run in _extract_runs(sentence, supported):
            word_spans = list(_WORD_SPAN.finditer(run))
            if not word_spans:
                continue
            total_words += len(word_spans)

            if len(run) >= 6:
                units.append((run, si, 0))

            # Clauses split at Latin and Greek clause boundaries, preserving verbatim slices.
            clause_spans: list[tuple[int, int]] = []
            pos = 0
            for m in _CLAUSE_SPLIT.finditer(run):
                end = m.start()
                if end > pos:
                    clause_spans.append((pos, end))
                pos = m.end()
            if pos < len(run):
                clause_spans.append((pos, len(run)))

            if len(clause_spans) > 1:
                for i in range(len(clause_spans)):
                    c_start = clause_spans[i][0]
                    for j in range(i, len(clause_spans)):
                        c_end = clause_spans[j][1]
                        if c_start == 0 and c_end == len(run):
                            continue
                        sub = run[c_start:c_end].strip()
                        if len(sub) >= 8:
                            units.append((sub, si, 1))

            n_words = len(word_spans)
            for n in (1, 2, 3, 4, 5, 6, 7, 9, 11, 13):
                if n > n_words:
                    break
                step = max(1, n // 2)
                for i in range(0, n_words - n + 1, step):
                    sub = run[word_spans[i].start() : word_spans[i + n - 1].end()]
                    if len(sub) >= 4:
                        units.append((sub, si, 2))

            for m in word_spans:
                fallback.append((m.group(), si, 2))

    if total_words < _MIN_WORDS:
        return None
    return units if units else fallback


def _pil_blur_array(vals: array.array, side: int, sigma: float) -> array.array:
    """Fast Gaussian blur of a float grid using Pillow's C blur on a rescaled 8-bit image."""
    from PIL import Image, ImageFilter

    lo = min(vals)
    hi = max(vals)
    span = hi - lo
    if span == 0.0:
        return array.array("f", vals)
    scale = 255.0 / span
    buf = bytes(int((v - lo) * scale + 0.5) for v in vals)
    blurred = Image.frombytes("L", (side, side), buf).filter(ImageFilter.GaussianBlur(sigma))
    inv = span / 255.0
    return array.array("f", (lo + p * inv for p in blurred.tobytes()))


def _compute_field(image) -> tuple[array.array, array.array, array.array]:
    """Compute tangent unit field (ca, sa) and stroke band spacing (sep) on a 512x512 grid."""
    from PIL import Image, ImageFilter

    n = _FIELD_SIDE
    grey = image.convert("L").resize((n, n), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1.6))
    g = grey.tobytes()

    gx = array.array("f", [0.0]) * (n * n)
    gy = array.array("f", [0.0]) * (n * n)
    energy = array.array("f", [0.0]) * (n * n)

    for y in range(n):
        ym = (y - 1 if y > 0 else 0) * n
        yp = (y + 1 if y < n - 1 else n - 1) * n
        row = y * n
        sy = 0.5 if 0 < y < n - 1 else 1.0
        for x in range(n):
            xm = x - 1 if x > 0 else 0
            xp = x + 1 if x < n - 1 else n - 1
            sx = 0.5 if 0 < x < n - 1 else 1.0
            dx = (g[row + xp] - g[row + xm]) * sx
            dy = (g[yp + x] - g[ym + x]) * sy
            idx = row + x
            gx[idx] = dx
            gy[idx] = dy
            energy[idx] = dx * dx + dy * dy

    sorted_e = sorted(energy)
    eps = sorted_e[int(0.45 * (len(sorted_e) - 1))] + 0.05

    cw = array.array("f", [0.0]) * (n * n)
    sw = array.array("f", [0.0]) * (n * n)
    se_arr = array.array("f", [0.0]) * (n * n)

    for y in range(n):
        yy = y / n
        sin_y = 0.25 * math.sin(4.0 * yy)
        row = y * n
        for x in range(n):
            xx = x / n
            base = 0.35 * math.sin(3.1 * xx + 1.2) + sin_y
            idx = row + x
            dx = gx[idx]
            dy = gy[idx]
            se = math.sqrt(energy[idx])
            se_arr[idx] = se
            w = 1.0 / (se + 3.0)
            cw[idx] = (-(dx * dx - dy * dy) + eps * math.cos(2.0 * base)) * w
            sw[idx] = (-(2.0 * dx * dy) + eps * math.sin(2.0 * base)) * w

    c = _pil_blur_array(cw, n, 5.5)
    s = _pil_blur_array(sw, n, 5.5)
    d = _pil_blur_array(se_arr, n, 4.0)

    sorted_d = sorted(d)
    p90 = sorted_d[int(0.90 * (len(sorted_d) - 1))] or 1.0

    ca = array.array("f", [0.0]) * (n * n)
    sa = array.array("f", [0.0]) * (n * n)
    sep0 = array.array("f", [0.0]) * (n * n)

    for y in range(n):
        yy = y / n
        yterm = ((yy - 0.42) / 0.32) ** 2
        row = y * n
        for x in range(n):
            xx = x / n
            idx = row + x
            ang = 0.5 * math.atan2(s[idx], c[idx])
            ca[idx] = math.cos(ang)
            sa[idx] = math.sin(ang)
            dv = min(1.0, max(0.0, d[idx] / p90))
            yc = math.exp(-(((xx - 0.5) / 0.26) ** 2 + yterm))
            dv = min(1.0, max(0.0, 0.75 * dv + (0.45 * yc if dv > 0.12 else 0.0)))
            sep0[idx] = 25.0 - 15.8 * dv

    sep = _pil_blur_array(sep0, n, 2.5)
    return ca, sa, sep


def _trace_lines(
    ca: array.array,
    sa: array.array,
    sep: array.array,
    rng: random.Random,
) -> list[tuple[float, list[tuple[float, float]]]]:
    """Trace non-overlapping curved strokes along the tangent field."""
    m = _FIELD_SIDE
    mask = bytearray(m * m)
    out: list[tuple[float, list[tuple[float, float]]]] = []
    step = _STEP
    limit_hi = SIZE - 2.0

    def walk(x: float, y: float, dx: float, dy: float, steps: int) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        turn = 0.0
        for _ in range(steps):
            idx = (int(y) >> 2) * m + (int(x) >> 2)
            ux = ca[idx]
            uy = sa[idx]
            dot = ux * dx + uy * dy
            if dot < 0.0:
                ux = -ux
                uy = -uy
                dot = -dot
            if dot < 0.93:
                break
            turn += dx * uy - dy * ux
            if abs(turn) > 2.2:
                break
            x += ux * step
            y += uy * step
            dx = ux
            dy = uy
            if not (2.0 < x < limit_hi and 2.0 < y < limit_hi) or mask[(int(y) >> 2) * m + (int(x) >> 2)]:
                break
            pts.append((x, y))
        return pts

    for tries, least in ((9000, 130), (16000, 60), (26000, 26)):
        for _ in range(tries):
            x = rng.random() * (SIZE - 6) + 3.0
            y = rng.random() * (SIZE - 6) + 3.0
            idx = (int(y) >> 2) * m + (int(x) >> 2)
            if mask[idx]:
                continue
            h = sep[idx]
            n_steps = int(h * 17.0 / step * (0.55 + 0.9 * rng.random()))
            fwd = walk(x, y, ca[idx], sa[idx], n_steps)
            bwd = walk(x, y, -ca[idx], -sa[idx], n_steps)
            line = bwd[::-1] + [(x, y)] + fwd
            if len(line) * step < least:
                continue
            sample = line[::4]
            h = sum(sep[(int(q) >> 2) * m + (int(p) >> 2)] for p, q in sample) / len(sample)
            if line[-1][0] - line[0][0] < -0.12 * abs(line[-1][1] - line[0][1]):
                line.reverse()
            r = max(1.0, h * 0.93 / 4.0)
            r2 = r * r
            for p, q in line[::2]:
                pf = p / 4.0
                qf = q / 4.0
                y0 = max(0, int(qf - r))
                y1 = min(m, int(qf + r) + 1)
                x0 = max(0, int(pf - r))
                x1 = min(m, int(pf + r) + 1)
                for yi in range(y0, y1):
                    dy2 = (yi - qf) ** 2
                    row = yi * m
                    for xi in range(x0, x1):
                        if dy2 + (xi - pf) ** 2 <= r2:
                            mask[row + xi] = 1
            out.append((h, line))
    return out


def _select_strokes(
    lines: list[tuple[float, list[tuple[float, float]]]],
    units: list[tuple[str, int, int]],
    n_sentences: int,
    image,
    font_path: str,
    rng: random.Random,
) -> tuple[list[tuple[float, list[tuple[float, float]], str, int, float, float, bool]], dict[str, float]]:
    """Pair each traced line with a fitting text run and compute its typography and tone."""
    from PIL import ImageFont

    lines.sort(key=lambda item: -item[0])
    measure_font = ImageFont.truetype(font_path, 100)
    adv: dict[str, float] = {}

    def text_width(text: str) -> float:
        total = 0.0
        for ch in text:
            w = adv.get(ch)
            if w is None:
                w = measure_font.getlength(ch) / 100.0
                adv[ch] = w
            total += w
        return total

    used = [0] * len(units)
    sused = [0] * n_sentences
    kinds = [u[2] for u in units]
    sids = [u[1] for u in units]

    # Bucket unit indices by character length for fast near-capacity search on large corpora.
    by_len: dict[int, list[int]] = {}
    for k, (text, _, _) in enumerate(units):
        by_len.setdefault(len(text), []).append(k)
    sorted_lens = sorted(by_len)
    cursors = {ln: 0 for ln in sorted_lens}
    bucket_window = 48

    src_px = image.load()
    strokes: list[tuple[float, list[tuple[float, float]], str, int, float, float, bool]] = []

    for h, line in lines:
        size = h * 1.06
        length = (len(line) - 1) * _STEP
        cap = max(1.0, length / (size * 0.5))
        inv_cap = 9.0 / cap
        cap_hi = cap * 1.06

        # Order distinct lengths by their minimum possible length penalty so we can prune early.
        order = sorted(
            sorted_lens,
            key=lambda ln: abs(ln - cap) * inv_cap + (6.0 if ln > cap_hi else 0.0),
        )

        best_score = math.inf
        best_k = 0
        best_ln = order[0]

        for ln in order:
            len_pen = abs(ln - cap) * inv_cap + (6.0 if ln > cap_hi else 0.0)
            if len_pen >= best_score:
                break
            bucket = by_len[ln]
            b_len = len(bucket)
            if b_len <= bucket_window:
                candidates = bucket
            else:
                start = cursors[ln]
                end = start + bucket_window
                if end <= b_len:
                    candidates = bucket[start:end]
                else:
                    candidates = bucket[start:] + bucket[: end - b_len]
            for k in candidates:
                sc = len_pen + kinds[k] * 1.7 + used[k] * 1.2 + sused[sids[k]] * 0.16 + rng.random() * 0.5
                if sc < best_score:
                    best_score = sc
                    best_k = k
                    best_ln = ln

        if len(by_len[best_ln]) > bucket_window:
            cursors[best_ln] = (cursors[best_ln] + 1) % len(by_len[best_ln])

        text = units[best_k][0]
        si = sids[best_k]
        used[best_k] += 1
        sused[si] += 1

        w = text_width(text) * size
        if w > length and w > 0.0:
            size = max(size * 0.72, size * length / w)
            w = text_width(text) * size
        gap = min((length - w) / max(1, len(text)), size * 0.16)

        lum_sum = 0.0
        for x, y in line:
            r, g, b = src_px[int(x), int(y)]
            lum_sum += r * 0.3 + g * 0.59 + b * 0.11
        dark = (lum_sum / len(line)) > 118.0

        strokes.append((h, line, text, si, size, gap, dark))

    return strokes, adv


def _render(
    image,
    soft_px,
    under,
    strokes: list[tuple[float, list[tuple[float, float]], str, int, float, float, bool]],
    adv: dict[str, float],
    font_path: str,
    scale: float,
    box: tuple[int, int, int, int],
    high_contrast: bool,
):
    """Render strokes into an RGB Pillow image at `scale` inside `box`."""
    from PIL import Image, ImageDraw, ImageFont

    x0, y0, x1, y1 = box
    w_out = int((x1 - x0) * scale)
    h_out = int((y1 - y0) * scale)

    bg = under.crop(box)
    if bg.size != (w_out, h_out):
        bg = bg.resize((w_out, h_out), Image.Resampling.BICUBIC)
    canvas = bg.point(lambda v: int(v * 0.96))
    draw = ImageDraw.Draw(canvas)

    paint_rng = random.Random(5)
    gd, gl, td, tl = (1.05, 0.80, 0.52, 1.45) if high_contrast else (1.035, 0.86, 0.83, 1.2)
    light_bias = 24 if high_contrast else 7
    pad = 40.0

    # First pass: brush paint bands. Keep RNG sequence identical across full and near renders.
    for h, line, _text, _si, _size, _gap, dark in strokes:
        nz0 = paint_rng.gauss(0.0, 3.2)
        nz1 = paint_rng.gauss(0.0, 3.2)
        nz2 = paint_rng.gauss(0.0, 3.2)
        if (x0 > 0 or y0 > 0 or x1 < SIZE or y1 < SIZE) and not any(
            x0 - pad <= px <= x1 + pad and y0 - pad <= py <= y1 + pad for px, py in line[::4]
        ):
            continue
        kcol = gd if dark else gl
        w_line = max(1, round(h * 1.12 * scale))
        n_pts = len(line)
        for i in range(0, n_pts - 1, 2):
            px0, py0 = line[i]
            j = min(i + 3, n_pts - 1)
            px1, py1 = line[j]
            c0, c1, c2 = soft_px[int(px0), int(py0)]
            fill = (
                max(0, min(255, int(c0 * kcol + nz0))),
                max(0, min(255, int(c1 * kcol + nz1))),
                max(0, min(255, int(c2 * kcol + nz2))),
            )
            draw.line(
                [((px0 - x0) * scale, (py0 - y0) * scale), ((px1 - x0) * scale, (py1 - y0) * scale)],
                fill=fill,
                width=w_line,
            )

    # Second pass: rotated letter stamps along each stroke.
    fonts: dict[int, ImageFont.FreeTypeFont] = {}
    stamps: dict[tuple[str, int, int], tuple[Image.Image, int, int] | None] = {}

    for _h, line, text, _si, size, gap, dark in strokes:
        if (x0 > 0 or y0 > 0 or x1 < SIZE or y1 < SIZE) and not any(
            x0 - pad <= px <= x1 + pad and y0 - pad <= py <= y1 + pad for px, py in line[::4]
        ):
            continue
        pos = 0.0
        q = max(8, round(size * scale))
        fnt = fonts.get(q)
        if fnt is None:
            fnt = ImageFont.truetype(font_path, q)
            fonts[q] = fnt
        n_pts = len(line)
        for ch in text:
            a = adv[ch] * size
            mpos = (pos + a * 0.5) / _STEP
            pos += a + gap
            i = int(mpos)
            if i >= n_pts - 1:
                break
            if ch == " ":
                continue
            frac = mpos - i
            lx0, ly0 = line[i]
            lx1, ly1 = line[i + 1]
            x = lx0 + (lx1 - lx0) * frac
            y = ly0 + (ly1 - ly0) * frac
            if not (x0 - 30.0 < x < x1 + 30.0 and y0 - 30.0 < y < y1 + 30.0):
                continue
            i0 = max(0, i - 1)
            i1 = min(n_pts - 1, i + 2)
            dx = line[i1][0] - line[i0][0]
            dy = line[i1][1] - line[i0][1]
            th = round(math.degrees(math.atan2(dy, dx)) / 3.0) * 3
            key = (ch, q, th)
            if key not in stamps:
                half = q * 2
                glyph = Image.new("L", (half * 2, half * 2))
                ImageDraw.Draw(glyph).text((half, half + q * 0.31), ch, 255, font=fnt, anchor="ms")
                glyph = glyph.rotate(-th, resample=Image.Resampling.BICUBIC)
                bbox = glyph.getbbox()
                stamps[key] = (glyph.crop(bbox), bbox[0] - half, bbox[1] - half) if bbox else None
            stamp = stamps[key]
            if stamp is None:
                continue
            c0, c1, c2 = soft_px[min(SIZE - 1, max(0, int(x))), min(SIZE - 1, max(0, int(y)))]
            if dark:
                col = (
                    max(0, min(255, int(c0 * td - 2))),
                    max(0, min(255, int(c1 * td - 2))),
                    max(0, min(255, int(c2 * td - 2))),
                )
            else:
                col = (
                    max(0, min(255, int(c0 * tl + light_bias))),
                    max(0, min(255, int(c1 * tl + light_bias))),
                    max(0, min(255, int(c2 * tl + light_bias))),
                )
            u = (x - x0) * scale
            v = (y - y0) * scale
            canvas.paste(col, (round(u + stamp[1]), round(v + stamp[2])), stamp[0])

    return canvas


def _webp_bytes(image, side: int, quality: int) -> bytes:
    """Resize `image` to (side, side) with LANCZOS and encode as WebP."""
    from PIL import Image

    resized = image if image.size == (side, side) else image.resize((side, side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    resized.save(buf, "WEBP", quality=quality, method=6)
    return buf.getvalue()


def paint(picture: bytes, sentences: Sequence[str], *, seed: int, answer: bool) -> Painted | None:
    """Paint a portrait or answer face out of `sentences`, returning WebPs and stroke geometry."""
    from PIL import Image, ImageFilter

    supported = _supported_codepoints(_FONT_PATH)
    units = _build_units(sentences, supported)
    if units is None:
        return None

    with Image.open(io.BytesIO(picture)) as src:
        image = src.convert("RGB").resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    rng = random.Random(seed)
    ca, sa, sep = _compute_field(image)
    lines = _trace_lines(ca, sa, sep, rng)
    font_path = str(_FONT_PATH)
    raw_strokes, adv = _select_strokes(lines, units, len(sentences), image, font_path, rng)

    stroke_records: list[Stroke] = []
    for h, line, text, si, size, gap, dark in raw_strokes:
        sampled = line[::6]
        if (len(line) - 1) % 6 != 0:
            sampled.append(line[-1])
        pts = tuple(round(coord) for pt in sampled for coord in pt)
        stroke_records.append(
            Stroke(
                band=round(h, 1),
                size=round(size, 1),
                gap=round(gap, 2),
                dark=dark,
                sentence=si,
                text=text,
                points=pts,
            )
        )
    strokes_tuple = tuple(stroke_records)

    soft_px = image.filter(ImageFilter.GaussianBlur(3)).load()
    under = image.filter(ImageFilter.GaussianBlur(12))

    full_canvas = _render(image, soft_px, under, raw_strokes, adv, font_path, 1.0, (0, 0, SIZE, SIZE), False)

    if answer:
        return Painted(
            pictures={720: _webp_bytes(full_canvas, 720, 58)},
            near=None,
            near_place=None,
            strokes=strokes_tuple,
        )

    pictures = {
        240: _webp_bytes(full_canvas, 240, 62),
        640: _webp_bytes(full_canvas, 640, 50),
        1120: _webp_bytes(full_canvas, 1120, 50),
    }
    place = near_place(strokes_tuple)
    px0 = _PLACE_X[place % 3]
    py0 = _PLACE_Y[place // 3]
    near_canvas = _render(
        image,
        soft_px,
        under,
        raw_strokes,
        adv,
        font_path,
        1.5,
        (px0, py0, px0 + _PLACE_SIDE, py0 + _PLACE_SIDE),
        True,
    )
    near_blob = _webp_bytes(near_canvas, 720, 42)
    return Painted(
        pictures=pictures,
        near=near_blob,
        near_place=place,
        strokes=strokes_tuple,
    )
