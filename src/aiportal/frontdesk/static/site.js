// The portal's script: a reading glass that reveals the sentences painted into a face.
//
// Everything on the site works without this file; when it runs, it reads the stroke data
// already served for the painting. Its pure functions are exported so Node can test them
// without a browser or a document.

const PAINTING_SIDE = 2048;
const STROKE_FONT = '700 100px "Stroke Serif"';
const GLASS_MIN_RADIUS = 72;
const GLASS_MAX_RADIUS = 150;
const GLASS_SHARE = 0.23;
const NARROW_PAINTING = 600;
const ZOOM_WIDE = 1.55;
const ZOOM_NARROW = 1.25;
const ARROW_STEP = 22;
const FACE_CLEARANCE = 480;
const PALETTE_SIDE = 200;
const HANDLE_INSET = 4;
const ACTIVE_BAND = "#ffffff";
const ACTIVE_INK = "#470f08";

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
  if (candidate.sentenceLength !== best.sentenceLength) {
    return candidate.sentenceLength > best.sentenceLength;
  }
  if (candidate.hitsOwn !== best.hitsOwn) {
    return candidate.hitsOwn > best.hitsOwn;
  }
  if (candidate.clearOfHead !== best.clearOfHead) {
    return candidate.clearOfHead > best.clearOfHead;
  }
  if (candidate.clearOfHead && candidate.runLength !== best.runLength) {
    return candidate.runLength > best.runLength;
  }
  return candidate.headDist > best.headDist;
}

/**
 * Picks where the glass begins: on the stroke of the longest sentence whose middle lies
 * outside the face and leaves room for the whole circle; otherwise the farthest stroke with
 * room; otherwise the top-left corner where the circle fits.
 */
function chooseStart(prepared, sentences, radiusUnits) {
  const center = PAINTING_SIDE / 2;
  // Portraits place the head slightly above geometric center; preferring strokes clear of the
  // head keeps the glass beside the face rather than over the forehead or eyes.
  const headY = PAINTING_SIDE * 0.37;
  const clearance = Math.max(FACE_CLEARANCE, radiusUnits);
  const headClearance = radiusUnits + 240;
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

/** Unit advance width of a single glyph in Stroke Serif, cached across frames. */
function charAdvance(char, context, cache) {
  const cached = cache.get(char);
  if (cached !== undefined) return cached;
  context.save();
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.font = STROKE_FONT;
  const width = context.measureText(char).width / 100;
  context.restore();
  cache.set(char, width);
  return width;
}

/** Paints the oil band beneath a stroke's letters. Expects the painting's coordinate transform. */
function drawBand(context, stroke, sampleColor, solidColor) {
  const { points, band, dark } = stroke;
  context.lineWidth = band * 1.14;
  context.lineJoin = "round";

  if (solidColor) {
    context.lineCap = "round";
    context.strokeStyle = solidColor;
    context.beginPath();
    context.moveTo(points[0], points[1]);
    for (let index = 2; index < points.length; index += 2) {
      context.lineTo(points[index], points[index + 1]);
    }
    context.stroke();
    return;
  }

  context.lineCap = "butt";
  const tone = dark ? 1.06 : 0.74;
  for (let index = 2; index < points.length; index += 2) {
    const ax = points[index - 2];
    const ay = points[index - 1];
    const bx = points[index];
    const by = points[index + 1];
    context.strokeStyle = sampleColor((ax + bx) / 2, (ay + by) / 2, tone);
    context.beginPath();
    context.moveTo(ax, ay);
    context.lineTo(bx, by);
    // Overlap slightly into the next segment so butt caps leave no hairline crack on curves.
    if (index + 2 < points.length) {
      context.lineTo(bx + (points[index + 2] - bx) * 0.15, by + (points[index + 3] - by) * 0.15);
    }
    context.stroke();
  }
}

/** Draws each letter of a stroke rotated along its centerline. */
function drawLetters(context, stroke, sampleColor, scale, originX, originY, solidInk, advanceCache) {
  let distance = 0;
  context.textAlign = "center";
  context.font = `700 ${stroke.size * scale}px "Stroke Serif"`;
  const baseline = stroke.size * 0.31 * scale;

  for (const char of stroke.text) {
    const advance = charAdvance(char, context, advanceCache) * stroke.size;
    if (char !== " ") {
      const [x, y, angle] = spotAlong(stroke, distance + advance / 2);
      const cos = Math.cos(angle);
      const sin = Math.sin(angle);
      context.setTransform(
        cos,
        sin,
        -sin,
        cos,
        (x - originX) * scale - sin * baseline,
        (y - originY) * scale + cos * baseline,
      );
      context.fillStyle = solidInk || (stroke.dark ? sampleColor(x, y, 0.36) : sampleColor(x, y, 1.35, 70));
      context.fillText(char, 0, 0);
    }
    distance += advance + stroke.gap;
  }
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

async function fetchStrokes(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`strokes ${response.status}`);
  return response.json();
}

/** Fetches stroke data and the brush font, then mounts the interactive reading glass. */
async function mountGlass(box) {
  const image = box.querySelector("img");
  const heard = box.nextElementSibling?.matches(".heard") ? box.nextElementSibling : null;
  const strokesUrl = box.dataset.strokes;
  if (!image || !heard || !strokesUrl) return;

  const [data, loadedFonts] = await Promise.all([
    fetchStrokes(strokesUrl),
    document.fonts.load(STROKE_FONT),
    image.decode(),
  ]);
  // `document.fonts.load` resolves to an empty list when the font file is missing (404).
  if (!loadedFonts || loadedFonts.length === 0) return;
  if (!image.naturalWidth || !image.naturalHeight) return;

  const prepared = prepare(data.strokes || []);
  if (prepared.length === 0) return;

  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  const sampleColor = buildPalette(image);
  if (!context || !sampleColor) return;

  const quote = heard.querySelector("blockquote");
  const beneath = heard.querySelector(".beneath");
  const from = heard.querySelector(".from");
  const openLink = heard.querySelector("a.open");
  if (!quote || !beneath || !from || !openLink) return;

  const paintingLanguage = box.dataset.language || "";
  const pageLanguage = document.documentElement.lang || "";
  const advanceCache = new Map();

  canvas.className = "glass";
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "application");
  canvas.setAttribute("aria-label", heard.dataset.label || "");

  const handle = document.createElement("button");
  handle.type = "button";
  handle.className = "glass-handle";
  handle.tabIndex = -1;
  handle.setAttribute("aria-label", heard.dataset.handle || "");

  let width = box.clientWidth;
  if (width <= 0) return;

  let radius = 0;
  let zoom = ZOOM_WIDE;
  let dpr = Math.min(2, window.devicePixelRatio || 1);
  let cx = PAINTING_SIDE / 2;
  let cy = PAINTING_SIDE / 2;
  let current = null;
  let frameQueued = false;
  let drag = null;
  let lastPointerType = "mouse";

  function measureGlass(paintingWidth) {
    radius = Math.round(clamp(paintingWidth * GLASS_SHARE, GLASS_MIN_RADIUS, GLASS_MAX_RADIUS));
    zoom = paintingWidth < NARROW_PAINTING ? ZOOM_NARROW : ZOOM_WIDE;
    dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(2 * radius * dpr);
    canvas.height = canvas.width;
    canvas.style.width = `${2 * radius}px`;
    canvas.style.height = `${2 * radius}px`;
  }

  function describe(stroke) {
    const entry = data.sentences[stroke.sentence];
    if (!entry) return;
    const [sentenceText, originalText, pieceIndex, sentenceId] = entry;
    const piece = data.pieces[pieceIndex];
    if (!piece) return;
    const [label, href, labelLanguage] = piece;

    quote.textContent = "";
    const matchIndex = sentenceText.indexOf(stroke.text);
    if (matchIndex < 0) {
      quote.textContent = sentenceText;
    } else {
      const mark = document.createElement("mark");
      mark.textContent = stroke.text;
      quote.append(
        sentenceText.slice(0, matchIndex),
        mark,
        sentenceText.slice(matchIndex + stroke.text.length),
      );
    }

    if (paintingLanguage && paintingLanguage !== pageLanguage) {
      quote.lang = paintingLanguage;
    } else {
      quote.removeAttribute("lang");
    }

    if (originalText) {
      beneath.textContent = originalText;
      beneath.hidden = false;
    } else {
      beneath.textContent = "";
      beneath.hidden = true;
    }

    from.textContent = label;
    if (labelLanguage && labelLanguage !== pageLanguage) {
      from.lang = labelLanguage;
    } else {
      from.removeAttribute("lang");
    }

    openLink.setAttribute("href", `${href}#${sentenceId}`);
  }

  function openCurrent() {
    if (!current) return;
    const entry = data.sentences[current.sentence];
    if (!entry) return;
    const [, , pieceIndex, sentenceId] = entry;
    const piece = data.pieces[pieceIndex];
    if (!piece) return;
    const [, href] = piece;

    if (href === location.pathname) {
      const nextHash = `#${sentenceId}`;
      if (location.hash !== nextHash) {
        location.hash = nextHash;
      }
      focusSentence(sentenceId);
    } else {
      location.assign(`${href}#${sentenceId}`);
    }
  }

  function draw() {
    frameQueued = false;
    const paintingWidth = box.clientWidth;
    if (paintingWidth <= 0) return;

    const screenScale = paintingWidth / PAINTING_SIDE;
    const centerX = cx * screenScale;
    const centerY = cy * screenScale;
    canvas.style.transform = `translate(${centerX - radius}px, ${centerY - radius}px)`;

    const handleWidth = handle.offsetWidth || 44;
    const handleHeight = handle.offsetHeight || 44;
    handle.style.transform = `translate(${centerX - handleWidth / 2}px, ${centerY + radius - handleHeight - HANDLE_INSET}px)`;

    const scale = zoom * dpr;
    const halfView = radius / zoom;
    const originX = cx - halfView;
    const originY = cy - halfView;
    const viewRight = cx + halfView;
    const viewBottom = cy + halfView;
    const canvasSide = canvas.width;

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

    const active = strokeAt(prepared, cx, cy) ?? current;
    const visible = prepared.filter(
      ({ box: bounds }) =>
        bounds.x1 > originX && bounds.x0 < viewRight && bounds.y1 > originY && bounds.y0 < viewBottom,
    );

    context.setTransform(scale, 0, 0, scale, -originX * scale, -originY * scale);
    for (const stroke of visible) {
      if (stroke !== active) drawBand(context, stroke, sampleColor, null);
    }
    if (active) {
      drawBand(context, active, sampleColor, ACTIVE_BAND);
    }

    for (const stroke of visible) {
      if (stroke !== active) {
        drawLetters(context, stroke, sampleColor, scale, originX, originY, null, advanceCache);
      }
    }
    if (active) {
      drawLetters(context, active, sampleColor, scale, originX, originY, ACTIVE_INK, advanceCache);
    }
    context.restore();

    if (active && active !== current) {
      current = active;
      describe(current);
    }
  }

  function scheduleDraw() {
    if (!frameQueued) {
      frameQueued = true;
      requestAnimationFrame(draw);
    }
  }

  function moveToClient(clientX, clientY) {
    const rect = box.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    cx = clamp(((clientX - rect.left) * PAINTING_SIDE) / rect.width, 0, PAINTING_SIDE);
    cy = clamp(((clientY - rect.top) * PAINTING_SIDE) / rect.height, 0, PAINTING_SIDE);
    scheduleDraw();
  }

  measureGlass(width);
  const startUnits = (radius * PAINTING_SIDE) / width;
  [cx, cy] = chooseStart(prepared, data.sentences, startUnits);

  box.classList.add("glass-ready");
  box.append(canvas, handle);
  heard.hidden = false;
  draw();

  box.addEventListener("pointerdown", (event) => {
    lastPointerType = event.pointerType || lastPointerType;
  });

  box.addEventListener("pointermove", (event) => {
    if (event.pointerType === "mouse") {
      moveToClient(event.clientX, event.clientY);
    }
  });

  box.addEventListener("click", (event) => {
    if (event.target === handle || handle.contains(event.target)) return;
    const pointer = event.pointerType || lastPointerType;
    if (pointer === "mouse") {
      moveToClient(event.clientX, event.clientY);
      const hit = strokeAt(prepared, cx, cy);
      if (hit && hit !== current) {
        current = hit;
        describe(current);
      }
      openCurrent();
    } else {
      moveToClient(event.clientX, event.clientY);
    }
  });

  canvas.addEventListener("keydown", (event) => {
    const step = ARROW_DIRECTIONS[event.key];
    if (step) {
      cx = clamp(cx + step[0] * ARROW_STEP, 0, PAINTING_SIDE);
      cy = clamp(cy + step[1] * ARROW_STEP, 0, PAINTING_SIDE);
      scheduleDraw();
      event.preventDefault();
    } else if (event.key === "Enter") {
      event.preventDefault();
      openCurrent();
    }
  });

  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    event.stopPropagation();
    handle.setPointerCapture(event.pointerId);
    drag = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startCx: cx,
      startCy: cy,
    };
  });

  handle.addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    const paintingWidth = box.clientWidth;
    if (paintingWidth <= 0) return;
    const unitsPerPixel = PAINTING_SIDE / paintingWidth;
    cx = clamp(drag.startCx + (event.clientX - drag.startX) * unitsPerPixel, 0, PAINTING_SIDE);
    cy = clamp(drag.startCy + (event.clientY - drag.startY) * unitsPerPixel, 0, PAINTING_SIDE);
    scheduleDraw();
  });

  const endDrag = (event) => {
    if (drag && event.pointerId === drag.id) drag = null;
  };
  handle.addEventListener("pointerup", endDrag);
  handle.addEventListener("pointercancel", endDrag);
  handle.addEventListener("lostpointercapture", endDrag);

  // If the link targets the hash already in the address bar, the browser will not fire hashchange.
  openLink.addEventListener("click", () => {
    if (!current) return;
    const entry = data.sentences[current.sentence];
    if (!entry) return;
    const [, , pieceIndex, sentenceId] = entry;
    const piece = data.pieces[pieceIndex];
    if (piece && piece[1] === location.pathname && location.hash === `#${sentenceId}`) {
      focusSentence(sentenceId);
    }
  });

  // Redraw only when the painting's width changes, not when a phone's address bar shifts height.
  if (typeof ResizeObserver !== "undefined") {
    const watcher = new ResizeObserver(() => {
      const nextWidth = box.clientWidth;
      if (nextWidth <= 0 || nextWidth === width) return;
      width = nextWidth;
      drag = null;
      measureGlass(width);
      scheduleDraw();
    });
    watcher.observe(box);
  }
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
