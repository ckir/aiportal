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
// Shift the band's ground slightly lighter under dark ink and darker under light ink, matching brushwork.py.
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
const FOCUS_RING_DARK = "#470f08";
const FOCUS_RING_LIGHT = "#ffffff";
const FOCUS_OUTER_PX = 4;
const FOCUS_INNER_PX = 3;

const STARTS_WITH_WORD = /^[\p{L}\p{N}\p{M}]/u;
const ENDS_WITH_WORD = /[\p{L}\p{N}\p{M}]$/u;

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

/**
 * Finds the stroke nearest to (x, y) in painting units (0..2048), considering only strokes
 * whose centerline passes within half their band width of the point.
 */
export function strokeAt(prepared, x, y) {
  let nearest = null;
  let bestSquared = Infinity;
  for (const stroke of prepared) {
    const { box, band, points } = stroke;
    if (x < box.x0 || x > box.x1 || y < box.y0 || y > box.y1) continue;
    const limitSquared = (band / 2) ** 2;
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
    if (closest <= limitSquared && closest < bestSquared) {
      bestSquared = closest;
      nearest = stroke;
    }
  }
  return nearest;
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

/** Draws a two-tone inner focus ring inside the circle so keyboard focus reads on light and dark paint. */
function drawFocusRing(context, canvasSide, dpr) {
  const center = canvasSide / 2;
  const outerWidth = FOCUS_OUTER_PX * dpr;
  const innerWidth = FOCUS_INNER_PX * dpr;

  context.setTransform(1, 0, 0, 1, 0, 0);
  context.beginPath();
  context.arc(center, center, center - outerWidth / 2, 0, Math.PI * 2);
  context.lineWidth = outerWidth;
  context.strokeStyle = FOCUS_RING_DARK;
  context.stroke();

  context.beginPath();
  context.arc(center, center, center - outerWidth - innerWidth / 2, 0, Math.PI * 2);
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

async function fetchStrokes(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`strokes ${response.status}`);
  return response.json();
}

/** Creates the glass canvas and touch handle elements with their accessible names. */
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
  handle.setAttribute("aria-label", heard.dataset.handle || "");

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

  const active = strokeAt(prepared, state.cx, state.cy) ?? state.current;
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
      const hit = strokeAt(prepared, state.cx, state.cy);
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
  // `document.fonts.load` resolves to an empty list when the font file is missing (404).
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

  function syncCurrent() {
    const hit = strokeAt(prepared, state.cx, state.cy);
    if (hit) state.current = hit;
    if (state.current && state.current !== state.described) {
      if (describeStroke(elements, data, state.current, languages)) {
        state.described = state.current;
      }
    }
  }

  function draw() {
    frameId = null;
    if (state.width <= 0 || state.height <= 0) return;
    positionGlass();
    const active = renderGlass(context, canvas, image, prepared, state, sampleColor, advanceCache, layoutCache);
    if (active) state.current = active;
    if (state.current && state.current !== state.described) {
      if (describeStroke(elements, data, state.current, languages)) {
        state.described = state.current;
      }
    }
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
    moveToClient,
    scheduleDraw,
    syncCurrent,
  });
  watchGlassBox(box, state, redrawOnMetricsChange);
}

/** Delays fetching stroke data and the brush font until the painting first appears on screen. */
function observeGlass(box) {
  if (typeof IntersectionObserver === "undefined") {
    mountGlass(box).catch(() => {});
    return;
  }
  const observer = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    mountGlass(box).catch(() => {});
  });
  observer.observe(box);
}

if (typeof document !== "undefined") {
  focusHashTarget();
  window.addEventListener("hashchange", focusHashTarget);
  for (const box of document.querySelectorAll(".canvas[data-glass]")) {
    observeGlass(box);
  }
}
