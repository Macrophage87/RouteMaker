// The release test's made-up rides: the real Ride screen of this checkout, on a phone-sized page, ridden from start to
// end by a made-up GPS, with every sentence, card and re-route written down and checked (README.md, beside this file).
//
//   node scripts/rides/rideTest.mjs [scenario ...] [--route answer.json ...] [--live URL] [--out DIR] [--port 5185]
//
// Nothing leaves the page by default: the server's answers are fixtures/cues/*.json or made up here. The page's clock is
// stepped, a second for each GPS fix, so nothing depends on how fast this computer is.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, join, resolve } from "node:path";
import { S_RIDE, connect, mock, newPage, sleep } from "../a11y/cdp.mjs";
import { ACCURACY_M, NOISE_M, SPEECH_CHARS_S, SPEECH_START_S, WARN_MIN_S, seeded } from "../../frontend/src/lib/cueBench.ts";
import { abbreviateStreet } from "../../frontend/src/lib/course.ts";
import { bearingOf, moved, onLine } from "../../frontend/src/lib/lineTrack.ts";
import { ARRIVE_M, GPS_WEAK_SAID, isStartUTurn, isUnnamed, lineAlong, rideModel, snap, wayWords } from "../../frontend/src/lib/navigate.ts";
import { setsOffBack, withUTurn } from "../../frontend/src/lib/replanning.ts";
import { walkModel } from "../../frontend/src/lib/walkCues.ts";

const REPO = resolve(import.meta.dirname, "../..");
/** 12 mph, and a walk's 3 mph (our defaults, unmeasured). */
const RIDE_MS = 12 * 0.44704;
const WALK_MS = 1.4;
/** Rides at once, each on its own page and clock. */
const AT_ONCE = 3;

// ---- The scenarios ----
// `does`, in order along the line: { atM, straight: n } rides straight on at a turn and past the first n - 1 re-routes;
// { atM, stand: s, roughM } stands s seconds, its fixes roughM metres rough from the 11th second; { atM, toM, roughM }
// rides on with rough fixes. `known`: a check that fails, in these words, for a bug of the app's still open, and why.

const ARRIVAL = "arrival said once, at the end";
const fixture = (name) => JSON.parse(readFileSync(`${REPO}/fixtures/cues/${name}.json`, "utf8")).route;
/** A made-up route from `from`, setting off on `bearing`: [turn or null, street, metres] each. */
function made(from, bearing, legs, more = {}) {
  const coordinates = [from], description = [];
  let m = 0;
  for (const [movement, street, metres] of legs) {
    bearing += { left: -90, right: 90, uturn: 180 }[movement] ?? 0;
    for (let d = 20; d <= metres; d += 20) coordinates.push(moved(coordinates.at(-1), bearing, 20));
    description.push({ kind: "stretch", from_m: m, to_m: m + metres, street, tier: 1, facility: "none", text: `${street}.`, severity: null, turn: movement ? { movement, onto: street, control: null, severity: null } : null });
    m += metres;
  }
  return { preset: "default", geometry: { type: "LineString", coordinates }, distance_m: m, duration_s: m / 5, description, leg_ends: [coordinates.length - 1], ...more };
}
const MALL = [-77.0353, 38.8895];
const walkOf = (from, bearing) => {
  const a = moved(from, bearing, 60), b = moved(a, bearing + 90, 50), c = moved(b, bearing, 40);
  const turn = (movement, street, point) => ({ movement, street, point, control: null, busy: null, slip: null });
  return { geometry: { type: "LineString", coordinates: [from, a, b, c] }, distance_m: 150, duration_s: 110, to: "your destination", turns: [turn("right", null, a), turn("left", "Garden Path", b)] };
};
const SCENARIOS = {
  "wrong-turn": () => ({ route: fixture("kenyon-warder"), does: [{ atM: 561, straight: 2 }] }),
  "red-light": () => ({ route: fixture("kenyon-warder"), does: [{ atM: 520, stand: 90, roughM: 60 }] }),
  stop: () => ({ route: fixture("capitol-hill-stop"), does: [{ atM: 1050, stand: 60 }] }),
  "stop-passed": () => ({ route: fixture("capitol-hill-stop"), does: [] }),
  "quick-turns": () => ({ route: fixture("takoma-mbt-jog"), does: [] }),
  "weak-gps": () => ({ route: fixture("downtown-grid"), does: [{ atM: 610, toM: 740, roughM: 80 }] }),
  "doubles-back": () => ({
    // Out on one street, round a block, back over the same street and across its own line.
    route: made(MALL, 0, [[null, "Stem Street", 300], ["right", "East Street", 160], ["left", "North Street", 160], ["left", "West Street", 160], ["left", "Stem Street", 460], ["uturn", "Stem Street", 200], ["left", "Last Street", 160]]),
    does: [],
  }),
  "final-walk": () => {
    const route = made(MALL, 0, [[null, "First Street", 300], ["right", "Second Street", 240]]);
    return { route: { ...route, walk_in: { start: null, end: walkOf(route.geometry.coordinates.at(-1), 90) } }, does: [] };
  },
};
/** A route file: a plain /api/route answer, or one kept under `route` or `j`, with the request's points if it has them. */
function fromFile(path) {
  const kept = JSON.parse(readFileSync(path, "utf8"));
  const asked = typeof kept.req === "string" ? JSON.parse(kept.req) : kept.req;
  return { route: kept.route ?? kept.j ?? kept, points: kept.points ?? asked?.points, does: [] };
}

/** Its points: each leg's end on the line, after the start. */
const pointsOf = (route) => {
  const line = route.geometry.coordinates;
  return [line[0], ...(route.leg_ends?.length ? route.leg_ends.map((i) => line[Math.min(i, line.length - 1)]) : [line.at(-1)])];
};

/** The made-up server's re-route: straight back from `here` to the line at `backM`, then on as planned. */
function reroute(route, model, here, backM) {
  const scale = model.lengthM / route.distance_m;
  const line = model.coordinates.filter((_, i) => model.along[i] > backM + 1);
  const joint = onLine(model, backM).point;
  const coordinates = [here, joint, ...line];
  const back = lineAlong([here, joint])[1];
  const lengthM = lineAlong(coordinates).at(-1);
  const flip = { left: "right", right: "left", bear_left: "bear_right", bear_right: "bear_left" };
  const was = route.description.findLast((e) => e.kind === "stretch" && e.from_m * scale < backM - 1);
  const rest = route.description.filter((e) => e.to_m * scale > backM + 1).map((e, i) => {
    const from_m = Math.max(0, e.from_m * scale - backM) + back;
    return { ...e, from_m, to_m: e.to_m * scale - backM + back, turn: i === 0 && e.turn ? { ...e.turn, movement: flip[e.turn.movement] ?? e.turn.movement } : e.turn };
  });
  return { ...route, geometry: { type: "LineString", coordinates }, distance_m: lengthM, duration_s: lengthM / 5, time_marks: null, stress_spans: [], leg_ends: [coordinates.length - 1], description: [{ ...was, from_m: 0, to_m: back, turn: null, crossings: null }, ...rest] };
}

// ---- The rider ----

class Rider {
  constructor(model, does, walk) {
    this.lines = [{ model, fromFix: 0 }];
    this.does = [...does];
    this.walk = walk;
    this.m = 0;
    this.off = null;
    this.standing = 0;
    this.departures = 0;
    this.ends = 0;
    this.rand = seeded(7);
  }
  get line() { return this.lines.at(-1); }
  /** A re-route's line: ridden from here, or ridden past where the scenario ignores it. */
  follow(model, fix) {
    // As Ride does: a new line that sets off behind the rider begins with a U-turn.
    if (setsOffBack(model.coordinates, this.heading)) model = withUTurn(model);
    this.lines.push({ model, fromFix: fix });
    if (this.off && (this.off.left -= 1) > 0) { [this.m, this.line.ignored] = [0, true]; this.departures += 1; return; }
    this.m = snap(model, this.at)?.alongM ?? 0;
    this.off = null;
  }
  /** The next second's fix; null once the ride is over. */
  next(fix) {
    const { model } = this.line;
    const speed = this.line.walk ? WALK_MS : RIDE_MS;
    const doing = this.does[0];
    let acc = ACCURACY_M, still = false, what = "";
    if (this.off) {
      this.off.pastM += speed;
      if (this.off.pastM > 1500) return null;
      what = "off the line";
    } else if (doing?.stand && this.m >= doing.atM) {
      this.standing += 1;
      still = true;
      what = "standing";
      if (doing.roughM && this.standing > 10) acc = doing.roughM;
      if (this.standing >= doing.stand) this.does.shift();
    } else if (doing?.straight && this.m + speed >= doing.atM) {
      const at = onLine(model, doing.atM).point;
      this.off = { at, bearing: bearingOf(onLine(model, Math.max(0, doing.atM - 20)).point, at), pastM: this.m + speed - doing.atM, left: doing.straight };
      this.m = doing.atM;
      this.departures += 1;
      this.does.shift();
      what = "rides straight on";
    } else if (this.m >= model.lengthM) {
      still = true;
      what = "at the end";
      if ((this.ends += 1) > 8) {
        if (!this.walk) return null;
        this.lines.push({ model: this.walk, fromFix: fix, walk: true });
        [this.m, this.ends, this.walk] = [0, 0, null];
      }
    } else this.m = Math.min(model.lengthM, this.m + speed);
    if (doing?.toM && this.m >= doing.atM) {
      acc = doing.roughM;
      what = "rough fixes";
      if (this.m >= doing.toM) this.does.shift();
    }
    const placed = this.off ? { point: moved(this.off.at, this.off.bearing, this.off.pastM), headingDeg: this.off.bearing } : onLine(this.line.model, this.m);
    this.at = placed.point;
    this.heading = still ? null : placed.headingDeg;
    // The noise is across the line; a rough fix with no speed drifts anywhere within half its circle, as at a light.
    const drift = still && acc > ACCURACY_M;
    const point = drift ? moved(placed.point, this.rand() * 360, (this.rand() * acc) / 2) : moved(placed.point, placed.headingDeg + 90, still ? 0 : (this.rand() * 2 - 1) * NOISE_M);
    return { m: this.m, line: this.lines.length - 1, what, coords: { latitude: point[1], longitude: point[0], accuracy: acc, speed: still ? (drift ? null : 0) : speed, heading: still ? null : placed.headingDeg } };
  }
}

// ---- The checks, by distance along the line and fix number ----

const MOVES = { left: /\bleft\b/i, right: /\bright\b/i, bear_left: /\bleft\b/i, bear_right: /\bright\b/i, uturn: /U-turn/i };
/** The first way a text says to turn: "right, then immediately left" is a right. */
const way1 = (text) => /\b(left|right|U-turn)\b/i.exec(text)?.[1].toLowerCase();
/** Whether `text` says this turn: its way, and its street where it has a name (`way`: the way alone is enough). */
function names(text, cue, way = false) {
  if (cue.cross || cue.across ? !/\bcross\b/i.test(text) : cue.exit ? !/\bexit\b/i.test(text) : !MOVES[cue.movement]?.test(text)) return false;
  if (way || cue.cross || cue.stay || cue.movement === "uturn" || !cue.street || isUnnamed(cue.street)) return true;
  const low = text.toLowerCase();
  return [cue.street, wayWords(cue.street), abbreviateStreet(cue.street)].some((name) => low.includes(name.toLowerCase()));
}

function judge({ rows, said, asked, rider, errors, writes, does }) {
  const found = [];
  const fail = (check, fix, words) => found.push({ check, fix, m: Math.round(rows[fix]?.m ?? 0), words });
  // Said, but for a sentence cut off in its first second (cueBench.ts rules).
  const says = said.filter((s, i) => s.what === "say" && s.text.trim() && !(said[i + 1]?.what === "cut" && said[i + 1].at - s.at < 1000));
  const reached = [];
  rider.lines.forEach((line, n) => {
    const toFix = rider.lines[n + 1]?.fromFix ?? rows.length;
    const turns = line.model.cues.filter((c) => c.kind === "turn" && c.movement);
    turns.forEach((cue, i) => {
      if (line.ignored) return;
      const at = rows.findIndex((r, fix) => fix >= line.fromFix && fix <= toFix && r.line === n && r.m >= cue.atM);
      if (at < 0) return;
      reached.push({ cue, at, n });
      const twin = turns.slice(0, i).findLast((c) => c.movement === cue.movement && c.street === cue.street && !cue.joined);
      const since = twin ? rows.findIndex((r) => r.line === n && r.m >= twin.atM) : Math.max(0, line.fromFix - 1);
      // A re-route's U-turn is where the new line starts, so it is said as the line comes.
      const by = isStartUTurn(cue) ? at + 2 : at;
      const before = says.filter((s) => s.fix >= since && s.fix < by && names(s.text, cue));
      if (!before.length) return fail("said before it is reached", at, `${cue.text} was not said`);
      const prev = turns[i - 1];
      const room = (cue.atM - (prev?.atM ?? 0)) / RIDE_MS;
      const lead = at - before[0].fix;
      if (!cue.joined && !line.walk && lead < WARN_MIN_S && room >= WARN_MIN_S + 2) fail("said before it is reached", at, `${cue.text} was first said ${lead} s before it`);
    });
  });
  says.forEach((s, i) => {
    const { line: n, m } = rows[s.fix] ?? {};
    if (n === undefined || !/^In \d|\bnow\b/.test(s.text) || !way1(s.text)) return;
    const turnsOf = (line, from) => line?.model.cues.filter((c) => c.kind === "turn" && c.movement && c.atM > from) ?? [];
    // At the end of the ride, the walk's turns too.
    const ahead = [...turnsOf(rider.lines[n], m - 15), ...(rows[s.fix].what === "at the end" ? turnsOf(rider.lines[n + 1], 0) : [])];
    const same = ahead.filter((c) => way1(c.text) === way1(s.text));
    const cue = same.find((c) => names(s.text, c)) ?? same.find((c) => names(s.text, c, true));
    if (!cue) return fail("card and voice name the same turn", s.fix, `"${s.text}" names no turn ahead`);
    // The card may stay on a turn already said "now" while the voice goes on to the next; and it may show no turn (a road crossed first).
    const now = says.slice(0, i).findLast((p) => /\bnow\b/.test(p.text));
    const shows = (card, c) => way1(card) === way1(c.text) && names(card, c);
    // Weak GPS: the card holds its place while the voice reckons on, so its turn may be a little behind.
    const held = /^About here/.test(s.text) ? turnsOf(rider.lines[n], m - 100) : ahead;
    const fits = (card) => !way1(card) || shows(card, cue) || (now && s.fix - now.fix < 15 && held.some((c) => c.atM < cue.atM && shows(card, c) && way1(now.text) === way1(c.text)));
    if (![s.full, rows[s.fix].full].some(fits)) fail("card and voice name the same turn", s.fix, `"${s.text}" while the card shows "${rows[s.fix].card}"`);
  });
  rows.forEach((r, fix) => r.marker && !rows[fix - 1]?.marker && fail("the rider is in view", fix, `the marker is ${r.marker}`));
  if (asked.length !== rider.departures) fail("one re-route for each departure", asked.at(-1) ?? rows.length - 1, `${asked.length} re-routes for ${rider.departures} departures`);
  // Each line's own end, the ride's and then the walk's: within ARRIVE_M of it and a fix or two.
  const arrived = says.filter((s) => /^You have arrived|^The ride ends here/.test(s.text));
  const ends = rider.lines.at(-1).walk ? [rider.lines.length - 2, rider.lines.length - 1] : [rider.lines.length - 1];
  const early = arrived.some((s, i) => rows[s.fix].line !== ends[i] || rows[s.fix].m < rider.lines[ends[i]].model.lengthM - ARRIVE_M - 10);
  if (arrived.length !== ends.length || early) fail(ARRIVAL, arrived.at(-1)?.fix ?? rows.length - 1, arrived.length ? arrived.map((s) => `"${s.text}" ${Math.round(rider.lines[rows[s.fix].line].model.lengthM - rows[s.fix].m)} m before the end`).join(", ") : "never said");
  const weak = does.some((d) => d.stand) ? rows.findIndex((r) => r.notes.includes(GPS_WEAK_SAID)) : -1;
  if (weak >= 0) fail("no weak GPS at a light", weak, GPS_WEAK_SAID);
  for (const e of errors) fail("no page errors", e.fix, e.text.split("\n")[0]);
  for (const w of writes) fail("no write request", w.fix, w.text);
  return { found, reached };
}

// ---- In the page ----

// Put in the page before the app's own code: a clock the test steps, a made-up GPS, and a voice that is
// written down. The clock is the real one until ride() is called; from then on time passes only in __ride.run(ms), so
// Date, performance.now, every timer and every frame of the app agree, and a ride takes as long as the work it makes.
// CSS transitions, workers and the network stay in real time: run() waits for a request under way to be answered.
function inPage(startS, charsS) {
  const RealDate = Date, realNow = performance.now.bind(performance), realTimeout = window.setTimeout.bind(window), realFetch = window.fetch.bind(window);
  const t0 = RealDate.now() - realNow();
  let now = 0; // ms on performance.now's scale
  let stepped = false;
  const clock = () => (stepped ? now : realNow());
  window.Date = class extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(t0 + clock()); }
    static now() { return Math.round(t0 + clock()); }
  };
  performance.now = clock;

  const timers = new Map();
  let ids = 1_000_000;
  const add = (fn, ms, every, args) => { const id = (ids += 1); timers.set(id, { at: clock() + Math.max(every === null ? 0 : 1, Number(ms) || 0), fn, every, args }); return id; };
  const drop = (id) => void timers.delete(id);
  window.setTimeout = (fn, ms, ...args) => add(fn, ms, null, args);
  window.setInterval = (fn, ms, ...args) => add(fn, ms, Math.max(1, Number(ms) || 0), args);
  window.clearTimeout = window.clearInterval = window.cancelAnimationFrame = drop;
  // Two frames a second once stepped: enough for the map to follow, and most of a ride's time is drawing it.
  window.requestAnimationFrame = (fn) => add(() => fn(clock()), stepped ? 500 : 16, null, []);
  const fire = (id, timer) => {
    if (timer.every === null) timers.delete(id); else timer.at += timer.every;
    try { if (typeof timer.fn === "function") timer.fn(...timer.args); } catch (error) { window.reportError(error); }
  };
  const due = (to) => {
    let next = null;
    for (const [id, timer] of timers) if (timer.at <= to && (!next || timer.at < next[1].at)) next = [id, timer];
    return next;
  };
  const pump = () => {
    if (stepped) return;
    for (let n = 0, next = due(clock()); next && n < 500; n += 1, next = due(clock())) fire(...next);
    realTimeout(pump, 4);
  };
  realTimeout(pump, 0);

  // A turn of the real event loop, for promises, React and the workers' answers.
  const channel = new MessageChannel();
  const turns = [];
  channel.port1.onmessage = () => turns.shift()?.();
  const breathe = () => new Promise((go) => { turns.push(go); channel.port2.postMessage(0); });

  let asking = 0;
  const asked = [];
  let planned = 0;
  // A plan takes at least this long on the ride's clock (our default, unmeasured), or as long as a real server took.
  const PLAN_MS = 2000;
  window.fetch = async (input, init) => {
    const path = new URL(input instanceof Request ? input.url : String(input), location.href).pathname;
    if (!stepped || !path.startsWith("/api/")) return realFetch(input, init);
    const plan = path === "/api/route";
    const signal = init?.signal ?? (input instanceof Request ? input.signal : null);
    if (plan) asked.push(ride.fix);
    asking += 1;
    const from = realNow();
    let answer;
    try {
      const got = await realFetch(input, init);
      const body = [204, 205, 304].includes(got.status) ? null : await got.arrayBuffer();
      answer = new Response(body, { status: got.status, headers: got.headers });
    } finally {
      asking -= 1;
    }
    if (plan) await new Promise((go) => window.setTimeout(go, Math.max(PLAN_MS, realNow() - from)));
    if (signal?.aborted) throw new DOMException("aborted", "AbortError");
    if (plan) planned += 1;
    return answer;
  };

  const watches = new Map();
  let last = null;
  const position = () => ({ coords: { ...last, altitude: null, altitudeAccuracy: null }, timestamp: Date.now() });
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: {
    getCurrentPosition(ok) { window.setTimeout(() => last && ok(position()), 50); },
    watchPosition(ok) { const id = (ids += 1); watches.set(id, ok); window.setTimeout(() => last && watches.has(id) && ok(position()), 50); return id; },
    clearWatch(id) { watches.delete(id); },
  } });

  const said = [];
  const words = (el) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
  /** The same with each piece of text apart: a shown "Left" and the "Left, then ..." a screen reader gets are two words. */
  const apart = (el) => { const parts = []; const walk = el && document.createTreeWalker(el, NodeFilter.SHOW_TEXT); while (walk?.nextNode()) parts.push(walk.currentNode.data); return parts.join(" ").replace(/\s+/g, " ").trim(); };
  /** The card: `full` with what only a screen reader gets (whole street names), `card` as seen. */
  const card = () => {
    const el = document.querySelector(".ride .cue-card .cue-next, .ride .cue-card .cue-off, .ride .cue-card .cue-sheet") ?? document.querySelector(".ride .cue-card .cue-text");
    const lines = [...(el?.querySelectorAll("p, li") ?? [])];
    const seenIn = (line) => { const copy = line.cloneNode(true); for (const hidden of copy.querySelectorAll(".visually-hidden")) hidden.remove(); return words(copy); };
    return { card: (lines.length ? lines : el ? [el] : []).map(seenIn).filter(Boolean).join(" · "), full: apart(el) };
  };
  let speaking = null;
  const queue = [];
  const stop = (what) => { const { u, timer } = speaking; drop(timer); speaking = null; said.push({ fix: ride.fix, at: clock(), what, text: u.text }); };
  const next = () => {
    const u = queue.shift();
    if (!u || speaking) return;
    said.push({ fix: ride.fix, at: clock(), what: "say", text: u.text, ...card() });
    speaking = { u, timer: window.setTimeout(() => { stop("end"); u.onend?.(new Event("end")); next(); }, startS * 1000 + (u.text.length / charsS) * 1000) };
  };
  Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
    get speaking() { return speaking !== null; }, get pending() { return queue.length > 0; }, paused: false,
    speak(u) { queue.push(u); next(); }, cancel() { queue.length = 0; if (speaking) stop("cut"); },
    pause() {}, resume() {}, getVoices: () => [], addEventListener() {}, removeEventListener() {},
  } });
  window.SpeechSynthesisUtterance = function (text) { this.text = text; };
  Object.defineProperty(navigator, "wakeLock", { configurable: true, value: { request: async () => ({ released: false, release: async () => {}, addEventListener() {} }) } });
  try {
    sessionStorage.setItem("routemaker.tab-mode", "plan");
    localStorage.setItem("routemaker.ride", '{"output":"both","verbosity":"full","chosen":true}');
  } catch { /* about:blank */ }

  const seen = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden" ? r : null; };
  const look = () => {
    const marker = document.querySelector(".rider-marker");
    const m = marker && seen(marker);
    const x = m ? m.x + m.width / 2 : 0, y = m ? m.y + m.height / 2 : 0;
    let marks = "";
    if (!m) marks = "not shown";
    else if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) marks = `off the screen at ${Math.round(x)}, ${Math.round(y)}`;
    else for (const el of document.querySelectorAll(".ride .cue-card, .ride button, dialog[open]")) {
      const r = seen(el);
      if (r && x > r.left - 8 && x < r.right + 8 && y > r.top - 8 && y < r.bottom + 8) { marks = `under ${el.getAttribute("aria-label") || words(el).slice(0, 40)}`; break; }
    }
    return { ...card(), marker: marks, notes: [...new Set([...document.querySelectorAll(".ride [role=status], .ride [role=alert]")].map(words).filter(Boolean))].join(" | "), dialog: words(document.querySelector("dialog[open]")).slice(0, 120) };
  };

  const ride = (window.__ride = {
    fix: -1,
    said, asked,
    /** The re-routes answered. */
    get planned() { return planned; },
    /** The place, before Start ride and with every fix. */
    place(at) { last = at; },
    ride() { now = realNow(); stepped = true; },
    async run(ms) {
      const to = now + ms;
      for (;;) {
        await breathe();
        for (const from = realNow(); asking > 0 && realNow() - from < 90_000; ) await new Promise((go) => realTimeout(go, 5));
        const next = due(to);
        if (!next) break;
        now = Math.max(now, next[1].at);
        fire(...next);
      }
      now = to;
      await breathe();
    },
    async step(n, at) {
      ride.fix = n;
      last = at;
      for (const ok of [...watches.values()]) ok(position());
      await ride.run(1000);
      return look();
    },
  });
}

// ---- One ride ----

/** The posts that only ask (sim/simRide.tsx ASKS). */
const ASKS = /^\/api\/(route|route\/(cancel|neighbours|loop-shapes)|closures\/check|weather\/(check|hours)|offline\/network|bikeshare\/stations|nearest|stop-order)$/;

async function rideOne(browser, origin, live, name, { route: given, points, does }, dir) {
  // The fixtures keep only what Ride reads: the rest of an answer as the browser check has it.
  const route = given.stress_m ? given : { ...structuredClone(S_RIDE), description_overview: given.description, ...given };
  points ??= pointsOf(route);
  const page = await newPage(browser, { width: 390, height: 844, mobile: true });
  const errors = [], writes = [];
  let fix = -1, model = rideModel(route), answer = route, rider = null, plans = 0;
  const walk = route.walk_in?.end;
  rider = new Rider(model, does, walk ? walkModel({ coordinates: walk.geometry.coordinates, turns: walk.turns ?? [], to: walk.to }) : null);
  const taken = [];
  const answerTo = (body) => {
    plans += 1;
    if (plans === 1) return route;
    const here = JSON.parse(body).points[0];
    const on = rider.off ? rider.m : snap(model, here)?.alongM ?? 0;
    return reroute(answer, model, here, on);
  };
  const take = (got) => { if (fix < 0) return; answer = got; model = rideModel(got); taken.push(model); };
  page.listeners.add(async (msg) => {
    if (msg.method === "Runtime.exceptionThrown") errors.push({ fix, text: String(msg.params.exceptionDetails.exception?.description ?? msg.params.exceptionDetails.text).slice(0, 300) });
    if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") errors.push({ fix, text: `console: ${msg.params.args.map((a) => a.value ?? a.description).join(" ").slice(0, 300)}` });
    if (msg.method !== "Fetch.requestPaused") return;
    const { requestId, request, responseStatusCode } = msg.params;
    const path = new URL(request.url).pathname;
    if (responseStatusCode === undefined && path.startsWith("/api/") && !/^(GET|HEAD)$/.test(request.method) && !ASKS.test(path) && path !== "/api/usage") writes.push({ fix, text: `${request.method} ${path}` });
    if (!live) return;
    // The real server: only what asks reaches it, and the first plan is the one given.
    const send = (method, params) => page.s(method, { requestId, ...params }).catch(() => {});
    const json = (body) => send("Fetch.fulfillRequest", { responseCode: 200, responseHeaders: [{ name: "Content-Type", value: "application/json" }], body: Buffer.from(JSON.stringify(body)).toString("base64") });
    if (responseStatusCode !== undefined) {
      const { body, base64Encoded } = await page.s("Fetch.getResponseBody", { requestId });
      if (responseStatusCode === 200) take(JSON.parse(base64Encoded ? Buffer.from(body, "base64").toString() : body));
      return send("Fetch.continueRequest", {});
    }
    if (!/^(GET|HEAD)$/.test(request.method) && !ASKS.test(path)) return send("Fetch.failRequest", { errorReason: "BlockedByClient" });
    if (path === "/api/route" && (plans += 1) === 1) return json(route);
    return send("Fetch.continueRequest", {});
  });
  if (live) await page.s("Fetch.enable", { patterns: [{ urlPattern: "*/api/*" }, { urlPattern: "*/api/route", requestStage: "Response" }] });
  else {
    await mock(page, () => { const got = answerTo(page.routeBodies.at(-1)); take(got); return got; });
  }
  await page.s("Network.enable");
  await page.s("Network.setBypassServiceWorker", { bypass: true });
  await page.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await page.s("Emulation.setTimezoneOverride", { timezoneId: "America/New_York" });
  await page.s("Page.addScriptToEvaluateOnNewDocument", { source: `(${inPage})(${SPEECH_START_S}, ${SPEECH_CHARS_S});` });
  const rows = [], shots = [];
  const shot = async (why) => shots.push({ fix, why, png: (await page.png()).toString("base64") });
  try {
    const at = points.map((p) => p.map((v) => v.toFixed(5)).join(",")).join(";");
    await page.s("Page.navigate", { url: `${origin}/#p=${at}&preset=${route.preset ?? "default"}&v=2&stress=70&hills=0` });
    if (!(await page.waitFor("!!document.querySelector('.plan-map-bar .plan-bar-start')", 60_000))) throw new Error("no Start ride button");
    const first = rider.next(0);
    await page.eval(`window.__ride.place(${JSON.stringify(first.coords)}); true`);
    await sleep(1000);
    await page.eval("window.__ride.ride(); document.querySelector('.plan-map-bar .plan-bar-start').click(); window.__ride.run(100)");
    if (!(await page.waitFor("(async () => { await window.__ride.run(50); return !!document.querySelector('section.ride'); })()", 20_000))) throw new Error("the ride did not start");
    let spoken = 0;
    for (let next = first; next; next = rider.next(fix + 1)) {
      fix += 1;
      const seen = await page.eval(`window.__ride.step(${fix}, ${JSON.stringify(next.coords)})`);
      const more = await page.eval(`window.__ride.said.slice(${spoken})`);
      spoken += more.length;
      rows.push({ m: next.m, line: next.line, what: next.what, acc: next.coords.accuracy, ...seen });
      const now = more.filter((s) => s.what === "say").map((s) => s.text);
      if (fix === 0 || now.some((t) => !/^In /.test(t)) || (seen.marker && !rows[fix - 1]?.marker)) await shot(now.at(-1) ?? seen.marker);
      // Taken once the app has it: the answer waits on the ride's clock.
      const plan = await page.eval("window.__ride.planned");
      if (plan > rider.lines.filter((l) => !l.walk).length - 1 && taken[plan - 1]) rider.follow(taken[plan - 1], fix + 1);
    }
    await shot("the end");
  } catch (error) {
    errors.push({ fix, text: `the test stopped: ${error.message}` });
    await shot("stopped").catch(() => {});
  }
  const said = rows.length ? await page.eval("window.__ride.said") : [];
  const asked = rows.length ? await page.eval("window.__ride.asked") : [];
  await page.close();
  const verdict = judge({ rows, said, asked, rider, errors, writes, does });
  writeOut(dir, name, route, { rows, said, asked, rider, ...verdict });
  await sheet(browser, `${dir}/${name}.png`, shots);
  return { ...verdict, rows, turns: verdict.reached.length };
}

function writeOut(dir, name, route, { rows, said, asked, rider, found }) {
  const lines = [`${name}: ${rows.length} fixes, one a second. fix, metres along the line (re-route number), what`, ""];
  // The answer's own turns that Ride has no cue for: for a look, as some are left out on purpose.
  const { model } = rider.lines[0], scale = model.lengthM / route.distance_m;
  for (const e of route.description) if (MOVES[e.turn?.movement] && !model.cues.some((c) => c.kind === "turn" && Math.abs(c.atM - e.from_m * scale) < 30)) lines.push(`no cue for the answer's turn at ${Math.round(e.from_m * scale)} m: ${e.text}`);
  let card = "", what = "";
  for (const s of said) if (s.fix < 0 && s.what === "say" && s.text.trim()) lines.push(`before the first fix: says "${s.text}"`);
  rows.forEach((r, fix) => {
    const put = (text) => lines.push(`${String(fix).padStart(5)} ${String(Math.round(r.m)).padStart(6)} m${r.line ? ` (${rider.lines[r.line].walk ? "walk" : r.line})` : ""}  ${text}`);
    if (r.what !== what) put(`[${(what = r.what) || "rides on"}]`);
    if (asked.includes(fix)) put("[a re-route is asked for]");
    for (const s of said) if (s.fix === fix && s.what !== "end") put(s.what === "say" ? `says "${s.text}"` : `  cut off: "${s.text}"`);
    // The card's distance counts down each second: written when its words change.
    const words = r.card.replace(/\(?[\d.,]+ (ft|mi|m|km)\b\)?/g, "").replace(/\s+/g, " ");
    if (words !== card) { card = words; put(`card: ${r.card}`); }
    if (r.dialog && r.dialog !== rows[fix - 1]?.dialog) put(`dialog: ${r.dialog}`);
    for (const f of found) if (f.fix === fix) put(`FAIL ${f.check}: ${f.words}`);
  });
  writeFileSync(`${dir}/${name}.txt`, `${lines.join("\n")}\n`);
}

/** The ride's pictures on one sheet, each under its fix and what was said. */
async function sheet(browser, path, shots) {
  const page = await newPage(browser, { width: 1240, height: 900 });
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
  const html = shots.map((s) => `<figure><figcaption>${s.fix}: ${esc(s.why)}</figcaption><img src="data:image/png;base64,${s.png}"></figure>`).join("");
  const { frameTree } = await page.s("Page.getFrameTree");
  await page.s("Page.setDocumentContent", { frameId: frameTree.frame.id, html: `<style>body{margin:8px;display:grid;grid-template-columns:repeat(6,1fr);gap:8px;font:12px sans-serif}figure{margin:0}img{width:100%}figcaption{height:3em;overflow:hidden}</style>${html}` });
  await page.eval("Promise.all([...document.images].map((i) => i.decode().catch(() => {}))).then(() => true)");
  const height = await page.eval("document.documentElement.scrollHeight");
  await page.s("Emulation.setDeviceMetricsOverride", { width: 1240, height, deviceScaleFactor: 1, mobile: false });
  await page.shot(path);
  await page.close();
}

// ---- The run ----

const args = process.argv.slice(2);
const option = (flag, fallback) => { const i = args.indexOf(flag); return i < 0 ? fallback : args.splice(i, 2)[1]; };
const live = option("--live", null);
const out = resolve(option("--out", join(tmpdir(), "ride-test")));
const port = Number(option("--port", 5185));
const files = [];
for (let file = option("--route", null); file; file = option("--route", null)) files.push(file);
const unknown = args.filter((a) => !SCENARIOS[a]);
if (unknown.length) {
  console.error(`No scenario ${unknown.join(", ")}. There are: ${Object.keys(SCENARIOS).join(", ")}.`);
  process.exit(2);
}
const rides = [...(args.length || files.length ? args : Object.keys(SCENARIOS)).map((n) => [n, SCENARIOS[n]()]), ...files.map((f) => [basename(f, ".json"), fromFile(f)])];

mkdirSync(out, { recursive: true });
const work = mkdtempSync(join(tmpdir(), "ride-test-"));
const started = [];
const run = (command, params, options = {}) => { const child = spawn(command, params, { stdio: ["ignore", "ignore", "inherit"], ...options }); started.push(child); return child; };
const over = (child) => new Promise((go, no) => { child.once("error", no); child.once("exit", go); });
let status = 0;
try {
  let origin = live?.replace(/\/$/, "");
  if (!origin) {
    const vite = ["node_modules/vite/bin/vite.js"], cwd = `${REPO}/frontend`;
    if (await over(run(process.execPath, [...vite, "build", "--logLevel", "error", "--outDir", `${work}/site`], { cwd }))) throw new Error("the build failed");
    run(process.execPath, [...vite, "preview", "--host", "127.0.0.1", "--port", String(port), "--strictPort", "--outDir", `${work}/site`], { cwd });
    origin = `http://127.0.0.1:${port}`;
    for (let i = 0; i < 100 && !(await fetch(origin).then((r) => r.ok, () => false)); i += 1) await sleep(100);
  }
  run(process.env.CHROMIUM ?? "chromium", ["--headless=new", "--no-first-run", `--remote-debugging-port=${port + 1000}`, `--user-data-dir=${work}/chromium`, "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-background-timer-throttling", "about:blank"], { stdio: "ignore" }).once("error", (e) => { console.error(`${e.message}: set CHROMIUM to a Chromium or Chrome.`); process.exit(2); });
  const browser = await connect(port + 1000);
  const queue = [...rides];
  const one = async ([name, ride]) => {
    const from = Date.now();
    const { found, rows, turns } = await rideOne(browser, origin, !!live, name, ride, out);
    const { known } = ride;
    const isKnown = (f) => known?.check === f.check && known.words.test(f.words);
    const open = found.filter((f) => !isKnown(f));
    const mended = known && open.length === found.length;
    if (mended) console.log(`     ${name}: "${known.check}" passes now: take its \`known\` away.`);
    if (open.length || mended) status = 1;
    console.log(`${open.length ? "FAIL" : found.length ? "KNOWN" : "PASS"} ${name}: ${turns} turns, ${rows.length} s ridden in ${Math.round((Date.now() - from) / 1000)} s${found.map((f) => `\n     ${f.check}, fix ${f.fix} at ${f.m} m: ${f.words}${isKnown(f) ? ` (known: ${known.why})` : ""}`).join("")}`);
  };
  await Promise.all(Array.from({ length: AT_ONCE }, async () => { while (queue.length) await one(queue.shift()); }));
  browser.close();
  console.log(`Transcripts and pictures: ${out}`);
} finally {
  for (const child of started) child.kill();
  await sleep(300);
  rmSync(work, { recursive: true, force: true, maxRetries: 5 });
}
process.exit(status);
