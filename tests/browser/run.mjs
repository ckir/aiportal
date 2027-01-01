// The scenarios of tests/test_frontdesk_browser.py, played in one Chrome: `node run.mjs URL`.
//
// One JSON object a line comes in, {"scenario": …, "path": …}, and one goes out for it: what was seen.
// Nothing is judged here but that a page lacks what a scenario needs: {"missing": …}. {"error": …} is a
// fault of these tools. With AIPORTAL_BROWSER_SHOTS=folder every scenario leaves pictures of its pages there.

import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { createInterface } from "node:readline";

import { launch, Missing } from "./cdp.mjs";

const SITE = process.argv[2];
const SHOTS = process.env.AIPORTAL_BROWSER_SHOTS;
const PHONE = { width: 360, height: 740, scale: 3, touch: true };
const TALL_PHONE = { width: 390, height: 844, scale: 3, touch: true };
const DESK = { width: 1440, height: 900 };
const PRESS = 22; // units of the painting that one press of an arrow key moves the glass
const PAINTING = 2048; // the side of the square in which strokes are measured

const last = (list) => list[list.length - 1];
const pathOf = (url) => url.slice(SITE.length);

/** Runs in the page ahead of its own scripts: what the scenarios ask with, and a record of what comes and goes. */
function eyes() {
  const words = (element) => element?.textContent.replace(/\s+/g, " ").trim() ?? null;

  const opacity = (element) => {
    let through = 1;
    for (let one = element; one; one = one.parentElement) through *= Number(getComputedStyle(one).opacity);
    return through;
  };

  const visible = (element) => {
    if (!element?.checkVisibility({ visibilityProperty: true })) return false;
    const { width, height } = element.getBoundingClientRect();
    return width > 0 && height > 0 && opacity(element) > 0.99;
  };

  const onScreen = (element) => {
    const { top, bottom } = element.getBoundingClientRect();
    return bottom > top && top >= -1 && bottom <= innerHeight + 1;
  };

  /** What is drawn on a canvas, from a small copy of it: the page's own context stays as it is. */
  const drawing = (canvas) => {
    const part = Math.min(1, 300 / Math.max(canvas.width, canvas.height, 1));
    const copy = document.createElement("canvas");
    copy.width = Math.max(1, Math.round(canvas.width * part));
    copy.height = Math.max(1, Math.round(canvas.height * part));
    const context = copy.getContext("2d", { willReadFrequently: true });
    if (canvas.width && canvas.height) context.drawImage(canvas, 0, 0, copy.width, copy.height);
    const pixels = new Uint32Array(context.getImageData(0, 0, copy.width, copy.height).data.buffer);
    let painted = 0;
    let sum = 0;
    for (const pixel of pixels) {
      if (pixel >>> 24) painted++;
      sum = (Math.imul(sum, 31) + pixel) | 0;
    }
    return { painted, pixels: pixels.length, colours: new Set(pixels).size, sum };
  };

  const frames = async (count) => {
    for (let one = 0; one < count; one++) {
      await new Promise((resolve, reject) => {
        const late = setTimeout(() => reject(new Error("no frame in 3000 ms")), 3000);
        frame(() => {
          clearTimeout(late);
          resolve();
        });
      });
    }
  };

  const cards = () =>
    [...document.querySelectorAll("main article")].map((card) => {
      const picture = card.querySelector("img");
      return {
        name: words(card.querySelector("h2")),
        text: words(card.querySelector(".text")),
        all: words(card),
        picture: picture && { loaded: picture.complete && picture.naturalWidth > 0, visible: visible(picture) },
      };
    });

  /** The page of a duel after a vote, once nothing on it moves or is missing any more. */
  const finished = () =>
    Boolean(document.querySelector(".reaction")) &&
    !document.querySelector(".flight, main canvas") &&
    [...document.querySelectorAll("main article img")].every((picture) => picture.complete && visible(picture));

  const chosenPlace = (number) => {
    const place = document.querySelector(`#card-${number} .canvas`);
    return Boolean(place) && onScreen(place);
  };

  const flightCanvas = () => {
    const flight = document.querySelector(".flight");
    return flight?.matches("canvas") ? flight : (flight?.querySelector("canvas") ?? null);
  };

  /** Two looks at the flying words, the second 400 ms after the first. Null where none fly in time. */
  const twoLooks = async (number) => {
    const look = () => {
      const canvas = flightCanvas();
      const focus = document.activeElement.matches(".reaction");
      return canvas && { ...drawing(canvas), place: chosenPlace(number), focus };
    };
    for (const end = performance.now() + 4000; performance.now() < end; await frames(1)) {
      const first = look();
      if (!first?.painted) continue;
      await new Promise((resolve) => setTimeout(resolve, 400));
      return [first, look()];
    }
    return null;
  };

  // What comes and goes, in milliseconds of the page's clock. It is seen here at once, not when somebody asks.
  const record = { sent: null, answered: null, flights: [], breaking: [], frames: [] };
  const frame = window.requestAnimationFrame.bind(window); // the browser's own, whatever a test does to the page's

  const countFrames = (before) =>
    frame((now) => {
      if (before) record.frames.push(Math.round(now - before));
      if (document.querySelector(".flight")) countFrames(now);
    });

  const noteChange = () => {
    const now = performance.now();
    if (document.querySelector(".reaction")) record.answered ??= now;
    const flying = Boolean(document.querySelector(".flight"));
    const flight = record.flights.at(-1);
    if (flying && (!flight || flight.to)) {
      record.flights.push({ from: now, to: null });
      countFrames(null);
    }
    if (!flying && flight && !flight.to) flight.to = now;
    for (const card of document.querySelectorAll(".card.breaking")) {
      if (record.breaking.some(({ id }) => id === card.id)) continue;
      record.breaking.push({ id: card.id, seal: visible(card.querySelector(".card-head .seal")) });
    }
  };

  const everything = { subtree: true, childList: true, attributes: true, attributeFilter: ["class"] };
  new MutationObserver(noteChange).observe(document, everything);
  addEventListener("submit", () => (record.sent ??= performance.now()), true);

  window.eyes = {
    cards, chosenPlace, drawing, finished, frames, onScreen, opacity, record, twoLooks, visible, words,
  };
}

async function open(browser, path, options) {
  const page = await browser.open("about:blank", options);
  await page.before(eyes);
  await page.go(SITE + path);
  return page;
}

/** Said at once, without waiting for something that no script will bring. */
async function needScript(page) {
  const found = await page.evaluate(() => Boolean(document.querySelector('script[type="module"][src]')));
  if (!found) throw new Missing("the page has no script");
}

const shots = new Map(); // how many of each name

/** Every scenario ends with one of each page it leaves; these calls are for moments on the way. */
async function shoot(page, name) {
  if (!SHOTS) return;
  await mkdir(SHOTS, { recursive: true });
  const number = (shots.get(name) ?? 0) + 1;
  shots.set(name, number);
  await page.screenshot(join(SHOTS, `${name}-${number}.png`));
}

// Any page

/** All pages at all widths in one tab: what does not fit, what the console says, what is asked for elsewhere. */
async function sweep(browser, { paths, widths }) {
  const page = await browser.open("about:blank", DESK);
  const seen = [];
  for (const path of paths) {
    page.clear();
    await page.resize({ width: widths[0] });
    await page.go(SITE + path);
    const tooWide = [];
    for (const width of widths) {
      await page.resize({ width });
      await page.until((wanted) => innerWidth === wanted, `a width of ${width}`, 3000, width);
      // Not against `innerWidth`: a scrollbar takes its part of that.
      const { wide, room } = await page.evaluate(() => {
        const { scrollWidth: wide, clientWidth: room } = document.documentElement;
        return { wide, room };
      });
      if (wide > room) tooWide.push({ width, wide, room });
      await shoot(page, `page${path.replaceAll("/", "_")}-${width}`);
    }
    const elsewhere = page.requests().map(({ url }) => url).filter((url) => !url.startsWith(`${SITE}/`));
    seen.push({ path, tooWide, elsewhere, messages: page.messages() });
  }
  return { seen };
}

// The front page

async function frontWeight(browser, { path }) {
  const page = await open(browser, path, PHONE);
  await page.quiet();
  const fonts = await page.evaluate(() =>
    [...document.fonts].filter(({ status }) => status === "loaded").map(({ family }) => family.replaceAll('"', "")),
  );
  return { fonts, requests: page.requests().map(({ url, bytes }) => ({ path: pathOf(url), bytes })) };
}

/** The bottoms of what the first view must hold. The opening is the first long link after the prompt. */
async function firstView(browser, { path, prompt }) {
  const page = await open(browser, path, TALL_PHONE);
  await page.quiet();
  return page.evaluate((wanted) => {
    const links = [...document.querySelectorAll("main a")];
    const firstLine = (element) => {
      const text = document.createRange();
      text.selectNodeContents(element);
      const box = [...text.getClientRects()].find(({ width }) => width > 0);
      return box ? { top: box.top, bottom: box.bottom } : null;
    };
    const heading = links.findIndex((link) => eyes.words(link) === wanted);
    const opening = links.slice(heading + 1).find((link) => eyes.words(link).length > 40);
    const face = document.querySelector(".frame")?.getBoundingClientRect();
    const whole = links[heading]?.getBoundingClientRect();
    return {
      height: innerHeight,
      scrolled: scrollY,
      prompt: whole ? { top: whole.top, bottom: whole.bottom } : null,
      opening: opening && links[heading].href === opening.href ? firstLine(opening) : null,
      face: face ? { top: face.top, bottom: face.bottom, width: face.width, height: face.height } : null,
    };
  }, prompt);
}

/** The opening of the large face: for a reader who wants no motion, and for everyone else. */
async function frontCalm(browser, { path }) {
  const look = () => {
    const edges = (selector) => {
      const box = document.querySelector(selector)?.getBoundingClientRect();
      return box ? [box.left, box.top, box.right, box.bottom].map(Math.round) : null;
    };
    const running = document.getAnimations().filter(({ playState }) => playState === "running").length;
    return { running, all: document.getAnimations().length, frame: edges(".frame"), face: edges(".frame .zoom img") };
  };
  const calm = await open(browser, path, { ...DESK, calm: true });
  const lively = await open(browser, path, DESK);
  return { calm: await calm.evaluate(look), lively: await lively.evaluate(look) };
}

// The vote

async function keyboardVote(browser, { path }) {
  const page = await open(browser, path, { ...DESK, script: false });
  const at = () => {
    const { localName, value } = document.activeElement;
    return localName === "button" ? value : localName;
  };
  const walk = async (end) => {
    const passed = [];
    for (let step = 0; step < 60; step++) {
      await page.key("Tab");
      const place = await page.evaluate(at);
      if (/^\d+$/.test(place)) passed.push(place);
      if (place === end) return passed;
    }
    throw new Missing(`Tab never comes to the button "${end}"`);
  };
  const order = await walk("skip");
  await page.reload();
  await walk("2");
  const text = await page.evaluate(() => document.activeElement.closest("article").querySelector(".text").textContent);
  await page.key("Enter");
  await page.until(() => !document.querySelector("form button[value='1']"), "the page after the vote");
  await allPictures(page);
  await page.evaluate(eyes); // it does not run ahead of a page without scripts
  return { order, text: text.replace(/\s+/g, " ").trim(), cards: await page.evaluate(() => eyes.cards()) };
}

/** The browser may fetch a picture only some time after the page. */
function allPictures(page) {
  const loaded = () => [...document.querySelectorAll("main article img")].every(({ naturalWidth }) => naturalWidth > 0);
  return page.until(loaded, "all pictures", 5000);
}

const button = (choice) => (choice === "skip" ? "button[value='skip']" : `#card-${choice} button`);

async function press(page, choice) {
  await needScript(page);
  page.clear();
  await page.click(button(choice));
}

/** Waits for the finished page and tells what stands on it and what happened on the way. */
async function outcome(page, limit = 6000) {
  await page.until(() => document.querySelector(".reaction"), "the page after the vote");
  await page.until(() => eyes.finished(), "the names and all pictures, without any overlay", limit);
  const seen = await page.evaluate(() => ({
    now: performance.now(),
    path: location.pathname,
    focus: document.activeElement.matches(".reaction"),
    cards: eyes.cards(),
    notices: [...document.querySelectorAll(".notice, [role=alert], [role=status]")].map(eyes.words),
    seals: document.querySelectorAll(".seal").length,
    animations: document.getAnimations().length,
    wide: document.documentElement.scrollWidth,
    record: eyes.record,
  }));
  return { ...seen, messages: page.messages(), posts: page.requests().filter(({ method }) => method === "POST") };
}

/** The last card's button, by Enter, on a phone. `looks` is null where no words fly. */
async function vote(browser, { path }) {
  const page = await open(browser, path, PHONE);
  await needScript(page);
  const chosen = await page.evaluate(() => document.querySelectorAll("main article").length);
  await page.box(button(chosen), true);
  await page.evaluate((selector) => document.querySelector(selector).focus(), button(chosen));
  page.clear();
  await page.key("Enter");
  const looks = await page.evaluate((number) => eyes.twoLooks(number), chosen);
  await shoot(page, "vote-flying");
  const seen = await outcome(page);
  const place = await page.evaluate((number) => eyes.chosenPlace(number), chosen);
  return { ...seen, looks, place, chosen };
}

/** Everything but the strokes comes at once. */
async function voteSlowStrokes(browser, { path }) {
  const page = await open(browser, path, PHONE);
  await page.delay("*.json", 10_000);
  await press(page, 3);
  await page.until(() => document.querySelector(".reaction"), "the page after the vote");
  const atOnce = () => {
    const { answered, breaking } = eyes.record;
    const focus = document.activeElement.matches(".reaction");
    if (focus && eyes.chosenPlace(3) && breaking.some(({ id }) => id === "card-3")) return performance.now() - answered;
    return false;
  };
  const ready = await page.until(atOnce, "the focus, the picture's place on the screen and the breaking seal", 1000);
  await page.until(() => performance.now() - eyes.record.answered >= 4000, "four seconds", 5000);
  const finished = await page.evaluate(() => eyes.finished());
  return { ...(await outcome(page)), ready, finished };
}

let kept = null; // the page between the two steps of a scenario

/** The page is out of date where its token is spoilt, or voting closes between the steps. */
async function refused(browser, { path, step, spoil }) {
  if (step !== "vote") {
    kept = await open(browser, path, DESK);
    await needScript(kept);
  }
  if (step === "open") return {};
  const page = kept;
  if (spoil) await page.evaluate(() => void (document.querySelector("input[name=token]").value = "spoilt"));
  await press(page, 1);
  await page.until(() => !document.querySelector("form button"), "the page of the refusal");
  const seen = await page.evaluate(() => ({
    message: eyes.words(document.querySelector("main .notice")),
    focus: document.activeElement.matches(".notice"),
    path: location.pathname,
  }));
  await page.reload();
  const { url, status } = last(page.requests().filter(({ type }) => type === "Document"));
  return { ...seen, reloaded: { path: pathOf(url), status } };
}

/** The first POST goes wrong: it finds no server, or a gateway answers for the site. */
async function votePostFails(browser, { path, fault }) {
  const page = await open(browser, path, DESK);
  const once = { once: true, method: "POST" };
  if (fault === "blocked") await page.block("*/react", once);
  else await page.answer("*/react", 502, "<!doctype html><title>502</title><p>Bad gateway", once);
  await press(page, 2);
  return outcome(page);
}

/** What the vote does not need fails. */
async function voteWithout(browser, { path, without }) {
  const page = await browser.open("about:blank", DESK);
  await page.before(eyes);
  if (without === "strokes") await page.block("*.json");
  if (without === "picture") await page.block("*/answers/2/*.webp");
  if (without === "canvas") await page.before(breakCanvas);
  if (without === "drawing") await page.before(breakDrawing);
  await page.go(SITE + path);
  await press(page, 2);
  const seen = await outcome(page);
  const thrown = await page.evaluate(() => window.thrown ?? 0);
  const blocked = page.requests().filter(({ refused }) => refused).length;
  return { ...seen, faults: thrown + blocked };
}

/** No canvas can be had at all. */
function breakCanvas() {
  window.thrown = 0;
  for (const { prototype } of [HTMLCanvasElement, OffscreenCanvas]) {
    prototype.getContext = () => {
      window.thrown++;
      throw new Error("no canvas in this test");
    };
  }
}

/** Drawing goes wrong only once the flight is there: in a frame, where no `await` hears of it. */
function breakDrawing() {
  window.thrown = 0;
  const drawing = ["clearRect", "drawImage", "fill", "fillRect", "fillText", "putImageData", "stroke", "strokeText"];
  for (const { prototype } of [CanvasRenderingContext2D, OffscreenCanvasRenderingContext2D]) {
    for (const name of drawing) {
      const draw = prototype[name];
      prototype[name] = function (...args) {
        if (!document.querySelector(".flight")) return draw.apply(this, args);
        window.thrown++;
        throw new Error("no drawing in this test");
      };
    }
  }
}

/** Away while the words fly, and back again. */
async function voteHistory(browser, { path, front }) {
  const page = await open(browser, front, DESK);
  await page.go(SITE + path);
  await press(page, 1);
  await page.until(() => document.querySelector(".flight"), "flying words");
  // A browser that keeps the page itself, not only its address, keeps what stands there after the page's own
  // `pagehide`. This one does not keep a page of `no-store`, so the page leaves word of it.
  await page.evaluate(() =>
    addEventListener("pagehide", () => {
      sessionStorage.setItem("left", Boolean(document.querySelector(".flight, main canvas")));
    }),
  );
  await page.back();
  const away = await page.evaluate(() => location.pathname);
  await page.forward();
  const again = await page.evaluate(() => ({
    left: JSON.parse(sessionStorage.getItem("left")),
    shown: Boolean(document.querySelector(".flight, main canvas")),
  }));
  return { ...(await outcome(page)), away, again };
}

/** What the server sends for the page's address now, card by card, beside what stands on the page. */
async function sameAsServed(page) {
  return page.evaluate(async () => {
    const served = new DOMParser().parseFromString(await (await fetch(location.href)).text(), "text/html");
    return {
      shown: eyes.cards().map(({ all }) => all),
      served: [...served.querySelectorAll("main article")].map(eyes.words),
    };
  });
}

/** Another tab of the same reader has voted for another answer meanwhile. */
async function voteSecondTab(browser, { path }) {
  const first = await open(browser, path, DESK);
  await needScript(first);
  const mine = await first.evaluate(() => eyes.cards()[0].text);
  const second = await first.second("about:blank", DESK);
  await second.before(eyes);
  await second.go(SITE + path);
  const other = await second.evaluate((text) => 1 + eyes.cards().findIndex((card) => card.text !== text), mine);
  const theirs = await second.evaluate((number) => eyes.cards()[number - 1].text, other);
  await press(second, other);
  await second.until(() => document.querySelector(".reaction"), "the page after the vote");
  await first.show();
  await press(first, 1);
  await first.until(() => document.querySelector(".reaction"), "the page after the vote");
  await first.quiet();
  return { ...(await outcome(first)), ...(await sameAsServed(first)), mine, theirs };
}

/** The translation comes between the steps: the page read in English comes back in Greek. */
async function lateTranslation(browser, { path, step }) {
  if (step === "open") {
    kept = await open(browser, path, DESK);
    await needScript(kept);
    return { cards: await kept.evaluate(() => eyes.cards()) };
  }
  const page = kept;
  await press(page, 1);
  await page.until(() => document.querySelector(".reaction"), "the page after the vote");
  await page.quiet();
  return { ...(await outcome(page)), ...(await sameAsServed(page)) };
}

async function skip(browser, { path }) {
  const page = await open(browser, path, DESK);
  await press(page, "skip");
  await page.until(() => document.querySelector(".reaction"), "the page after the skip");
  await page.quiet();
  return outcome(page);
}

async function closedDuel(browser, { path }) {
  const page = await open(browser, path, DESK);
  await allPictures(page);
  await page.quiet();
  return page.evaluate(() => ({
    cards: eyes.cards(),
    seals: document.querySelectorAll(".seal").length,
    overlays: document.querySelectorAll(".flight, main canvas").length + eyes.record.flights.length,
  }));
}

async function voteCalm(browser, { path }) {
  const page = await open(browser, path, { ...PHONE, calm: true });
  await press(page, 3);
  await page.until(() => document.querySelector(".reaction"), "the page after the vote");
  await page.until(() => eyes.chosenPlace(3), "the chosen card's picture on the screen", 300);
  await page.quiet();
  return outcome(page);
}

/** Every frame comes 90 ms late, as on a phone that is too slow; everything else is as fast as ever. */
async function voteLateFrames(browser, { path }) {
  const page = await browser.open("about:blank", DESK);
  await page.before(eyes);
  await page.before(lateFrames);
  await page.go(SITE + path);
  await press(page, 1);
  await page.until(() => eyes.record.flights.length, "flying words", 4000);
  return outcome(page);
}

function lateFrames() {
  const ask = window.requestAnimationFrame.bind(window);
  const forget = window.cancelAnimationFrame.bind(window);
  const asked = new Map(); // by the timer's number, which the page is given: the browser's, once it is known
  window.requestAnimationFrame = (draw) => {
    const timer = setTimeout(() => {
      asked.set(timer, ask((now) => {
        asked.delete(timer);
        draw(now);
      }));
    }, 90);
    return timer;
  };
  window.cancelAnimationFrame = (timer) => {
    clearTimeout(timer);
    if (asked.has(timer)) forget(asked.get(timer));
    asked.delete(timer);
  };
}

/** What the form of a duel can do just now. */
function formNow(page) {
  return page.evaluate(() => {
    const form = document.querySelector("form[data-vote]");
    const buttons = [...form.querySelectorAll("button")];
    return {
      ariaBusy: form.getAttribute("aria-busy"),
      disabled: buttons.filter((button) => button.disabled).length,
      sending: buttons.filter((button) => button.classList.contains("sending")).length,
      path: location.pathname,
    };
  });
}

/** Enter on the box that asks to be counted, and in a second step a vote. */
async function consentEnter(browser, { path, step }) {
  if (step === "open") {
    kept = await open(browser, path, DESK);
    await needScript(kept);
    await kept.box("input[name=count]", true);
    await kept.evaluate(() => document.querySelector("input[name=count]").focus());
    kept.clear();
    await kept.key("Enter");
    await kept.asked("/react");
    await kept.quiet();
    const posts = kept.requests().filter(({ method }) => method === "POST");
    return { posts: posts.map(({ type, status }) => ({ type, status })), form: await formNow(kept) };
  }
  await press(kept, 2);
  return outcome(kept);
}

/** A vote with the box ticked, by a browser with or without the script: what the browser keeps of it. */
async function countedVote(browser, { path, script }) {
  const page = await open(browser, path, { ...DESK, script });
  await page.click("input[name=count]");
  const ticked = await page.evaluate(() => document.querySelector("input[name=count]").checked);
  page.clear();
  await page.click(button(2));
  await page.until(() => document.querySelector(".reaction"), "the page after the vote");
  await page.quiet();
  const posts = page.requests().filter(({ method }) => method === "POST").map(({ type }) => type);
  return { ticked, posts, cookies: await page.cookies() };
}

/** While the words fly the window gets another width, or the reader goes to another tab. */
async function flightInterrupted(browser, { path, by }) {
  const page = await open(browser, path, DESK);
  await press(page, 1);
  await page.until(() => document.querySelector(".flight"), "flying words");
  // Heard after the page's own listeners: what is left of the overlay in the very moment of the change.
  await page.evaluate(() => {
    const note = () =>
      (window.left ??= {
        overlays: document.querySelectorAll(".flight, .flight-paint").length,
        hidden: document.hidden,
        width: innerWidth,
      });
    addEventListener("resize", note);
    document.addEventListener("visibilitychange", note);
  });
  if (by === "width") await page.resize({ width: DESK.width - 300 });
  else await page.hide();
  const left = await page.until(() => window.left, "the change, as the page hears of it");
  if (by !== "width") await page.show();
  return { ...(await outcome(page)), left };
}

/** Runs ahead of the page: the words drawn for a flight, and whether every stroke that lands is painted. */
function watchFlight() {
  const watched = { words: [], painted: 0, dropped: 0, widths: [] };
  const begun = new WeakMap(); // by the context: lines of its path that no `stroke` has painted yet
  const context = CanvasRenderingContext2D.prototype;
  const { fillText, beginPath, moveTo, stroke } = context;
  const landing = (one) => one.canvas.matches?.(".flight-paint");
  context.fillText = function (text, ...rest) {
    watched.words.push(text);
    return fillText.call(this, text, ...rest);
  };
  context.beginPath = function () {
    if (landing(this)) watched.dropped += begun.get(this) ?? 0;
    begun.set(this, 0);
    return beginPath.call(this);
  };
  context.moveTo = function (...place) {
    begun.set(this, (begun.get(this) ?? 0) + 1);
    return moveTo.apply(this, place);
  };
  context.stroke = function (...path) {
    if (landing(this)) {
      watched.painted += begun.get(this) ?? 0;
      if (!watched.widths.includes(this.lineWidth)) watched.widths.push(this.lineWidth);
    }
    begun.set(this, 0);
    return stroke.apply(this, path);
  };
  window.watched = watched;
}

/** A vote for the card that holds `word`, watched: its words, its strokes and the files it was made of. */
async function flightWatched(browser, { path, word, screen }) {
  const page = await browser.open("about:blank", screen === "phone" ? PHONE : DESK);
  await page.before(eyes);
  await page.before(watchFlight);
  await page.go(SITE + path);
  const chosen = await page.evaluate((wanted) => 1 + eyes.cards().findIndex(({ text }) => text.includes(wanted)), word);
  if (!chosen) throw new Missing(`no card with the word "${word}"`);
  await page.box(button(chosen), true);
  await press(page, chosen);
  const seen = await outcome(page);
  const made = await page.evaluate(async (number) => {
    const place = document.querySelector(`#card-${number} .canvas`);
    const data = await (await fetch(place.dataset.strokes)).json();
    return {
      watched: window.watched,
      strokes: data.strokes.length,
      strokesFile: place.dataset.strokes,
      picture: place.querySelector("img").getAttribute("src"),
      language: document.documentElement.lang,
    };
  }, chosen);
  const asked = seen.posts.length ? page.requests().map(({ url }) => pathOf(url)) : [];
  return { ...seen, ...made, chosen, asked };
}

// The glass

const BOX = ".canvas[data-glass]";

async function openGlass(browser, path, options) {
  const page = await open(browser, path, options);
  await needScript(page);
  await page.box(BOX, true);
  await page.until(() => document.querySelector(".glass"), "the glass");
  await page.until(() => eyes.drawing(document.querySelector(".glass")).colours > 1, "something drawn in the glass");
  await page.evaluate(() => eyes.frames(2));
  return page;
}

/** No canvas gives a context, as in a browser that cannot make one. */
function noCanvas() {
  window.refused = 0;
  for (const { prototype } of [HTMLCanvasElement, OffscreenCanvas]) {
    prototype.getContext = () => {
      window.refused++;
      return null;
    };
  }
}

/** As in a browser that cannot tell when the painting comes onto the screen. */
function noObserver() {
  delete window.IntersectionObserver;
}

/** A model's page on which the glass cannot start: what stands there once it has given up. */
async function modelWithout(browser, { path, without }) {
  const script = without !== "script";
  const page = await browser.open("about:blank", { ...DESK, script });
  await page.before(eyes);
  if (without === "strokes" || without === "observer") await page.block("*/strokes.json");
  if (without === "file") await page.block("*/site.js");
  if (without === "font") await page.answer("*/stroke.woff2", 404, "");
  // Without the style sheet nothing names the font of the strokes, and none is loaded.
  if (without === "style") await page.block("*/site.css");
  if (without === "canvas") await page.before(noCanvas);
  if (without === "observer") await page.before(noObserver);
  await page.go(SITE + path);
  if (script) await needScript(page);
  else await page.evaluate(eyes); // it does not run ahead of a page without scripts
  await page.box(BOX, true);
  // No script is there to give the room back: the style sheet does it, after seconds that nobody waits for here.
  if (without === "file") await page.evaluate(() => document.getAnimations().forEach((one) => one.finish()));
  else if (script) {
    // The glass has begun: it has asked for all it needs, and every answer is there.
    for (const file of without === "style" ? ["/strokes.json"] : ["/strokes.json", "/stroke.woff2"]) {
      await page.asked(file);
    }
    await page.quiet();
    await page.evaluate(() => document.fonts.ready.then(() => eyes.frames(3)));
  }
  const seen = await page.evaluate((selector) => {
    const face = document.querySelector(`${selector} img`);
    return {
      face: { loaded: face.complete && face.naturalWidth > 0, visible: eyes.visible(face) },
      glasses: document.querySelectorAll(".glass, .glass-handle, .glass-ready").length,
      heard: eyes.visible(document.querySelector(".heard")),
      room: document.querySelector(".heard").offsetHeight,
      words: eyes.words(document.querySelector(".portrait .sheet")),
      wordsVisible: eyes.visible(document.querySelector(".portrait .sheet .text")),
      answers: [...document.querySelectorAll("article.piece")].filter(eyes.visible).map(eyes.words),
      refused: window.refused ?? 0,
    };
  }, BOX);
  const failed = page.requests().filter(({ refused, status }) => refused || status >= 400).length;
  return { ...seen, faults: seen.refused + failed, messages: page.messages() };
}

/** What moves on a model's page from its first frame until the glass stands, without the reader's doing. */
async function modelStill(browser, { path, width, height }) {
  const page = await browser.open("about:blank", { width, height, scale: 2, touch: width < 800 });
  await page.before(eyes);
  // Sentences as long as the longest of a real painting, where the glass begins.
  const [strokes] = (await (await fetch(SITE + path)).text()).match(/[^"]*strokes\.json/);
  const data = await (await fetch(SITE + strokes)).json();
  const long = (text) => text && `${text} `.repeat(9).slice(0, 300);
  data.sentences = data.sentences.map(([text, original, ...rest]) => [long(text), long(original), ...rest]);
  await page.answer("*/strokes.json", 200, JSON.stringify(data));
  // The glass comes late, as on a slow line: the page has been drawn without it.
  await page.delay("*/stroke.woff2", 700);
  await page.go(SITE + path);
  await page.asked("/strokes.json"); // the font is still on its way, and the glass waits for it
  // The script has come, so the style sheet must no longer count the seconds after which the room would close.
  const counting = await page.evaluate(() => document.getAnimations().length);
  await page.until(() => document.querySelector(".glass-ready"), "the glass");
  const seen = await page.evaluate(async () => {
    await eyes.frames(5);
    const shifts = await new Promise((done) => {
      const found = [];
      new PerformanceObserver((list) => found.push(...list.getEntries())).observe({ type: "layout-shift", buffered: true });
      setTimeout(() => done(found), 200);
    });
    return {
      shift: shifts.reduce((sum, { value }) => sum + value, 0),
      moved: shifts.flatMap(({ sources }) => sources.map(({ node }) => node?.className || node?.nodeName)),
      heard: eyes.visible(document.querySelector(".heard")),
    };
  });
  return { ...seen, counting };
}

/** A reader who comes by a link to a sentence far below the painting: the glass has not begun, and its room stays. */
async function modelBelow(browser, { path }) {
  const page = await browser.open("about:blank", PHONE);
  const ids = [...(await (await fetch(SITE + path)).text()).matchAll(/<span id="([^"]+)"/g)].map(([, id]) => id);
  await page.go(`${SITE}${path}#${ids.at(-1)}`);
  await needScript(page);
  await page.quiet();
  const seen = await page.evaluate(() => ({
    scrolled: scrollY,
    counting: document.getAnimations().length,
    room: document.querySelector(".heard").offsetHeight,
  }));
  return { ...seen, begun: page.requests().some(({ url }) => url.endsWith("/strokes.json")) };
}

/** Where the glass stands, in points from the painting's corner, and what is drawn in it. */
function glassNow(page) {
  return page.evaluate((selector) => {
    const painting = document.querySelector(selector).getBoundingClientRect();
    const canvas = document.querySelector(".glass");
    const glass = canvas.getBoundingClientRect();
    return {
      x: glass.left + glass.width / 2 - painting.left,
      y: glass.top + glass.height / 2 - painting.top,
      radius: glass.width / 2,
      side: painting.width,
      drawing: eyes.drawing(canvas),
      scrolled: scrollY,
      path: location.pathname + location.hash,
      sentence: eyes.words(document.querySelector(".heard blockquote")),
    };
  }, BOX);
}

/** The strokes as the server sends them, each with its middle, its sentence and the place of that sentence. */
async function strokesOf(page) {
  return page.evaluate(async (selector) => {
    const data = await (await fetch(document.querySelector(selector).dataset.strokes)).json();
    return data.strokes.map(([, , , , number, run, points]) => {
      const [sentence, original, piece, id] = data.sentences[number];
      const [label, href, language] = data.pieces[piece];
      const middle = Math.floor(points.length / 4) * 2;
      return {
        run, sentence, original, label, language, id,
        x: points[middle], y: points[middle + 1],
        address: `${href}#${id}`, here: href === location.pathname,
      };
    });
  }, BOX);
}

/** A place of the painting as a point on the screen, scrolled to its middle. */
function pointOn(page, { x, y }) {
  return page.evaluate(
    (selector, across, down) => {
      const box = () => document.querySelector(selector).getBoundingClientRect();
      scrollTo({ top: scrollY + box().top + down * box().height - innerHeight / 2, behavior: "instant" });
      return { x: box().left + across * box().width, y: box().top + down * box().height };
    },
    BOX,
    x / PAINTING,
    y / PAINTING,
  );
}

/** What stands beside the painting. */
function heard(page) {
  return page.evaluate(() => {
    const beside = document.querySelector(".heard");
    const beneath = beside.querySelector(".beneath");
    return {
      visible: eyes.visible(beside),
      sentence: eyes.words(beside.querySelector("blockquote")),
      mark: eyes.words(beside.querySelector("blockquote mark")),
      beneath: eyes.visible(beneath) ? { text: eyes.words(beneath), language: beneath.lang } : null,
      from: eyes.words(beside.querySelector(".from")),
      open: beside.querySelector("a.open").getAttribute("href"),
    };
  });
}

/** After a click or Enter: the address, and the element that has the focus. */
async function opened(page, address) {
  await page.until(
    (wanted) => location.pathname + location.hash === wanted && document.activeElement?.id === location.hash.slice(1),
    `the focus on ${address}`,
    5000,
    address,
  );
  return page.evaluate(() => ({
    text: eyes.words(document.activeElement),
    target: document.activeElement.matches(":target"),
    onScreen: eyes.onScreen(document.activeElement),
  }));
}

const legible = ({ x, y }) => [x, y].every((value) => value > PAINTING / 5 && value < (PAINTING * 4) / 5);

/** The mouse goes to a stroke of this page and to one of the interview, and each is opened by a click. */
async function glassMouse(browser, { path }) {
  const visits = [];
  let start = null;
  for (const here of [true, false]) {
    const page = await openGlass(browser, path, DESK);
    const strokes = await strokesOf(page);
    start ??= { ...(await glassNow(page)), heard: await heard(page), strokes };
    const { sentence: first } = await glassNow(page);
    const wanted = strokes.find((stroke) => stroke.here === here && stroke.sentence !== first && legible(stroke));
    const point = await pointOn(page, wanted);
    await page.move(point);
    await page.until(
      (sentence) => eyes.words(document.querySelector(".heard blockquote")) === sentence,
      `the sentence "${wanted.sentence}"`,
      3000,
      wanted.sentence,
    );
    const beside = await heard(page);
    await shoot(page, "glass");
    await page.click(point);
    visits.push({ wanted, heard: beside, opened: await opened(page, wanted.address), messages: page.messages() });
  }
  return { start, visits };
}

/** The mouse on a stroke: what stands beside the painting then, and which elements its three texts are made of. */
async function hover(page, wanted) {
  await page.move(await pointOn(page, wanted));
  await page.until(
    (sentence, run) =>
      eyes.words(document.querySelector(".heard blockquote")) === sentence &&
      eyes.words(document.querySelector(".heard blockquote mark")) === run,
    `the words "${wanted.run}" of the sentence "${wanted.sentence}"`,
    3000,
    wanted.sentence,
    wanted.run,
  );
  const elements = await page.evaluate(() =>
    [...document.querySelectorAll(".heard :is(blockquote, .beneath, .from) *")].map(({ localName }) => localName),
  );
  return { wanted, heard: await heard(page), elements };
}

/** The mouse goes to two strokes of the sentence that holds `part`: one whose own words hold it, and one without. */
async function glassPlain(browser, { path, part }) {
  const page = await openGlass(browser, path, DESK);
  const strokes = (await strokesOf(page)).filter(({ sentence }) => sentence.includes(part));
  const visits = [];
  for (const holds of [true, false]) {
    const wanted = strokes.find(({ run }) => run.includes(part) === holds);
    if (!wanted) throw new Missing(`no stroke ${holds ? "with" : "without"} "${part}" in its words`);
    visits.push(await hover(page, wanted));
  }
  return { visits, messages: page.messages() };
}

/** The mouse goes to the widest, the narrowest and the most bent stroke of those that lie under no other one. */
async function glassWidths(browser, { path }) {
  const page = await openGlass(browser, path, DESK);
  const strokes = await strokesOf(page);
  const lone = await page.evaluate(async (selector) => {
    const data = await (await fetch(document.querySelector(selector).dataset.strokes)).json();
    const far = (x, y, [band, , , , , , points]) => {
      let least = Infinity;
      for (let at = 2; at < points.length; at += 2) {
        const [ax, ay, bx, by] = points.slice(at - 2, at + 2);
        const along = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2 || 1);
        const part = Math.max(0, Math.min(1, along));
        least = Math.min(least, Math.hypot(x - ax - part * (bx - ax), y - ay - part * (by - ay)));
      }
      return least - band / 2;
    };
    return data.strokes.map((stroke, number) => {
      const [band, size, , , , , points] = stroke;
      const middle = Math.floor(points.length / 4) * 2;
      // Four units of room: no other stroke comes that near to its middle.
      const [x, y] = points.slice(middle, middle + 2);
      const alone = data.strokes.every((other) => other === stroke || far(x, y, other) > 4);
      return alone ? { number, band, size, bends: points.length / 2 } : null;
    });
  }, BOX);
  const most = (measure) => lone.filter(Boolean).sort((one, other) => measure(other) - measure(one))[0];
  const chosen = [most(({ band }) => band), most(({ band }) => -band), most(({ bends }) => bends)];
  if (chosen.includes(undefined)) throw new Missing("no stroke of the painting lies alone");
  const visits = [];
  for (const stroke of chosen) visits.push({ ...(await hover(page, strokes[stroke.number])), ...stroke });
  const { drawing } = await glassNow(page);
  const kinds = (of) => new Set(lone.filter(Boolean).map(of)).size;
  const alike = { bands: kinds(({ band }) => band), sizes: kinds(({ size }) => size) };
  return { visits, drawing, strokes: strokes.length, lone: alike, messages: page.messages() };
}

/** Tab to the glass, arrow keys to another sentence, Enter: once for this page, once for the interview's. */
async function glassKeys(browser, { path }) {
  const visits = [];
  for (const here of [true, false]) {
    const page = await openGlass(browser, path, DESK);
    const strokes = await strokesOf(page);
    for (let step = 0; !(await page.evaluate(() => document.activeElement.matches(".glass"))); step++) {
      if (step === 60) throw new Missing("Tab never comes to the glass");
      await page.key("Tab");
    }
    const wanted = await arrowsTo(page, strokes, here);
    const beside = await heard(page);
    await page.key("Enter");
    visits.push({ wanted, heard: beside, opened: await opened(page, wanted.address) });
  }
  return { visits };
}

/** From wherever the glass stands across and down (or up) to the nearest such stroke of another sentence, of this
 *  page or of another one. */
async function arrowsTo(page, strokes, here) {
  const { x, y, side, sentence } = await glassNow(page);
  const place = { x: (x * PAINTING) / side, y: (y * PAINTING) / side };
  const presses = (stroke) => [Math.round((stroke.x - place.x) / PRESS), Math.round((stroke.y - place.y) / PRESS)];
  const far = (stroke) => presses(stroke).reduce((sum, count) => sum + Math.abs(count), 0);
  const others = strokes
    .filter((stroke) => stroke.here === here && stroke.sentence !== sentence)
    .filter((stroke) => presses(stroke).every((count) => count !== 0));
  const wanted = others.sort((one, other) => far(one) - far(other))[0];
  const [across, down] = presses(wanted);
  for (let step = 0; step < Math.abs(across); step++) await page.key(across > 0 ? "ArrowRight" : "ArrowLeft");
  for (let step = 0; step < Math.abs(down); step++) await page.key(down > 0 ? "ArrowDown" : "ArrowUp");
  await page.until(
    (run) => eyes.words(document.querySelector(".heard blockquote mark")) === run,
    `the words "${wanted.run}" after ${across} presses across and ${down} down`,
    3000,
    wanted.run,
  );
  return wanted;
}

async function glassPhone(browser, { path }) {
  const page = await openGlass(browser, path, PHONE);
  return { start: { ...(await glassNow(page)), strokes: await strokesOf(page) } };
}

async function glassTouch(browser, { path }) {
  const page = await openGlass(browser, path, PHONE);
  const strokes = await strokesOf(page);
  const { sentence } = await glassNow(page);
  const upperLeft = strokes
    .filter((stroke) => stroke.sentence !== sentence && legible(stroke))
    .sort((one, other) => one.x + one.y - other.x - other.y)[0];
  const farAway = { x: PAINTING * 0.85, y: PAINTING * 0.8 };

  const finger = await pointOn(page, upperLeft);
  const side = (await glassNow(page)).side;
  await page.tap(finger);
  await page.until(
    (wanted) => eyes.words(document.querySelector(".heard blockquote")) === wanted,
    "the sentence under the finger",
    3000,
    upperLeft.sentence,
  );
  const wanted = { x: (upperLeft.x * side) / PAINTING, y: (upperLeft.y * side) / PAINTING };
  const tapped = { ...(await glassNow(page)), wanted };

  /** The finger goes from `from` by `by`; the glass and the page before and after. */
  const pull = async (from, by) => {
    const before = await glassNow(page);
    await page.drag(from, { x: from.x + by.x, y: from.y + by.y });
    await stillness(page);
    return { before, after: await glassNow(page), by };
  };

  const up = { x: 0, y: -150 };
  const middle = await pointOn(page, upperLeft);
  const onGlass = await pull({ x: middle.x, y: middle.y - tapped.radius / 2 }, up);
  const besideGlass = await pull(await pointOn(page, farAway), up);

  await pointOn(page, upperLeft);
  const handle = await page.box(".glass-handle");
  await shoot(page, "glass-touch");
  const byHandle = await pull(handle, { x: 50, y: -40 });

  const before = await glassNow(page);
  await page.resize({ height: PHONE.height - 60 });
  await page.until((height) => innerHeight === height, "the lower screen", 3000, PHONE.height - 60);
  await page.evaluate(() => eyes.frames(5));
  return { tapped, onGlass, besideGlass, byHandle, handle, lower: { before, after: await glassNow(page) } };
}

/** Until the page scrolls no further. */
async function stillness(page) {
  const stands = await page.evaluate(async () => {
    const end = performance.now() + 5000;
    let still = 0;
    for (let before = null; still < 8 && performance.now() < end; await eyes.frames(1)) {
      still = scrollY === before ? still + 1 : 0;
      before = scrollY;
    }
    return still === 8;
  });
  if (!stands) throw new Missing("the page scrolls on for 5000 ms");
}

/** Places the glass at the painting's edges on a phone and pulls the handle back up from the bottom edge. */
async function glassHandleEdges(browser, { path }) {
  const page = await openGlass(browser, path, PHONE);
  const measureEdge = async (target) => {
    const point = await pointOn(page, target);
    await page.tap(point);
    await page.evaluate(() => eyes.frames(3));
    return page.evaluate((selector) => {
      const painting = document.querySelector(selector).getBoundingClientRect();
      const glass = document.querySelector(".glass").getBoundingClientRect();
      const handle = document.querySelector(".glass-handle").getBoundingClientRect();
      return {
        glassX: glass.left + glass.width / 2 - painting.left,
        glassY: glass.top + glass.height / 2 - painting.top,
        side: painting.width,
        handle: {
          left: handle.left - painting.left,
          top: handle.top - painting.top,
          right: handle.right - painting.left,
          bottom: handle.bottom - painting.top,
          width: handle.width,
          height: handle.height,
        },
      };
    }, BOX);
  };

  const places = [];
  for (const target of [
    { x: PAINTING / 2, y: 12 },
    { x: 12, y: PAINTING / 2 },
    { x: PAINTING - 12, y: PAINTING / 2 },
    { x: PAINTING / 2, y: PAINTING - 12 },
    { x: 12, y: 12 },
    { x: 12, y: PAINTING - 12 },
    { x: PAINTING - 12, y: PAINTING - 12 },
  ]) {
    places.push(await measureEdge(target));
  }

  const handle = await page.box(".glass-handle");
  const before = await glassNow(page);
  await page.drag(handle, { x: handle.x, y: handle.y - 60 });
  await stillness(page);
  const after = await glassNow(page);
  return { places, pulled: { before, after } };
}

/** What a screen reader finds on a phone, after a finger has touched the handle and pulled the glass by it. */
async function glassSpoken(browser, { path }) {
  const page = await openGlass(browser, path, PHONE);
  const handle = await page.box(".glass-handle");
  const before = await glassNow(page);
  page.clear();
  await page.tap(handle);
  await page.drag(handle, { x: handle.x + 30, y: handle.y - 30 });
  await page.until(
    (x, y) => {
      const glass = document.querySelector(".glass").getBoundingClientRect();
      return Math.abs(glass.left - x) > 10 && Math.abs(glass.top - y) > 10;
    },
    "the glass somewhere else",
    3000,
    handle.x - before.radius,
    before.y,
  );
  const spoken = await page.spoken();
  const label = await page.evaluate(() => document.querySelector(".heard").dataset.label);
  return {
    label,
    glass: spoken.filter(({ role }) => role === "application"),
    buttons: spoken.filter(({ role }) => role === "button"),
    focus: await page.evaluate(() => document.activeElement.className),
    messages: page.messages(),
  };
}

/** Dispatches arrow keys and Enter in one task (no frame between them) and reports what opened and what stands beside. */
async function glassKeysBurst(browser, { path }) {
  const page = await openGlass(browser, path, DESK);
  const strokes = await strokesOf(page);
  for (let step = 0; !(await page.evaluate(() => document.activeElement.matches(".glass"))); step++) {
    if (step === 60) throw new Missing("Tab never comes to the glass");
    await page.key("Tab");
  }
  const start = await glassNow(page);
  const place = { x: (start.x * PAINTING) / start.side, y: (start.y * PAINTING) / start.side };
  const presses = (stroke) => [Math.round((stroke.x - place.x) / PRESS), Math.round((stroke.y - place.y) / PRESS)];
  const far = (stroke) => presses(stroke).reduce((sum, count) => sum + Math.abs(count), 0);
  const wanted = strokes
    .filter((stroke) => stroke.here && stroke.sentence !== start.sentence)
    .filter((stroke) => presses(stroke).every((count) => count !== 0))
    .sort((one, other) => far(one) - far(other))[0];
  const [across, down] = presses(wanted);

  const heardAtEnter = await page.evaluate(
    (dx, dy) => {
      const glass = document.querySelector(".glass");
      const send = (key) => glass.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      for (let step = 0; step < Math.abs(dx); step++) send(dx > 0 ? "ArrowRight" : "ArrowLeft");
      for (let step = 0; step < Math.abs(dy); step++) send(dy > 0 ? "ArrowDown" : "ArrowUp");
      send("Enter");
      return eyes.words(document.querySelector(".heard blockquote"));
    },
    across,
    down,
  );
  return { start: start.sentence, wanted, heardAtEnter, opened: await opened(page, wanted.address) };
}

/** Measures the glass's focus ring unfocused, after a mouse click, and with keyboard focus. */
async function glassFocus(browser, { path }) {
  const page = await openGlass(browser, path, DESK);
  const strokes = await strokesOf(page);
  const samePage = strokes.find((stroke) => stroke.here && legible(stroke));
  await page.move(await pointOn(page, samePage));
  await page.evaluate(() => eyes.frames(3));

  const inspect = () =>
    page.evaluate(() => {
      const canvas = document.querySelector(".glass");
      const style = getComputedStyle(canvas);
      // Sample the canvas 5.5 CSS px inside its edge along 8 compass points to inspect any inner focus ring.
      const scale = canvas.width / canvas.getBoundingClientRect().width;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      const center = canvas.width / 2;
      const sampleRadius = Math.max(1, center - 5.5 * scale);
      let red = 0;
      let green = 0;
      let blue = 0;
      const count = 8;
      for (let index = 0; index < count; index++) {
        const angle = (index * Math.PI * 2) / count;
        const px = Math.round(center + Math.cos(angle) * sampleRadius);
        const py = Math.round(center + Math.sin(angle) * sampleRadius);
        const pixel = context.getImageData(px, py, 1, 1).data;
        red += pixel[0];
        green += pixel[1];
        blue += pixel[2];
      }
      return {
        hasFocus: document.activeElement === canvas,
        focusVisible: canvas.matches(":focus-visible"),
        outlineStyle: style.outlineStyle,
        outlineWidth: parseFloat(style.outlineWidth) || 0,
        outlineOffset: parseFloat(style.outlineOffset) || 0,
        outlineColor: style.outlineColor,
        innerRing: [Math.round(red / count), Math.round(green / count), Math.round(blue / count)],
        drawing: eyes.drawing(canvas),
      };
    });

  const glassBox = await page.box(".glass");
  await page.move({ x: glassBox.x, y: glassBox.y });
  await page.evaluate(() => eyes.frames(3));
  const unfocused = await inspect();
  // Stop the synthetic click from opening a sentence so the glass keeps mouse focus while inspected.
  await page.evaluate(() => {
    window.addEventListener("click", (event) => event.stopPropagation(), { capture: true, once: true });
  });
  await page.click({ x: glassBox.x, y: glassBox.y });
  await page.evaluate(() => eyes.frames(3));
  const afterMouse = await inspect();

  await page.click("h1");
  for (let step = 0; !(await page.evaluate(() => document.activeElement.matches(".glass"))); step++) {
    if (step === 60) throw new Missing("Tab never comes to the glass");
    await page.key("Tab");
  }
  await page.evaluate(() => eyes.frames(3));
  const focused = await inspect();
  return { unfocused, afterMouse, focused };
}

/** Taps a gap between strokes on a phone: verifies the nearest stroke in the glass is read, highlighted white, and opened. */
async function glassGapTap(browser, { path }) {
  const page = await openGlass(browser, path, PHONE);
  const start = await glassNow(page);
  const found = await page.evaluate(
    async (selector, startSentence) => {
      const box = document.querySelector(selector);
      const data = await (await fetch(box.dataset.strokes)).json();
      const glass = document.querySelector(".glass").getBoundingClientRect();
      const radius = glass.width / 2;
      const halfView = radius / 1.25; // narrow painting (< 600 px) zooms at 1.25

      const segDist = (px, py, ax, ay, bx, by) => {
        const dx = bx - ax;
        const dy = by - ay;
        const len2 = dx * dx + dy * dy;
        const t = len2 > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2)) : 0;
        const nx = ax + t * dx;
        const ny = ay + t * dy;
        return { dist: Math.hypot(px - nx, py - ny), nx, ny };
      };

      const strokeDist = (points, px, py) => {
        let best = { dist: Infinity, nx: points[0], ny: points[1] };
        for (let i = 2; i < points.length; i += 2) {
          const cur = segDist(px, py, points[i - 2], points[i - 1], points[i], points[i + 1]);
          if (cur.dist < best.dist) best = cur;
        }
        return best;
      };

      const strokes = data.strokes.map(([band, , , , number, run, points]) => {
        const [sentence, , piece, id] = data.sentences[number];
        const [, href] = data.pieces[piece];
        return { band, run, sentence, points, address: `${href}#${id}`, here: href === location.pathname };
      });

      let picked = null;
      let pickedScore = -1;
      for (let gx = 120; gx <= 1928; gx += 24) {
        for (let gy = 120; gy <= 1928; gy += 24) {
          let bestEdge = Infinity;
          let secondEdge = Infinity;
          let winner = null;
          let near = null;
          for (const other of strokes) {
            if (other.points.length < 4) continue;
            const hit = strokeDist(other.points, gx, gy);
            const edge = hit.dist - other.band / 2;
            if (edge < bestEdge) {
              secondEdge = bestEdge;
              bestEdge = edge;
              winner = other;
              near = { x: hit.nx, y: hit.ny };
            } else if (edge < secondEdge) {
              secondEdge = edge;
            }
          }
          if (!winner || !winner.here || winner.sentence === startSentence) continue;
          if (bestEdge < 3 || bestEdge > halfView - 8) continue;
          const margin = secondEdge - bestEdge;
          if (margin < 4) continue;
          const score = Math.min(bestEdge, margin);
          if (score > pickedScore) {
            pickedScore = score;
            picked = {
              gap: { x: gx, y: gy },
              near,
              edge: bestEdge,
              margin,
              halfView,
              wanted: { sentence: winner.sentence, run: winner.run, address: winner.address },
            };
          }
        }
      }
      return picked;
    },
    BOX,
    start.sentence,
  );
  if (!found) throw new Missing("no clean gap found between strokes on the test painting");

  await page.tap(await pointOn(page, found.gap));
  await page.evaluate(() => eyes.frames(4));
  const after = await glassNow(page);
  const beside = await heard(page);
  const whiteNear = await page.evaluate(
    (selector, near) => {
      const box = document.querySelector(selector).getBoundingClientRect();
      const canvas = document.querySelector(".glass");
      const glass = canvas.getBoundingClientRect();
      const radius = glass.width / 2;
      const dpr = canvas.width / glass.width;
      const zoom = 1.25;
      const scale = zoom * dpr;
      const cx = ((glass.left + radius - box.left) * 2048) / box.width;
      const cy = ((glass.top + radius - box.top) * 2048) / box.height;
      const px = Math.round((near.x - (cx - radius / zoom)) * scale);
      const py = Math.round((near.y - (cy - radius / zoom)) * scale);
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      const x0 = Math.max(0, px - 10);
      const y0 = Math.max(0, py - 10);
      const w = Math.min(canvas.width, px + 11) - x0;
      const h = Math.min(canvas.height, py + 11) - y0;
      if (w <= 0 || h <= 0) return 0;
      const data = ctx.getImageData(x0, y0, w, h).data;
      let white = 0;
      for (let i = 0; i < data.length; i += 4) {
        if (data[i] >= 250 && data[i + 1] >= 250 && data[i + 2] >= 250 && data[i + 3] >= 250) white += 1;
      }
      return white;
    },
    BOX,
    found.near,
  );

  await page.evaluate(() => document.querySelector(".glass").focus());
  await page.key("Enter");
  const target = await opened(page, found.wanted.address);
  return { start: start.sentence, found, after, heard: beside, whiteNear, opened: target };
}

/** Verifies `.flight` scrolls with the picture, never extends page size, and both flight canvases are aria-hidden. */
async function flightScrollAndAria(browser, { path }) {
  const page = await open(browser, path, PHONE);
  await needScript(page);
  const chosen = await page.evaluate(() => document.querySelectorAll("main article").length);
  await page.box(button(chosen), true);
  await page.click(button(chosen));
  await page.until(() => Boolean(document.querySelector(".flight")), "flying words", 5000);
  const during = await page.evaluate((number) => {
    const flight = document.querySelector(".flight");
    const paint = document.querySelector(".flight-paint");
    const picture = document.querySelector(`#card-${number} .canvas`);
    const fRect = flight.getBoundingClientRect();
    const pRect = picture.getBoundingClientRect();
    const scrollBefore = window.scrollY;
    const targetScroll = scrollBefore > 120 ? scrollBefore - 120 : scrollBefore + 120;
    window.scrollTo({ top: targetScroll, behavior: "instant" });
    const fAfter = flight.getBoundingClientRect();
    const pAfter = picture.getBoundingClientRect();
    return {
      position: getComputedStyle(flight).position,
      flightAriaHidden: flight.getAttribute("aria-hidden"),
      paintAriaHidden: paint?.getAttribute("aria-hidden") ?? null,
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      docHeightDuring: document.documentElement.scrollHeight,
      scrolled: Math.abs(window.scrollY - scrollBefore),
      gapBefore: fRect.top - pRect.top,
      gapAfter: fAfter.top - pAfter.top,
    };
  }, chosen);
  const done = await outcome(page);
  const docHeightAfter = await page.evaluate(() => document.documentElement.scrollHeight);
  return { ...done, ...during, docHeightAfter };
}

/** Delays the first vote POST past 10 s: checks aria-busy, pressed look, handover timing, and browser fallback. */
async function voteTimeout(browser, { path }) {
  const page = await open(browser, path, DESK);
  await page.delay("*/react", 16_000, { once: true, method: "POST" });
  await press(page, 2);
  await page.until(() => Boolean(document.querySelector("#card-2 button")?.disabled), "disabled buttons", 2000);
  const pending = await page.evaluate(() => {
    const form = document.querySelector("form[data-vote]");
    const pressed = document.querySelector("#card-2 button");
    const other = document.querySelector("#card-1 button");
    const pStyle = getComputedStyle(pressed);
    const oStyle = getComputedStyle(other);
    return {
      ariaBusy: form?.getAttribute("aria-busy") ?? null,
      pressedDisabled: pressed.disabled,
      otherDisabled: other.disabled,
      pressedOpacity: Number(pStyle.opacity),
      otherOpacity: Number(oStyle.opacity),
      pressedBg: pStyle.backgroundColor,
      otherBg: oStyle.backgroundColor,
    };
  });
  await page.until(() => document.querySelector(".reaction"), "the page after the vote", 18_000);
  const seen = await outcome(page, 10_000);
  const [firstPost, secondPost] = seen.posts;
  const handoverMs = firstPost && secondPost ? secondPost.at - firstPost.at : null;
  return { ...seen, pending, handoverMs };
}

/** Verifies the vote form lives again after a failed hand-over: via Back/bfcache (`pageshow`) or 10 s stopped POST. */
async function voteFormRecovers(browser, { path, mode }) {
  const readForm = (page) =>
    page.evaluate(() => {
      const form = document.querySelector("form[data-vote]");
      const buttons = [...(form?.querySelectorAll("button") ?? [])];
      return {
        hasForm: Boolean(form),
        ariaBusy: form?.getAttribute("aria-busy") ?? null,
        disabledCount: buttons.filter((button) => button.disabled).length,
        buttonCount: buttons.length,
        sendingCount: buttons.filter((button) => button.classList.contains("sending")).length,
      };
    });

  const page = await open(browser, path, DESK);
  await needScript(page);

  if (mode === "back") {
    await page.evaluate(() => {
      window.pageShows = [];
      window.addEventListener("pageshow", (event) => window.pageShows.push(Boolean(event.persisted)));
    });
    // Both POSTs fail: first the script's Fetch, then the browser's fallback Document POST.
    await page.block("*/react", { once: true, method: "POST" });
    await page.block("*/react", { once: true, method: "POST" });
    await press(page, 2);
    await page.until(() => !document.querySelector("form[data-vote]"), "the browser error page", 5000);
    await page.back();
    await page.until(() => Boolean(document.querySelector("form[data-vote]")), "the duel form after Back", 5000);
    const pageShows = await page.evaluate(() => window.pageShows ?? []);
    const afterBack = await readForm(page);
    await press(page, 2);
    const done = await outcome(page);
    return { ...done, pageShows, afterBack };
  }

  // First POST (Fetch) fails; second POST (browser handover) is aborted so the page stays where it is.
  await page.block("*/react", { once: true, method: "POST", reason: "Aborted" });
  await page.block("*/react", { once: true, method: "POST", reason: "ConnectionFailed" });
  await press(page, 2);
  await page.until(
    () => Boolean(document.querySelector("#card-2 button")?.disabled),
    "locked form after handover",
    3000,
  );
  // Wait for the browser's handed-over POST to be recorded so we time from hand-over.
  const handoverDeadline = performance.now() + 3000;
  let handoverAt = null;
  while (performance.now() < handoverDeadline) {
    const docPost = page.requests().find((req) => req.method === "POST" && req.type === "Document");
    if (docPost) {
      handoverAt = docPost.at;
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  const locked = await readForm(page);

  if (mode === "pageshow") {
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    const recovered = await readForm(page);
    await press(page, 2);
    const done = await outcome(page);
    return { ...done, locked, recovered };
  }

  await page.until(
    () => [...document.querySelectorAll("form[data-vote] button")].every((button) => !button.disabled),
    "the vote form to unlock after handover",
    14_000,
  );
  const recoveredMs = handoverAt === null ? null : performance.now() - handoverAt;
  const recovered = await readForm(page);
  await press(page, 2);
  const done = await outcome(page);
  return { ...done, locked, recovered, recoveredMs };
}

const SCENARIOS = {
  "sweep": sweep,
  "front-weight": frontWeight,
  "first-view": firstView,
  "front-calm": frontCalm,
  "keyboard-vote": keyboardVote,
  "vote": vote,
  "vote-slow-strokes": voteSlowStrokes,
  "refused": refused,
  "vote-post-fails": votePostFails,
  "vote-without": voteWithout,
  "vote-history": voteHistory,
  "vote-second-tab": voteSecondTab,
  "late-translation": lateTranslation,
  "skip": skip,
  "closed-duel": closedDuel,
  "vote-calm": voteCalm,
  "vote-late-frames": voteLateFrames,
  "consent-enter": consentEnter,
  "counted-vote": countedVote,
  "flight-interrupted": flightInterrupted,
  "flight-watched": flightWatched,
  "model-without": modelWithout,
  "model-still": modelStill,
  "model-below": modelBelow,
  "glass-mouse": glassMouse,
  "glass-plain": glassPlain,
  "glass-widths": glassWidths,
  "glass-keys": glassKeys,
  "glass-phone": glassPhone,
  "glass-touch": glassTouch,
  "glass-handle-edges": glassHandleEdges,
  "glass-spoken": glassSpoken,
  "glass-keys-burst": glassKeysBurst,
  "glass-focus": glassFocus,
  "glass-gap-tap": glassGapTap,
  "flight-scroll-and-aria": flightScrollAndAria,
  "vote-timeout": voteTimeout,
  "vote-form-recovers": voteFormRecovers,
};

async function play(browser, command) {
  // Not a second step: whatever a first one left open is of no use any more.
  if (command.step !== "vote") await browser.closeContexts();
  let staysOpen = false;
  try {
    const seen = await SCENARIOS[command.scenario](browser, command);
    staysOpen = command.step === "open";
    return seen;
  } catch (error) {
    return error instanceof Missing ? { missing: error.message } : { error: error.stack };
  } finally {
    for (const page of browser.pages()) await shoot(page, command.scenario).catch(() => {});
    if (!staysOpen) await browser.closeContexts();
  }
}

const browser = await launch();
const lines = createInterface({ input: process.stdin });
for (const signal of ["SIGINT", "SIGTERM"]) process.once(signal, () => lines.close());
try {
  for await (const line of lines) console.log(JSON.stringify(await play(browser, JSON.parse(line))));
} finally {
  await browser.close();
}
