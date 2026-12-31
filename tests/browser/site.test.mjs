// The pure functions of the site's script, without a browser: `node --test tests/browser/site.test.mjs`.
// The names of the tests begin with the function's: tests/test_frontdesk_browser.py runs each part by itself.

import assert from "node:assert/strict";
import { test } from "node:test";

// Not one import for each name: a function that is still to come would take the tests of the others with it.
import * as site from "../../src/aiportal/frontdesk/static/site.js";

const stroke = (points, { band = 40, text = "a few words" } = {}) => [band, 26, 0.5, 1, 0, text, points];

// prepare

test("prepare names the parts of a stroke and measures it", () => {
  const [made, ...others] = site.prepare([[40, 26.5, 0.5, 1, 7, "a few words", [100, 200, 103, 204, 103, 214]]]);
  assert.equal(others.length, 0);
  const { at, box, points, ...rest } = made;
  assert.deepEqual(rest, { band: 40, size: 26.5, gap: 0.5, dark: true, sentence: 7, text: "a few words" });
  assert.deepEqual([...points], [100, 200, 103, 204, 103, 214]);
  assert.deepEqual([...at], [0, 5, 15]);
  assert.deepEqual(box, { x0: 80, y0: 180, x1: 123, y1: 234 });
});

test("prepare finds the box of a stroke that runs backwards", () => {
  const [{ box }] = site.prepare([stroke([500, 90, 300, 100, 400, 60], { band: 30 })]);
  assert.deepEqual(box, { x0: 285, y0: 45, x1: 515, y1: 115 });
});

test("prepare makes a boolean of dark", () => {
  const light = [40, 26, 0.5, 0, 0, "light", [0, 0, 10, 0]];
  assert.deepEqual(site.prepare([light, stroke([0, 0, 10, 0])]).map(({ dark }) => dark), [false, true]);
});

test("prepare leaves out a stroke of fewer than two points and keeps the order of the others", () => {
  const strokes = [
    stroke([0, 0, 10, 0], { text: "first" }),
    stroke([5, 5], { text: "a dot" }),
    stroke([], { text: "nothing" }),
    stroke([0, 90, 10, 90], { text: "last" }),
  ];
  assert.deepEqual(site.prepare(strokes).map(({ text }) => text), ["first", "last"]);
  assert.deepEqual(site.prepare([]), []);
});

// strokeAt

const found = (strokes, x, y) => site.strokeAt(site.prepare(strokes), x, y)?.text ?? null;

test("strokeAt finds a stroke up to half its band away, and not beyond", () => {
  const strokes = [stroke([100, 500, 300, 500])];
  assert.equal(found(strokes, 200, 500), "a few words");
  assert.equal(found(strokes, 200, 520), "a few words");
  assert.equal(found(strokes, 200, 480), "a few words");
  assert.equal(found(strokes, 200, 520.01), null);
  assert.equal(found(strokes, 200, 479.99), null);
});

test("strokeAt measures from the ends as from the line", () => {
  const strokes = [stroke([100, 500, 300, 500])];
  assert.equal(found(strokes, 320, 500), "a few words");
  assert.equal(found(strokes, 80, 500), "a few words");
  assert.equal(found(strokes, 320.01, 500), null);
  // Within the stroke's box, but further from its end than half the band.
  assert.equal(found(strokes, 315, 515), null);
});

test("strokeAt measures from each part of a bent stroke, not from its points alone", () => {
  const strokes = [stroke([100, 100, 500, 100, 500, 500])];
  assert.equal(found(strokes, 300, 115), "a few words");
  assert.equal(found(strokes, 485, 300), "a few words");
  assert.equal(found(strokes, 300, 300), null);
});

test("strokeAt gives the nearest of several, in any order", () => {
  const upper = stroke([100, 100, 300, 100], { text: "upper" });
  const lower = stroke([100, 120, 300, 120], { text: "lower" });
  for (const strokes of [[upper, lower], [lower, upper]]) {
    assert.equal(found(strokes, 200, 108), "upper");
    assert.equal(found(strokes, 200, 112), "lower");
  }
});

test("strokeAt goes by each stroke's own band", () => {
  const broad = stroke([100, 100, 300, 100], { band: 100, text: "broad" });
  const thin = stroke([100, 160, 300, 160], { band: 10, text: "thin" });
  assert.equal(found([broad, thin], 200, 145), "broad"); // the thin one is nearer, but does not reach so far
  assert.equal(found([broad, thin], 200, 156), "thin");
});

test("strokeAt gives null where there is no stroke at all", () => {
  assert.equal(site.strokeAt([], 1024, 1024), null);
});

// strokeInGlass

const inGlass = (strokes, x, y, radius, currentIndex = null) => {
  const prepared = site.prepare(strokes);
  const current = currentIndex === null ? null : prepared[currentIndex];
  return site.strokeInGlass(prepared, x, y, radius, current)?.text ?? null;
};

test("strokeInGlass picks the nearest edge over the nearest centerline when the middle is in a gap", () => {
  const broad = stroke([100, 100, 300, 100], { band: 80, text: "broad" }); // centerline 50 away, edge 10 away
  const thin = stroke([100, 190, 300, 190], { band: 10, text: "thin" }); // centerline 40 away, edge 35 away
  for (const strokes of [[broad, thin], [thin, broad]]) {
    assert.equal(found(strokes, 200, 150), null);
    assert.equal(inGlass(strokes, 200, 150, 60), "broad");
  }
});

test("strokeInGlass agrees with strokeAt when the middle covers a stroke", () => {
  const broad = stroke([100, 100, 300, 100], { band: 120, text: "broad" });
  const thin = stroke([100, 160, 300, 160], { band: 10, text: "thin" });
  assert.equal(found([broad, thin], 200, 156), "thin");
  assert.equal(inGlass([broad, thin], 200, 156, 60), "thin");
});

test("strokeInGlass gives null when every stroke's edge lies outside the glass or there are no strokes", () => {
  const broad = stroke([100, 100, 300, 100], { band: 80, text: "broad" }); // edge 10 away from (200, 150)
  assert.equal(inGlass([broad], 200, 150, 10), "broad");
  assert.equal(inGlass([broad], 200, 150, 9.99), null);
  assert.equal(inGlass([broad], 200, 150, 0), null);
  assert.equal(site.strokeInGlass([], 1024, 1024, 60), null);
});

test("strokeInGlass keeps the current stroke steady between equidistant strokes and switches once clearly nearer", () => {
  const upper = stroke([100, 100, 300, 100], { band: 40, text: "upper" }); // edge at y = 120
  const lower = stroke([100, 200, 300, 200], { band: 40, text: "lower" }); // edge at y = 180
  // At y = 150 both edges are 30 away; slight jitter toward upper stays with lower while lower is inside the glass.
  assert.equal(inGlass([upper, lower], 200, 150, 60, 1), "lower");
  assert.equal(inGlass([upper, lower], 200, 149.5, 60, 1), "lower");
  // Moving clearly nearer to upper switches to upper; if lower leaves the glass, upper wins too.
  assert.equal(inGlass([upper, lower], 200, 145, 60, 1), "upper");
  assert.equal(inGlass([upper, lower], 200, 145, 28, 1), "upper");
});

// findRun

test("findRun matches whole words before a part of a longer word, in English and Greek", () => {
  assert.equal(site.findRun("An oversized coat hangs over the chair.", "over"), 24);
  assert.equal(site.findRun("They were moreover over it.", "over"), 19);
  assert.equal(site.findRun("Μια τεχνητής νοημοσύνης μηχανή είναι τεχνητή.", "τεχνητή"), 37);
  assert.equal(site.findRun("Είπε «τεχνητή» και όχι τεχνητήρια.", "τεχνητή"), 6);
});

test("findRun falls back to the first place anywhere only when no word-border match exists", () => {
  assert.equal(site.findRun("oversized", "over"), 0);
  assert.equal(site.findRun("τεχνητής", "τεχνητή"), 0);
  assert.equal(site.findRun("over and over", "over"), 0);
  assert.equal(site.findRun("nothing here", "absent"), -1);
  assert.equal(site.findRun("anything", ""), -1);
});

// sameCards

const cards = (...chosen) =>
  ["one", "two", "three"].map((text, place) => ({ language: "en", text, chosen: chosen.includes(place) }));
const changed = (list, place, change) => list.map((card, index) => (index === place ? { ...card, ...change } : card));

test("sameCards is true for the cards that were voted on, with the choice marked", () => {
  for (const choice of [0, 1, 2]) assert.equal(site.sameCards(cards(), cards(choice), choice), true);
});

test("sameCards is true for a skip that marks none", () => {
  assert.equal(site.sameCards(cards(), cards(), null), true);
});

test("sameCards is false for another number of cards, or for none", () => {
  assert.equal(site.sameCards(cards(), cards(0).slice(0, 2), 0), false);
  assert.equal(site.sameCards(cards().slice(0, 2), cards(0), 0), false);
  assert.equal(site.sameCards([], [], null), false);
});

test("sameCards is false for another text, language or order", () => {
  for (const place of [0, 1, 2]) {
    assert.equal(site.sameCards(cards(), changed(cards(0), place, { text: "another" }), 0), false);
    assert.equal(site.sameCards(cards(), changed(cards(0), place, { language: "el" }), 0), false);
  }
  const [one, two, three] = cards(0);
  assert.equal(site.sameCards(cards(), [one, three, two], 0), false);
});

test("sameCards is false for another choice, for none and for a second one", () => {
  assert.equal(site.sameCards(cards(), cards(1), 0), false);
  assert.equal(site.sameCards(cards(), cards(0), 1), false);
  assert.equal(site.sameCards(cards(), cards(), 0), false);
  assert.equal(site.sameCards(cards(), cards(0, 2), 0), false);
});

test("sameCards is false for a skip where an answer is marked", () => {
  assert.equal(site.sameCards(cards(), cards(0), null), false);
});

// Pace

/** What `frame` answers from the first call on, each later one the given time after the one before. */
function paced(gaps, setupMs = 0) {
  const pace = new site.Pace(setupMs);
  let now = 1000; // the page's clock does not begin with the flight
  return [pace.frame(now, false), ...gaps.map((gap) => pace.frame((now += gap), false))];
}

const go = (count) => Array(count).fill("go");

test("Pace allows a preparation of 600 ms and no more", () => {
  assert.deepEqual(paced([16, 16], 600), go(3));
  assert.deepEqual(paced([16, 16], 600.1), ["stop", "stop", "stop"]);
});

test("Pace stops when the page is hidden, at the first call too, and for good", () => {
  const hiddenAtOnce = new site.Pace(0);
  assert.equal(hiddenAtOnce.frame(0, true), "stop");
  assert.equal(hiddenAtOnce.frame(16, false), "stop");
  const hiddenLater = new site.Pace(0);
  assert.deepEqual([hiddenLater.frame(0, false), hiddenLater.frame(16, false)], go(2));
  assert.equal(hiddenLater.frame(32, true), "stop");
  assert.equal(hiddenLater.frame(48, false), "stop");
});

test("Pace stops at the fourth late frame, the first gap not counted", () => {
  // The gap before the second call is none of them: the first frame of a flight is always late.
  assert.deepEqual(paced([500, 68, 68, 68]), go(5));
  assert.deepEqual(paced([500, 68, 68, 68, 68]), [...go(5), "stop"]);
});

test("Pace calls a frame late over 67 ms, not at 67", () => {
  assert.deepEqual(paced([16, ...Array(20).fill(67)]), go(22));
  assert.deepEqual(paced([16, ...Array(4).fill(67.1)]), [...go(5), "stop"]);
});

test("Pace looks at the last six frames only", () => {
  assert.deepEqual(paced([16, 68, 68, 68, 16, 16, 68]), [...go(7), "stop"]); // four of six
  assert.deepEqual(paced([16, 68, 68, 68, 16, 16, 16, 68]), go(9)); // the first has gone out of sight
});

test("Pace stays with its stop when the frames come in time again", () => {
  assert.deepEqual(paced([16, 68, 68, 68, 68, 16, 16, 16, 16, 16, 16, 16]).slice(5), Array(8).fill("stop"));
});

test("Pace ends a flight 3000 ms after its first call", () => {
  const inTime = [16, ...Array(59).fill(50)]; // the last call at 2966
  assert.deepEqual(paced([...inTime, 33]), go(62)); // 2999
  assert.deepEqual(paced([...inTime, 34]), [...go(61), "stop"]); // 3000
});

test("Pace does not look at the time in its first two calls", () => {
  assert.deepEqual(paced([5000]), go(2));
  assert.deepEqual(paced([5000, 16]), [...go(2), "stop"]);
});

// packWordSheet

test("packWordSheet keeps long phrases uncut and never overlaps neighbours", () => {
  const items = [
    { text: "short", width: 42 },
    { text: "a very long English phrase well over 340 pixels", width: 581 },
    { text: "μια πολύ μακριά ελληνική φράση που ξεπερνά κατά πολύ τα 340 εικονοστοιχεία", width: 679 },
    { text: "another phrase", width: 120 },
    { text: "an extraordinary phrase wider than the default sheet row width of 1024 pixels", width: 1280 },
  ];
  const packed = site.packWordSheet(items, 18);
  assert.ok(packed.width >= 1280);
  const placed = items.map((item) => {
    const slot = packed.slots.get(item.text);
    assert.ok(slot, `missing slot for ${item.text}`);
    assert.ok(slot.width >= item.width, `phrase cut: ${slot.width} < ${item.width}`);
    assert.ok(slot.x >= 0 && slot.x + slot.width <= packed.width);
    assert.ok(slot.y >= 0 && slot.y + 18 <= packed.height);
    return slot;
  });
  for (let i = 0; i < placed.length; i++) {
    for (let j = i + 1; j < placed.length; j++) {
      const a = placed[i];
      const b = placed[j];
      const overlapX = a.x < b.x + b.width && b.x < a.x + a.width;
      const overlapY = a.y < b.y + 18 && b.y < a.y + 18;
      assert.equal(overlapX && overlapY, false, `slots ${i} and ${j} overlap`);
    }
  }
});

test("packWordSheet handles empty input and repeated phrases cleanly", () => {
  const packed = site.packWordSheet(
    [
      { text: "one", width: 30 },
      { text: "one", width: 30 },
      { text: "two", width: 40 },
    ],
    18,
  );
  assert.equal(packed.slots.size, 2);
  assert.equal(site.packWordSheet([], 18).slots.size, 0);
});
