// The portal's script: a reading glass that reveals the sentences painted into a face.
//
// Everything on the site works without this file; when it runs, it reads the stroke data
// already served for the painting. Its pure functions are exported so Node can test them
// without a browser or a document.

const PAINTING_SIDE = 2048;
const STROKE_FONT_FAMILY = '"Stroke Serif"';
const strokeFont = (pixels) => `700 ${pixels}px ${STROKE_FONT_FAMILY}`;

const GLASS_MIN_RADIUS = 72;
const GLASS_MAX_RADIUS = 150;
const GLASS_SHARE = 0.23;
const NARROW_PAINTING = 600;
const ZOOM_WIDE = 1.55;
const ZOOM_NARROW = 1.25;
const ARROW_STEP = 22;
// Keep the active stroke steady when a slow drag rides the equidistant midline between two gaps.
const GLASS_STICKY_UNITS = 1.5;
const FACE_CLEARANCE = 480;
// Portraits place the head above the square's middle (37% down), with ~240 painting units
// of half-width around the face to stay clear of when choosing where the glass begins.
const HEAD_CENTER_Y_SHARE = 0.37;
const HEAD_RADIUS_UNITS = 240;

const PALETTE_SIDE = 200;
const HANDLE_INSET = 4;
const DEFAULT_HANDLE_SIDE = 44;

// Widen each painted band slightly past its nominal width so adjacent strokes cover the photo between them.
const BAND_EXPANSION = 1.14;
// Extend each butt-capped segment 15% into the next so curved strokes leave no hairline cracks at vertices.
const SEGMENT_OVERLAP = 0.15;
// Shift the zoomed band's ground lighter under dark ink and darker under light ink so letters read sharply in the lens.
const BAND_LIGHTEN = 1.06;
const BAND_DARKEN = 0.74;
// Darken sampled colours for dark ink, and brighten plus lift toward white for light ink so glyphs read on all tones.
const DARK_INK_SCALE = 0.36;
const LIGHT_INK_SCALE = 1.35;
const LIGHT_INK_LIFT = 70;
// Shift the alphabetic baseline down by ~31% of font size so glyphs sit vertically centered on the stroke's centerline.
const BASELINE_OFFSET = 0.31;

const ACTIVE_BAND = "#ffffff";
const ACTIVE_INK = "#470f08";
const FOCUS_RING_LIGHT = "#ffffff";
// Matches CSS `.glass:focus-visible` outline width (4 px); canvas adds a 3 px inner light ring meeting it.
const FOCUS_OUTER_PX = 4;
const FOCUS_INNER_PX = 3;

const STARTS_WITH_WORD = /^[\p{L}\p{N}\p{M}]/u;
const ENDS_WITH_WORD = /[\p{L}\p{N}\p{M}]$/u;

// Vote and flight timing and geometry constants.
// Matches the site's single responsive breakpoint in site.css (`@media (min-width: 50rem)`).
const WIDE_SCREEN_QUERY = "(min-width: 50rem)";
const VOTE_TIMEOUT_MS = 10_000;
const HANDOVER_RESET_MS = 10_000;
const FLIGHT_WAIT_MS = 3000;
const FLIGHT_DURATION_MS = 2400;
const FLIGHT_WORD_MS = 600;
const FLIGHT_FADE_MS = 300;
const FLIGHT_MAX_MS = 3000;
const PACE_SETUP_LIMIT_MS = 600;
const PACE_LATE_FRAME_MS = 67;
const PACE_WINDOW = 6;
const PACE_LATE_STOP = 4;
// Match brushwork's uncovered area (~79%) without per-pixel readback, capped at 560 px wide.
const UNCOVER_MAX_SIDE = 560;
const UNCOVER_NARROW_SCALE = 1.5;
const UNCOVER_BAND_SCALE = 1.32;
// Matches `--wall-deep` in site.css: the dark red ground of the uncovering canvas before strokes land.
const UNCOVER_GROUND = "#470f08";
// Durations below include a 50 ms margin over their matching CSS animations in site.css:
// `.seal` (0.45s + 0.45s), `.arriving img` (0.5s), and `.flight-reveal img` (0.3s).
const SEAL_BREAK_MS = 950;
const PICTURE_ARRIVE_MS = 550;
const FLIGHT_REVEAL_MS = 350;
// Keep the air lively without overloading software-rendered viewports.
const FLIGHT_MAX_AIR_WORDS_WIDE = 200;
const FLIGHT_MAX_AIR_WORDS_NARROW = 120;
const FLIGHT_MIN_RUN_LENGTH = 6;
const FLIGHT_FONT_PX = 13;
const FLIGHT_LINE_HEIGHT_PX = 18;
const FLIGHT_ARC_PX = 44;
// Default sprite-sheet row width (grows if any single phrase is wider); gutter keeps rotated blits from bleeding.
const WORD_SHEET_MIN_WIDTH = 1024;
const WORD_SLOT_PAD = 4;
const WORD_SLOT_GUTTER = 2;
// Extra margin in CSS pixels around each rotated sprite's reach for overlay bounds and dirty-rect clearing.
const SPRITE_REACH_PAD = 4;
// Small page-space margins around the card/picture so rotated flying phrases are not clipped at the edges.
const OVERLAY_PAD_X = 24;
const OVERLAY_PAD_TOP = 16;
const OVERLAY_PAD_BOTTOM = 24;
// Breathing room above the chosen picture when jumping it into view.
const VIEWPORT_TOP_PADDING = 16;
// Start off-screen paragraphs slightly below the overlay's lower edge so words enter smoothly from below.
const OFFSCREEN_LAUNCH_OFFSET = 20;
// Keep each phrase's horizontal launch inside its line box so words stay over the text column.
const FALLBACK_ALONG = 0.25;
const UNMATCHED_ALONG = 0.2;
const ALONG_MIN = 0.05;
const ALONG_MAX = 0.75;
// Bound landing word scale so tiny or oversized strokes stay legible as they arrive.
const MIN_LAND_SCALE = 0.55;
const MAX_LAND_SCALE = 1.8;
// Front-load launches slightly so broad background strokes fill briskly before fine facial strokes taper in.
const LAUNCH_CURVE_EXPONENT = 0.85;
// Warm terracotta ink that reads cleanly over both white paper and dark canvas ground.
const FLIGHT_WORD_INK = "#c0563e";
const BODY_FONT_FAMILY = '"Portal Text", Georgia, serif';

const ARROW_DIRECTIONS = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

function clamp(value, low, high) {
  return Math.max(low, Math.min(high, value));
}

/** Squared distance from (x, y) to the line segment (ax, ay)-(bx, by). */
function distanceSquaredToSegment(x, y, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const lengthSquared = dx * dx + dy * dy;
  const part = lengthSquared > 0 ? clamp(((x - ax) * dx + (y - ay) * dy) / lengthSquared, 0, 1) : 0;
  const nearX = ax + part * dx;
  const nearY = ay + part * dy;
  return (x - nearX) ** 2 + (y - nearY) ** 2;
}

/**
 * Turns the raw stroke tuples from strokes.json into named records with cumulative arc lengths
 * and padded bounding boxes. Strokes with fewer than two points are dropped.
 */
export function prepare(strokes) {
  const prepared = [];
  for (const [band, size, gap, dark, sentence, text, points] of strokes) {
    if (!points || points.length < 4) continue;
    let x0 = points[0];
    let x1 = points[0];
    let y0 = points[1];
    let y1 = points[1];
    const at = [0];
    for (let index = 2; index < points.length; index += 2) {
      const px = points[index];
      const py = points[index + 1];
      if (px < x0) x0 = px;
      if (px > x1) x1 = px;
      if (py < y0) y0 = py;
      if (py > y1) y1 = py;
      at.push(at[at.length - 1] + Math.hypot(px - points[index - 2], py - points[index - 1]));
    }
    const half = band / 2;
    prepared.push({
      band,
      size,
      gap,
      dark: Boolean(dark),
      sentence,
      text,
      points,
      at,
      box: { x0: x0 - half, y0: y0 - half, x1: x1 + half, y1: y1 + half },
    });
  }
  return prepared;
}

/** Minimum squared distance from (x, y) to any segment of a prepared stroke's centerline. */
function distanceSquaredToStroke(stroke, x, y) {
  const { points } = stroke;
  let closest = Infinity;
  for (let index = 2; index < points.length; index += 2) {
    const distSquared = distanceSquaredToSegment(
      x,
      y,
      points[index - 2],
      points[index - 1],
      points[index],
      points[index + 1],
    );
    if (distSquared < closest) closest = distSquared;
  }
  return closest;
}

/**
 * Finds the stroke nearest to (x, y) in painting units (0..2048), considering only strokes
 * whose centerline passes within half their band width of the point.
 */
export function strokeAt(prepared, x, y) {
  let nearest = null;
  let bestSquared = Infinity;
  for (const stroke of prepared) {
    const { box, band } = stroke;
    if (x < box.x0 || x > box.x1 || y < box.y0 || y > box.y1) continue;
    const closest = distanceSquaredToStroke(stroke, x, y);
    if (closest <= (band / 2) ** 2 && closest < bestSquared) {
      bestSquared = closest;
      nearest = stroke;
    }
  }
  return nearest;
}

/**
 * Finds the stroke read by a glass centered at (x, y) with visible radius `radius` in painting units.
 * When the center covers a stroke, `strokeAt` decides; otherwise the stroke whose edge (distance less
 * half its band) lies nearest inside the glass wins. Passing `current` keeps a slow drag from flickering
 * between strokes at the same edge distance while `current` remains inside the glass.
 */
export function strokeInGlass(prepared, x, y, radius, current = null) {
  const direct = strokeAt(prepared, x, y);
  if (direct) return direct;
  if (radius <= 0 || prepared.length === 0) return null;

  let best = null;
  let bestEdge = Infinity;
  let currentEdge = Infinity;
  for (const stroke of prepared) {
    const { box, band } = stroke;
    if (x < box.x0 - radius || x > box.x1 + radius || y < box.y0 - radius || y > box.y1 + radius) continue;
    const edge = Math.sqrt(distanceSquaredToStroke(stroke, x, y)) - band / 2;
    if (edge > radius) continue;
    if (stroke === current) currentEdge = edge;
    if (edge < bestEdge) {
      bestEdge = edge;
      best = stroke;
    }
  }
  if (currentEdge <= radius && currentEdge <= bestEdge + GLASS_STICKY_UNITS) return current;
  return best;
}

/**
 * Finds `run` inside `sentence`, preferring a match that stands at word borders in any script
 * (English and Greek alike), and falling back to the first occurrence anywhere if none does.
 */
export function findRun(sentence, run) {
  if (!run) return -1;
  const first = sentence.indexOf(run);
  if (first < 0) return -1;

  const startsWord = STARTS_WITH_WORD.test(run);
  const endsWord = ENDS_WITH_WORD.test(run);
  for (let index = first; index >= 0; index = sentence.indexOf(run, index + 1)) {
    const end = index + run.length;
    const leftClear = index === 0 || !startsWord || !ENDS_WITH_WORD.test(sentence.slice(Math.max(0, index - 2), index));
    const rightClear = end === sentence.length || !endsWord || !STARTS_WITH_WORD.test(sentence.slice(end, end + 2));
    if (leftClear && rightClear) return index;
  }
  return first;
}

/**
 * Checks whether the revealed cards after a vote match the cards the reader saw before voting:
 * same count (at least one), same language and text in page order, and only `choice` (or none
 * for a skip) marked as chosen.
 */
export function sameCards(before, after, choice) {
  if (!Array.isArray(before) || !Array.isArray(after) || before.length === 0 || before.length !== after.length) {
    return false;
  }
  if (choice !== null && (!Number.isInteger(choice) || choice < 0 || choice >= after.length)) {
    return false;
  }
  for (let index = 0; index < before.length; index++) {
    const prev = before[index];
    const next = after[index];
    if (prev.language !== next.language || prev.text !== next.text) return false;
    if (Boolean(next.chosen) !== (choice === index)) return false;
  }
  return true;
}

/**
 * Tracks whether a word flight is still smooth enough to keep running.
 * Once it returns "stop", every later call returns "stop".
 */
export class Pace {
  #stopped;
  #first = null;
  #last = null;
  #calls = 0;
  #recent = [];

  constructor(setupMs) {
    this.#stopped = setupMs > PACE_SETUP_LIMIT_MS;
  }

  get stopped() {
    return this.#stopped;
  }

  frame(now, hidden) {
    if (this.#stopped) return "stop";
    if (hidden) {
      this.#stopped = true;
      return "stop";
    }
    this.#calls += 1;
    if (this.#calls === 1) {
      this.#first = now;
      this.#last = now;
      return "go";
    }
    if (this.#calls === 2) {
      this.#last = now;
      return "go";
    }

    const gap = now - this.#last;
    this.#last = now;
    this.#recent.push(gap);
    if (this.#recent.length > PACE_WINDOW) this.#recent.shift();

    let late = 0;
    for (const ms of this.#recent) {
      if (ms > PACE_LATE_FRAME_MS) late += 1;
    }
    if (late >= PACE_LATE_STOP || now - this.#first >= FLIGHT_MAX_MS) {
      this.#stopped = true;
      return "stop";
    }
    return "go";
  }
}

/**
 * Packs measured phrases into rows on a sprite sheet without ever truncating a phrase or overlapping neighbours.
 * Grows the sheet width whenever any phrase exceeds `minWidth`.
 */
export function packWordSheet(items, lineHeight, minWidth = WORD_SHEET_MIN_WIDTH) {
  const unique = [];
  const seen = new Set();
  let maxSlotWidth = 0;
  for (const item of items) {
    if (!item?.text || seen.has(item.text)) continue;
    seen.add(item.text);
    const width = Math.max(1, Math.ceil(item.width));
    if (width > maxSlotWidth) maxSlotWidth = width;
    unique.push({ text: item.text, width });
  }
  if (unique.length === 0) {
    return { width: 0, height: 0, slots: new Map() };
  }

  const sheetWidth = Math.max(minWidth, maxSlotWidth);
  const rowStride = lineHeight + WORD_SLOT_GUTTER;
  const slots = new Map();
  let sx = 0;
  let sy = 0;
  for (const { text, width } of unique) {
    if (sx > 0 && sx + width > sheetWidth) {
      sx = 0;
      sy += rowStride;
    }
    slots.set(text, { x: sx, y: sy, width });
    sx += width + WORD_SLOT_GUTTER;
  }
  return { width: sheetWidth, height: sy + lineHeight, slots };
}

/** Middle vertex of a stroke, matching the centerline point used to place the glass on it. */
function strokeMiddle(stroke) {
  const offset = Math.floor(stroke.points.length / 4) * 2;
  return [stroke.points[offset], stroke.points[offset + 1]];
}

/** Position and smoothed tangent angle at `distance` painting units along a stroke. */
function spotAlong(stroke, distance) {
  const { at, points } = stroke;
  let seg = 1;
  while (seg < at.length - 1 && at[seg] < distance) seg++;
  const span = at[seg] - at[seg - 1] || 1;
  const part = (distance - at[seg - 1]) / span;
  const offset = seg * 2;
  const ax = points[offset - 2];
  const ay = points[offset - 1];
  const bx = points[offset];
  const by = points[offset + 1];

  const baseAngle = Math.atan2(by - ay, bx - ax);
  let angle = baseAngle;
  let neighbour = baseAngle;
  if (part > 0.5 && offset + 2 < points.length) {
    neighbour = Math.atan2(points[offset + 3] - by, points[offset + 2] - bx);
  } else if (part < 0.5 && offset > 3) {
    neighbour = Math.atan2(ay - points[offset - 3], ax - points[offset - 4]);
  }
  let turn = neighbour - baseAngle;
  if (turn > Math.PI) turn -= 2 * Math.PI;
  if (turn < -Math.PI) turn += 2 * Math.PI;
  // Blend smoothly into the neighbouring segment so letters do not kink sharply at vertices.
  angle += turn * Math.abs(part - 0.5);

  return [ax + (bx - ax) * part, ay + (by - ay) * part, angle];
}

function isBetterStart(candidate, best) {
  if (!best) return true;
  if (candidate.clearOfHead !== best.clearOfHead) {
    return candidate.clearOfHead > best.clearOfHead;
  }
  if (candidate.sentenceLength !== best.sentenceLength) {
    return candidate.sentenceLength > best.sentenceLength;
  }
  if (candidate.hitsOwn !== best.hitsOwn) {
    return candidate.hitsOwn > best.hitsOwn;
  }
  if (candidate.clearOfHead && candidate.runLength !== best.runLength) {
    return candidate.runLength > best.runLength;
  }
  return candidate.headDist > best.headDist;
}

/**
 * Picks where the glass begins: among strokes clear of the head and with room for the whole
 * circle, the longest sentence wins; if none is clear of the head, the longest sentence outside
 * the center wins; otherwise the farthest stroke with room, or the top-left corner where it fits.
 */
function chooseStart(prepared, sentences, radiusUnits) {
  const center = PAINTING_SIDE / 2;
  const headY = PAINTING_SIDE * HEAD_CENTER_Y_SHARE;
  const clearance = Math.max(FACE_CLEARANCE, radiusUnits);
  const headClearance = radiusUnits + HEAD_RADIUS_UNITS;
  const fits = (x, y) =>
    x >= radiusUnits && x <= PAINTING_SIDE - radiusUnits && y >= radiusUnits && y <= PAINTING_SIDE - radiusUnits;

  let best = null;
  let farthestInRoom = null;
  let farthestDist = -1;

  for (const stroke of prepared) {
    const [x, y] = strokeMiddle(stroke);
    if (!fits(x, y)) continue;
    const dist = Math.hypot(x - center, y - center);

    if (dist > farthestDist) {
      farthestDist = dist;
      farthestInRoom = [x, y];
    }

    if (dist <= clearance) continue;
    const sentenceLength = sentences[stroke.sentence]?.[0]?.length ?? 0;
    const headDist = Math.hypot(x - center, y - headY);
    const candidate = {
      point: [x, y],
      sentenceLength,
      // Prefer a point where strokeAt resolves to this sentence if another stroke crosses here.
      hitsOwn: strokeAt(prepared, x, y)?.sentence === stroke.sentence ? 1 : 0,
      clearOfHead: headDist >= headClearance ? 1 : 0,
      runLength: stroke.text.length,
      headDist,
    };

    if (isBetterStart(candidate, best)) best = candidate;
  }

  if (best) return best.point;
  if (farthestInRoom) return farthestInRoom;
  const corner = clamp(radiusUnits, 0, center);
  return [corner, corner];
}

/** Samples colours from a small downscaled copy of the painting so frames stay fast. */
function buildPalette(image) {
  const sample = document.createElement("canvas");
  sample.width = PALETTE_SIDE;
  sample.height = PALETTE_SIDE;
  const context = sample.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  context.drawImage(image, 0, 0, PALETTE_SIDE, PALETTE_SIDE);
  const data = context.getImageData(0, 0, PALETTE_SIDE, PALETTE_SIDE).data;

  return (x, y, scale, lift = 0) => {
    const col = clamp(Math.floor((x * PALETTE_SIDE) / PAINTING_SIDE), 0, PALETTE_SIDE - 1);
    const row = clamp(Math.floor((y * PALETTE_SIDE) / PAINTING_SIDE), 0, PALETTE_SIDE - 1);
    const index = 4 * (row * PALETTE_SIDE + col);
    const red = clamp(Math.floor(data[index] * scale + lift), 0, 255);
    const green = clamp(Math.floor(data[index + 1] * scale + lift), 0, 255);
    const blue = clamp(Math.floor(data[index + 2] * scale + lift), 0, 255);
    return `rgb(${red},${green},${blue})`;
  };
}

/** Unit advance width of a single glyph in Stroke Serif, cached across strokes. */
function charAdvance(char, context, cache) {
  const cached = cache.get(char);
  if (cached !== undefined) return cached;
  context.save();
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.font = strokeFont(100);
  const width = context.measureText(char).width / 100;
  context.restore();
  cache.set(char, width);
  return width;
}

/**
 * Computes a stroke's frame-invariant band segments, solid active path, and letter placements
 * once when the stroke first enters the glass.
 */
function buildStrokeLayout(stroke, sampleColor, context, advanceCache) {
  const { points, band, dark, size, gap, text } = stroke;
  const bandTone = dark ? BAND_LIGHTEN : BAND_DARKEN;
  const bandSegments = [];
  const solidPath = new Path2D();
  solidPath.moveTo(points[0], points[1]);

  for (let index = 2; index < points.length; index += 2) {
    const ax = points[index - 2];
    const ay = points[index - 1];
    const bx = points[index];
    const by = points[index + 1];
    solidPath.lineTo(bx, by);

    const path = new Path2D();
    path.moveTo(ax, ay);
    path.lineTo(bx, by);
    if (index + 2 < points.length) {
      path.lineTo(
        bx + (points[index + 2] - bx) * SEGMENT_OVERLAP,
        by + (points[index + 3] - by) * SEGMENT_OVERLAP,
      );
    }
    bandSegments.push({
      path,
      color: sampleColor((ax + bx) / 2, (ay + by) / 2, bandTone),
    });
  }

  const glyphs = [];
  const baseline = size * BASELINE_OFFSET;
  let distance = 0;
  for (const char of text) {
    const advance = charAdvance(char, context, advanceCache) * size;
    if (char !== " ") {
      const [x, y, angle] = spotAlong(stroke, distance + advance / 2);
      const cos = Math.cos(angle);
      const sin = Math.sin(angle);
      glyphs.push({
        char,
        // Pre-apply the vertical baseline offset in painting units so frames only translate and scale.
        gx: x - sin * baseline,
        gy: y + cos * baseline,
        cos,
        sin,
        color: dark ? sampleColor(x, y, DARK_INK_SCALE) : sampleColor(x, y, LIGHT_INK_SCALE, LIGHT_INK_LIFT),
      });
    }
    distance += advance + gap;
  }

  return { bandWidth: band * BAND_EXPANSION, bandSegments, solidPath, glyphs };
}

/** Paints the cached oil band beneath a stroke. Expects the painting's coordinate transform. */
function drawBand(context, layout, solidColor) {
  context.lineWidth = layout.bandWidth;
  context.lineJoin = "round";

  if (solidColor) {
    context.lineCap = "round";
    context.strokeStyle = solidColor;
    context.stroke(layout.solidPath);
    return;
  }

  context.lineCap = "butt";
  for (const segment of layout.bandSegments) {
    context.strokeStyle = segment.color;
    context.stroke(segment.path);
  }
}

/** Draws a stroke's cached glyphs rotated along its centerline. */
function drawLetters(context, layout, scale, originX, originY, solidInk) {
  if (solidInk) context.fillStyle = solidInk;
  for (const glyph of layout.glyphs) {
    context.setTransform(
      glyph.cos,
      glyph.sin,
      -glyph.sin,
      glyph.cos,
      (glyph.gx - originX) * scale,
      (glyph.gy - originY) * scale,
    );
    if (!solidInk) context.fillStyle = glyph.color;
    context.fillText(glyph.char, 0, 0);
  }
}

/** Draws an inner light ring meeting CSS `.glass:focus-visible`'s dark outer outline so focus reads on dark paint. */
function drawFocusRing(context, canvasSide, dpr) {
  const center = canvasSide / 2;
  // Overlap 0.5 px beneath the dark CSS outline's inner edge so the two rings meet without a subpixel seam.
  const innerWidth = (FOCUS_INNER_PX + 0.5) * dpr;
  const radius = center - FOCUS_OUTER_PX * dpr - (FOCUS_INNER_PX - 0.5) * 0.5 * dpr;

  context.setTransform(1, 0, 0, 1, 0, 0);
  context.beginPath();
  context.arc(center, center, radius, 0, Math.PI * 2);
  context.lineWidth = innerWidth;
  context.strokeStyle = FOCUS_RING_LIGHT;
  context.stroke();
}

/** Resolves a stroke's sentence and source piece once for display and navigation. */
function lookupStroke(data, stroke) {
  if (!stroke) return null;
  const entry = data.sentences[stroke.sentence];
  if (!entry) return null;
  const [sentenceText, originalText, pieceIndex, sentenceId] = entry;
  const piece = data.pieces[pieceIndex];
  if (!piece) return null;
  const [label, href, labelLanguage] = piece;
  return { sentenceText, originalText, sentenceId, label, href, labelLanguage };
}

/** Updates the `.heard` readout beside the painting with the active stroke's sentence and source. */
function describeStroke(elements, data, stroke, languages) {
  const info = lookupStroke(data, stroke);
  if (!info) return false;

  const { quote, beneath, from, openLink } = elements;
  const { paintingLanguage, pageLanguage } = languages;

  quote.textContent = "";
  const matchIndex = findRun(info.sentenceText, stroke.text);
  if (matchIndex < 0) {
    quote.textContent = info.sentenceText;
  } else {
    const mark = document.createElement("mark");
    mark.textContent = stroke.text;
    quote.append(
      info.sentenceText.slice(0, matchIndex),
      mark,
      info.sentenceText.slice(matchIndex + stroke.text.length),
    );
  }

  if (paintingLanguage && paintingLanguage !== pageLanguage) {
    quote.lang = paintingLanguage;
  } else {
    quote.removeAttribute("lang");
  }

  if (info.originalText) {
    beneath.textContent = info.originalText;
    beneath.hidden = false;
  } else {
    beneath.textContent = "";
    beneath.hidden = true;
  }

  from.textContent = info.label;
  if (info.labelLanguage && info.labelLanguage !== pageLanguage) {
    from.lang = info.labelLanguage;
  } else {
    from.removeAttribute("lang");
  }

  openLink.setAttribute("href", `${info.href}#${info.sentenceId}`);
  return true;
}

/** Moves focus to the sentence element named by `id`, if it exists on this page. */
function focusSentence(id) {
  if (!id) return;
  const target = document.getElementById(id);
  if (!target || !target.matches(".text span")) return;
  target.tabIndex = -1;
  target.scrollIntoView({ block: "center", behavior: "instant" });
  target.focus({ preventScroll: true });
}

/** Gives focus to whichever sentence `location.hash` names on load or history navigation. */
function focusHashTarget() {
  if (location.hash.length < 2) return;
  let id;
  try {
    id = decodeURIComponent(location.hash.slice(1));
  } catch {
    return;
  }
  focusSentence(id);
}

/** Opens the active stroke's sentence, focusing once whether the hash changes or stays the same. */
function openStroke(data, stroke) {
  const info = lookupStroke(data, stroke);
  if (!info) return;

  if (info.href === location.pathname) {
    const nextHash = `#${info.sentenceId}`;
    if (location.hash === nextHash) {
      focusSentence(info.sentenceId);
    } else {
      // Updating location.hash fires `hashchange`, which calls `focusHashTarget` once.
      location.hash = nextHash;
    }
  } else {
    location.assign(`${info.href}#${info.sentenceId}`);
  }
}

async function fetchStrokes(url, signal) {
  const response = await fetch(url, signal ? { signal } : undefined);
  if (!response.ok) throw new Error(`strokes ${response.status}`);
  return response.json();
}

/** Creates the glass canvas with its accessible name, and the touch handle, which is for fingers alone. */
function createGlassElements(heard) {
  const canvas = document.createElement("canvas");
  canvas.className = "glass";
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "application");
  canvas.setAttribute("aria-label", heard.dataset.label || "");

  const handle = document.createElement("button");
  handle.type = "button";
  handle.className = "glass-handle";
  handle.tabIndex = -1;
  // Pressing it does nothing, so a screen reader is not told of a button.
  handle.setAttribute("aria-hidden", "true");

  return { canvas, handle };
}

/** Paints one frame of the reading glass using cached per-stroke layouts. */
function renderGlass(context, canvas, image, prepared, state, sampleColor, advanceCache, layoutCache) {
  const scale = state.zoom * state.dpr;
  const halfView = state.radius / state.zoom;
  const originX = state.cx - halfView;
  const originY = state.cy - halfView;
  const viewRight = state.cx + halfView;
  const viewBottom = state.cy + halfView;
  const canvasSide = canvas.width;

  const active = strokeInGlass(prepared, state.cx, state.cy, halfView, state.current) ?? state.current;
  const visible = prepared.filter(
    ({ box: bounds }) =>
      bounds.x1 > originX && bounds.x0 < viewRight && bounds.y1 > originY && bounds.y0 < viewBottom,
  );

  const layoutOf = (stroke) => {
    let layout = layoutCache.get(stroke);
    if (!layout) {
      layout = buildStrokeLayout(stroke, sampleColor, context, advanceCache);
      layoutCache.set(stroke, layout);
    }
    return layout;
  };

  for (const stroke of visible) layoutOf(stroke);
  if (active) layoutOf(active);

  context.setTransform(1, 0, 0, 1, 0, 0);
  context.clearRect(0, 0, canvasSide, canvasSide);
  context.save();
  context.beginPath();
  context.arc(canvasSide / 2, canvasSide / 2, canvasSide / 2, 0, Math.PI * 2);
  context.clip();
  context.drawImage(
    image,
    0,
    0,
    image.naturalWidth,
    image.naturalHeight,
    -originX * scale,
    -originY * scale,
    PAINTING_SIDE * scale,
    PAINTING_SIDE * scale,
  );

  context.setTransform(scale, 0, 0, scale, -originX * scale, -originY * scale);
  for (const stroke of visible) {
    if (stroke !== active) drawBand(context, layoutOf(stroke), null);
  }
  if (active) {
    drawBand(context, layoutOf(active), ACTIVE_BAND);
  }

  context.textAlign = "center";
  let lastSize = -1;
  const setFontSize = (size) => {
    if (size !== lastSize) {
      context.font = strokeFont(size * scale);
      lastSize = size;
    }
  };
  for (const stroke of visible) {
    if (stroke !== active) {
      setFontSize(stroke.size);
      drawLetters(context, layoutOf(stroke), scale, originX, originY, null);
    }
  }
  if (active) {
    setFontSize(active.size);
    drawLetters(context, layoutOf(active), scale, originX, originY, ACTIVE_INK);
  }

  if (canvas.matches(":focus-visible")) {
    drawFocusRing(context, canvasSide, state.dpr);
  }
  context.restore();

  return active;
}

/** Wires mouse, hovering pen, touch, handle drag, and keyboard interaction for the glass. */
function wireGlassInput(box, canvas, handle, openLink, data, prepared, state, actions) {
  box.addEventListener("pointerdown", (event) => {
    state.lastPointerType = event.pointerType || state.lastPointerType;
  });

  box.addEventListener("pointermove", (event) => {
    if (event.pointerType === "mouse") {
      actions.moveToClient(event.clientX, event.clientY);
    } else if (event.pointerType === "pen" && event.buttons === 0) {
      state.penHovered = true;
      actions.moveToClient(event.clientX, event.clientY);
    }
  });

  box.addEventListener("click", (event) => {
    if (event.target === handle || handle.contains(event.target)) return;
    const pointer = event.pointerType || state.lastPointerType;
    if (pointer === "mouse" || (pointer === "pen" && state.penHovered)) {
      actions.moveToClient(event.clientX, event.clientY);
      actions.syncCurrent();
      openStroke(data, state.current);
    } else {
      actions.moveToClient(event.clientX, event.clientY);
    }
  });

  canvas.addEventListener("focus", actions.scheduleDraw);
  canvas.addEventListener("blur", actions.scheduleDraw);

  canvas.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const step = ARROW_DIRECTIONS[event.key];
    if (step) {
      state.cx = clamp(state.cx + step[0] * ARROW_STEP, 0, PAINTING_SIDE);
      state.cy = clamp(state.cy + step[1] * ARROW_STEP, 0, PAINTING_SIDE);
      const hit = actions.activeStroke();
      if (hit) state.current = hit;
      actions.scheduleDraw();
      event.preventDefault();
    } else if (event.key === "Enter") {
      event.preventDefault();
      actions.syncCurrent();
      openStroke(data, state.current);
    }
  });

  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    event.stopPropagation();
    handle.setPointerCapture(event.pointerId);
    state.drag = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startCx: state.cx,
      startCy: state.cy,
    };
  });

  handle.addEventListener("pointermove", (event) => {
    const drag = state.drag;
    if (!drag || event.pointerId !== drag.id || state.width <= 0 || state.height <= 0) return;
    state.cx = clamp(drag.startCx + ((event.clientX - drag.startX) * PAINTING_SIDE) / state.width, 0, PAINTING_SIDE);
    state.cy = clamp(drag.startCy + ((event.clientY - drag.startY) * PAINTING_SIDE) / state.height, 0, PAINTING_SIDE);
    actions.scheduleDraw();
  });

  const endDrag = (event) => {
    if (state.drag && event.pointerId === state.drag.id) state.drag = null;
  };
  handle.addEventListener("pointerup", endDrag);
  handle.addEventListener("pointercancel", endDrag);
  handle.addEventListener("lostpointercapture", endDrag);

  // If the link targets the hash already in the address bar, the browser will not fire hashchange.
  openLink.addEventListener("click", () => {
    const info = lookupStroke(data, state.current);
    if (info && info.href === location.pathname && location.hash === `#${info.sentenceId}`) {
      focusSentence(info.sentenceId);
    }
  });
}

/** Watches width changes (ignoring height-only mobile bar shifts) and pixel-ratio changes between screens. */
function watchGlassBox(box, state, onMetricsChange) {
  if (typeof ResizeObserver !== "undefined") {
    const watcher = new ResizeObserver(() => {
      const nextWidth = box.clientWidth;
      if (nextWidth <= 0 || nextWidth === state.width) return;
      state.drag = null;
      onMetricsChange();
    });
    watcher.observe(box);
  }

  if (typeof window.matchMedia === "function") {
    const listen = () => {
      if (!box.isConnected) return;
      const query = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`);
      query.addEventListener(
        "change",
        () => {
          if (!box.isConnected) return;
          if (Math.min(2, window.devicePixelRatio || 1) !== state.dpr) {
            onMetricsChange();
          }
          listen();
        },
        { once: true },
      );
    };
    listen();
  }
}

/** Fetches stroke data and the brush font, then mounts the interactive reading glass. */
async function mountGlass(box) {
  const image = box.querySelector("img");
  const heard = box.nextElementSibling?.matches(".heard") ? box.nextElementSibling : null;
  const strokesUrl = box.dataset.strokes;
  if (!image || !heard || !strokesUrl) return;

  const [data, loadedFonts] = await Promise.all([
    fetchStrokes(strokesUrl),
    document.fonts.load(strokeFont(100)),
    image.decode(),
  ]);
  // An empty list: no rule names the font, as when site.css failed. A missing font file rejects instead.
  if (!loadedFonts || loadedFonts.length === 0) return;
  if (!image.naturalWidth || !image.naturalHeight) return;

  const prepared = prepare(data.strokes || []);
  if (prepared.length === 0) return;

  const elements = {
    quote: heard.querySelector("blockquote"),
    beneath: heard.querySelector(".beneath"),
    from: heard.querySelector(".from"),
    openLink: heard.querySelector("a.open"),
  };
  if (!elements.quote || !elements.beneath || !elements.from || !elements.openLink) return;

  const { canvas, handle } = createGlassElements(heard);
  const context = canvas.getContext("2d");
  const sampleColor = buildPalette(image);
  if (!context || !sampleColor || box.clientWidth <= 0) return;

  const languages = {
    paintingLanguage: box.dataset.language || "",
    pageLanguage: document.documentElement.lang || "",
  };
  const advanceCache = new Map();
  const layoutCache = new Map();

  const state = {
    width: box.clientWidth,
    height: box.clientHeight || box.clientWidth,
    handleWidth: DEFAULT_HANDLE_SIDE,
    handleHeight: DEFAULT_HANDLE_SIDE,
    radius: 0,
    zoom: ZOOM_WIDE,
    dpr: Math.min(2, window.devicePixelRatio || 1),
    cx: PAINTING_SIDE / 2,
    cy: PAINTING_SIDE / 2,
    current: null,
    described: null,
    drag: null,
    lastPointerType: "mouse",
    penHovered: false,
  };
  let frameId = null;

  function measureGlass() {
    state.width = box.clientWidth;
    state.height = box.clientHeight || state.width;
    if (handle.offsetWidth > 0 && handle.offsetHeight > 0) {
      state.handleWidth = handle.offsetWidth;
      state.handleHeight = handle.offsetHeight;
    }
    state.radius = Math.round(clamp(state.width * GLASS_SHARE, GLASS_MIN_RADIUS, GLASS_MAX_RADIUS));
    state.zoom = state.width < NARROW_PAINTING ? ZOOM_NARROW : ZOOM_WIDE;
    state.dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(2 * state.radius * state.dpr);
    canvas.height = canvas.width;
    canvas.style.width = `${2 * state.radius}px`;
    canvas.style.height = `${2 * state.radius}px`;
  }

  function positionGlass() {
    const screenScaleX = state.width / PAINTING_SIDE;
    const screenScaleY = state.height / PAINTING_SIDE;
    const centerX = state.cx * screenScaleX;
    const centerY = state.cy * screenScaleY;
    canvas.style.transform = `translate(${centerX - state.radius}px, ${centerY - state.radius}px)`;

    // Keep the handle's touch box wholly inside the painting even when the glass center reaches an edge.
    const handleX = clamp(centerX - state.handleWidth / 2, 0, Math.max(0, state.width - state.handleWidth));
    const handleY = clamp(
      centerY + state.radius - state.handleHeight - HANDLE_INSET,
      0,
      Math.max(0, state.height - state.handleHeight),
    );
    handle.style.transform = `translate(${handleX}px, ${handleY}px)`;
  }

  function commitStroke(stroke) {
    if (stroke) state.current = stroke;
    if (state.current && state.current !== state.described) {
      if (describeStroke(elements, data, state.current, languages)) {
        state.described = state.current;
      }
    }
  }

  function activeStroke() {
    return strokeInGlass(prepared, state.cx, state.cy, state.radius / state.zoom, state.current);
  }

  function syncCurrent() {
    commitStroke(activeStroke());
  }

  function draw() {
    frameId = null;
    if (state.width <= 0 || state.height <= 0) return;
    positionGlass();
    commitStroke(renderGlass(context, canvas, image, prepared, state, sampleColor, advanceCache, layoutCache));
  }

  function scheduleDraw() {
    if (frameId === null) {
      frameId = requestAnimationFrame(draw);
    }
  }

  function moveToClient(clientX, clientY) {
    const rect = box.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    state.cx = clamp(((clientX - rect.left) * PAINTING_SIDE) / rect.width, 0, PAINTING_SIDE);
    state.cy = clamp(((clientY - rect.top) * PAINTING_SIDE) / rect.height, 0, PAINTING_SIDE);
    scheduleDraw();
  }

  function redrawOnMetricsChange() {
    if (frameId !== null) {
      cancelAnimationFrame(frameId);
      frameId = null;
    }
    measureGlass();
    draw();
  }

  measureGlass();
  const startUnits = (state.radius * PAINTING_SIDE) / state.width;
  [state.cx, state.cy] = chooseStart(prepared, data.sentences, startUnits);

  const first = strokeAt(prepared, state.cx, state.cy);
  if (!first || !lookupStroke(data, first)) return;

  // Draw and describe first so nothing appears if the initial frame or sentence cannot be shown.
  draw();
  if (!state.described) return;

  box.append(canvas, handle);
  if (handle.offsetWidth > 0 && handle.offsetHeight > 0) {
    state.handleWidth = handle.offsetWidth;
    state.handleHeight = handle.offsetHeight;
    positionGlass();
  }
  box.classList.add("glass-ready");
  heard.hidden = false;

  wireGlassInput(box, canvas, handle, elements.openLink, data, prepared, state, {
    activeStroke,
    moveToClient,
    scheduleDraw,
    syncCurrent,
  });
  watchGlassBox(box, state, redrawOnMetricsChange);
}

/** Starts the glass. Where it cannot start, the room that site.css keeps for its sentence is given back. */
async function startGlass(box) {
  try {
    await mountGlass(box);
  } catch {
    // The page reads well without the glass.
  }
  box.parentElement.querySelector(".heard[hidden]")?.classList.add("silent");
}

/** Delays fetching stroke data and the brush font until the painting first appears on screen. */
function observeGlass(box) {
  box.parentElement.querySelector(".heard")?.classList.add("awaited");
  if (typeof IntersectionObserver === "undefined") {
    startGlass(box);
    return;
  }
  const observer = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    startGlass(box);
  });
  observer.observe(box);
}

// The vote and the flying words.

/** Reads each card's first `.text` (never inside `<details>`), its language, and whether it is chosen. */
function readCards(root, pageLanguage) {
  return [...root.querySelectorAll("article.card")].map((card) => {
    const textEl =
      card.querySelector(":scope > .text") ||
      [...card.querySelectorAll(".text")].find((element) => !element.closest("details"));
    return {
      language: textEl?.getAttribute("lang") || pageLanguage,
      text: textEl ? textEl.textContent : "",
      chosen: card.classList.contains("chosen"),
    };
  });
}

/** Runs `cleanup` once after `ms` or immediately if `signal` aborts, removing the abort listener either way. */
function afterOrAbort(ms, signal, cleanup) {
  if (signal.aborted) {
    cleanup();
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      cleanup();
      resolve();
    };
    const timer = setTimeout(finish, ms);
    signal.addEventListener("abort", finish, { once: true });
  });
}

/** Jumps the viewport so the chosen card's picture stands on screen, doing nothing if it already fits wholly. */
function scrollPictureIntoView(card) {
  if (!card) return;
  const pictureBox = card.querySelector(".canvas, .face, .portrait") || card;
  const rect = pictureBox.getBoundingClientRect();
  if (rect.top < 0 || rect.bottom > window.innerHeight) {
    window.scrollTo({ top: Math.max(0, window.scrollY + rect.top - VIEWPORT_TOP_PADDING), behavior: "instant" });
  }
}

/** Places each old card's seal into the revealed card's heading, breaks them apart, and cleans up after. */
function breakSeals(cards, oldSeals, signal) {
  const inserted = [];
  for (let index = 0; index < cards.length; index++) {
    const seal = oldSeals[index];
    const head = cards[index]?.querySelector(".card-head");
    if (!seal || !head) continue;
    head.prepend(seal);
    cards[index].classList.add("breaking");
    inserted.push([cards[index], seal]);
  }
  if (inserted.length === 0) return Promise.resolve();

  return afterOrAbort(SEAL_BREAK_MS, signal, () => {
    for (const [card, seal] of inserted) {
      card.classList.remove("breaking");
      seal.remove();
    }
  });
}

/** Fades in the pictures of revealed cards (except `skipCard`, which has its own arrival or flight). */
function fadeInPictures(cards, skipCard, signal) {
  const targets = [];
  for (const card of cards) {
    if (card === skipCard) continue;
    const box = card.querySelector(".canvas, .face, .portrait");
    if (!box) continue;
    box.classList.add("arriving");
    targets.push(box);
  }
  if (targets.length === 0) return Promise.resolve();

  return afterOrAbort(PICTURE_ARRIVE_MS, signal, () => {
    for (const box of targets) box.classList.remove("arriving");
  });
}

/** Clears inline styles applied during the final 300 ms picture fade-in. */
function resetChosenImage(img) {
  if (!img) return;
  img.style.visibility = "";
  img.style.position = "";
  img.style.zIndex = "";
  img.style.opacity = "";
}

/** Reveals the chosen picture smoothly without a flight when strokes are late or unavailable. */
function revealPictureFallback(box, img, fade, signal) {
  resetChosenImage(img);
  if (!box) return Promise.resolve();
  box.classList.remove("flight-pending");
  if (!fade || signal.aborted) return Promise.resolve();
  box.classList.add("flight-reveal");
  return afterOrAbort(FLIGHT_REVEAL_MS, signal, () => box.classList.remove("flight-reveal"));
}

/** Waits for an already-mounted `<img>` to finish loading and decoding, respecting `signal`. */
function waitForImage(image, signal) {
  if (signal.aborted) return Promise.reject(new Error("aborted"));
  if (image.complete && image.naturalWidth === 0) return Promise.reject(new Error("image failed"));

  const ready = image.complete
    ? image.decode()
    : new Promise((resolve, reject) => {
        const onLoad = () => {
          cleanup();
          image.decode().then(resolve, reject);
        };
        const onError = () => {
          cleanup();
          reject(new Error("image failed"));
        };
        const onAbort = () => {
          cleanup();
          reject(new Error("aborted"));
        };
        const cleanup = () => {
          image.removeEventListener("load", onLoad);
          image.removeEventListener("error", onError);
          signal.removeEventListener("abort", onAbort);
        };
        image.addEventListener("load", onLoad, { once: true });
        image.addEventListener("error", onError, { once: true });
        signal.addEventListener("abort", onAbort, { once: true });
      });

  return ready.then(() => {
    if (!image.naturalWidth || !image.naturalHeight) throw new Error("empty image");
  });
}

/** Waits at most `FLIGHT_WAIT_MS` for strokes and picture, aborting whichever is still pending on error or abort. */
async function waitForFlightAssets(strokesUrl, image, signal) {
  const waitController = new AbortController();
  const onOuterAbort = () => waitController.abort();
  signal.addEventListener("abort", onOuterAbort, { once: true });
  const timer = setTimeout(() => waitController.abort(), FLIGHT_WAIT_MS);

  try {
    const [data] = await Promise.all([
      fetchStrokes(strokesUrl, waitController.signal),
      waitForImage(image, waitController.signal),
    ]);
    if (signal.aborted) return null;
    return data;
  } finally {
    clearTimeout(timer);
    // Always abort the child controller so an early stroke failure detaches the image's listeners immediately.
    waitController.abort();
    signal.removeEventListener("abort", onOuterAbort);
  }
}

/** Finds where each sentence's span sits in document coordinates by its id so words rise from their real lines. */
function measureSentenceOrigins(card, sentences, scrollX, scrollY) {
  const bySentence = new Map();
  for (let index = 0; index < sentences.length; index++) {
    const [sentenceText, , , sentenceId] = sentences[index];
    const span = sentenceId ? document.getElementById(sentenceId) : null;
    if (!span || !card.contains(span)) continue;
    const rects = [...span.getClientRects()]
      .filter((rect) => rect.width > 0 && rect.height > 0)
      .map((rect) => ({
        left: rect.left + scrollX,
        top: rect.top + scrollY,
        width: rect.width,
        height: rect.height,
      }));
    if (rects.length > 0) {
      bySentence.set(index, { sentenceText, rects });
    }
  }
  return bySentence;
}

/** Computes a stroke's starting document X and overlay-relative Y from its sentence span's line boxes. */
function strokeOrigin(stroke, origins, fallbackRect, overlayTop, overlayHeight) {
  const info = origins.get(stroke.sentence);
  let rect = fallbackRect;
  let along = FALLBACK_ALONG;
  if (info) {
    const matchIndex = findRun(info.sentenceText, stroke.text);
    const ratio = matchIndex >= 0 ? matchIndex / Math.max(1, info.sentenceText.length) : UNMATCHED_ALONG;
    const lineIndex = Math.min(info.rects.length - 1, Math.floor(ratio * info.rects.length));
    rect = info.rects[lineIndex];
    along = (ratio * info.rects.length) % 1;
  }
  const docStartX = rect.left + rect.width * clamp(along, ALONG_MIN, ALONG_MAX);
  const startY = Math.min(rect.top + rect.height / 2 - overlayTop, overlayHeight + OFFSCREEN_LAUNCH_OFFSET);
  return [docStartX, startY];
}

/** Packs unique flying phrases into one offscreen sprite sheet at `dpr` scale without cutting or overlapping any phrase. */
function buildWordSheet(jobs, dpr) {
  const unique = [...new Set(jobs.filter((job) => job.flies).map((job) => job.stroke.text))];
  const sheet = document.createElement("canvas");
  const ctx = sheet.getContext("2d");
  if (!ctx || unique.length === 0) return null;

  const lineHeight = FLIGHT_LINE_HEIGHT_PX;
  const font = `600 ${FLIGHT_FONT_PX}px ${BODY_FONT_FAMILY}`;
  ctx.font = font;

  const measured = unique.map((text) => ({
    text,
    width: Math.ceil(ctx.measureText(text).width) + WORD_SLOT_PAD,
  }));
  const packed = packWordSheet(measured, lineHeight);
  if (packed.width <= 0 || packed.height <= 0) return null;

  sheet.width = Math.round(packed.width * dpr);
  sheet.height = Math.round(packed.height * dpr);
  ctx.scale(dpr, dpr);
  ctx.font = font;
  ctx.fillStyle = FLIGHT_WORD_INK;
  ctx.textBaseline = "alphabetic";
  for (const [phrase, slot] of packed.slots) {
    ctx.fillText(phrase, slot.x + WORD_SLOT_PAD / 2, slot.y + FLIGHT_FONT_PX);
  }
  return { sheet, slots: packed.slots, lineHeight, dpr };
}

/** Builds a 1:1 pattern of the finished painting scaled to `paintSide` so landing strokes uncover it directly. */
function buildUncoverPattern(paintCtx, image, paintSide) {
  const source = document.createElement("canvas");
  source.width = paintSide;
  source.height = paintSide;
  const sourceCtx = source.getContext("2d");
  if (!sourceCtx) return null;
  sourceCtx.drawImage(image, 0, 0, paintSide, paintSide);
  return paintCtx.createPattern(source, "no-repeat");
}

/** Runs the flying-words animation from the chosen card's sentences into its author's portrait. */
function runFlight(chosenCard, chosenCanvasBox, chosenImg, data, signal) {
  const setupStart = performance.now();
  const prepared = prepare(data.strokes || []);
  if (prepared.length === 0) return Promise.resolve(false);

  const pictureRect = chosenCanvasBox.getBoundingClientRect();
  const cardRect = chosenCard.getBoundingClientRect();
  const textEl = chosenCard.querySelector(":scope > .text") || chosenCard;
  const textRect = textEl.getBoundingClientRect();
  if (pictureRect.width <= 0 || pictureRect.height <= 0) return Promise.resolve(false);

  const scrollX = window.scrollX;
  const scrollY = window.scrollY;
  const docWidth = document.documentElement.clientWidth;
  const docHeight = document.documentElement.scrollHeight;
  const picLeft = pictureRect.left + scrollX;
  const picRight = pictureRect.right + scrollX;
  const picTop = pictureRect.top + scrollY;
  const picBottom = pictureRect.bottom + scrollY;
  const docTextRect = {
    left: textRect.left + scrollX,
    top: textRect.top + scrollY,
    width: textRect.width,
    height: textRect.height,
  };

  const wideScreen = window.matchMedia?.(WIDE_SCREEN_QUERY)?.matches ?? true;
  // Cap narrow-screen flight density at 1.5x (matching paintCanvas) so 120 flying words stay smooth on phones.
  const dpr = Math.min(wideScreen ? 2 : UNCOVER_NARROW_SCALE, window.devicePixelRatio || 1);
  // Narrow screens paint at 1.5x for crisp strokes on phones; wide screens match picture width; both cap at 560 px.
  const paintDensity = wideScreen ? 1 : UNCOVER_NARROW_SCALE;
  const paintSide = Math.min(UNCOVER_MAX_SIDE, Math.max(1, Math.round(pictureRect.width * paintDensity)));
  const paintScale = paintSide / PAINTING_SIDE;
  const screenScale = pictureRect.width / PAINTING_SIDE;

  const paintCanvas = document.createElement("canvas");
  paintCanvas.className = "flight-paint";
  paintCanvas.setAttribute("aria-hidden", "true");
  paintCanvas.width = paintSide;
  paintCanvas.height = paintSide;
  const paintCtx = paintCanvas.getContext("2d", { alpha: false });
  if (!paintCtx) return Promise.resolve(false);
  const pattern = buildUncoverPattern(paintCtx, chosenImg, paintSide);
  if (!pattern) return Promise.resolve(false);
  paintCtx.fillStyle = UNCOVER_GROUND;
  paintCtx.fillRect(0, 0, paintSide, paintSide);
  paintCtx.strokeStyle = pattern;
  paintCtx.lineCap = "round";
  paintCtx.lineJoin = "round";

  const overlayTop = Math.max(0, Math.floor(Math.min(picTop, docTextRect.top) - OVERLAY_PAD_TOP));
  const overlayBottom = Math.min(
    docHeight,
    Math.ceil(Math.min(Math.max(picBottom, docTextRect.top + docTextRect.height) + OVERLAY_PAD_BOTTOM, picTop + window.innerHeight)),
  );
  const airHeight = Math.max(1, overlayBottom - overlayTop);

  const origins = measureSentenceOrigins(chosenCard, data.sentences || [], scrollX, scrollY);
  const hasLongRuns = prepared.some((stroke) => stroke.text.length >= FLIGHT_MIN_RUN_LENGTH);
  const jobs = prepared
    .map((stroke) => {
      const [docStartX, startY] = strokeOrigin(stroke, origins, docTextRect, overlayTop, airHeight);
      const pts = stroke.points;
      // Pre-scale stroke points once for fast batched landing into `paintCanvas`.
      const scaled = new Float32Array(pts.length);
      for (let index = 0; index < pts.length; index++) scaled[index] = pts[index] * paintScale;
      const docEndX = picLeft + pts[0] * screenScale;
      const endY = picTop + pts[1] * screenScale - overlayTop;
      const endAngle = Math.atan2(pts[pts.length - 1] - pts[1], pts[pts.length - 2] - pts[0]);
      return {
        stroke,
        scaled,
        bandKey: Math.max(1, Math.round(stroke.band * UNCOVER_BAND_SCALE * paintScale)),
        docStartX,
        docEndX,
        startX: 0,
        startY,
        endX: 0,
        endY,
        endAngle,
        endScale: clamp((stroke.size * screenScale) / FLIGHT_FONT_PX, MIN_LAND_SCALE, MAX_LAND_SCALE),
        flies: hasLongRuns ? stroke.text.length >= FLIGHT_MIN_RUN_LENGTH : stroke.text.trim().length > 0,
        launch: 0,
        landed: false,
        slot: null,
      };
    })
    .sort((first, second) => second.stroke.band - first.stroke.band);

  // Thin flying phrases evenly when a painting has many strokes so the air stays readable and fast.
  const maxAirWords = wideScreen ? FLIGHT_MAX_AIR_WORDS_WIDE : FLIGHT_MAX_AIR_WORDS_NARROW;
  const flyers = jobs.filter((job) => job.flies);
  if (flyers.length > maxAirWords) {
    const keepRatio = maxAirWords / flyers.length;
    let kept = 0;
    for (let index = 0; index < flyers.length; index++) {
      if ((index + 1) * keepRatio >= kept + 1) {
        kept += 1;
      } else {
        flyers[index].flies = false;
      }
    }
  }

  const span = FLIGHT_DURATION_MS - FLIGHT_WORD_MS;
  for (let index = 0; index < jobs.length; index++) {
    jobs[index].launch = span * (index / jobs.length) ** LAUNCH_CURVE_EXPONENT;
  }

  const sprite = buildWordSheet(jobs, dpr);
  if (sprite) {
    for (const job of jobs) {
      if (!job.flies) continue;
      const slot = sprite.slots.get(job.stroke.text);
      if (slot) {
        job.slot = {
          sx: slot.x * sprite.dpr,
          sy: slot.y * sprite.dpr,
          sw: slot.width * sprite.dpr,
          sh: sprite.lineHeight * sprite.dpr,
          dw: slot.width,
          dh: sprite.lineHeight,
          radius: Math.hypot(slot.width, sprite.lineHeight / 2),
        };
      }
    }
  }

  // Position `.flight` in document coordinates so scrolling moves words and picture together;
  // on wide screens widen horizontally to cover every flying phrase's reach, clamped to page edges.
  let leftBound = Math.min(picLeft, cardRect.left + scrollX) - OVERLAY_PAD_X;
  let rightBound = Math.max(picRight, cardRect.right + scrollX) + OVERLAY_PAD_X;
  if (wideScreen) {
    for (const job of jobs) {
      if (!job.flies || !job.slot) continue;
      const reach = job.slot.radius * Math.max(1, job.endScale) + SPRITE_REACH_PAD;
      leftBound = Math.min(leftBound, Math.min(job.docStartX, job.docEndX) - reach);
      rightBound = Math.max(rightBound, Math.max(job.docStartX, job.docEndX) + reach);
    }
  }
  const overlayLeft = Math.max(0, Math.floor(leftBound));
  const overlayRight = Math.min(docWidth, Math.ceil(rightBound));
  const airWidth = Math.max(1, overlayRight - overlayLeft);
  for (const job of jobs) {
    job.startX = job.docStartX - overlayLeft;
    job.endX = job.docEndX - overlayLeft;
  }

  const airCanvas = document.createElement("canvas");
  airCanvas.className = "flight";
  airCanvas.setAttribute("aria-hidden", "true");
  airCanvas.width = Math.round(airWidth * dpr);
  airCanvas.height = Math.round(airHeight * dpr);
  airCanvas.style.left = `${overlayLeft}px`;
  airCanvas.style.top = `${overlayTop}px`;
  airCanvas.style.width = `${airWidth}px`;
  airCanvas.style.height = `${airHeight}px`;
  const airCtx = airCanvas.getContext("2d");
  if (!airCtx) return Promise.resolve(false);

  const setupMs = performance.now() - setupStart;
  const pace = new Pace(setupMs);
  if (pace.stopped || document.hidden || signal.aborted) {
    return Promise.resolve(false);
  }

  return new Promise((resolve) => {
    let rafId = null;
    let settled = false;
    let firstPending = 0;
    let startTime = null;
    let fadeShown = false;
    // Dirty rectangle in physical `airCanvas` pixels from the previous frame so clearRect avoids untouched areas.
    let dirty = null;

    const finish = (completed) => {
      if (settled) return;
      settled = true;
      if (rafId !== null) cancelAnimationFrame(rafId);
      signal.removeEventListener("abort", onAbort);
      airCanvas.remove();
      paintCanvas.remove();
      resetChosenImage(chosenImg);
      chosenCanvasBox.classList.remove("flight-pending");
      chosenCard.classList.remove("leaving");
      resolve(completed);
    };

    const onAbort = () => finish(false);
    signal.addEventListener("abort", onAbort, { once: true });

    chosenCanvasBox.append(paintCanvas);
    chosenCard.classList.add("leaving");
    document.body.append(airCanvas);

    const step = (now) => {
      rafId = null;
      if (settled) return;
      try {
        if (signal.aborted || pace.frame(now, document.hidden) === "stop") {
          finish(false);
          return;
        }
        startTime ??= now;
        const elapsed = now - startTime;

        airCtx.setTransform(1, 0, 0, 1, 0, 0);
        if (dirty) {
          airCtx.clearRect(dirty.x, dirty.y, dirty.w, dirty.h);
          dirty = null;
        } else {
          airCtx.clearRect(0, 0, airCanvas.width, airCanvas.height);
        }

        let minX = Infinity;
        let minY = Infinity;
        let maxX = -Infinity;
        let maxY = -Infinity;
        let batchWidth = -1;
        let batchOpen = false;
        const flushLanding = () => {
          if (!batchOpen) return;
          paintCtx.lineWidth = batchWidth;
          paintCtx.stroke();
          batchOpen = false;
        };

        for (let index = firstPending; index < jobs.length; index++) {
          const job = jobs[index];
          const progress = (elapsed - job.launch) / FLIGHT_WORD_MS;
          if (progress < 0) break;
          if (progress >= 1) {
            if (!job.landed) {
              job.landed = true;
              // Group consecutive same-width landings into one canvas path to cut software pattern strokes.
              if (job.bandKey !== batchWidth) {
                flushLanding();
                batchWidth = job.bandKey;
                paintCtx.beginPath();
                batchOpen = true;
              }
              const pts = job.scaled;
              paintCtx.moveTo(pts[0], pts[1]);
              for (let p = 2; p < pts.length; p += 2) {
                paintCtx.lineTo(pts[p], pts[p + 1]);
              }
            }
            continue;
          }
          if (!job.flies || !job.slot) continue;

          const eased = progress * progress * (3 - 2 * progress);
          const x = job.startX + (job.endX - job.startX) * eased;
          const y = job.startY + (job.endY - job.startY) * eased - Math.sin(eased * Math.PI) * FLIGHT_ARC_PX;
          const zoom = 1 + (job.endScale - 1) * eased;
          const angle = job.endAngle * eased;
          const cos = Math.cos(angle) * zoom * dpr;
          const sin = Math.sin(angle) * zoom * dpr;
          const slot = job.slot;
          const px = x * dpr;
          const py = y * dpr;

          airCtx.setTransform(cos, sin, -sin, cos, px, py);
          airCtx.drawImage(sprite.sheet, slot.sx, slot.sy, slot.sw, slot.sh, 0, -slot.dh / 2, slot.dw, slot.dh);

          const reach = (slot.radius * zoom + SPRITE_REACH_PAD) * dpr;
          if (px - reach < minX) minX = px - reach;
          if (py - reach < minY) minY = py - reach;
          if (px + reach > maxX) maxX = px + reach;
          if (py + reach > maxY) maxY = py + reach;
        }
        flushLanding();

        if (minX < maxX && minY < maxY) {
          const x0 = Math.max(0, Math.floor(minX));
          const y0 = Math.max(0, Math.floor(minY));
          const x1 = Math.min(airCanvas.width, Math.ceil(maxX));
          const y1 = Math.min(airCanvas.height, Math.ceil(maxY));
          if (x1 > x0 && y1 > y0) dirty = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
        }

        while (firstPending < jobs.length && jobs[firstPending].landed) firstPending += 1;

        const fadeStart = FLIGHT_DURATION_MS - FLIGHT_FADE_MS;
        if (elapsed >= fadeStart) {
          if (!fadeShown) {
            fadeShown = true;
            chosenImg.style.position = "relative";
            chosenImg.style.zIndex = "1";
            chosenImg.style.visibility = "visible";
          }
          const opacity = clamp((elapsed - fadeStart) / FLIGHT_FADE_MS, 0, 1);
          chosenImg.style.opacity = String(opacity);
        }

        if (firstPending < jobs.length || elapsed < FLIGHT_DURATION_MS) {
          rafId = requestAnimationFrame(step);
        } else {
          finish(true);
        }
      } catch {
        finish(false);
      }
    };

    rafId = requestAnimationFrame(step);
  });
}

/** Handles submitting `form[data-vote]`: replaces `<main>`, breaks seals, and flies the chosen answer's words. */
function wireVoteForm(form) {
  let submitting = false;
  let bypassSubmit = false;
  let handedToBrowser = false;
  let handoverTimer = null;

  const resetForm = () => {
    if (handoverTimer !== null) {
      clearTimeout(handoverTimer);
      handoverTimer = null;
    }
    submitting = false;
    bypassSubmit = false;
    handedToBrowser = false;
    form.removeAttribute("aria-busy");
    for (const button of form.querySelectorAll("button")) {
      button.disabled = false;
      button.classList.remove("sending");
    }
  };

  const onPageShow = (event) => {
    if (event.persisted && form.isConnected) resetForm();
  };
  window.addEventListener("pageshow", onPageShow);

  form.addEventListener("submit", async (event) => {
    if (bypassSubmit) {
      bypassSubmit = false;
      return;
    }
    if (handedToBrowser) {
      event.preventDefault();
      return;
    }
    const submitter = event.submitter;
    if (!submitter || submitter.name !== "choice" || submitter.value === "stay") return;

    event.preventDefault();
    if (submitting) return;
    submitting = true;

    const choice = submitter.value === "skip" ? null : /^\d+$/.test(submitter.value) ? Number(submitter.value) - 1 : null;
    const currentMain = document.querySelector("main");
    const pageLanguage = document.documentElement.lang || "";
    const beforeCards = currentMain ? readCards(currentMain, pageLanguage) : [];
    const oldSeals = currentMain
      ? [...currentMain.querySelectorAll("article.card")].map((card) => card.querySelector(".card-head .seal"))
      : [];

    const body = new URLSearchParams(new FormData(form));
    body.set(submitter.name, submitter.value);

    const buttons = [...form.querySelectorAll("button")];
    form.setAttribute("aria-busy", "true");
    submitter.classList.add("sending");
    for (const button of buttons) button.disabled = true;

    const postController = new AbortController();
    const postTimer = setTimeout(() => postController.abort(), VOTE_TIMEOUT_MS);
    let response;
    let doc;
    try {
      response = await fetch(form.action, {
        method: "POST",
        body,
        credentials: "same-origin",
        signal: postController.signal,
      });
      const html = await response.text();
      doc = new DOMParser().parseFromString(html, "text/html");
    } catch {
      doc = null;
    } finally {
      clearTimeout(postTimer);
    }

    const newMain = doc?.querySelector("main") ?? null;
    if (!newMain || !currentMain) {
      // Hand the form to the browser once, locking buttons while that POST runs and freeing them if the page stays.
      handedToBrowser = true;
      try {
        submitter.disabled = false;
        bypassSubmit = true;
        form.requestSubmit(submitter);
        for (const button of buttons) button.disabled = true;
        handoverTimer = setTimeout(() => {
          if (form.isConnected) resetForm();
        }, HANDOVER_RESET_MS);
      } catch {
        resetForm();
      }
      return;
    }

    // Replace the page's content with the server's answer; never synthesize author names here.
    window.removeEventListener("pageshow", onPageShow);
    currentMain.replaceWith(newMain);

    // Everything after replacement stands in one try so any fault leaves the server's page intact.
    let life = null;
    let onResize = null;
    let onPageHide = null;
    let onVisibilityChange = null;
    let chosenCanvasBox = null;
    let chosenImg = null;
    let chosenCard = null;

    try {
      if (doc.title) document.title = doc.title;
      if (doc.body?.className) document.body.className = doc.body.className;
      const oldSwitch = document.querySelector("nav a.switch");
      const newSwitch = doc.querySelector("nav a.switch");
      if (oldSwitch && newSwitch) oldSwitch.replaceWith(newSwitch);
      if (response.redirected) {
        const finalUrl = new URL(response.url);
        if (finalUrl.origin === location.origin) {
          history.replaceState(null, "", finalUrl.pathname + finalUrl.search + finalUrl.hash);
        }
      }

      life = new AbortController();
      const startWidth = window.innerWidth;
      onResize = () => {
        if (window.innerWidth !== startWidth) life.abort();
      };
      onPageHide = () => life.abort();
      onVisibilityChange = () => {
        if (document.hidden) life.abort();
      };
      window.addEventListener("resize", onResize);
      window.addEventListener("pagehide", onPageHide);
      document.addEventListener("visibilitychange", onVisibilityChange);

      const newCards = [...newMain.querySelectorAll("article.card")];
      const hasRevealed = newCards.length > 0 && !newCards[0].classList.contains("sealed");

      // Branch 1: refusal or error (no revealed cards).
      if (!hasRevealed) {
        const notice = newMain.querySelector(".notice");
        if (notice) notice.focus();
        return;
      }

      chosenCard = newCards.find((card) => card.classList.contains("chosen")) ?? null;
      const reaction = newMain.querySelector(".reaction");
      if (reaction) {
        // After a skip (no chosen card), let focus scroll `.reaction` onto the screen; otherwise stay with the face.
        reaction.focus(chosenCard ? { preventScroll: true } : undefined);
      }

      const afterLanguage = doc.documentElement.lang || pageLanguage;
      const afterCards = readCards(newMain, afterLanguage);
      const cardsMatch = sameCards(beforeCards, afterCards, choice);
      const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ?? false;

      // Branch 2: cards changed meanwhile or reduced motion is preferred.
      if (!cardsMatch || reducedMotion) {
        scrollPictureIntoView(chosenCard);
        return;
      }

      chosenCanvasBox = choice !== null ? (chosenCard?.querySelector(".canvas[data-strokes]") ?? null) : null;
      chosenImg = chosenCanvasBox?.querySelector("img") ?? null;

      // Branch 3: skip, or a vote whose chosen card has no answer strokes.
      if (choice === null || !chosenCanvasBox || !chosenImg) {
        scrollPictureIntoView(chosenCard);
        await Promise.all([
          breakSeals(newCards, oldSeals, life.signal),
          fadeInPictures(newCards, null, life.signal),
        ]);
        return;
      }

      // Branch 4: vote with strokes — position chosen card, break seals, fade others, then fly words.
      chosenCanvasBox.classList.add("flight-pending");
      scrollPictureIntoView(chosenCard);
      const sealsDone = breakSeals(newCards, oldSeals, life.signal);
      const othersDone = fadeInPictures(newCards, chosenCard, life.signal);

      let data = null;
      try {
        data = await waitForFlightAssets(chosenCanvasBox.dataset.strokes, chosenImg, life.signal);
      } catch {
        data = null;
      }

      if (!data || life.signal.aborted) {
        const canFade = chosenImg.complete && chosenImg.naturalWidth > 0;
        await Promise.all([
          sealsDone,
          othersDone,
          revealPictureFallback(chosenCanvasBox, chosenImg, canFade, life.signal),
        ]);
        return;
      }

      const flew = await runFlight(chosenCard, chosenCanvasBox, chosenImg, data, life.signal);
      if (!flew) {
        revealPictureFallback(chosenCanvasBox, chosenImg, false, life.signal);
      }
      await Promise.all([sealsDone, othersDone]);
    } catch {
      life?.abort();
      for (const overlay of document.querySelectorAll(".flight, .flight-paint")) overlay.remove();
      resetChosenImage(chosenImg);
      if (chosenCanvasBox) chosenCanvasBox.classList.remove("flight-pending", "flight-reveal");
      if (chosenCard) chosenCard.classList.remove("leaving");
    } finally {
      if (onResize) window.removeEventListener("resize", onResize);
      if (onPageHide) window.removeEventListener("pagehide", onPageHide);
      if (onVisibilityChange) document.removeEventListener("visibilitychange", onVisibilityChange);
    }
  });
}

if (typeof document !== "undefined") {
  focusHashTarget();
  window.addEventListener("hashchange", focusHashTarget);
  for (const box of document.querySelectorAll(".canvas[data-glass]")) {
    observeGlass(box);
  }
  const voteForm = document.querySelector("form[data-vote]");
  if (voteForm) wireVoteForm(voteForm);
}
