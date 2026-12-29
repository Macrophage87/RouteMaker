// Stop by stop on transit (Stephen, 2026-11-02): the stops followed by any fix that places the rider, a Wi-Fi fix
// underground too, else by the timetable; "Next stop" once the stop before the rider's is left, then "Get off here".
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { ARRIVED_SAID, pointAt, type RideFix } from "./navigate.ts";
import { CARD_STOPS_AHEAD, DWELL_S, STALE_MS, boardingGroups, moreStopsText, onBoardCardRows, onBoardWhere, lineColour, onBoardFeatures, onBoardPath, onBoardSecondsLeft, onBoardSecondsTo, laterDepartureText, lineBadge, lowPowerOnBoard, leftText, nextDepartureText, onBoardLeg, onBoardRows, stopsLeftText, type OnBoardLeg, type OnBoardState } from "./onBoard.ts";
import { offLeg, onBoardStart, onBoardStep } from "./onBoardStep.ts";
import { liveForBoarding, liveNextText } from "./liveBoarding.ts";
import { onwardOf, type OnwardPart } from "./onward.ts";
import { gpsQuietHere, onwardResumed, onwardStart, onwardStep, onwardWhere, walkLeft } from "./onwardFollow.ts";
import { walkStart } from "./walkCues.ts";
import { arrivalClock } from "./arrival.ts";
import { englishOf, setCatalogForTest, setLanguageForTest } from "./i18n.ts";
import { walkPart } from "./onward.ts";
import { rideWhere } from "./onwardFollow.ts";
import { CATALOG as AM } from "../i18n/am.ts";
import { CATALOG as JA } from "../i18n/ja.ts";

const M_PER_DEG = 111_195;
function north(m: number): LonLat {
  return [-77.0, 38.9 + m / M_PER_DEG];
}
function fix(point: LonLat, accuracyM: number, at: number): RideFix {
  return { point, accuracyM, speedMs: null, headingDeg: null, at };
}

// Takoma to Union Station: five stops 1.2 km apart, 2 min between them.
const NAMES = ["Takoma", "Fort Totten", "Brookland-CUA", "Rhode Island Ave", "NoMa-Gallaudet U", "Union Station"];
const STEP: TransitStep = {
  mode: "metro",
  text: "Board the Red Line toward Shady Grove (every 8 min, scheduled; about 4 min wait); ride 10 min to Union Station.",
  seconds: 600,
  wait_s: 240,
  to: "Union Station",
  lines: ["Red Line"],
  system: "Metro",
  with_bike: true,
  route_line: false,
  coordinates: NAMES.map((_, i) => north(i * 1200)),
  stops: NAMES.map((name, i) => ({ name, point: north(i * 1200), after_s: i * 120 })),
  toward: "Shady Grove",
};
const LEG = onBoardLeg(STEP)!;

test("a transit step with its stops is one to follow; one without (an older API) is not", () => {
  assert.equal(LEG.line, "Red Line");
  assert.equal(LEG.toward, "Shady Grove");
  assert.equal(LEG.bus, false);
  assert.equal(onBoardLeg({ ...STEP, stops: null }), null);
});

test("on board by GPS: passing stops, 'Next stop' once the stop before is left, 'Get off here' at it, never twice", () => {
  const t0 = 1_000_000;
  let s: OnBoardState = onBoardStart(t0);
  const said: string[] = [];
  const go = (m: number, acc: number, dt: number) => {
    const out = onBoardStep(LEG, s, t0 + dt, fix(north(m), acc, t0 + dt));
    s = out.state;
    said.push(...out.said);
  };
  // Waiting on the platform: not on board.
  go(30, 20, 10_000);
  assert.equal(s.boardedAt, null);
  assert.equal(stopsLeftText(LEG, s), "5 stops left");
  // Wi-Fi fixes at Fort Totten then Brookland, 300 m out: on board once two agree.
  go(1200, 300, 300_000);
  assert.equal(s.boardedAt, null);
  go(2400, 300, 400_000);
  assert.ok(s.boardedAt !== null);
  assert.equal(s.at, 1);
  go(2450, 300, 420_000);
  assert.equal(s.at, 2);
  assert.deepEqual(said, []);
  assert.deepEqual(
    onBoardRows(LEG, s).map((r) => [r.name, r.next, r.off]).slice(2),
    [["Brookland-CUA", false, false], ["Rhode Island Ave", true, false], ["NoMa-Gallaudet U", false, false], ["Union Station", false, true]],
  );
  go(3600, 100, 500_000);
  // Pulling into NoMa, and at its platform: NoMa is the stop coming up, so "Next stop: Union Station" waits
  // (Stephen, 2026-11-14: "It also says next stop early ... one stop early").
  go(4700, 100, 595_000);
  go(4800, 100, 600_000);
  go(4850, 100, 610_000);
  assert.deepEqual(said, []);
  // Out of NoMa, on the way to Union Station: said once.
  go(5050, 100, 630_000);
  assert.deepEqual(said, ["Next stop: Union Station. Get off there."]);
  go(5200, 100, 640_000);
  assert.equal(said.length, 1);
  go(6000, 100, 700_000);
  assert.deepEqual(said, ["Next stop: Union Station. Get off there.", "Get off here: Union Station."]);
  assert.equal(s.done, true);
  // A fix back down the line (a rough one) never moves the stops back.
  const after = onBoardStep(LEG, { ...s, done: false, at: 5 }, t0 + 710_000, fix(north(1200), 400, t0 + 710_000));
  assert.equal(after.state.at, 5);
});

test("one rough fix far down the line is not taken: no 'Get off' from a stray Wi-Fi fix (review of #886)", () => {
  let s = { ...onBoardStart(0), boardedAt: 0, at: 1, fixAt: 60_000 };
  // 20 s after the last fix the train can be at most about 1.6 km on; a fix 4 km ahead is outside the window.
  const out = onBoardStep(LEG, s, 80_000, fix(north(5200), 450, 80_000));
  assert.equal(out.state.at, 1);
  assert.deepEqual(out.said, []);
  // One rough fix in the window moves the stops on, but never to the last two alone.
  s = onBoardStep(LEG, s, 200_000, fix(north(4800), 300, 200_000)).state;
  assert.equal(s.at, 3);
});

test("stops a block apart: boarded at the next stop, and a bus's button is said only once the stop before the rider's is left", () => {
  const close = onBoardLeg({ ...STEP, mode: "bus", lines: ["B10"], stops: [0, 300, 600, 900].map((m, i) => ({ name: `S${i}`, point: north(m), after_s: i * 60 })) })!;
  let s = onBoardStart(0);
  const said: string[] = [];
  const go = (m: number, at: number) => {
    const out = onBoardStep(close, s, at, fix(north(m), 10, at));
    s = out.state;
    said.push(...out.said);
  };
  for (const [m, at] of [[20, 10_000], [310, 70_000], [560, 130_000], [600, 135_000]] as const) go(m, at);
  assert.ok(s.boardedAt !== null);
  assert.equal(s.at, 2);
  // At S2: the button pressed now would stop the bus at S2, so it waits.
  assert.deepEqual(said, []);
  go(730, 150_000);
  assert.deepEqual(said, ["Next stop: S3. Press the stop button to get off there."]);
  // Two stops 350 m apart: a good fix at the second ends the ride.
  const two = onBoardLeg({ ...STEP, stops: [0, 350].map((m, i) => ({ name: `T${i}`, point: north(m), after_s: i * 60 })) })!;
  let t2 = onBoardStart(0);
  t2 = onBoardStep(two, t2, 10_000, fix(north(150), 10, 10_000)).state;
  assert.equal(t2.done, false);
  const end = onBoardStep(two, t2, 60_000, fix(north(340), 10, 60_000));
  assert.deepEqual(end.said, ["Get off here: T1."]);
});
test("a fix too rough or off the line says nothing; a bus says to press the stop button", () => {
  const s = onBoardStart(0);
  assert.equal(onBoardStep(LEG, s, 1000, fix(north(3000), 900, 1000)).state.fixAt, null);
  assert.equal(onBoardStep(LEG, s, 1000, fix([-76.9, 38.9], 30, 1000)).state.fixAt, null);
  const bus = onBoardLeg({ ...STEP, mode: "bus", lines: ["B10"] })!;
  assert.deepEqual(onBoardStep(bus, { ...s, boardedAt: 0, at: 3 }, 5000, fix(north(4800), 50, 5000)).said, []);
  const out = onBoardStep(bus, { ...s, boardedAt: 0, at: 3 }, 20_000, fix(north(5100), 50, 20_000));
  assert.deepEqual(out.said, ["Next stop: Union Station. Press the stop button to get off there."]);
});

test("no fix underground: the timetable, from the planned wait, places the train and says so", () => {
  let s = onBoardStart(0);
  // Nothing for a while: still waiting (the planned wait and STALE_MS have not run out).
  s = onBoardStep(LEG, s, 200_000).state;
  assert.equal(s.boardedAt, null);
  // Past the wait and STALE_MS: boarded at the end of the planned wait (240 s), stops by their scheduled seconds.
  s = onBoardStep(LEG, s, 240_000 + STALE_MS + 1).state;
  assert.equal(s.boardedAt, 240_000);
  // Due at NoMa: not yet "Next stop"; DWELL_S on, the train has left it.
  const due = onBoardStep(LEG, s, 240_000 + 4 * 120_000 + 1000);
  assert.equal(due.state.at, 4);
  assert.deepEqual(due.said, []);
  const out1 = onBoardStep(LEG, due.state, 240_000 + 4 * 120_000 + DWELL_S * 1000 + 1000);
  assert.deepEqual(out1.said, ["Next stop should be Union Station, by the timetable. Get off there."]);
  const out2 = onBoardStep(LEG, out1.state, 240_000 + 5 * 120_000 + 1000);
  assert.deepEqual(out2.said, ["Union Station should be about now, by the timetable. Get off there."]);
  assert.equal(out2.state.done, true);
});

test("reached by the timetable, which live times then put back: left DWELL_S later as an estimate, never said as a fact", () => {
  const start = onBoardStart(0);
  const due = onBoardStep(LEG, start, 240_000 + 4 * 120_000);
  const out = onBoardStep(LEG, { ...due.state, boardedAt: due.state.boardedAt! + 300_000, live: "RD" }, 240_000 + 4 * 120_000 + DWELL_S * 1000 + 1000);
  assert.deepEqual(out.said, ["Next stop should be Union Station. Get off there."]);
});

test("boarding first seen two stops on: the time left, each stop's time and the timetable count from the first stop's departure", () => {
  const t0 = 1_000_000;
  // The train left Takoma at t0; the first fix on board is at Brookland-CUA (240 s on), and none after it (a tunnel).
  const seen = t0 + 240_000;
  let s = onBoardStep(LEG, onBoardStart(t0 - 60_000), seen, fix(north(2400), 20, seen)).state;
  assert.equal(s.at, 2);
  assert.equal(s.boardedAt, t0);
  // 6 min left there, and a minute on 5 (not held at 6 till the next stop).
  assert.equal(onBoardSecondsLeft(LEG, s, seen), 360);
  assert.equal(onBoardSecondsLeft(LEG, s, seen + 60_000), 300);
  assert.equal(onBoardSecondsTo(LEG, s, seen + 60_000, 3), 60);
  // No fix since: the timetable says the stop before the rider's on time, and the rider's at its time (600 s on).
  const due = onBoardStep(LEG, s, t0 + 481_000);
  assert.equal(due.state.at, 4);
  assert.deepEqual(due.said, []);
  const before = onBoardStep(LEG, due.state, t0 + 481_000 + DWELL_S * 1000);
  assert.deepEqual(before.said, ["Next stop should be Union Station, by the timetable. Get off there."]);
  s = before.state;
  const off = onBoardStep(LEG, s, t0 + 601_000);
  assert.deepEqual(off.said, ["Union Station should be about now, by the timetable. Get off there."]);
});

test("seen on the platform after the planned wait (a train missed): the timetable counts from then (review of #886)", () => {
  let s = onBoardStart(0);
  s = onBoardStep(LEG, s, 600_000, fix(north(20), 20, 600_000)).state;
  s = onBoardStep(LEG, s, 600_000 + STALE_MS + 1).state;
  assert.equal(s.boardedAt, 600_000);
  assert.equal(onBoardStep(LEG, s, 600_000 + 300_000).state.at, 2);
});

test("after the line: the walk to the station, the train, the walk on; a ride after it stops the list", () => {
  const walk = (coordinates: LonLat[]): TransitStep => ({ mode: "walk", text: "Walk 3 min.", seconds: 180, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates, turns: [] });
  const steps: TransitStep[] = [
    { ...walk([]), mode: "bikeshare", route_line: true },
    walk([north(-300), north(0)]),
    { ...walk([]), mode: "enter" },
    STEP,
    { ...walk([]), mode: "exit" },
    walk([north(6000), north(6300)]),
    { ...walk([north(6300), north(6400)]), mode: "ride" },
    walk([north(6400), north(6500)]),
  ];
  const parts = onwardOf(steps, 0);
  assert.deepEqual(parts.map((p) => p.kind), ["walk", "transit", "walk"]);
  // The walk to the station ends at the station; the train then begins.
  let s = onwardStart(parts, 0);
  s = onwardStep(parts, s, 1000, fix(north(-300), 5, 1000), "full").state;
  s = onwardStep(parts, s, 4000, fix(north(-10), 5, 4000), "full").state;
  assert.equal(s.index, 1);
  assert.ok(s.board);
});

test("a walk not seen to end (no GPS on the way down) hands over after its planned time; a rough fix at the stop does too", () => {
  const walk = (coordinates: LonLat[]): TransitStep => ({ mode: "walk", text: "Walk 3 min.", seconds: 180, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates, turns: [] });
  const parts = onwardOf([{ ...walk([]), mode: "bikeshare", route_line: true }, walk([north(-300), north(0)]), STEP], 0);
  let s = onwardStart(parts, 0);
  s = onwardStep(parts, s, 1000, fix(north(-300), 5, 1000), "full").state;
  assert.equal(onwardStep(parts, s, 200_000, null, "full").state.index, 0);
  assert.equal(onwardStep(parts, s, (180 * 1.5 + 180) * 1000 + 1, null, "full").state.index, 1);
  assert.equal(onwardStep(parts, s, 60_000, fix(north(30), 250, 60_000), "full").state.index, 1);
});

const stepOf = (mode: string, extra: Partial<TransitStep> = {}): TransitStep => ({ mode, text: `${mode}.`, seconds: 180, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [], turns: [], ...extra }) as TransitStep;
const BUS: TransitStep = { ...STEP, mode: "bus", lines: ["D80"], stops: [6400, 6800, 7200].map((m, i) => ({ name: `Bus ${i}`, point: north(m), after_s: i * 60 })), coordinates: [north(6400), north(6800), north(7200)] };
/** The train, 400 m of walk with a crossing 100 m short of the bus, the bus, and a last walk. */
const TO_BUS = onwardOf(
  [stepOf("walk", { route_line: true }), stepOf("enter", { seconds: 120 }), STEP, stepOf("exit"), stepOf("walk", { text: "Walk 4 min to the stop at Bus 0.", to: "the stop at Bus 0", coordinates: [north(6000), north(6400)], turns: [{ movement: "cross", street: "K Street", control: "signal", busy: false, slip: false, point: north(6300) }] as never }), BUS, stepOf("walk", { coordinates: [north(7200), north(7500)] })],
  0,
);

test("the walk to a bus stop on good fixes goes on to the stop, its last crossing said; the stop is named", () => {
  let s = { ...onwardStart(TO_BUS, 0), index: 1, walk: walkStart() };
  assert.equal((TO_BUS[1] as { said?: string }).said, "Walk 4 min to the stop at Bus 0.");
  const said: string[] = [];
  for (let m = 6000, at = 1000; m <= 6380; m += 5, at += 4000) {
    const out = onwardStep(TO_BUS, s, at, fix(north(m), 8, at), "full");
    if (m < 6375) assert.equal(out.state.index, 1, `${m} m`);
    s = out.state as typeof s;
    said.push(...out.events.map((e) => e.spoken));
    if (m === 6340) assert.match(walkLeft(TO_BUS, s)!, /^Walk to the stop at Bus 0, 200 ft \(6\d m\)\.$/);
  }
  assert.equal(s.index, 2);
  assert.ok(said.includes("Cross K Street at the signal."), said.join("|"));
});

test("with no fix below ground, the way into the station counts before the train's planned wait", () => {
  assert.equal(TO_BUS[0].kind === "transit" && TO_BUS[0].leg.waitS, (STEP.wait_s ?? 0) + 120);
  // The bus is boarded at the curb: its own wait alone.
  assert.equal(TO_BUS[2].kind === "transit" && TO_BUS[2].leg.waitS, BUS.wait_s);
});

test("a missed stop on good fixes is said once, and no walk is over meanwhile by its time", () => {
  let s = { ...onwardStart(TO_BUS, 0), index: 1, walk: walkStart() };
  const missed: string[] = [];
  // Rode on past Union Station, 1.2 km the other side of the walk, for 20 minutes.
  for (let at = 1000; at <= 1_200_000; at += 5000) {
    const out = onwardStep(TO_BUS, s, at, fix(north(7600), 8, at), "full");
    s = out.state as typeof s;
    if (out.missed) missed.push(out.missed);
  }
  assert.equal(s.index, 1);
  assert.deepEqual(missed, ["You may have passed Union Station. Get off and go back, or plan again."]);
  // At the stop, near the walk, on a rough fix that may be there, or for a moment: nothing.
  const quiet = (point: LonLat, accuracy: number, n: number) => {
    let q = { ...onwardStart(TO_BUS, 0), index: 1, walk: walkStart() };
    let heard = 0;
    for (let i = 0; i < n; i += 1) {
      const out = onwardStep(TO_BUS, q, 1000 + i * 5000, fix(point, accuracy, 1000 + i * 5000), "full");
      q = out.state as typeof q;
      heard += out.missed ? 1 : 0;
    }
    return heard;
  };
  assert.equal(quiet(north(5800), 8, 10), 0);
  assert.equal(quiet([-77.003, 38.9 + 6200 / 111_195], 8, 10), 0);
  assert.equal(quiet(north(6650), 300, 10), 0);
  // Under ground at a station well beyond, on its Wi-Fi: said all the same.
  assert.equal(quiet(north(7600), 300, 10), 1);
  assert.equal(quiet(north(7600), 8, 2), 0);
});

test("off the train early: the stop not reached yet is said, and the bus never boarded is not ridden by the timetable", () => {
  let s = { ...onwardStart(TO_BUS, 0), index: 1, walk: walkStart() };
  let missed = "";
  for (let at = 1000; at <= 30_000; at += 5000) {
    const out = onwardStep(TO_BUS, s, at, fix(north(4800), 8, at), "full");
    s = out.state as typeof s;
    missed ||= out.missed ?? "";
  }
  assert.equal(missed, "Union Station is still ahead. Plan again.");
  const bus = (TO_BUS[2] as { leg: OnBoardLeg }).leg;
  let b = onBoardStart(0);
  for (let at = 5000; at <= 3_600_000; at += 5000) b = onBoardStep(bus, b, at, fix(north(4800), 8, at)).state;
  assert.equal(b.boardedAt, null);
  // No good fix for STALE_MS: the timetable again.
  b = onBoardStep(bus, b, 3_600_000 + STALE_MS + 1).state;
  assert.equal(b.boardedAt, 3_600_000);
});

/** Rides `track` ([seconds, metres north], in between at an even pace) from the walk to the bus: what is missed, said, and followed. */
function toBus(parts: OnwardPart[], track: [number, number][], place: (m: number) => LonLat = north) {
  let s = { ...onwardStart(parts, 0), index: 1, walk: walkStart() };
  const said: string[] = [];
  const handed: number[] = [];
  let missed = "";
  for (let i = 1; i < track.length; i += 1) {
    const [[t0, m0], [t1, m1]] = [track[i - 1], track[i]];
    for (let at = t0; at < t1; at += 2) {
      const out = onwardStep(parts, s, at * 1000 + 1000, fix(place(m0 + ((m1 - m0) * (at - t0)) / (t1 - t0)), 8, at * 1000 + 1000), "full");
      if (out.state.index !== s.index) handed.push(at);
      s = out.state as typeof s;
      missed ||= out.missed ?? "";
      said.push(...out.said);
    }
  }
  return { index: s.index, said, missed, handed };
}
const LONG_BUS: TransitStep = { ...BUS, stops: [6400, 7000, 7600, 8200, 8800, 9400].map((m, i) => ({ name: `Bus ${i}`, point: north(m), after_s: i * 90 })), coordinates: [6400, 7000, 7600, 8200, 8800, 9400].map(north) };
const toLongBus = (walk: LonLat[]) => onwardOf([stepOf("walk", { route_line: true }), STEP, stepOf("walk", { to: "the stop at Bus 0", coordinates: walk }), LONG_BUS, stepOf("walk", { coordinates: [north(9400), north(9600)] })], 0);

test("a bus boarded at another of its stops is followed once the walk's time is over, and nothing is said missed", () => {
  // The bus turns east at Bus 0; the rider cuts across to Bus 1 and rides on from there.
  const place = (m: number): LonLat => (m <= 6400 ? north(m) : [-77.0 + (m - 6400) / 86_536, north(6400)[1]]);
  const bent = toLongBus([north(6000), north(6400)]).map((part) => (part.kind === "transit" && part.leg.bus ? { ...part, leg: { ...part.leg, track: null, stops: part.leg.stops.map((stop, i) => ({ ...stop, point: place(6400 + i * 600) })) } } : part));
  const ride = toBus(bent, [[0, 7000], [560, 7000], [960, 9400], [990, 9400]], place);
  assert.equal(ride.missed, "");
  assert.equal(ride.index, 3, ride.said.join(" | "));
  assert.ok(ride.said.includes("Next stop: Bus 5. Press the stop button to get off there."), ride.said.join(" | "));
});

test("a slow walk back along the bus's street to its stop is not taken as riding the bus", () => {
  const ride = toBus(toLongBus([north(7000), north(6400)]), [[0, 7000], [700, 6800], [1000, 6600]]);
  assert.deepEqual(ride, { index: 1, said: [], missed: "", handed: [] });
});

test("a surface station by another entrance: the walk is over by its time, on good fixes on the platform", () => {
  const parts = onwardOf([stepOf("walk", { route_line: true }), BUS, stepOf("walk", { to: "Takoma", coordinates: [[-77.004, north(200)[1]], north(200)] }), STEP], 0);
  assert.equal(toBus(parts, [[0, 0], [440, 0]]).index, 1);
  assert.equal(toBus(parts, [[0, 0], [460, 0]]).index, 2);
  // A street away from the station, it is not.
  assert.equal(toBus(parts, [[0, -400], [460, -400]]).index, 1);
});

test("a line that bends far from the straight way between two stops is not off the ride: its track, or half the hop", () => {
  const far = onBoardLeg({ ...STEP, stops: [0, 9000].map((m, i) => ({ name: `T${i}`, point: north(m), after_s: i * 600 })), coordinates: [] })!;
  const bend: LonLat = [-76.97, 38.9 + 4500 / 111_195];
  assert.equal(offLeg(far, bend), false);
  assert.equal(offLeg({ ...far, track: [north(0), bend, north(9000)] }, bend), false);
  assert.equal(offLeg({ ...far, track: [north(0), north(4500), north(9000)] }, bend), true);
});

test("waiting to board, the card's next departure: a timed one's minutes, a frequent one's interval (Stephen, 2026-11-03: \"7 min works fine\")", () => {
  const departs_at = "2026-11-03T18:27:00-05:00";
  const at = Date.parse(departs_at);
  const timed = { departs: "6:27 pm", departs_at };
  assert.equal(nextDepartureText({ everyMin: null }, timed, at - 12 * 60_000), "12 min");
  assert.equal(nextDepartureText({ everyMin: null }, timed, at - 30_000), "1 min");
  // An hour or more off: its time, on the phone's clock (never the API's English "6:27 pm").
  const plain = (text: string | null) => text?.replace(/\s/gu, " ") ?? null;
  assert.equal(plain(nextDepartureText({ everyMin: null }, timed, at - 75 * 60_000)), "6:27 PM");
  assert.equal(nextDepartureText({ everyMin: null }, timed, at + 1000), "Now");
  // Two minutes past it may have left: never the next one any more, and its time is said as that.
  assert.equal(nextDepartureText({ everyMin: null }, timed, at + 5 * 60_000), null);
  assert.equal(plain(leftText({ everyMin: null }, timed, at + 5 * 60_000)), "6:27 PM");
  assert.equal(leftText({ everyMin: null }, timed, at + 60_000), null);
  assert.equal(plain(leftText({ everyMin: null, departs: "6:27 pm" }, null, at + 5 * 60_000)), "6:27 PM");
  assert.equal(nextDepartureText({ everyMin: 5 }, null, at), "every 5 min");
  // The plan's countdown is another step's: the step's own time, its minutes within the hour.
  assert.equal(plain(nextDepartureText({ everyMin: null, departs: "7:42 am" }, null, at)), "7:42 AM");
  assert.equal(nextDepartureText({ everyMin: null, departs: "6:39 pm" }, null, at), "12 min");
  assert.equal(nextDepartureText({ everyMin: null, departs: "12:05 am" }, null, Date.parse("2026-11-03T23:50:00-05:00")), "15 min", "past midnight");
  assert.equal(nextDepartureText({ everyMin: null }, null, at), null);
  // The one after it, in case the rider can't make it.
  assert.equal(laterDepartureText({ next: "7:15 pm", next_at: "2026-11-03T19:15:00-05:00" }, at), "48 min");
  assert.equal(laterDepartureText({ next: null, next_at: null }, at), null);
  assert.equal(plain(laterDepartureText({ next: "8:15 pm", next_at: null }, at)), "8:15 PM");
  assert.equal(laterDepartureText(null, at), null);
});

test("the trains that will do, grouped by where they are signed to, with their lines' colours (Stephen, 2026-11-03)", () => {
  const trains = [
    { line: "Orange Line", toward: "New Carrollton" },
    { line: "Silver Line", toward: "New Carrollton" },
    { line: "Blue Line", toward: "Downtown Largo" },
    { line: "Silver Line", toward: "Downtown Largo" },
  ];
  assert.deepEqual(boardingGroups(trains, "Stadium-Armory"), [
    { lines: ["Orange Line", "Silver Line"], toward: "New Carrollton" },
    { lines: ["Blue Line", "Silver Line"], toward: "Downtown Largo" },
  ]);
  // Signed to the stop the rider gets off at: no end shown.
  assert.deepEqual(boardingGroups([{ line: "Red Line", toward: "Glenmont" }], "Glenmont"), [{ lines: ["Red Line"], toward: null }]);
  assert.deepEqual(lineBadge("Red Line"), { background: "#bf0d3e", color: "#ffffff" });
  assert.equal(lineBadge("Yellow Line")!.color, "#111827");
  assert.equal(lineBadge("Blue Line")!.color, "#111827");
  assert.equal(lineBadge("Green Line")!.color, "#111827");
  assert.deepEqual(lineBadge("MARC Penn Line"), { background: "#8a6500", color: "#ffffff" });
  assert.equal(lineBadge("C53"), null);
  // The leg carries every train that will do, from the API's `towards`; one, the planned way, from an older API.
  const step = { mode: "metro", lines: ["Orange Line", "Silver Line"], wait_s: 120, toward: "New Carrollton", stops: [{ name: "A", point: [0, 0], after_s: 0 }, { name: "B", point: [0, 0.01], after_s: 60 }] } as unknown as TransitStep;
  assert.deepEqual(onBoardLeg({ ...step, towards: [{ line: "Orange Line", toward: "New Carrollton" }, { line: "Silver Line", toward: "New Carrollton" }] })!.trains!.length, 2);
  assert.deepEqual(onBoardLeg(step)!.trains, [{ line: "Orange Line / Silver Line", toward: "New Carrollton" }]);
});

test("the next live trains are the ones that make the ride, soonest first, each named (Stephen, 2026-11-03)", () => {
  const groups = [
    { lines: ["Orange Line", "Silver Line"], toward: "New Carrollton" },
    { lines: ["Blue Line", "Silver Line"], toward: "Downtown Largo" },
  ];
  const stops = [{ name: "Federal Triangle" }, { name: "Smithsonian" }, { name: "Eastern Market" }];
  const live = [
    { line: "Silver Line", toward: "Downtown Largo", minutes: [7, 19] },
    { line: "Orange Line", toward: "New Carrollton", minutes: [3] },
    // The other way, and a line that does not make the ride: skipped.
    { line: "Orange Line", toward: "Vienna", minutes: [1] },
    { line: "Red Line", toward: "Glenmont", minutes: [0] },
    // A short turn that ends at the rider's stop makes it; one that turns back before it does not.
    { line: "Blue Line", toward: "Eastern Market", minutes: [12] },
    { line: "Silver Line", toward: "Smithsonian", minutes: [5] },
  ];
  assert.deepEqual(liveForBoarding(live, groups, stops).slice(0, 3), [
    { line: "Orange Line", toward: "New Carrollton", minutes: 3 },
    { line: "Silver Line", toward: "Downtown Largo", minutes: 7 },
    { line: "Blue Line", toward: "Eastern Market", minutes: 12 },
  ]);
  assert.deepEqual(liveForBoarding([], groups, stops), []);
  assert.equal(liveNextText(3), "3 min");
  assert.equal(liveNextText(0), "Arriving");
});

test("a live train goes the ride's way by where WMATA says it ends, never by its name alone", () => {
  const groups = [{ lines: ["Orange Line", "Silver Line"], toward: "New Carrollton" }];
  const triangle: [number, number] = [-77.0282, 38.8937];
  const market: [number, number] = [-76.995334, 38.884124];
  const stops = [
    { name: "Federal Triangle", point: triangle },
    { name: "Eastern Market", point: market },
  ];
  const live = [
    // Signed differently from the schedule's end, but ending past the rider's stop: it makes the ride.
    { line: "Orange Line", toward: "NewCrltn", end: [-76.8718, 38.9478] as [number, number], minutes: [4] },
    // Ends the other way, or short of the stop: skipped.
    { line: "Silver Line", toward: "Vienna/Fairfax-GMU", end: [-77.2716, 38.8779] as [number, number], minutes: [2] },
    { line: "Orange Line", toward: "Smithsonian", end: [-77.028, 38.8881] as [number, number], minutes: [1] },
  ];
  assert.deepEqual(liveForBoarding(live, groups, stops), [{ line: "Orange Line", toward: "NewCrltn", minutes: 4 }]);
});

test("single tracking: a train signed to the line's other end is not the ride's, though it leaves from the same track", () => {
  const groups = [{ lines: ["Orange Line"], toward: "Vienna/Fairfax-GMU" }];
  const stops = [
    { name: "Metro Center", point: [-77.0281, 38.8983] as [number, number] },
    { name: "Clarendon", point: [-77.0954, 38.8867] as [number, number] },
  ];
  const live = [
    { line: "Orange Line", toward: "New Carrollton", end: [-76.8718, 38.9478] as [number, number], track: "C01:1", minutes: [2] },
    { line: "Orange Line", toward: "Vienna/Fairfax-GMU", end: [-77.2716, 38.8779] as [number, number], track: "C01:1", minutes: [9] },
  ];
  assert.deepEqual(liveForBoarding(live, groups, stops).map((train) => train.minutes), [9]);
});

test("Largo and Downtown Largo are one end, and Mt and Mount Vernon: such a train goes the ride's way", () => {
  const largo = [{ name: "Metro Center" }, { name: "Eastern Market" }];
  for (const [sign, toward] of [["Downtown Largo", "Largo"], ["Largo", "Downtown Largo"], ["Largo Town Center", "Downtown Largo"]]) {
    const live = [
      { line: "Silver Line", toward: sign, track: "C01:2", minutes: [4] },
      { line: "Silver Line", toward: "Ashburn", track: "C01:2", minutes: [2] },
    ];
    assert.deepEqual(liveForBoarding(live, [{ lines: ["Silver Line"], toward }], largo).map((train) => train.minutes), [4], `${sign}, ${toward}`);
  }
  const yellow = [{ line: "Yellow Line", toward: "Mount Vernon Square", track: "F01:1", minutes: [3] }];
  assert.equal(liveForBoarding(yellow, [{ lines: ["Yellow Line"], toward: "Mt Vernon Sq 7th St-Convention Center" }], [{ name: "Pentagon" }, { name: "Archives" }]).length, 1);
});

test("without WMATA's end, a train's line and name must belong together; names compare without punctuation", () => {
  const groups = [
    { lines: ["Orange Line"], toward: "Vienna/Fairfax-GMU" },
    { lines: ["Silver Line"], toward: "Ashburn" },
  ];
  const stops = [{ name: "Rosslyn" }, { name: "Ballston-MU" }];
  const live = [
    { line: "Orange Line", toward: "Vienna Fairfax GMU", minutes: [3] },
    // Orange is a ride line and Ashburn a ride end, but no Orange train goes to Ashburn.
    { line: "Orange Line", toward: "Ashburn", minutes: [1] },
  ];
  assert.deepEqual(liveForBoarding(live, groups, stops), [{ line: "Orange Line", toward: "Vienna Fairfax GMU", minutes: 3 }]);
});

test("live minutes count down from the reading's time, and a reading too old says nothing", () => {
  const groups = [{ lines: ["Red Line"], toward: "Glenmont" }];
  const stops = [{ name: "Union Station" }, { name: "Glenmont" }];
  const live = [{ line: "Red Line", toward: "Glenmont", minutes: [1, 6] }];
  const asOf = "2026-11-03T18:00:00-05:00";
  const t0 = Date.parse(asOf);
  assert.deepEqual(
    liveForBoarding(live, groups, stops, { asOf, nowMs: t0 + 2 * 60_000 }).map((x) => x.minutes),
    [4],
  );
  assert.deepEqual(liveForBoarding(live, groups, stops, { asOf, nowMs: t0 + 4 * 60_000 }), []);
});

// Stephen, 2026-11-04: "When on transit, put the approximate time left to arrival. Also, if you can show the path too."
test("time left on board: none while waiting; the timetable's run from the stop reached, held at the next stop when late", () => {
  const t0 = 1_000_000;
  // Waiting: no time left shown (the boarding card has the departure).
  assert.equal(onBoardSecondsLeft(LEG, { at: 0, boardedAt: null }, t0), null);
  // Just boarded at Takoma: the whole run, 10 min.
  assert.equal(onBoardSecondsLeft(LEG, { at: 0, boardedAt: t0 }, t0), 600);
  // A minute on: 9 min left.
  assert.equal(onBoardSecondsLeft(LEG, { at: 0, boardedAt: t0 }, t0 + 60_000), 540);
  // Five minutes on, still short of Fort Totten (a late train): held at Fort Totten's, 8 min.
  assert.equal(onBoardSecondsLeft(LEG, { at: 0, boardedAt: t0 }, t0 + 300_000), 480);
  // The fix says Rhode Island Ave already (an early train, a late boarding seen): from there, 4 min.
  assert.equal(onBoardSecondsLeft(LEG, { at: 3, boardedAt: t0 }, t0 + 60_000), 240);
  // At the stop to get off: none left.
  assert.equal(onBoardSecondsLeft(LEG, { at: 5, boardedAt: t0 }, t0 + 900_000), 0);
});

test("the trip's end after the stop to get off: every later step's time and wait, from the plan", () => {
  const exit: TransitStep = { ...STEP, mode: "exit", text: "Leave the station.", seconds: 90, wait_s: 0, lines: [], stops: null };
  const ride: TransitStep = { ...STEP, mode: "ride", text: "Ride to the end.", seconds: 420, wait_s: 0, lines: [], stops: null, coordinates: [north(6000), north(7000)] };
  const enter: TransitStep = { ...STEP, mode: "enter", text: "Into the station.", seconds: 60, wait_s: 0, lines: [], stops: null };
  const parts = onwardOf([{ ...STEP, mode: "ride", route_line: true, coordinates: [] }, enter, STEP, exit, ride], 0);
  const train = parts.find((p) => p.kind === "transit");
  assert.ok(train && train.kind === "transit");
  assert.equal(train.leg.afterS, 510);
  // From onBoardLeg alone (no plan around it): not known.
  assert.equal(LEG.afterS, null);
});

test("the path on the map: the stops ahead in the line's colour, the one to get off marked; a bus names it", () => {
  const waiting = onBoardPath(LEG, 0)!;
  assert.equal(waiting.coordinates.length, 6);
  assert.equal(waiting.colour, lineColour(["Red Line"]));
  assert.notEqual(waiting.colour, null);
  assert.deepEqual(
    waiting.stops.map((s) => s.off),
    [false, false, false, false, false, true],
  );
  // Three stops on: only the rest drawn; at the stop before the last, still a line to it.
  assert.equal(onBoardPath(LEG, 3)!.coordinates.length, 3);
  assert.equal(onBoardPath(LEG, 5)!.coordinates.length, 2);
  // A line with no colour of its own: the map's transit colour.
  const bus = onBoardLeg({ ...STEP, mode: "bus", lines: ["B10"], towards: null })!;
  const busPath = onBoardPath(bus, 0)!;
  assert.equal(busPath.colour, null);
  const features = onBoardFeatures(busPath).features as { geometry: { type: string }; properties: { colour: string; off?: boolean; bus?: boolean } }[];
  assert.equal(features[0].geometry.type, "LineString");
  assert.equal(features.length, 7);
  assert.ok(features.every((f) => /^#/.test(f.properties.colour)));
  assert.deepEqual(features.filter((f) => f.properties.off).length, 1);
  assert.equal(onBoardFeatures(null).features.length, 0);
});

// Stephen, 2026-11-04: "It also has an erroneous you have arrived when pressing the map center button" (on the train).
test("Where am I? on transit: the line and stop to get off while waiting; the stops and time left on board; never 'arrived'", () => {
  const exit: TransitStep = { ...STEP, mode: "exit", text: "Leave the station.", seconds: 90, wait_s: 0, lines: [], stops: null };
  const parts = onwardOf([{ ...STEP, mode: "ride", route_line: true, coordinates: [] }, STEP, exit], 0);
  const t0 = 1_000_000;
  const waiting = onwardWhere(parts, onwardStart(parts, t0), t0)!;
  assert.deepEqual(waiting.shown, ["Red Line toward Shady Grove", "Get off at Union Station"]);
  assert.ok(!/arrived/i.test(waiting.spoken));
  const state = onwardStart(parts, t0);
  const riding = { ...state, board: { ...state.board!, boardedAt: t0, at: 2 } };
  const on = onwardWhere(parts, riding, t0 + 60_000)!;
  assert.equal(on.shown[1].startsWith("3 stops left · 6 min"), true);
  assert.equal(on.spoken.replace(/\s/gu, " "), `Red Line toward Shady Grove. Get off at Union Station. 3 stops left, about 6 minutes, arriving about ${arrivalClock(t0 + 60_000, 360).replace(/\s/gu, " ")}.`);
  // Nothing followed any more: the line's own answer stands.
  assert.equal(onwardWhere(parts, { ...state, index: parts.length }, t0), null);
  assert.equal(onwardWhere([], null, t0), null);
});

test("the path follows the line's track where the API sent one, from the stop reached", () => {
  // A track with a bend between each pair of stops: twice the stops, less one.
  const track: LonLat[] = [];
  NAMES.forEach((_, i) => {
    track.push(north(i * 1200));
    if (i < NAMES.length - 1) track.push([-76.995, 38.9 + (i * 1200 + 600) / M_PER_DEG]);
  });
  const leg = onBoardLeg({ ...STEP, coordinates: track })!;
  assert.equal(leg.track?.length, 11);
  const waiting = onBoardPath(leg, 0)!;
  assert.equal(waiting.coordinates.length, 11);
  // At Rhode Island Ave (stop 3): the track from there, its bends kept.
  const on = onBoardPath(leg, 3)!;
  assert.deepEqual(on.coordinates[0], north(3600));
  assert.equal(on.coordinates.length, 5);
  // Stops-only coordinates (an older schedule): no track, stop to stop.
  assert.equal(LEG.track, null);
});

test("each stop ahead's time: its timetable time from where the train is; a passed one is 0; none while waiting", () => {
  const t0 = 1_000_000;
  assert.equal(onBoardSecondsTo(LEG, { at: 0, boardedAt: null }, t0, 3), null);
  // A minute after boarding at Takoma: Brookland (stop 2, 4 min in) is 3 min off; Fort Totten 1 min.
  assert.equal(onBoardSecondsTo(LEG, { at: 0, boardedAt: t0 }, t0 + 60_000, 2), 180);
  assert.equal(onBoardSecondsTo(LEG, { at: 0, boardedAt: t0 }, t0 + 60_000, 1), 60);
  // Past Brookland (the fix says stop 3): it is 0, Union Station 4 min.
  assert.equal(onBoardSecondsTo(LEG, { at: 3, boardedAt: t0 }, t0 + 60_000, 2), 0);
  assert.equal(onBoardSecondsTo(LEG, { at: 3, boardedAt: t0 }, t0 + 60_000, 5), onBoardSecondsLeft(LEG, { at: 3, boardedAt: t0 }, t0 + 60_000));
});

// Review 2026-11-05: Where am I? on the train in whole sentences, said in words, read back in English where the phone
// has no voice for the language.
test("Where am I? on transit is whole sentences: the time said in words, each language's full stop, read back in English", () => {
  const clock = () => "18:24";
  const waiting = onBoardWhere(LEG, { at: 0, boardedAt: null }, 0, clock);
  assert.equal(waiting.spoken, "Red Line toward Shady Grove. Get off at Union Station.");
  const on = onBoardWhere(LEG, { at: 0, boardedAt: 0 }, 0, clock);
  assert.equal(on.spoken, "Red Line toward Shady Grove. Get off at Union Station. 5 stops left, about 10 minutes, arriving about 18:24.");
  assert.doesNotMatch(on.spoken, /\bmin\b/);
  // An hour and more in words too, never "1 h 05 min".
  const long = { ...LEG, stops: LEG.stops.map((stop, i) => ({ ...stop, after_s: i * 780 })) };
  assert.match(onBoardWhere(long, { at: 0, boardedAt: 0 }, 0, clock).spoken, /about 1 hour 5 minutes,/);
  setCatalogForTest("am", AM);
  setCatalogForTest("ja", JA);
  try {
    setLanguageForTest("am");
    const am = onBoardWhere(LEG, { at: 0, boardedAt: 0 }, 0, clock).spoken;
    assert.match(am, /።$/);
    assert.equal(englishOf(am, "am"), on.spoken);
    assert.equal(englishOf(onBoardWhere(LEG, { at: 0, boardedAt: null }, 0, clock).spoken, "am"), waiting.spoken);
    // A line signed to the stop to get off: one sentence, read back too.
    const toEnd = { ...LEG, toward: "Union Station" };
    assert.equal(englishOf(onBoardWhere(toEnd, { at: 0, boardedAt: null }, 0, clock).spoken, "am"), "Red Line, get off at Union Station.");
    setLanguageForTest("ja");
    const ja = onBoardWhere(LEG, { at: 0, boardedAt: 0 }, 0, clock).spoken;
    assert.match(ja, /。$/);
    assert.doesNotMatch(ja, /\.$/);
  } finally {
    setLanguageForTest("en");
  }
});

test("Where am I? on a walk says the distance in words, in one unit, and ends the turn's sentence once", () => {
  const M = 111_195;
  const KX = M * Math.cos((38.9 * Math.PI) / 180);
  const at = (east: number, north: number): LonLat => [-77.0 + east / KX, 38.9 + north / M];
  const walk = walkPart({ coordinates: [at(0, 0), at(0, 200), at(-200, 200)], turns: [{ movement: "left", street: "F St NE", point: at(0, 200) }], to: "Union Station" })!;
  const state = { ...onwardStart([walk], 0), walk: { ...onwardStart([walk], 0).walk!, progressM: 120 } };
  const where = onwardWhere([walk], state, 0)!;
  assert.equal(where.shown[0], "In 260 ft (80 m), left onto F St NE.");
  assert.equal(where.spoken, "In 250 feet, left onto F St NE.");
});

test("Where am I? on the last walk, with no turn left and no name: the walk left, never 'You have arrived' (Stephen, 2026-11-14)", () => {
  const M = 111_195;
  const KX = M * Math.cos((38.9 * Math.PI) / 180);
  const at = (east: number, north: number): LonLat => [-77.0 + east / KX, 38.9 + north / M];
  const walk = walkPart({ coordinates: [at(0, 0), at(0, 300)], turns: [], to: null })!;
  const start = onwardStart([walk], 0);
  const where = onwardWhere([walk], { ...start, walk: { ...start.walk!, progressM: 100 } }, 0)!;
  assert.equal(where.spoken, "Walk 700 feet to the finish.");
  assert.ok(!/arrived/i.test(where.shown.join(" ")));
  // A walk with no name to a train: the stop it boards at.
  const parts = [walkPart({ coordinates: [at(0, 0), at(0, 300)], turns: [], to: null })!, ...onwardOf([{ ...STEP, mode: "ride", route_line: true, coordinates: [] }, STEP], 0)];
  assert.equal(onwardWhere(parts, onwardStart(parts, 0), 0)!.spoken, "Walk to Takoma.");
});

test("the on-board card: the next three stops, one row for the rest, then the stop to get off", () => {
  const s: OnBoardState = { ...onBoardStart(0), boardedAt: 0, at: 0 };
  const { rows, hidden } = onBoardCardRows(LEG, s);
  assert.equal(CARD_STOPS_AHEAD, 3);
  assert.deepEqual(rows.map((r) => [r.index, r.name]), [[1, "Fort Totten"], [2, "Brookland-CUA"], [3, "Rhode Island Ave"], [5, "Union Station"]]);
  assert.equal(hidden, 1);
  assert.equal(moreStopsText(hidden), "1 more stop");
  assert.equal(moreStopsText(4), "4 more stops");
  // Nearer the end, nothing is left out; at the stop before it, the stop to get off alone.
  assert.deepEqual(onBoardCardRows(LEG, { ...s, at: 2 }).rows.map((r) => r.index), [3, 4, 5]);
  assert.equal(onBoardCardRows(LEG, { ...s, at: 2 }).hidden, 0);
  assert.deepEqual(onBoardCardRows(LEG, { ...s, at: 4 }).rows.map((r) => r.index), [5]);
});

test("the on-board card has no unlabelled arrival clock beside Trip ends and says the time in words", () => {
  const card = readFileSync(new URL("../OnBoardCard.tsx", import.meta.url), "utf8");
  const left = card.slice(card.indexOf('<p className="cue-then onboard-left">'), card.indexOf("</p>", card.indexOf('<p className="cue-then onboard-left">')));
  assert.doesNotMatch(left, /arrivalClock|ride-arrive/);
  assert.match(left, /formatDurationSpoken\(left\)/);
  assert.match(card, /const \{ rows, hidden \} = onBoardCardRows\(leg, state\);/);
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(css, /\.onboard-stops li \{[^}]*flex-wrap: nowrap;/);
});

test("a fix counts at its own time: a cached one repeated places nothing new, and the timetable still takes over", () => {
  let s = onBoardStart(0);
  // Boarded and placed at Fort Totten by a fix taken at 300 s.
  s = onBoardStep(LEG, { ...s, boardedAt: 240_000 }, 300_000, fix(north(1200), 300, 300_000)).state;
  assert.equal(s.at, 1);
  assert.equal(s.fixAt, 300_000);
  // The same reading given again later (a low-power watch's cache): it keeps its time, so it is not fresh...
  s = onBoardStep(LEG, s, 300_000 + STALE_MS - 1000, fix(north(1200), 300, 300_000)).state;
  assert.equal(s.fixAt, 300_000);
  // ...and past STALE_MS the timetable moves the train on, though readings still come.
  const later = 240_000 + 3 * 120_000 + 1000;
  s = onBoardStep(LEG, s, later, fix(north(1200), 300, 300_000)).state;
  assert.equal(s.at, 3, "by the timetable");
  // A fix older than the last one used places nothing either.
  const older = onBoardStep(LEG, { ...s, fixAt: 400_000 }, 410_000, fix(north(4800), 50, 390_000)).state;
  assert.equal(older.at, 3);
  assert.equal(older.fixAt, 400_000);
});

test("the watch is low power on a train or bus until 'Next stop', so the GPS is warm before getting off", () => {
  assert.equal(lowPowerOnBoard(false, null), false);
  assert.equal(lowPowerOnBoard(true, null), true, "arriving at the platform, before following starts");
  const waiting = onBoardStart(0);
  assert.equal(lowPowerOnBoard(true, waiting), true);
  // Out of NoMa: "Next stop: Union Station" is said, and high accuracy comes back with it.
  const near = onBoardStep(LEG, { ...waiting, boardedAt: 0, at: 3 }, 500_000, fix(north(5000), 50, 500_000));
  assert.equal(near.state.saidNext, true);
  assert.equal(lowPowerOnBoard(true, near.state), false);
  assert.equal(lowPowerOnBoard(true, { saidNext: false, done: true }), false);
  // At NoMa, the stop before the rider's: high accuracy already, so the fix that tells NoMa left comes in time.
  const atNoma = onBoardStep(LEG, { ...waiting, boardedAt: 0, at: 3 }, 500_000, fix(north(4800), 50, 500_000));
  assert.equal(atNoma.state.saidNext, false);
  assert.equal(lowPowerOnBoard(true, atNoma.state), false);
  assert.equal(lowPowerOnBoard(false, waiting), false, "the walk after");
});

test("on a U-shaped line, a live train's track tells its way, not where it ends (Stephen, 2026-11-08)", () => {
  // Gallery Place to Tenleytown on the Red Line toward Shady Grove: Glenmont lies nearer Tenleytown than Gallery
  // Place does, so by where it ends a Glenmont train looked like it went the ride's way.
  const groups = [{ lines: ["Red Line"], toward: "Shady Grove" }];
  const gallery: [number, number] = [-77.0219, 38.8983];
  const tenley: [number, number] = [-77.0795, 38.9479];
  const stops = [
    { name: "Gallery Pl-Chinatown", point: gallery },
    { name: "Tenleytown-AU", point: tenley },
  ];
  const glenmont: [number, number] = [-77.0535, 39.0617];
  const shady: [number, number] = [-77.1652, 39.1199];
  const grosvenor: [number, number] = [-77.1038, 39.0294];
  const farragut: [number, number] = [-77.0397, 38.9036];
  const live = [
    { line: "Red Line", toward: "Shady Grove", end: shady, track: "B01:2", minutes: [0] },
    { line: "Red Line", toward: "Glenmont", end: glenmont, track: "B01:1", minutes: [0, 6] },
    // The ride's way, signed short of the end but past the stop to get off: it makes the ride.
    { line: "Red Line", toward: "Grosvenor", end: grosvenor, track: "B01:2", minutes: [5] },
    // The ride's way, but turning back before Tenleytown: skipped.
    { line: "Red Line", toward: "Farragut North", end: farragut, track: "B01:2", minutes: [2] },
  ];
  assert.deepEqual(liveForBoarding(live, groups, stops), [
    { line: "Red Line", toward: "Shady Grove", minutes: 0 },
    { line: "Red Line", toward: "Grosvenor", minutes: 5 },
  ]);
  // No train to Shady Grove live: the Glenmont trains' track is the other way all the same; a train with no known end
  // on the ride's track is not shown.
  const noShady = live.filter((train) => train.toward !== "Shady Grove");
  assert.deepEqual(liveForBoarding([...noShady, { line: "Red Line", toward: "Train", track: "B01:2", minutes: [1] }], groups, stops), [
    { line: "Red Line", toward: "Grosvenor", minutes: 5 },
  ]);
  // With no track, its sign names the line's other end (its place alone passed for the ride's way).
  const untracked = live.map(({ track: _track, ...train }) => train);
  assert.ok(!liveForBoarding(untracked, groups, stops).some((train) => train.toward === "Glenmont"));
});

test("weak GPS is not said in a station on the way to or from a train (Stephen, 2026-11-08)", () => {
  const station: LonLat = [-77.0795, 38.9479];
  const away: LonLat = [-77.0795, 38.96];
  const train = { kind: "transit" as const, leg: { ...LEG, stops: [{ ...LEG.stops[0], point: station }, ...LEG.stops.slice(1)] } };
  const walkOut = walkPart({ coordinates: [station, away], turns: [], to: null })!;
  const walkIn = walkPart({ coordinates: [away, station], turns: [], to: null })!;
  const line = { arrived: true, end: null };
  // On the train, and off it until the walk's first good fix up top.
  const after: OnwardPart[] = [train, walkOut];
  assert.equal(gpsQuietHere(after, onwardStart(after, 0), line, null), true);
  const outState = { index: 1, since: 0, board: null, walk: { ...onwardStart([walkOut], 0).walk!, goodFix: null } };
  assert.equal(gpsQuietHere(after, outState, line, station, 60_000), true);
  // No good fix all the way: quiet only so long, then a walk's weak GPS is told as any walk's.
  assert.equal(gpsQuietHere(after, outState, line, station, 6 * 60_000), false);
  const up = { ...outState, walk: { ...outState.walk, goodFix: { point: away, accuracyM: 8, speedMs: 1.4, headingDeg: null, at: 1 } } };
  assert.equal(gpsQuietHere(after, up, line, away), false);
  // Walking in: only once the last good fix was near the station.
  const before: OnwardPart[] = [walkIn, train];
  assert.equal(gpsQuietHere(before, onwardStart(before, 0), line, away), false);
  assert.equal(gpsQuietHere(before, onwardStart(before, 0), line, [-77.0795, 38.949]), true);
  // Riding (or walking) the line to the station itself.
  assert.equal(gpsQuietHere([train], null, { arrived: false, end: station }, [-77.0795, 38.949]), true);
  assert.equal(gpsQuietHere([train], null, { arrived: false, end: station }, away), false);
  // No transit at all: never.
  assert.equal(gpsQuietHere([walkOut], onwardStart([walkOut], 0), line, station), false);
});

test("'Next stop' with no fix after the stop before the rider's: said once the train has stood there DWELL_S (Stephen, 2026-11-14)", () => {
  // A Wi-Fi fix on NoMa's platform, then nothing (the tunnel): said DWELL_S after reaching NoMa, not on the way in.
  const s = { ...onBoardStart(0), boardedAt: 0, at: 3, fixAt: 590_000 };
  const at = onBoardStep(LEG, s, 600_000, fix(north(4790), 60, 600_000));
  assert.equal(at.state.at, 4);
  assert.deepEqual(at.said, []);
  assert.deepEqual(onBoardStep(LEG, at.state, 600_000 + DWELL_S * 1000 - 1000).said, []);
  const left = onBoardStep(LEG, at.state, 600_000 + DWELL_S * 1000);
  assert.deepEqual(left.said, ["Next stop: Union Station. Get off there."]);
  assert.deepEqual(onBoardStep(LEG, left.state, 640_000).said, []);
});

test("Where am I? said on coming back to the screen past the line: the train followed, not the walk's 'You have arrived' (Stephen, 2026-11-14)", () => {
  const parts = onwardOf([{ ...STEP, mode: "walk", route_line: false, coordinates: [] }, STEP], 0);
  const arrived = () => ({ shown: ["You have arrived at the end of the route."], spoken: "You have arrived at the end of the route." });
  const t0 = 1_000_000;
  const waiting = rideWhere(true, parts, onwardStart(parts, t0), arrived, t0);
  assert.ok(!/arrived/i.test(waiting.spoken), waiting.spoken);
  assert.match(waiting.spoken, /Get off at Union Station/);
  // Still on the line, or everything after it done: the line's own answer.
  assert.equal(rideWhere(false, parts, null, () => ({ shown: ["On F St NE."], spoken: "On F St NE." }), t0).spoken, "On F St NE.");
  assert.equal(rideWhere(true, parts, { ...onwardStart(parts, t0), index: parts.length }, arrived, t0).spoken, "You have arrived at the end of the route.");
});

test("a last walk has arrived by the way left along it, not as the crow flies; indoors a rough fix still arrives", () => {
  // 60 m north, 50 m east, 40 m north to the door.
  const east = (e: number, n: number): [number, number] => [north(n)[0] + e / (111_195 * Math.cos((north(n)[1] * Math.PI) / 180)), north(n)[1]];
  const line = [east(0, 0), east(0, 60), east(50, 60), east(50, 100)];
  const part = walkPart({ coordinates: line, turns: [], to: null });
  assert.ok(part?.kind === "walk");
  const [parts, model] = [[part], part.model];
  let ms = 0;
  const walk = (points: [number, number][], accuracyM = 8) => {
    let s = onwardStart(parts, (ms = 0));
    const said: string[] = [];
    for (const p of points) {
      const out = onwardStep(parts, s, (ms += 3000), fix(p, accuracyM, ms), "full");
      s = out.state;
      said.push(...out.said);
    }
    return said;
  };
  const upTo = (m: number) => Array.from({ length: Math.floor(m / 4) + 1 }, (_, i) => pointAt(model, i * 4));
  // 20 m and more before the last corner, 38 m from the door as the crow flies; at the corner, 40 m of walking left.
  assert.deepEqual(walk(upTo(112)), []);
  assert.deepEqual(walk(upTo(130)), [ARRIVED_SAID]);
  // Indoors: the walk's last fixes rough, and stopped 35 m short of the door.
  assert.deepEqual(walk(upTo(116), 40), [ARRIVED_SAID]);
  // A door off the line: 35 m to the side of the walk's end, not placed on it from where they left it.
  assert.deepEqual(walk([...upTo(100), east(84, 70), east(84, 85)]), [ARRIVED_SAID]);
});

test("off a train to a dock by the station: rough fixes from the platform do not end the walk, the first good ones up top do", () => {
  const out = walkPart({ coordinates: [north(6000), north(6034)], turns: [], to: "7th & F St NW", seconds: 60 } as never)!;
  const parts: OnwardPart[] = [{ kind: "transit", leg: LEG }, out];
  let s = { index: 1, since: 0, board: null, walk: walkStart() } as ReturnType<typeof onwardStart>;
  const go = (m: number, acc: number, at: number) => (s = onwardStep(parts, s, at, fix(north(m), acc, at), "full").state);
  // A minute on the platform and the stairs, by Wi-Fi.
  for (let t = 2; t <= 60; t += 2) go(6010, 100, t * 1000);
  assert.equal(s.index, 1, "still on the way out");
  for (const [m, t] of [[6010, 62], [6020, 66], [6030, 70], [6034, 74]] as const) go(m, 8, t * 1000);
  assert.equal(s.index, 2, "at the dock");
});

test("a walk whose line goes round to the front: standing at the back door is arriving, waiting for a light on the way is not", () => {
  const at = (e: number, n: number): [number, number] => [-77 + e / 86_600, 38.9 + n / 111_200];
  // Past the building's side, round it and back: at the back door, 28 m from the end, some 200 m of the line are left.
  const round = [[0, 0], [100, 0], [100, 60], [160, 60], [160, 0], [130, 0]].map(([e, n]) => at(e, n));
  const part = walkPart({ coordinates: round, turns: [], to: null } as unknown as Parameters<typeof walkPart>[0])!;
  const stand = (e: number, thenBeats: number) => {
    let state = onwardStart([part], 0);
    const said: string[] = [];
    let now = 0;
    const step = (fix: Parameters<typeof onwardStep>[3]) => {
      const out = onwardStep([part], state, now, fix, "full");
      state = out.state;
      said.push(...out.said);
    };
    for (let x = 0; x <= e; x += 2, now += 1500) step({ point: at(x, 0), accuracyM: 6, speedMs: 1.3, headingDeg: 90, at: now });
    // Stopped: the phone sends no fix, and only the clock ticks.
    for (let i = 0; i < thenBeats; i += 1) {
      now += 1000;
      step(null);
    }
    return said.length;
  };
  assert.equal(stand(100, 20), 0, "a pause");
  assert.equal(stand(100, 40), 1, "stood at the door");
  assert.equal(stand(50, 90), 0, "a light farther back");
});

/** A walk of `lengthM` from the train to a bus stop, or (`last`) to the door, with these turns: how far on, and whether a crossing. */
function shortWalk(lengthM: number, turns: { m: number; cross?: boolean }[], last = false) {
  const walk = stepOf("walk", {
    coordinates: [north(6400 - lengthM), north(6400)],
    turns: turns.map(({ m, cross }) => ({ movement: cross ? "cross" : "left", street: cross ? "M Street" : "Oak Street", control: cross ? "signal" : null, busy: false, slip: false, point: north(6400 - lengthM + m) })) as never,
  });
  const parts = onwardOf([stepOf("walk", { route_line: true }), STEP, walk, ...(last ? [] : [BUS])], 0);
  let s = { ...onwardStart(parts, 0), index: 1, walk: walkStart() };
  let ms = 0;
  const heard: string[] = [];
  return {
    parts,
    heard,
    over: () => s.index !== 1,
    /** A fix `m` along the walk, `seconds` after the last; null: only the clock. */
    go: (m: number | null, accuracy = 8, seconds = 3) => {
      ms += seconds * 1000;
      const out = onwardStep(parts, s, ms, m === null ? null : fix(north(6400 - lengthM + m), accuracy, ms), "full");
      s = out.state as typeof s;
      heard.push(...out.events.map((e) => e.spoken), ...out.said);
    },
  };
}

test("a walk is not over with a crossing or turn ahead on good fixes, however near its end it starts", () => {
  for (const { lengthM, turns } of [
    { lengthM: 60, turns: [{ m: 40, cross: true }] },
    { lengthM: 266, turns: [{ m: 106 }, { m: 240, cross: true }] },
    // A narrow street, its far curb the stop's.
    { lengthM: 60, turns: [{ m: 52, cross: true }] },
    { lengthM: 60, turns: [{ m: 55 }] },
  ]) {
    for (const last of [false, true]) {
      const walk = shortWalk(lengthM, turns, last);
      const crossing = turns[turns.length - 1];
      for (let m = 0; m <= lengthM; m += 2) {
        walk.go(m);
        if (m < crossing.m - (crossing.cross ? 0 : 5)) assert.ok(!walk.over(), `${lengthM} m: over ${m} m along`);
      }
      const words = crossing.cross ? /^Cross M Street at the signal\.$/ : /^Left now onto Oak Street\.$/;
      assert.ok(walk.over(), `${lengthM} m, ${last}: ${walk.heard.join(" | ")}`);
      const said = walk.heard.findIndex((line) => words.test(line));
      assert.ok(said >= 0, walk.heard.join(" | "));
      const end = last ? walk.heard.indexOf(ARRIVED_SAID) : walk.heard.length;
      assert.ok(end > said && walk.heard.slice(end + 1).length === 0, walk.heard.join(" | "));
    }
  }
});

test("waiting for the light at a walk's last crossing is not arriving, nor is one rough fix there; its time still ends it", () => {
  const door = shortWalk(60, [{ m: 40, cross: true }], true);
  for (let m = 0; m <= 38; m += 2) door.go(m);
  for (let i = 0; i < 80; i += 1) door.go(null, 0, 1);
  assert.ok(!door.over(), door.heard.join(" | "));
  const stop = shortWalk(60, [{ m: 40, cross: true }]);
  stop.go(0, 120);
  assert.ok(!stop.over(), "a rough fix before any good one");
  for (let m = 0; m <= 30; m += 2) stop.go(m);
  stop.go(30, 120);
  assert.ok(!stop.over(), "a rough fix between good ones");
  for (let i = 0; i < 8; i += 1) stop.go(30, 120);
  assert.ok(stop.over(), "rough fixes alone");
  const timed = shortWalk(60, [{ m: 40, cross: true }]);
  timed.go(0);
  timed.go(null, 0, 180 * 1.5 + 180);
  assert.ok(timed.over(), "its time");
});

test("resumed on the platform with the train late: a fix is waited for, then the timetable counts from the departure, not the resume", () => {
  const leg = onBoardLeg(STEP)!;
  const planned = leg.waitS * 1000;
  // The page back 100 s after the planned departure, its last fix long before.
  const back = planned + 100_000;
  const past = { index: 0, since: 0, walk: null, board: onBoardStart(0) };
  const resumed = onwardResumed(past, back)!.board!;
  const late = onBoardStep(leg, onBoardStep(leg, resumed, back).state, back + 60_000).state;
  assert.equal(late.boardedAt, null, "still waiting for a fix");
  const there = onBoardStep(leg, late, back + 70_000, fix(leg.stops[0].point, 30, back + 70_000)).state;
  assert.equal(onBoardStep(leg, there, back + STALE_MS + 1000).state.boardedAt, null, "seen on the platform");
  // Really on board, no fix below ground: as if the page had never closed.
  const none = onBoardStep(leg, late, back + STALE_MS).state;
  const never = onBoardStep(leg, onBoardStart(0), back + STALE_MS).state;
  assert.equal(none.boardedAt, planned);
  assert.deepEqual([none.at, none.left], [never.at, never.left]);
  // Boarding already seen: the timetable goes on at once.
  const aboard = { ...past, board: { ...onBoardStart(0), boardedAt: planned } };
  assert.equal(onBoardStep(leg, onwardResumed(aboard, back + 400_000)!.board!, back + 400_000).state.at, onBoardStep(leg, aboard.board, back + 400_000).state.at);
});

test("off a train to a bus: the walk between them waits till the train slows, then is followed as any walk", () => {
  // The way out runs along the track, from 140 m short of the stop to 10 m short of it, a turn on the way.
  const bus = { ...LEG, bus: true, line: "D80", stops: [{ name: "Curb", point: north(5990), after_s: 0 }, { name: "Far", point: north(9000), after_s: 600 }] };
  const walk = walkPart({ coordinates: [north(5860), north(5930), north(5990)], turns: [{ movement: "left", street: "F St", point: north(5930) }], to: null } as unknown as Parameters<typeof walkPart>[0], 60)!;
  const parts: OnwardPart[] = [{ kind: "transit", leg: LEG, step: 0 }, walk, { kind: "transit", leg: bus, step: 2 }] as unknown as OnwardPart[];
  let s = onwardStart(parts, 0);
  let now = 0;
  const go = (from: number, to: number, speedMs: number) => {
    const said: string[] = [];
    for (let m = from; m <= to; m += speedMs) {
      const out = onwardStep(parts, s, (now += 1000), { point: north(m), accuracyM: 8, speedMs, headingDeg: 0, at: now }, "full");
      s = out.state;
      said.push(...out.said, ...out.events.map((e) => e.spoken));
    }
    return said;
  };
  const riding = go(0, 5985, 15);
  assert.equal(riding.at(-1), "Get off here: Union Station.", riding.slice(-3).join(" | "));
  assert.equal(s.index, 1, "the walk, not yet the bus");
  // Carried past, then no fix: the walk's time (1.5 times the plan and 3 minutes) counts from the last of the moving train.
  const carried = go(6000, 9000, 15);
  assert.ok(!carried.some((line) => /Board/.test(line)), carried.join(" | "));
  assert.equal(onwardStep(parts, s, now + 200_000, null, "full").state.index, 1);
  const walking = go(5862, 5990, 1.4);
  assert.match(walking.at(-1)!, /Get off at Far\.$/);
  assert.equal(s.index, 2);
});

test("off a bus, the walk's cues wait for walking pace at the stop, or a while at that pace anywhere, longest before the stop", () => {
  const parts = onwardOf([stepOf("walk", { route_line: true }), BUS, stepOf("walk", { coordinates: [north(7200), north(7300)], turns: [{ movement: "left", street: "K Street", point: north(7215) }] as never })], 0);
  const go = (track: [number, number][]) => {
    let s = { ...onwardStart(parts, 0), index: 1, walk: walkStart() };
    return track.map(([m, speedMs], i) => {
      const out = onwardStep(parts, s, (i + 1) * 5000, { ...fix(north(m), 5, (i + 1) * 5000), speedMs }, "full");
      s = out.state as typeof s;
      return !!s.walk?.goodFix;
    });
  };
  // Slowing, held at a light 40 m short, on to the stop, then on foot.
  assert.deepEqual(go([[7100, 6], [7160, 0], [7160, 0], [7185, 5], [7198, 4]]), [false, false, false, false, false]);
  assert.equal(go([[7160, 0], [7185, 5], [7201, 1], [7201, 1], [7201, 1]]).at(-1), false);
  assert.equal(go([[7160, 0], [7185, 5], [7201, 1], [7201, 1], [7201, 1], [7203, 1], [7205, 1], [7208, 1], [7210, 1]]).at(-1), true);
  // Held at the light for half a minute; put down there, it is a minute.
  assert.equal(go([[7100, 6], [7160, 0], [7160, 0], [7160, 0], [7160, 0], [7160, 0], [7160, 0], [7185, 5]]).at(-1), false);
  assert.deepEqual(go(Array.from({ length: 14 }, (_, i): [number, number] => [7160 + i, 1])).map((on, i) => (on ? i : 0)).filter(Boolean), [12, 13]);
});

test("off a bus, the last walk only a few yards, to a dock or the finish: over as the bus slows to a walk by its stop; one to another bus is not", () => {
  const walk = (m: number) => stepOf("walk", { coordinates: [north(7200), north(7200 + m)] });
  const next = { ...BUS, stops: BUS.stops!.map((stop, i) => ({ ...stop, point: north(7212 + i * 400) })), coordinates: [north(7212), north(8012)] };
  for (const [steps, over] of [[[walk(12)], true], [[walk(200)], false], [[walk(12), next], false]] as const) {
    const parts = onwardOf([stepOf("walk", { route_line: true }), BUS, ...steps], 0);
    let s: OnwardState = { ...onwardStart(parts, 0), index: 1, walk: walkStart() };
    for (const [i, [m, speedMs]] of ([[7100, 10], [7185, 6], [7198, 2], [7200, 0], [7200, 0]] as const).entries()) {
      if (i < 3) assert.equal(s.index, 1);
      s = onwardStep(parts, s, (i + 1) * 3000, { ...fix(north(m), 5, (i + 1) * 3000), speedMs }, "full").state;
    }
    assert.equal(s.index, over ? 2 : 1);
  }
});

test("off a train with a bus to walk to: a Wi-Fi fix on the platform ends no walk; at the stop, the bus is said", () => {
  // The bus stops 90 m from the station, within a rough fix's reach.
  const near = { ...BUS, text: "Board bus D80.", stops: BUS.stops!.map((stop, i) => ({ ...stop, point: north(6090 + i * 400) })), coordinates: [north(6090), north(6490), north(6890)] };
  const parts = onwardOf([stepOf("walk", { route_line: true }), stepOf("enter", { seconds: 120 }), STEP, stepOf("exit"), stepOf("walk", { text: "Walk 2 min to the stop at Bus 0.", seconds: 120, to: "the stop at Bus 0", coordinates: [north(6000), north(6090)] }), near], 0);
  let s = { ...onwardStart(parts, 0), index: 1, walk: walkStart() };
  const go = (m: number, accuracy: number, at: number) => {
    const out = onwardStep(parts, s, at, fix(north(m), accuracy, at), "full");
    s = out.state as typeof s;
    return out.said.join(" ");
  };
  assert.equal(go(6050, 150, 5000), "");
  assert.equal(s.index, 1, "one rough fix");
  // Carried on to the next station, six minutes there and back on its Wi-Fi.
  for (let at = 10_000; at <= 360_000; at += 10_000) go(7300, 150, at);
  assert.equal(s.index, 1, "carried past");
  let said = "";
  for (let i = 0; i <= 70; i += 1) said += go(6000 + Math.min(90, i * 1.3), 8, 400_000 + i * 1000);
  assert.equal(s.index, 2);
  assert.match(said, /D80/);
});

test("the line, its way and where to get off are said once on the platform, after the way in", () => {
  const part = onwardOf([stepOf("walk", { route_line: true }), stepOf("enter", { seconds: 120 }), STEP], 0)[0] as OnwardPart & { kind: "transit" };
  let s = onBoardStart(0);
  const said: [number, string][] = [];
  for (let at = 0; at <= 235_000; at += 5000) {
    const out = onBoardStep(part.leg, s, at, null);
    s = out.state;
    out.said.forEach((text) => said.push([at, text]));
  }
  assert.deepEqual(said, [[120_000, "Red Line toward Shady Grove. Get off at Union Station."]]);
});

test("a bus: the next stop is said once it has left the one before, however long it stood there; a bike on its rack with the stop", () => {
  const stops = [0, 600, 1200].map((m, i) => ({ name: `Bus ${i}`, point: north(m), after_s: i * 60 }));
  const leg = onBoardLeg({ ...STEP, mode: "bus", lines: ["D80"], stops, coordinates: stops.map((stop) => stop.point) })!;
  let s = onBoardStart(0);
  let at = 0;
  const go = (m: number) => {
    const out = onBoardStep(leg, s, (at += 1000), fix(north(m), 8, at));
    s = out.state;
    return out.said;
  };
  const said: string[] = [];
  for (let m = 0; m <= 600; m += 10) said.push(...go(m));
  for (let i = 0; i < 40; i += 1) said.push(...go(600));
  assert.deepEqual(said, []);
  for (let m = 600; m <= 660; m += 10) said.push(...go(m));
  assert.equal(said.length, 1);
  assert.match(said[0], /^Next stop: Bus 2\. Press the stop button/);
  for (let m = 660; m <= 1200; m += 10) said.push(...go(m));
  assert.equal(said.slice(1).join(" "), "Get off here: Bus 2. Take your bike off the rack.");
});

test("a stop the feed gives no name: a sentence without one, never a gap", () => {
  const stops = STEP.stops!.map((stop, i, all) => (i === 1 || i === all.length - 1 ? { ...stop, name: i === 1 ? "" : " " } : stop));
  const leg = onBoardLeg({ ...STEP, stops })!;
  assert.deepEqual([leg.stops[1].name, leg.stops[leg.stops.length - 1].name], ["Bus stop", "your stop"]);
});
