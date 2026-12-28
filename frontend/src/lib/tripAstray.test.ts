// A trip that does not go as planned, by made-up fixes: carried past a change, the wrong train, off a stop early, a train
// caught late, the phone away for two trains, one wrong Wi-Fi fix, another way into the station, a phone clock that is wrong.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import type { TransitDeparture, TransitStep } from "./api.ts";
import { boardSaid } from "./boardSaid.ts";
import { countdown, noteArrived, phoneTime, stationNow } from "./departure.ts";
import type { LonLat } from "./geo.ts";
import { rideModel, startState, type RideFix } from "./navigate.ts";
import { onBoardLeg, STALE_MS, type OnBoardLeg } from "./onBoard.ts";
import { onBoardStart, onBoardStep } from "./onBoardStep.ts";
import { OFF_TRAIN_START, offRule, offTrainStep } from "./offTrain.ts";
import type { OnwardPart, OnwardState } from "./onward.ts";
import { gettingOff, missedNow, onwardFrom, onwardStart, onwardStep } from "./onwardFollow.ts";
import type { RideTrip } from "./rideTrip.ts";
import { goneIn, tripRideStart } from "./tripRide.ts";
import { boardingNext } from "./transitCard.ts";
import { walkModel } from "./walkCues.ts";
import { straight } from "../testSupport/trainRide.tsx";

/** `east` and `north` metres from the station of the change. */
const at = (east: number, north = 0): LonLat => [-77 + east / (111_195 * Math.cos((38.9 * Math.PI) / 180)), 38.9 + north / 111_195];
const T0 = Date.parse("2026-11-03T18:20:00-05:00");
const fix = (point: LonLat, s: number, speedMs: number | null = null, accuracyM = 8): RideFix => ({ point, accuracyM, speedMs, headingDeg: null, at: T0 + s * 1000 });

/** A leg through these stops, `everyS` apart, along its track. */
function leg(names: string[], points: LonLat[], over: Partial<TransitStep> = {}, everyS = 120): OnBoardLeg {
  const track = points.flatMap((p, i) => (i === 0 ? [p] : [1, 2, 3, 4].map((k): LonLat => [points[i - 1][0] + ((p[0] - points[i - 1][0]) * k) / 4, points[i - 1][1] + ((p[1] - points[i - 1][1]) * k) / 4])));
  return onBoardLeg({ mode: "metro", lines: ["Red Line"], system: "Metro", wait_s: 240, toward: "Glenmont", with_bike: false, coordinates: track, stops: names.map((name, i) => ({ name, point: points[i], after_s: i * everyS })), ...over } as unknown as TransitStep)!;
}
// Red from the west to Center, then Orange from Center to the south.
const RED = leg(["West", "Middle", "Center"], [at(-4000), at(-2000), at(0)]);
const ORANGE = leg(["Center", "Second", "Third", "South"], [at(0), at(0, -2000), at(0, -4000), at(0, -6000)], { lines: ["Orange Line"], toward: "Largo" });
const CHANGE: OnwardPart[] = [{ kind: "transit", leg: RED }, { kind: "transit", leg: ORANGE }];

/** Fixes each second along `ways` ([from, to, metres a second]; standing at 0 for `s` seconds), from `state`; what is said and missed. */
function go(parts: readonly OnwardPart[], state: OnwardState, startS: number, ways: { from: LonLat; to?: LonLat; ms?: number; s: number; accuracyM?: number }[], says = true) {
  let s = startS;
  const said: string[] = [];
  for (const { from, to = from, ms = 0, s: forS, accuracyM = 8 } of ways) {
    for (let i = 1; i <= forS; i += 1) {
      s += 1;
      const p: LonLat = [from[0] + ((to[0] - from[0]) * i) / forS, from[1] + ((to[1] - from[1]) * i) / forS];
      const out = onwardStep(parts, state, T0 + s * 1000, fix(p, s, says ? ms : null, accuracyM), "full");
      state = out.state;
      said.push(...out.said, ...(out.missed ? [out.missed] : []));
    }
  }
  return { state, said, s };
}
const waitingAt = (parts: readonly OnwardPart[], index: number) => onwardFrom(parts, index, T0);

test("carried past a change: never on board the next line by how far to its side, and the stop passed is said and held", () => {
  const past = go(CHANGE, waitingAt(CHANGE, 1), 0, [{ from: at(0), to: at(560), ms: 14, s: 40 }, { from: at(560), s: 60 }]);
  assert.equal(past.state.board?.boardedAt, null);
  assert.deepEqual(past.said, ["You may have passed Center. Get off and go back, or plan again."]);
  assert.equal(missedNow(past.state)?.name, "Center");
  // Back at Center by one Wi-Fi fix, and on the right train from there.
  const back = go(CHANGE, past.state, past.s, [{ from: at(100), s: 1, accuracyM: 200 }]);
  assert.equal(missedNow(back.state), null);
  const on = go(CHANGE, back.state, back.s, [{ from: at(0), to: at(0, -1500), ms: 15, s: 100 }]);
  assert.notEqual(on.state.board?.boardedAt, null);
  assert.deepEqual(on.said, []);
});

test("asleep past the last stop, in a browser that gives no speed: said by how fast the fixes go; a cyclist off there is not told", () => {
  const off = { from: at(0, -6000), ms: 0, s: 20 };
  const done = go(CHANGE, waitingAt(CHANGE, 1), 0, [{ from: at(0), to: at(0, -6000), ms: 15, s: 400 }], false);
  assert.equal(done.state.index, 2);
  assert.deepEqual(go(CHANGE, done.state, done.s, [off, { from: at(0, -6000), to: at(0, -8000), ms: 14, s: 143 }], false).said, ["You may have passed South. Get off and go back, or plan again."]);
  assert.deepEqual(go(CHANGE, done.state, done.s, [off, { from: at(0, -6000), to: at(0, -8000), ms: 6, s: 333 }], false).said, []);
});

test("no fix all the way on the last train, then up on the street by bike: not told of the stop as passed", () => {
  const done = go(CHANGE, waitingAt(CHANGE, 1), 0, [{ from: at(0), to: at(0, -6000), ms: 15, s: 400 }], false);
  const one = go(CHANGE, { ...done.state, pace: { point: at(-4000), accuracyM: 8, at: T0, ms: 0 } }, done.s, [{ from: at(0, -6430), to: at(0, -6800), ms: 5, s: 74 }], false);
  assert.deepEqual(one.said, []);
});

test("the wrong way, or the other line, at a train's speed: the last stop they were at, to go back to; a cyclist going by is not told", () => {
  const wrongWay = go(CHANGE, waitingAt(CHANGE, 0), 0, [{ from: at(-4000), s: 30 }, { from: at(-4000), to: at(-7000), ms: 18, s: 166 }]);
  assert.deepEqual(wrongWay.said, ["You may have passed West. Get off and go back, or plan again."]);
  const otherLine = go(CHANGE, waitingAt(CHANGE, 1), 0, [{ from: at(0), to: at(0, -4000), ms: 18, s: 222 }, { from: at(0, -4000), to: at(3000, -4000), ms: 18, s: 166 }]);
  assert.deepEqual(otherLine.said, ["You may have passed Third. Get off and go back, or plan again."]);
  // On board already, off at a city train's speed.
  const slower = go(CHANGE, waitingAt(CHANGE, 1), 0, [{ from: at(0), to: at(0, -4000), ms: 18, s: 222 }, { from: at(0, -4000), to: at(3000, -4000), ms: 10, s: 300 }]);
  assert.deepEqual(slower.said, ["You may have passed Third. Get off and go back, or plan again."]);
  const cyclist = go(CHANGE, waitingAt(CHANGE, 0), 0, [{ from: at(-4000), to: at(-7000), ms: 8, s: 375 }]);
  assert.deepEqual(cyclist.said, []);
  // The right train, every stop of it.
  const right = go(CHANGE, waitingAt(CHANGE, 0), 0, [{ from: at(-4000), to: at(0), ms: 18, s: 222 }, { from: at(0), s: 60 }, { from: at(0), to: at(0, -6000), ms: 18, s: 333 }]);
  assert.equal(right.state.index, 2);
  assert.ok(!right.said.some((line) => line.includes("passed")), right.said.join(" | "));
});

test("off a stop early, at a rider's pace to where the next one leaves, or on the street at the last stop after a frozen place: followed from there", () => {
  const bus = leg(["A", "B", "C"], [at(-4000, 800), at(-1500, 800), at(-300, 800)], { mode: "bus", lines: ["C51"], coordinates: [] });
  const parts: OnwardPart[] = [{ kind: "transit", leg: bus }, { kind: "walk", model: walkModel({ coordinates: [at(-300, 800), at(0)], turns: [], to: "Center" })!, to: "Center", seconds: 600 }, { kind: "transit", leg: ORANGE }];
  const early = go(parts, waitingAt(parts, 0), 0, [{ from: at(-4000, 800), to: at(-1500, 800), ms: 12, s: 208 }, { from: at(-1500, 800), to: at(0), ms: 4, s: 425 }]);
  const there = go(parts, early.state, early.s, [{ from: at(0), s: 30 }]);
  assert.equal(there.state.index, 2);
  assert.deepEqual([...early.said, ...there.said].filter((line) => line.startsWith("Orange")), ["Orange Line toward Largo. Get off at South."]);
  // On the bus's own street, held there, it is still the bus.
  const held = go(parts, waitingAt(parts, 0), 0, [{ from: at(-4000, 800), to: at(-700, 800), ms: 12, s: 275 }, { from: at(-700, 800), s: 120 }]);
  assert.equal(held.state.index, 0);
  // The phone had them at Middle all the way; then up at South.
  const frozen = go(CHANGE, waitingAt(CHANGE, 0), 0, [{ from: at(-4000), to: at(-2000), ms: 18, s: 111 }, { from: at(-2000), s: 600 }, { from: at(20, -6000), s: 30 }]);
  assert.equal(frozen.state.index, 2);
  assert.deepEqual(frozen.said.filter((line) => line.includes("passed")), []);
  assert.equal(frozen.said.at(-1), "Get off here: South.");
});

test("a bus that turns a corner before the last stop, in slow traffic: Get off here is said", () => {
  for (const [east, north, ms, lightS] of [[300, 300, 4, 40], [150, 200, 6, 25], [500, 100, 5, 0]]) {
    const bus = leg(["A", "B", "C"], [at(-400), at(0), at(east, north)], { mode: "bus", lines: ["C51"], coordinates: [] }, 70);
    const parts: OnwardPart[] = [{ kind: "transit", leg: bus }, { kind: "walk", model: walkModel({ coordinates: [at(east, north), at(east, north + 200)], turns: [], to: null })!, to: null, seconds: 150 }];
    const ride = go(parts, waitingAt(parts, 0), 0, [{ from: at(-400), s: 10 }, { from: at(-400), to: at(0), ms: 8, s: 50 }, { from: at(0), s: 12 }, { from: at(0), to: at(east), ms, s: Math.round(east / ms) }, { from: at(east), s: lightS }, { from: at(east), to: at(east, north), ms, s: Math.round(north / ms) }]);
    assert.ok(ride.said.includes("Get off here: C."), `${east} ${north}: ${ride.said.join(" | ")}`);
  }
});

test("past the last stop, only what goes faster than a rider was carried there; a cyclist riding off is not told", () => {
  const parts: OnwardPart[] = [{ kind: "transit", leg: RED }];
  const done = go(parts, waitingAt(parts, 0), 0, [{ from: at(-4000), to: at(0), ms: 18, s: 222 }]);
  assert.equal(done.state.index, 1);
  assert.deepEqual(go(parts, done.state, done.s, [{ from: at(0), to: at(900), ms: 5, s: 180, accuracyM: 35 }]).said, []);
  assert.deepEqual(go(parts, done.state, done.s, [{ from: at(0), to: at(1800), ms: 15, s: 120 }]).said, ["You may have passed Center. Get off and go back, or plan again."]);
});

test("off a bus or ferry, riding on by fixes that may be 60 m out: not told of its stop as passed; carried on at its speed, told", () => {
  for (const over of [{ bus: true }, { ferry: true }]) {
    const parts: OnwardPart[] = [{ kind: "transit", leg: { ...RED, track: null, ...over } }];
    const done = onwardFrom(parts, 1, T0);
    const on = (ms: number) => go(parts, done, 0, [{ from: at(0), to: at(ms * 120), ms, s: 120, accuracyM: 60 }]).said;
    assert.deepEqual(on(5), []);
    assert.deepEqual(on(15), ["You may have passed Center. Get off and go back, or plan again."]);
  }
});

test("a timed train still ahead at the station leaves at its own time, however little is left to spare", () => {
  const timed = { ...RED, waitS: 900, departs: "6:25 pm", everyMin: null };
  const boardedAt = (sinceMs: number) => {
    let state = onBoardStart(sinceMs);
    for (let now = sinceMs; state.boardedAt === null; now += 5000) state = onBoardStep(timed, state, now).state;
    return state.boardedAt;
  };
  assert.equal(boardedAt(T0), T0 + 300_000);
  assert.equal(boardedAt(T0 - 1_200_000), T0 + 300_000);
  // Gone already: the planned wait for one after it.
  assert.equal(boardedAt(T0 + 360_000), T0 + 360_000 + 900_000);
});

test("the phone away for two trains: the second is followed from when the first got in, not from when it wakes", () => {
  const woke = T0 + 2_400_000;
  const boarded = { ...onBoardStart(T0), boardedAt: T0, at: 0, fixAt: T0 };
  let state = onwardStep(CHANGE, { ...onwardStart(CHANGE, T0), board: boarded }, woke, null, "full").state;
  assert.equal(state.index, 1);
  assert.equal(state.since, T0 + 240_000);
  state = onwardStep(CHANGE, state, woke + 1000, null, "full").state;
  assert.equal(state.index, 2);
});

test("after minutes underground one wrong Wi-Fi fix at a station ahead moves nothing on; a second there does", () => {
  const long = leg(["A", "B", "C", "D", "E"], [at(0), at(1500), at(3000), at(4500), at(6000)]);
  const boarded = { ...onBoardStart(T0), boardedAt: T0, at: 1, fixAt: T0 + 130_000, seen: { alongM: 1600, at: T0 + 130_000 } };
  const one = onBoardStep(long, boarded, T0 + 300_000, fix(at(6000), 300, null, 60));
  assert.deepEqual([one.state.at, one.said, one.state.done], [1, [], false]);
  const two = onBoardStep(long, one.state, T0 + 325_000, fix(at(5990), 325, null, 60));
  assert.deepEqual(two.said, ["Get off here: E."]);
  // Where the timetable has the train about there, one will do, as will one good fix.
  assert.deepEqual(onBoardStep(long, boarded, T0 + 420_000, fix(at(6000), 420, null, 60)).said, ["Get off here: E."]);
  assert.deepEqual(onBoardStep(long, boarded, T0 + 300_000, fix(at(6000), 300, null, 10)).said, ["Get off here: E."]);
});

test("a train ahead of the timetable with one Wi-Fi fix in each station: right from the second one on", () => {
  const long = leg(["A", "B", "C", "D", "E"], [at(0), at(1500), at(3000), at(4500), at(6000)]);
  // Its timetable begun four minutes late.
  let state = { ...onBoardStart(T0), boardedAt: T0 + 240_000, at: 0 };
  const said: string[] = [];
  for (const [i, s] of [[2, 250], [3, 370], [4, 490]]) {
    const out = onBoardStep(long, state, T0 + s * 1000, fix(at(i * 1500), s, null, 70));
    state = out.state as typeof state;
    if (i > 2) assert.equal(state.at, i);
    said.push(...out.said);
  }
  assert.equal(said.at(-1), "Get off here: E.");
});

test("a ride beside the line and back before the train comes: waiting again, whatever the timetable makes of it", () => {
  const out = go(CHANGE, waitingAt(CHANGE, 0), 0, [{ from: at(-4000), to: at(-3100), ms: 7, s: 128 }]);
  assert.notEqual(out.state.board?.boardedAt, null);
  const back = go(CHANGE, out.state, out.s, [{ from: at(-3100), to: at(-4000), ms: 7, s: 128 }]);
  assert.equal(back.state.board?.boardedAt, null);
  // Boarded for real after it, from there.
  assert.equal(go(CHANGE, back.state, back.s, [{ from: at(-4000), to: at(0), ms: 18, s: 222 }]).said.filter((line) => line.startsWith("Get off here")).length, 1);
});

test("Get off here leaves the card a minute after it is said, though rough fixes hold the walk to the bus back", () => {
  const bus = leg(["Stop", "Next"], [at(300), at(3000)], { mode: "bus", lines: ["D80"] });
  const parts: OnwardPart[] = [{ kind: "transit", leg: RED }, { kind: "walk", model: walkModel({ coordinates: [at(0), at(300)], turns: [], to: "Stop" })!, to: "Stop", seconds: 240 }, { kind: "transit", leg: bus }];
  const got = go(parts, waitingAt(parts, 0), 0, [{ from: at(-4000), to: at(-100), ms: 18, s: 216 }]);
  assert.equal(got.state.index, 1);
  assert.ok(gettingOff(parts, got.state, T0 + got.s * 1000));
  const later = go(parts, got.state, got.s, [{ from: at(-300), s: 90, accuracyM: 120 }]);
  assert.equal(later.state.index, 1);
  assert.equal(gettingOff(parts, later.state, T0 + later.s * 1000), null);
});

test("the last walk's time over, a good fix on its line short of the end: not arrived till there, or till no fix comes", () => {
  const parts: OnwardPart[] = [{ kind: "walk", model: walkModel({ coordinates: [at(0), at(0, 300)], turns: [], to: null })!, to: null, seconds: 60 }];
  const slow = go(parts, onwardStart(parts, T0), 0, [{ from: at(0), to: at(0, 180), ms: 0.6, s: 300 }]);
  assert.equal(slow.state.index, 0);
  assert.equal(onwardStep(parts, slow.state, T0 + 300_000 + STALE_MS + 1000, null, "full").state.index, 1);
  assert.ok(go(parts, slow.state, slow.s, [{ from: at(0, 180), to: at(0, 290), ms: 1.3, s: 85 }]).said.length === 1);
});

test("a bus ridden one stop still says to press the button; a slow ferry is boarded once off along its line", () => {
  const bus = leg(["A", "B"], [at(0), at(400)], { mode: "bus", lines: ["C51"] });
  const one: OnwardPart[] = [{ kind: "transit", leg: bus }];
  assert.deepEqual(go(one, waitingAt(one, 0), 0, [{ from: at(0), s: 60 }, { from: at(0), to: at(400), ms: 9, s: 44 }]).said, ["Next stop: B. Press the stop button to get off there.", "Get off here: B."]);
  const ferry: OnwardPart[] = [{ kind: "transit", leg: leg(["Wharf", "Old Town"], [at(0), at(0, -8000)], { mode: "ferry", lines: ["Water Taxi"] }) }];
  assert.equal(go(ferry, waitingAt(ferry, 0), 0, [{ from: at(0), s: 60 }]).state.board?.boardedAt, null);
  assert.notEqual(go(ferry, waitingAt(ferry, 0), 0, [{ from: at(0), to: at(0, -200), ms: 2, s: 100 }]).state.board?.boardedAt, null);
});

test("a bus held short of the stop, or at it with its doors shut: nobody is off; walking off it, or riding on past it, is", () => {
  const bus = leg(["A", "B", "C"], [at(-3000), at(-900), at(0)], { mode: "bus", lines: ["C51"], coordinates: [] });
  const off = (ways: [LonLat, LonLat, number, number][]) => {
    let state = OFF_TRAIN_START;
    let s = 0;
    for (const [from, to, ms, forS] of ways)
      for (let i = 1; i <= forS; i += 1) {
        s += 1;
        const here = fix([from[0] + ((to[0] - from[0]) * i) / forS, from[1] + ((to[1] - from[1]) * i) / forS], s, ms);
        state = offTrainStep(state, here, true, offRule(bus, here, state));
        if (state.off) return s;
      }
    return null;
  };
  assert.equal(off([[at(-83), at(-83), 0, 45]]), null);
  // Its streets are not known: round a corner from the stop, off the straight line between the two, it is held too.
  assert.equal(off([[at(-200, 120), at(-200, 120), 0, 45], [at(-200, 120), at(0, 120), 6, 33], [at(0, 120), at(0), 6, 20]]), null);
  // Round the block, it comes to the stop from beyond: held there, or slow all the way, nobody is off either.
  assert.equal(off([[at(110, 30), at(110, 30), 0, 45], [at(110, 30), at(0), 5, 22]]), null);
  assert.equal(off([[at(150, 40), at(0), 4, 39]]), null);
  assert.equal(off([[at(0), at(0), 0, 15], [at(0), at(1200), 11, 110]]), null);
  assert.equal(off([[at(0), at(0), 0, 60]]), 31);
  // In a queue 25 m short, then creeping up: the doors are not open yet.
  assert.equal(off([[at(-25), at(-25), 0, 25], [at(-25), at(0), 1.5, 17], [at(0), at(0), 0, 10]]), null);
  assert.ok(off([[at(0), at(0), 0, 10], [at(0), at(200, 40), 5, 41]])! < 40);
  // Stopped 25 m past the stop and 21 m to its side, a bike taken off the rack, then ridden off; or ridden back along the bus's street.
  assert.ok((off([[at(-200, 21), at(25, 21), 7, 32], [at(25, 21), at(25, 21), 0, 28], [at(25, 21), at(400, 21), 5, 75]]) ?? Infinity) < 70);
  assert.ok((off([[at(-200), at(0), 7, 29], [at(0), at(0), 0, 22], [at(0), at(-400), 5, 80]]) ?? Infinity) < 62);
  // Round a block 40 m from the stop, then held 45 m beyond it: not at it yet.
  assert.equal(off([[at(-200, 40), at(45, 40), 7, 35], [at(45, 40), at(45), 7, 6], [at(45), at(45), 0, 45]]), null);
});

const line = rideModel(straight([at(-6000, 1500), at(-4300, 1500), at(-4300, 200)]));
const toRed = { onward: [{ kind: "walk", model: walkModel({ coordinates: [at(-4300, 200), at(-4000)], turns: [], to: "West" })!, to: "West", seconds: 300 }, { kind: "transit", leg: RED }], shareBike: true } as unknown as RideTrip;
const inAt = (trip: RideTrip, lastGood: LonLat | null, last: RideFix | null, nowS: number) =>
  goneIn(line, trip, { ...tripRideStart(trip), ride: { ...startState(), fix: last }, lastGood: lastGood && { point: lastGood, at: T0 } }, T0, T0 + nowS * 1000);

test("the first station reached by another way than the line's end: the dock ridden past, Start ride pressed on the platform or aboard", () => {
  const byBike = inAt(toRed, at(-4010, 30), fix(at(-4010, 30), 0), 120);
  assert.equal(byBike?.index, 1);
  assert.equal(byBike?.ride.arrived, true);
  assert.deepEqual(byBike?.events.map((e) => e.spoken), ["Red Line toward Glenmont. Get off at Center."]);
  assert.equal(inAt(toRed, at(-4010, 30), fix(at(-4010, 30), 0), 30), null);
  assert.equal(inAt(toRed, at(-4300, 900), fix(at(-4300, 900), 0), 600), null);
  // Only Wi-Fi fixes, at the station or along its line.
  assert.equal(inAt(toRed, null, fix(at(-4050, 60), 90, null, 180), 91)?.index, 1);
  assert.equal(inAt(toRed, null, fix(at(-1500, 40), 90, null, 180), 91)?.index, 1);
  // Good ones along it at a train's speed, not a rider's by the tracks.
  assert.equal(inAt(toRed, at(-1500), fix(at(-1500), 90, 18), 91)?.index, 1);
  assert.equal(inAt(toRed, at(-1500), fix(at(-1500), 90, 9), 91), null);
  // At home, and on the way.
  assert.equal(inAt(toRed, null, fix(at(-6000, 1500), 90, null, 180), 91), null);
  assert.equal(inAt(toRed, null, fix(at(-4300, 900), 90, null, 180), 91), null);
  // Walking to the dock of a share bike's trip: come to the station another way, or only seen on the train's way at home.
  const toDock = { ...toRed, approach: { at: at(-6000, 1500) } } as unknown as RideTrip;
  assert.equal(inAt(toDock, at(-4010, 30), fix(at(-4010, 30), 0), 120)?.index, 1);
  assert.equal(inAt(toDock, null, fix(at(-1500, 500), 90, null, 180), 91), null);
  const byStation = { ...toDock, onward: [toRed.onward![0], { kind: "transit", leg: leg(["West", "B"], [at(-6000, 1400), at(0)]) }] } as RideTrip;
  assert.equal(inAt(byStation, at(-6000, 1420), fix(at(-6000, 1420), 0), 600), null);
  const bus = { ...toRed, onward: [toRed.onward![0], { kind: "transit", leg: leg(["West", "B"], [at(-4000), at(0)], { mode: "bus" }) }] } as RideTrip;
  assert.equal(inAt(bus, at(-4000), fix(at(-4000), 0), 600), null);
});

const DEPARTS = { departs: "6:40 pm", departs_at: "2026-11-03T18:40:00-05:00", planned_at: "2026-11-03T18:20:00-05:00", system: "Metro", source: "scheduled" } as unknown as TransitDeparture;
afterEach(() => noteArrived(DEPARTS, T0));

test("a phone clock five minutes off: the card, the words and the timetable go by the station's", () => {
  for (const off of [-300_000, 300_000]) {
    noteArrived({ ...DEPARTS }, T0 + off);
    assert.equal(stationNow(T0 + off), T0);
    assert.equal(phoneTime(T0), T0 + off);
    const card = boardingNext({ ...RED, everyMin: null }, DEPARTS as never, { trains: [], asOf: null }, T0 + off);
    assert.equal(card.next, "20 min");
    // Four minutes before it leaves; and two minutes after, not named any more.
    const part = { kind: "transit", leg: { ...RED, everyMin: null }, departure: DEPARTS} as unknown as OnwardPart & { kind: "transit" };
    assert.match(boardSaid(part, T0 + 16 * 60_000 + off), /Departs 6:40/);
    assert.ok(!boardSaid(part, T0 + 22 * 60_000 + off).includes("6:40"));
  }
  // The seconds an answer takes, or an old fixture, are no wrong clock.
  noteArrived({ ...DEPARTS }, T0 + 40_000);
  assert.equal(stationNow(T0), T0);
  noteArrived({ ...DEPARTS }, T0 + 9 * 86_400_000);
  assert.equal(stationNow(T0), T0);
  // Nor an answer read long after it was asked for: a slow plan, or the page asleep meanwhile. Its countdown has run since.
  const late = { ...DEPARTS, spare_s: 600 } as TransitDeparture;
  noteArrived(late, T0 + 600_000, T0 - 2000);
  assert.equal(stationNow(T0), T0);
  assert.equal(countdown(late, T0 + 600_000).toDepartS, 600);
  // A slow phone with a slow plan is still slow.
  noteArrived({ ...DEPARTS }, T0 - 290_000, T0 - 310_000);
  assert.equal(stationNow(T0 - 290_000), T0);
});
