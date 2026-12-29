// No fix underground (the owner, 2026-12-28: "the app goes by the timetable and can be up to about 6 minutes off"): the
// live next trains, read as the rider goes in, say which train is theirs, and on it, when it gets in.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { StationTimes, TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { onBoardLeg, type OnBoardState } from "./onBoard.ts";
import { onBoardStart, onBoardStep } from "./onBoardStep.ts";
import { liveStop, trainsDue, withTrains } from "./liveRide.ts";
import type { OnwardPart, OnwardState } from "./onward.ts";
import { gettingOff, onwardStart, onwardStep } from "./onwardFollow.ts";

const T0 = Date.parse("2026-12-28T17:00:00Z");
const at = (km: number): LonLat => [-77.1 + km / 86.5, 38.9];
const stops = [0, 2, 4, 6].map((km, i) => ({ name: ["Rosslyn", "Foggy Bottom", "Farragut West", "Metro Center"][i], point: at(km), after_s: i * 180 }));
const step = (over: object = {}) => ({ mode: "metro", system: "Metro", lines: ["Orange Line", "Silver Line"], towards: [{ line: "Orange Line", toward: "New Carrollton" }, { line: "Silver Line", toward: "Downtown Largo" }], toward: "New Carrollton", wait_s: 180, every_min: 6, stops, coordinates: [], ...over }) as unknown as TransitStep;
const LEG = { ...onBoardLeg(step())!, waitS: 420, enterS: 240 };
type Row = [line: string, toward: string, minutes: number[]];
const times = (rows: Row[], atS: number) => ({ service_day: "", source: "scheduled", lines: [], live: { station: "", trains: rows.map(([line, toward, minutes]) => ({ line, toward, minutes, when: "" })), elevators: [], alerts: [], credit: "", as_of: new Date(T0 + atS * 1000).toISOString() } }) as unknown as StationTimes;
const RUN = 540;

/** `readings`: what is read at the boarding stop and at the stop to get off, by the second. What is said, and when. */
function noGps(readings: { at: number; stop: "board" | "off"; rows: Row[] }[], leg = LEG, untilS = 1800, from: OnBoardState = onBoardStart(T0)) {
  let state = from;
  const said: [number, string][] = [];
  for (let t = 0; t <= untilS; t += 1) {
    for (const r of readings) if (r.at === t) state = withTrains(leg, state, r.stop, trainsDue(leg, times(r.rows, t), T0 + t * 1000) ?? [], T0 + t * 1000);
    const out = onBoardStep(leg, state, T0 + t * 1000);
    state = out.state;
    for (const text of out.said) said.push([t, text]);
  }
  return { said: said.filter(([, text]) => /should be/.test(text)), state };
}

test("with no live trains the timetable says it, and that it does", () => {
  const { said } = noGps([]);
  assert.deepEqual(said, [
    [420 + 360 + 20, "Next stop should be Metro Center, by the timetable. Get off there."],
    [420 + RUN, "Metro Center should be about now, by the timetable. Get off there."],
  ]);
});

test("read once on the street, then no signal: the first train once they can be on the platform, not one before it, the other way or another line", () => {
  // 1 min: gone before they are down. 3 min (180 s): theirs. The timetable has them leave at 420 s.
  const { said, state } = noGps([{ at: 0, stop: "board", rows: [["Orange Line", "New Carrollton", [1, 9]], ["Silver Line", "Downtown Largo", [3, 15]], ["Orange Line", "Vienna", [2]], ["Blue Line", "Franconia-Springfield", [2]]] }]);
  assert.deepEqual(said, [
    [180 + 20 + 360 + 20, "Next stop should be Metro Center. Get off there."],
    [180 + 20 + RUN, "Metro Center should be about now. Get off there."],
  ]);
  assert.equal(state.live, "Silver Line");
});

test("a train that came between two readings is kept: the rider may be on it", () => {
  const { said } = noGps([{ at: 60, stop: "board", rows: [["Orange Line", "New Carrollton", [2, 8]]] }, { at: 200, stop: "board", rows: [["Orange Line", "New Carrollton", [6, 12]]] }]);
  assert.equal(said.at(-1)![0], 180 + 20 + RUN);
});

test("held in the tunnel: its predicted time at the stop to get off is followed, never the next train's", () => {
  const late = (t: number, min: number) => ({ at: t, stop: "off" as const, rows: [["Orange Line", "New Carrollton", [min, min + 6]], ["Silver Line", "Downtown Largo", [min + 1]]] as Row[] });
  // Leaves at 200 s, due at 740 s; held 4 min, seen a little at each reading.
  const { said } = noGps([{ at: 0, stop: "board", rows: [["Orange Line", "New Carrollton", [3, 9]]] }, late(400, 7), late(460, 8), late(520, 8), late(580, 7)]);
  assert.deepEqual(said.map(([t]) => t), [1000 - 180 + 20, 1000]);
  // One 5 min off is another train: the ride goes by its own running.
  const other = noGps([{ at: 0, stop: "board", rows: [["Orange Line", "New Carrollton", [3, 9]]] }, late(400, 11)]);
  assert.equal(other.said.at(-1)![0], 740);
});

test("a fix still on the platform puts the train after it in place of the one thought taken", () => {
  let state = withTrains(LEG, onBoardStart(T0), "board", [{ line: "Orange Line", at: T0 + 180_000 }, { line: "Orange Line", at: T0 + 540_000 }], T0);
  const fix = (t: number) => ({ point: at(0), accuracyM: 60, speedMs: null, headingDeg: null, at: T0 + t * 1000 });
  for (let t = 0; t <= 1200; t += 1) state = onBoardStep(LEG, state, T0 + t * 1000, t === 400 || t === 430 ? fix(t) : null).state;
  assert.equal((state.boardedAt! - T0) / 1000, 560);
});

test("after a train itself only followed by the timetable, no live train is picked: when they got to the platform is a guess", () => {
  const { said } = noGps([{ at: 0, stop: "board", rows: [["Orange Line", "New Carrollton", [3, 9]]] }], LEG, 1800, { ...onBoardStart(T0), unsure: true });
  assert.match(said.at(-1)![1], /by the timetable/);
});

test("an old reading, one from another clock, and a bus's or commuter train's stop say nothing", () => {
  const rows: Row[] = [["Orange Line", "New Carrollton", [3]]];
  assert.equal(trainsDue(LEG, times(rows, -200), T0), null);
  assert.equal(trainsDue(LEG, times(rows, 0), T0 + 3_600_000), null);
  assert.equal(trainsDue(LEG, null, T0), null);
  const part = (mode: string) => ({ kind: "transit", leg: onBoardLeg(step({ mode })), said: "" }) as unknown as OnwardPart;
  assert.deepEqual(["metro", "light_rail", "bus", "ferry", "rail"].map((mode) => liveStop(part(mode), null, T0)), ["board", "board", null, null, null]);
});

test("the stop to get off is asked for only on board, on a train known, with no fix for a while", () => {
  const part = { kind: "transit", leg: LEG, said: "" } as unknown as OnwardPart;
  const on = (board: Partial<OnBoardState>) => liveStop(part, { index: 0, since: T0, walk: null, board: { ...onBoardStart(T0), ...board } } as OnwardState, T0 + 600_000);
  assert.equal(on({}), "board");
  assert.equal(on({ boardedAt: T0, fixAt: T0 + 590_000 }), null, "fixes come: they say it");
  assert.equal(on({ boardedAt: T0, fixAt: T0 + 400_000 }), "off");
  assert.equal(on({ boardedAt: T0, live: "Orange Line", guessed: { at: 0, left: -1, boarded: false } }), "off");
  assert.equal(on({ boardedAt: T0, guessed: { at: 0, left: -1, boarded: false } }), null, "by the timetable alone: which train is theirs is not known");
});

// Which of two trains a slow rider caught is not known without a fix: the stop is said for the first, and stays the thing
// to do on the card, said once more, till the second is in too.
const CHANGE = { ...onBoardLeg(step({ stops: [6, 8, 10].map((km, i) => ({ name: ["Metro Center", "Gallery Place", "Judiciary Square"][i], point: at(km), after_s: i * 120 })), lines: ["Red Line"], towards: [{ line: "Red Line", toward: "Glenmont" }], toward: "Glenmont" }))!, waitS: 180 };
const OFF = /^(Metro Center should be about now|If still on board, get off at Metro Center\.)/;
/** The trip through the change with trains at these seconds, fixes by the second; the card's getting-off line, and what is said of Metro Center after the train is due. */
function trip(due: number[], fixes: Record<number, LonLat> = {}, legs = [LEG, CHANGE], untilS = 2400) {
  const parts = legs.map((leg) => ({ kind: "transit", leg, said: "" })) as unknown as OnwardPart[];
  let state = onwardStart(parts, T0);
  state = { ...state, board: withTrains(LEG, state.board!, "board", due.map((s) => ({ line: "Orange Line", at: T0 + s * 1000 })), T0) };
  const said: number[] = [];
  const card: number[] = [];
  for (let t = 0; t <= untilS; t += 1) {
    const fix = fixes[t] ? { point: fixes[t], accuracyM: 20, speedMs: null, headingDeg: null, at: T0 + t * 1000 } : null;
    const out = onwardStep(parts, state, T0 + t * 1000, fix, "all" as never);
    state = out.state;
    if (out.said.some((text) => OFF.test(text))) said.push(t);
    if (gettingOff(parts, state, T0 + t * 1000)?.[0] === "Get off at Metro Center") card.push(t);
  }
  return { said, card, state };
}

test("a slow rider may be on the train after: the stop stays first on the card and is said once more when that one is in", () => {
  // On the platform between 2 and 5 min in: the train at 3 min, or the one at 9.
  for (const legs of [[LEG, CHANGE], [LEG]]) {
    const { said, card } = trip([180, 540, 900], {}, legs);
    assert.deepEqual(said, [200 + RUN, 560 + RUN], `${legs.length} trains`);
    assert.equal(card[0], 200 + RUN);
    // Off the last train, a minute more; at a change, till the next train they may be on.
    assert.equal(card.at(-1), 560 + RUN + (legs.length > 1 ? -1 : 59));
    assert.equal(card.length, card.at(-1)! - card[0] + 1, "never away between");
  }
});

test("only one train they can be on: said once, the card as before", () => {
  const { said, card } = trip([330, 690]);
  assert.deepEqual(said, [350 + RUN]);
  assert.equal(card.length, 60);
});

test("a fix at the change settles it: not said again", () => {
  const { said, card } = trip([180, 540], { 800: at(6) });
  assert.deepEqual(said, [200 + RUN]);
  assert.ok(card.at(-1)! < 200 + RUN + 120, `gone by ${card.at(-1)}`);
});

test("two fixes on the way settle which train it is: one time, that train's", () => {
  // On the later train: 2 km (180 s) on at 740 s, 3 km on at 830.
  const { said } = trip([180, 540], { 738: at(1.98), 742: at(2.02), 800: at(2.66), 830: at(3) });
  assert.equal(said.length, 1);
  assert.ok(Math.abs(said[0] - (560 + RUN)) <= 45, `${said[0]}`);
});

test("held on the way, both trains' times move: the later one is still said", () => {
  let board = onBoardStep(LEG, withTrains(LEG, onBoardStart(T0), "board", [180, 540].map((s) => ({ line: "Orange Line", at: T0 + s * 1000 })), T0), T0 + 300_000).state;
  assert.equal((board.later! - T0) / 1000, 560);
  board = withTrains(LEG, board, "off", [860, 1210].map((s) => ({ line: "Orange Line", at: T0 + s * 1000 })), T0 + 400_000);
  assert.deepEqual([board.boardedAt!, board.later!].map((ms) => (ms - T0) / 1000 + RUN), [860, 1210]);
});

test("the doubt goes with a change: the next train's stop is held for the slowest too", () => {
  const parts = [LEG, CHANGE].map((leg) => ({ kind: "transit", leg, said: "" })) as unknown as OnwardPart[];
  let state = onwardStart(parts, T0);
  state = { ...state, board: withTrains(LEG, state.board!, "board", [180, 540].map((s) => ({ line: "Orange Line", at: T0 + s * 1000 })), T0) };
  let at2: number | null = null;
  for (let t = 0; t <= 1200; t += 1) {
    if (t === 760) state = { ...state, board: withTrains(CHANGE, state.board!, "board", [840, 1080, 1320].map((s) => ({ line: "Red Line", at: T0 + s * 1000 })), T0 + t * 1000) };
    state = onwardStep(parts, state, T0 + t * 1000, null, "all" as never).state;
    if (at2 === null && state.index === 1 && state.board?.later) at2 = (state.board.later - T0) / 1000;
  }
  // In at 1,100 s off the later train, 2.5 min to the other platform: the train at 1,320 s.
  assert.equal(at2, 1340);
});
