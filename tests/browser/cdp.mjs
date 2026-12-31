// A headless Chrome driven over its debugging port, with nothing but what Node brings.
// One browser; every opened page has a browser context of its own: its own cookies and its own cache.

import { spawn } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as pause } from "node:timers/promises";

const START_MS = 20_000;
const LOAD_MS = 15_000;
const END_MS = 5_000;
const WAIT_MS = 3_000;
const POLL_MS = 20;
const QUIET_MS = 300;
const COMMAND_MS = 20_000; // longer than any answer takes, also that of a script which waits in the page

const FLAGS = [
  "--headless=new",
  "--remote-debugging-port=0",
  "--no-first-run",
  "--no-default-browser-check",
  "--disable-background-networking",
  "--disable-component-update",
  "--disable-default-apps",
  "--disable-extensions",
  "--disable-gpu",
  "--disable-sync",
  "--password-store=basic",
  // Without a screen Chrome sees no mouse either. This is one: a fine pointer that can hover.
  // A page opened with `touch` has a finger instead.
  "--blink-settings=primaryPointerType=4,availablePointerTypes=4,primaryHoverType=2,availableHoverTypes=2",
  "about:blank",
];

// Windows' codes of the keys, by which Chrome knows them.
const KEYS = { Tab: 9, Enter: 13, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40 };

// While a page is being replaced there is nothing to ask; the question is put again.
const BETWEEN_PAGES = /context was destroyed|Cannot find (default execution )?context|navigated or closed/;

/** The page lacks what was asked for. Everything else that is thrown here is the fault of the tests' own tools. */
export class Missing extends Error {}

export async function launch() {
  const folder = await mkdtemp(join(tmpdir(), "aiportal-chrome-"));
  // A home of its own as well: the reader's settings and certificates are neither read nor written.
  const env = { ...process.env, HOME: folder, XDG_CONFIG_HOME: folder, XDG_CACHE_HOME: folder };
  const chrome = spawn("google-chrome", [`--user-data-dir=${folder}`, ...FLAGS], {
    env,
    stdio: ["ignore", "ignore", "pipe"],
  });
  const ended = new Promise((resolve) => {
    chrome.once("exit", resolve);
    chrome.once("error", resolve);
  });
  try {
    return new Browser(await connect(await address(chrome, ended)), chrome, ended, folder);
  } catch (error) {
    await end(chrome, ended, folder);
    throw error;
  }
}

/** Chrome says on its error output where it listens. */
function address(chrome, ended) {
  return new Promise((resolve, reject) => {
    let said = "";
    const late = setTimeout(() => reject(new Error(`Chrome did not start in ${START_MS} ms: ${said}`)), START_MS);
    ended.then(() => {
      clearTimeout(late);
      reject(new Error(`Chrome ended at its start: ${said}`));
    });
    const read = (text) => {
      said += text;
      const found = /DevTools listening on (ws:\S+)/.exec(said);
      if (!found) return;
      clearTimeout(late);
      chrome.stderr.off("data", read);
      chrome.stderr.resume(); // read on and thrown away, or a full pipe would stop Chrome
      resolve(found[1]);
    };
    chrome.stderr.setEncoding("utf8").on("data", read);
  });
}

async function end(chrome, ended, folder) {
  const killer = setTimeout(() => chrome.kill("SIGKILL"), END_MS);
  await ended;
  clearTimeout(killer);
  await rm(folder, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
}

async function connect(url) {
  const socket = new WebSocket(url);
  await new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, { once: true });
    socket.addEventListener("error", () => reject(new Error("Chrome does not answer")), { once: true });
  });
  return new Connection(socket);
}

/** Commands and their answers by number, events by the session of their page. */
class Connection {
  #socket;
  #last = 0;
  #waiting = new Map();
  #listeners = new Map();

  constructor(socket) {
    this.#socket = socket;
    socket.addEventListener("message", ({ data }) => this.#receive(JSON.parse(data)));
    socket.addEventListener("close", () => {
      for (const { reject } of this.#waiting.values()) reject(new Error("Chrome is gone"));
      this.#waiting.clear();
    });
  }

  send(method, params = {}, sessionId = undefined) {
    const id = ++this.#last;
    let late;
    const answer = new Promise((resolve, reject) => {
      if (this.#socket.readyState !== WebSocket.OPEN) return reject(new Error("Chrome is gone"));
      this.#waiting.set(id, { resolve, reject, method });
      this.#socket.send(JSON.stringify({ id, method, params, sessionId }));
      late = setTimeout(() => {
        this.#waiting.delete(id);
        reject(new Error(`${method}: no answer in ${COMMAND_MS} ms`));
      }, COMMAND_MS);
    });
    return answer.finally(() => clearTimeout(late));
  }

  listen(sessionId, listener) {
    this.#listeners.set(sessionId, listener);
  }

  forget(sessionId) {
    this.#listeners.delete(sessionId);
  }

  #receive(message) {
    if (message.id === undefined) {
      this.#listeners.get(message.sessionId)?.(message.method, message.params);
      return;
    }
    const asked = this.#waiting.get(message.id);
    if (!asked) return; // it came too late
    this.#waiting.delete(message.id);
    if (message.error) asked.reject(new Error(`${asked.method}: ${message.error.message}`));
    else asked.resolve(message.result);
  }
}

class Browser {
  #connection;
  #chrome;
  #ended;
  #folder;
  #contexts = new Map(); // the pages of each open context, by its id

  constructor(connection, chrome, ended, folder) {
    this.#connection = connection;
    this.#chrome = chrome;
    this.#ended = ended;
    this.#folder = folder;
  }

  /** A page in a new context. For what must be set up before the first address: open "about:blank", then `go`. */
  async open(url, options = {}) {
    const { browserContextId } = await this.#connection.send("Target.createBrowserContext");
    this.#contexts.set(browserContextId, []);
    return this.openIn(browserContextId, url, options);
  }

  async openIn(browserContextId, url, options) {
    // A window for each: a tab behind another one is hidden, and gets no animation frames.
    const { targetId } = await this.#connection.send("Target.createTarget", {
      url: "about:blank",
      browserContextId,
      newWindow: true,
    });
    const { sessionId } = await this.#connection.send("Target.attachToTarget", { targetId, flatten: true });
    const page = new Page(this, this.#connection, sessionId, browserContextId);
    this.#contexts.get(browserContextId).push(page);
    await page.start(options);
    if (url !== "about:blank") await page.go(url);
    return page;
  }

  pages() {
    return [...this.#contexts.values()].flat();
  }

  async closeContexts() {
    for (const [browserContextId, pages] of this.#contexts) {
      this.#contexts.delete(browserContextId);
      for (const page of pages) page.end();
      await this.#connection.send("Target.disposeBrowserContext", { browserContextId });
    }
  }

  async close() {
    this.#connection.send("Browser.close").catch(() => {}); // it may be gone already
    await end(this.#chrome, this.#ended, this.#folder);
  }
}

class Page {
  #browser;
  #connection;
  #sessionId;
  #context;
  #screen;
  #requests = [];
  #running = new Map(); // the requests under way, by Chrome's number
  #lastTraffic = 0;
  #messages = [];
  #rules = [];
  #timers = new Set();
  #expected = new Map(); // events waited for, by name

  constructor(browser, connection, sessionId, context) {
    this.#browser = browser;
    this.#connection = connection;
    this.#sessionId = sessionId;
    this.#context = context;
    connection.listen(sessionId, (method, params) => this.#happened(method, params));
  }

  async start({ width = 1440, height = 900, scale = 1, touch = false, calm = false, script = true, slowdown = 1 }) {
    this.#screen = { width, height, deviceScaleFactor: scale, mobile: touch };
    await Promise.all([
      this.#send("Page.enable"),
      this.#send("Runtime.enable"),
      this.#send("Network.enable"),
      this.#send("Log.enable"),
      this.#send("Emulation.setDeviceMetricsOverride", this.#screen),
      this.#send("Emulation.setTouchEmulationEnabled", { enabled: touch, maxTouchPoints: 1 }),
      this.#send("Emulation.setFocusEmulationEnabled", { enabled: true }),
      this.#send("Emulation.setEmulatedMedia", {
        features: [{ name: "prefers-reduced-motion", value: calm ? "reduce" : "no-preference" }],
      }),
      this.#send("Emulation.setScriptExecutionDisabled", { value: !script }),
      this.#send("Emulation.setCPUThrottlingRate", { rate: slowdown }),
    ]);
  }

  end() {
    this.#timers.forEach(clearTimeout);
    this.#connection.forget(this.#sessionId);
  }

  /** Another page with the same cookies. */
  second(url, options = {}) {
    return this.#browser.openIn(this.#context, url, options);
  }

  #send(method, params) {
    return this.#connection.send(method, params, this.#sessionId);
  }

  // Going somewhere

  async go(url) {
    const loaded = this.#next("Page.loadEventFired");
    const { errorText } = await this.#send("Page.navigate", { url });
    if (errorText) throw new Error(`${url}: ${errorText}`);
    await loaded;
  }

  async reload() {
    const loaded = this.#next("Page.loadEventFired");
    await this.#send("Page.reload");
    await loaded;
  }

  back() {
    return this.#step(-1);
  }

  forward() {
    return this.#step(1);
  }

  /** As the browser's own buttons do it. */
  async #step(by) {
    const { currentIndex, entries } = await this.#send("Page.getNavigationHistory");
    const entry = entries[currentIndex + by];
    if (!entry) throw new Missing(`no page ${by < 0 ? "before" : "after"} ${entries[currentIndex].url}`);
    const shown = this.#next("Page.frameNavigated");
    await this.#send("Page.navigateToHistoryEntry", { entryId: entry.id });
    await shown;
    await this.until(() => document.readyState === "complete", "the page of the history", LOAD_MS);
  }

  #next(event) {
    return new Promise((resolve, reject) => {
      const late = setTimeout(() => reject(new Error(`no ${event} in ${LOAD_MS} ms`)), LOAD_MS);
      this.#timers.add(late);
      this.#expected.set(event, () => {
        clearTimeout(late);
        this.#timers.delete(late);
        resolve();
      });
    });
  }

  /** A script that runs ahead of the page's own, on every page from the next one on. */
  before(script) {
    return this.#send("Page.addScriptToEvaluateOnNewDocument", { source: asCall(script, []) });
  }

  // Asking the page

  /** What `script`, a function or an expression, gives in the page; arguments and result travel as JSON. */
  async evaluate(script, ...args) {
    const { result, exceptionDetails: failed } = await this.#send("Runtime.evaluate", {
      expression: asCall(script, args),
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (failed) throw new Error(`in the page: ${failed.exception?.description ?? failed.text}`);
    return result.value;
  }

  /** The first true value `script` gives. `what` names it, for the message when there is none in time. */
  async until(script, what, limit = WAIT_MS, ...args) {
    const last = performance.now() + limit;
    for (;;) {
      try {
        const found = await this.evaluate(script, ...args);
        if (found) return found;
      } catch (error) {
        if (!BETWEEN_PAGES.test(error.message)) throw error;
      }
      if (performance.now() > last) throw new Missing(`waited ${limit} ms for ${what}`);
      await pause(POLL_MS);
    }
  }

  /** Until nothing has been on its way for a moment. */
  async quiet(limit = LOAD_MS) {
    const last = performance.now() + limit;
    while (this.#running.size > 0 || performance.now() - this.#lastTraffic < QUIET_MS) {
      if (performance.now() > last) throw new Missing(`requests still under way after ${limit} ms`);
      await pause(POLL_MS);
    }
  }

  /** What a screen reader is told of: the role and the name of everything in the accessibility tree. */
  async spoken() {
    const { nodes } = await this.#send("Accessibility.getFullAXTree");
    return nodes
      .filter(({ ignored }) => !ignored)
      .map(({ role, name }) => ({ role: role?.value ?? null, name: name?.value ?? "" }));
  }

  /** Until a request whose address holds `part` has its answer, or has failed. */
  async asked(part, limit = WAIT_MS) {
    const last = performance.now() + limit;
    const over = ({ url, status, refused }) => url.includes(part) && (status !== null || refused !== null);
    while (!this.#requests.some(over)) {
      if (performance.now() > last) throw new Missing(`waited ${limit} ms for the answer to a request for ${part}`);
      await pause(POLL_MS);
    }
  }

  /** Where the first match of `selector` stands on the screen, scrolled to the middle when `show` is set. */
  async box(selector, show = false) {
    const box = await this.evaluate(
      (wanted, scroll) => {
        const element = document.querySelector(wanted);
        if (!element) return null;
        if (scroll) element.scrollIntoView({ block: "center", behavior: "instant" });
        const { left, top, width, height } = element.getBoundingClientRect();
        return { left, top, width, height, x: left + width / 2, y: top + height / 2 };
      },
      selector,
      show,
    );
    if (!box) throw new Missing(`there is no ${selector}`);
    return box;
  }

  // A reader's hands. A place is a selector, or a point {x, y} on the screen.

  #point(place) {
    return typeof place === "string" ? this.box(place, true) : place;
  }

  async move(place) {
    const { x, y } = await this.#point(place);
    await this.#send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
  }

  async click(place) {
    const { x, y } = await this.#point(place);
    const button = { x, y, button: "left", clickCount: 1 };
    await this.#send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
    await this.#send("Input.dispatchMouseEvent", { type: "mousePressed", ...button });
    await this.#send("Input.dispatchMouseEvent", { type: "mouseReleased", ...button });
  }

  async tap(place) {
    await this.drag(await this.#point(place), null);
  }

  /** One finger from a point to another; with `to` null it only touches. */
  async drag(from, to, steps = 12) {
    const touch = (type, points) => this.#send("Input.dispatchTouchEvent", { type, touchPoints: points });
    await touch("touchStart", [{ x: from.x, y: from.y }]);
    for (let step = 1; to && step <= steps; step++) {
      const part = step / steps;
      await touch("touchMove", [{ x: from.x + (to.x - from.x) * part, y: from.y + (to.y - from.y) * part }]);
    }
    await touch("touchEnd", []);
  }

  async key(name, { shift = false } = {}) {
    const code = KEYS[name];
    const key = { key: name, code: name, windowsVirtualKeyCode: code, modifiers: shift ? 8 : 0 };
    // Only with its character does Enter press a button.
    const text = name === "Enter" ? { text: "\r" } : {};
    await this.#send("Input.dispatchKeyEvent", { type: text.text ? "keyDown" : "rawKeyDown", ...key, ...text });
    await this.#send("Input.dispatchKeyEvent", { type: "keyUp", ...key });
  }

  /** Any of `width`, `height` and `scale`; the rest stays. */
  async resize({ scale, ...sides }) {
    Object.assign(this.#screen, sides, scale ? { deviceScaleFactor: scale } : {});
    await this.#send("Emulation.setDeviceMetricsOverride", this.#screen);
  }

  /** In front of its context's other pages, and seen again after `hide`. */
  async show() {
    await this.#send("Emulation.setFocusEmulationEnabled", { enabled: true });
    await this.#send("Page.bringToFront");
  }

  /** As when the reader goes to another tab: the page is hidden and gets no animation frames. */
  async hide() {
    await this.#send("Emulation.setFocusEmulationEnabled", { enabled: false });
    const { windowId } = await this.#send("Browser.getWindowForTarget");
    await this.#send("Browser.setWindowBounds", { windowId, bounds: { windowState: "minimized" } });
  }

  /** The cookies that the browser keeps for the page, each with its name and how it is kept. */
  async cookies() {
    const { cookies } = await this.#send("Network.getCookies");
    return cookies.map(({ name, path, httpOnly, secure, sameSite, session }) => ({
      name, path, httpOnly, secure, sameSite: sameSite ?? null, session,
    }));
  }

  async screenshot(path) {
    const { data } = await this.#send("Page.captureScreenshot", { format: "png" });
    await writeFile(path, Buffer.from(data, "base64"));
  }

  // The network. In a pattern "*" stands for anything; the newest rule that fits a request is used.

  /** The request finds no server. */
  block(pattern, { once = false, method, reason = "ConnectionFailed" } = {}) {
    return this.#rule(pattern, once, method, (requestId) =>
      this.#send("Fetch.failRequest", { requestId, errorReason: reason }),
    );
  }

  /** The request is answered here, and never reaches the server. */
  answer(pattern, status, body, { once = false, method } = {}) {
    return this.#rule(pattern, once, method, (requestId) =>
      this.#send("Fetch.fulfillRequest", {
        requestId,
        responseCode: status,
        responseHeaders: [{ name: "Content-Type", value: "text/html; charset=utf-8" }],
        body: Buffer.from(body).toString("base64"),
      }),
    );
  }

  /** The request leaves `ms` later. */
  delay(pattern, ms, { once = false, method } = {}) {
    return this.#rule(pattern, once, method, (requestId) => {
      const timer = setTimeout(() => {
        this.#timers.delete(timer);
        this.#send("Fetch.continueRequest", { requestId }).catch(() => {}); // given up by the page meanwhile
      }, ms);
      this.#timers.add(timer);
    });
  }

  async #rule(pattern, once, method, act) {
    const parts = pattern.split("*").map((part) => part.replace(/[.+?^${}()|[\]\\]/g, "\\$&"));
    this.#rules.unshift({ fits: new RegExp(`^${parts.join(".*")}$`), once, method, act });
    await this.#send("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
  }

  #paused({ requestId, request }) {
    const fitting = ({ fits, method = request.method }) => fits.test(request.url) && method === request.method;
    const rule = this.#rules.find(fitting);
    if (rule?.once) this.#rules.splice(this.#rules.indexOf(rule), 1);
    const acted = rule ? rule.act(requestId) : this.#send("Fetch.continueRequest", { requestId });
    acted?.catch(() => {}); // given up by the page meanwhile
  }

  /** Every request since the last `clear`, each step of a redirect one: url, method, type, status, bytes as they
   *  travelled with their headers, and `refused`, the reason why there was no answer. */
  requests() {
    return this.#requests.map((request) => ({ ...request }));
  }

  /** What the console shows, of the page's own (`console`, `exception`) and the browser's (`log`). */
  messages() {
    return [...this.#messages];
  }

  clear() {
    this.#requests = [];
    this.#messages = [];
  }

  #happened(method, params) {
    HEARD[method]?.(params, this.#heard);
    if (method === "Fetch.requestPaused") this.#paused(params);
    this.#expected.get(method)?.();
    this.#expected.delete(method);
  }

  /** What the events of `HEARD` write into. */
  #heard = {
    begin: (id, request) => {
      this.#running.set(id, request);
      this.#requests.push(request);
      this.#lastTraffic = performance.now();
    },
    change: (id, values) => Object.assign(this.#running.get(id) ?? {}, values),
    finish: (id, values) => {
      Object.assign(this.#running.get(id) ?? {}, values);
      this.#running.delete(id);
      this.#lastTraffic = performance.now();
    },
    say: (kind, text) => this.#messages.push({ kind, text }),
  };
}

const HEARD = {
  "Network.requestWillBeSent": ({ requestId, request, type, redirectResponse: before }, heard) => {
    // A redirect goes on under the same number.
    if (before) heard.finish(requestId, { status: before.status, bytes: before.encodedDataLength });
    heard.begin(requestId, {
      url: request.url,
      method: request.method,
      type,
      status: null,
      bytes: 0,
      refused: null,
      at: performance.now(),
    });
  },
  "Network.responseReceived": ({ requestId, response }, heard) => heard.change(requestId, { status: response.status }),
  "Network.loadingFinished": ({ requestId, encodedDataLength }, heard) =>
    heard.finish(requestId, { bytes: encodedDataLength }),
  "Network.loadingFailed": ({ requestId, errorText, blockedReason }, heard) =>
    heard.finish(requestId, { refused: blockedReason ?? errorText }),
  "Runtime.consoleAPICalled": ({ type, args }, heard) =>
    heard.say("console", `${type}: ${args.map((arg) => arg.value ?? arg.description).join(" ")}`),
  "Runtime.exceptionThrown": ({ exceptionDetails: thrown }, heard) =>
    heard.say("exception", thrown.exception?.description ?? thrown.text),
  "Log.entryAdded": ({ entry }, heard) => heard.say("log", `${entry.level}: ${entry.text} ${entry.url ?? ""}`.trim()),
};

function asCall(script, args) {
  return typeof script === "function" ? `(${script})(${args.map((arg) => JSON.stringify(arg)).join(", ")})` : script;
}
