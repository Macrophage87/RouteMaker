// The stop to get off by the phone's own fixes: "Get off here" is said there whatever the last hop's length, the train's
// speed and how often fixes come; a stray fix far on, and a bus's way back along the same street, are still not taken.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { onBoardLeg, type OnBoardState } from "./onBoard.ts";
import { onBoardFrom, onBoardStart, onBoardStep } from "./onBoardStep.ts";

const MILE = 1609.34;
const north = (m: number): LonLat => [-76.6, 39 + m / 111_195];

/** A leg through stops at `along` metres of a street folded back on itself at `turnM` (never, by default). */
function legOf(along: number[], afterS: number[], bus = false, turnM = Infinity) {
  const at = (m: number) => north(m <= turnM ? m : 2 * turnM - m);
  const step = { mode: bus ? "bus" : "rail", lines: ["Penn Line"], wait_s: 0, toward: "North", with_bike: false, stops: along.map((m, i) => ({ name: `S${i}`, point: at(m), after_s: afterS[i] })) } as unknown as TransitStep;
  return { leg: onBoardLeg(step)!, at };
}

/** Rides it with a fix every `everyS`, the train at `where(t)` metres; what is said and when. */
function ride(built: ReturnType<typeof legOf>, where: (t: number) => number, everyS: number, untilS: number, accuracyM = 10) {
  let state: OnBoardState = onBoardStart(0);
  const said: { t: number; text: string }[] = [];
  for (let t = 1; t <= untilS; t += 1) {
    const fix = t % everyS === 0 ? { point: built.at(where(t)), accuracyM, speedMs: null, headingDeg: null, at: t * 1000 } : null;
    const out = onBoardStep(built.leg, state, t * 1000, fix);
    state = out.state;
    for (const text of out.said) said.push({ t, text });
  }
  return { said, state };
}

for (const everyS of [1, 15, 60]) {
  test(`a fix each ${everyS} s: "Get off here" at the stop, hops of 0.5 to 8 miles at 25 to 80 mph`, () => {
    for (const mph of [25, 40, 56, 67, 80]) {
      for (const miles of [0.5, 0.8, 1, 1.5, 2, 2.3, 2.6, 3, 5, 8]) {
        const v = mph * 0.44704;
        const hop = miles * MILE;
        const DOORS = 60;
        const left = 1500 / v + DOORS;
        const there = left + hop / v;
        // The timetable is an hour behind, so only the fixes can say it.
        const built = legOf([0, 1500, 1500 + hop], [0, 3600, 7200]);
        const { said } = ride(built, (t) => (t < 1500 / v ? t * v : t < left ? 1500 : Math.min(1500 + hop, 1500 + (t - left) * v)), everyS, Math.ceil(there) + 200);
        const off = said.find((s) => s.text === "Get off here: S2.");
        const what = `${miles} mi at ${mph} mph: ${JSON.stringify(said)}`;
        assert.ok(off, what);
        assert.equal(said.length, 2, what);
        assert.equal(said[0].text, "Next stop: S2. Get off there.", what);
        // Not before it (150 m short counts as there), and by the second fix after it.
        assert.ok(off.t >= there - 151 / v - 1 && off.t <= there + 2 * everyS + 1, `${what}; there at ${there}`);
      }
    }
  });
}

test("one stray fix down the line moves nothing on, sure of itself or not", () => {
  const built = legOf([0, 1500, 5000, 9000], [0, 100, 300, 500]);
  for (const accuracyM of [40, 400]) {
    let state = { ...onBoardStart(0) };
    const v = 15;
    for (let t = 1; t <= 120; t += 1) state = onBoardStep(built.leg, state, t * 1000, { point: north(t * v), accuracyM: 10, speedMs: v, headingDeg: null, at: t * 1000 }).state;
    assert.equal(state.at, 1);
    const stray = onBoardStep(built.leg, state, 121_000, { point: north(9000), accuracyM, speedMs: null, headingDeg: null, at: 121_000 });
    assert.equal(stray.state.at, 1);
    assert.deepEqual(stray.said, []);
    assert.equal(stray.state.fixAt, state.fixAt, "not taken as where the train is");
  }
});

test("a bus out and back along one street: nothing on the way out past the stop's other side, \"Get off here\" on the way back", () => {
  // Turns round at 2,000 m; the rider gets off at 3,600 m, across the street from the stop at 400 m.
  const along = [0, 400, 800, 1200, 1600, 2400, 2800, 3200, 3600];
  const v = 8;
  const built = legOf(along, along.map((m) => 3600 + m), true, 2000);
  for (const everyS of [1, 15]) {
    const { said } = ride(built, (t) => Math.min(3600, t * v), everyS, 600);
    assert.equal(said.length, 2, JSON.stringify(said));
    assert.ok(said[0].t * v > 3200 && said[0].t * v < 3700, JSON.stringify(said));
    assert.equal(said[1].text, "Get off here: S8.");
    assert.ok(said[1].t * v >= 3400 && said[1].t * v < 4000, JSON.stringify(said));
  }
});

/** A leg whose track goes `points` (east, north, in metres), its stops at some of them. */
function bentLeg(points: [number, number][], stopsAt: number[], afterS: number[], mode = "rail") {
  const place = ([x, y]: [number, number]): LonLat => [-76.6 + x / (111_195 * Math.cos((39 * Math.PI) / 180)), 39 + y / 111_195];
  const track = points.map(place);
  const step = { mode, lines: ["Penn Line"], wait_s: 0, toward: "North", with_bike: false, coordinates: track, stops: stopsAt.map((p, i) => ({ name: `S${i}`, point: track[p], after_s: afterS[i] })) } as unknown as TransitStep;
  /** The place `m` metres along the track. */
  const at = (m: number): LonLat => {
    let left = m;
    for (let i = 1; i < points.length; i += 1) {
      const [a, b] = [points[i - 1], points[i]];
      const long = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (left <= long || i === points.length - 1) return place([a[0] + ((b[0] - a[0]) * Math.min(left, long)) / long, a[1] + ((b[1] - a[1]) * Math.min(left, long)) / long]);
      left -= long;
    }
    return track[0];
  };
  return { leg: onBoardLeg(step)!, at };
}

test("a line that bends into the rider's stop: \"Get off here\" within 150 m of it along the track, not where a straight line would have it", () => {
  // From S1 the track goes 4 km north, then comes round to S2 from the side: 1,000 m east, 300 m back south.
  const built = bentLeg([[0, 0], [0, 2000], [0, 6000], [500, 6000], [1000, 5700]], [0, 1, 4], [0, 3600, 7200]);
  const lengthM = 6000 + 500 + Math.hypot(500, 300);
  const v = 15;
  const { said } = ride(built, (t) => Math.min(lengthM, t * v), 1, Math.ceil(lengthM / v) + 60);
  assert.deepEqual(said.map((s) => s.text), ["Next stop: S2. Get off there.", "Get off here: S2."]);
  const short = lengthM - said[1].t * v;
  assert.ok(short <= 151 && short >= 100, `${Math.round(short)} m short`);
});

/** `t` seconds on, a fix at `m` metres or none: the state after, and what is said. */
function feed(built: ReturnType<typeof legOf>, state: OnBoardState, t: number, m: number | null, accuracyM = 10) {
  return onBoardStep(built.leg, state, t * 1000, m === null ? null : { point: built.at(m), accuracyM, speedMs: null, headingDeg: null, at: t * 1000 });
}

test("a train that comes late, after the timetable had the rider on board: back to waiting on two fixes at the stop, then followed as it runs", () => {
  const built = legOf([0, 2000, 4000, 6000], [0, 120, 240, 360]);
  let state = onBoardStart(0);
  // No fix on the way in: by the timetable the train has left and is two stops on.
  for (let t = 1; t <= 260; t += 1) state = feed(built, state, t, null).state;
  assert.equal(state.at, 2);
  // One fix at the boarding stop may be a stray one; the next one agrees.
  state = feed(built, state, 261, 10).state;
  assert.equal(state.at, 2);
  state = feed(built, state, 262, 15).state;
  assert.equal(state.boardedAt, null);
  assert.equal(state.at, 0);
  // The train comes at 400 s and does 15 m/s.
  const said: { t: number; text: string }[] = [];
  for (let t = 263; t <= 900; t += 1) {
    const out = feed(built, state, t, Math.min(6000, Math.max(10, (t - 400) * 15)));
    state = out.state;
    for (const text of out.said) said.push({ t, text });
  }
  assert.deepEqual(said.map((s) => s.text), ["Next stop: S3. Get off there.", "Get off here: S3."]);
  assert.ok(said[1].t >= 400 + 5800 / 15, JSON.stringify(said));
});

test("a train running late, seen by fixes and then lost underground: the timetable goes on from where it was, not from its planned time", () => {
  const built = legOf([0, 2000, 4000, 6000, 8000], [0, 120, 240, 360, 480]);
  let state = onBoardStart(0);
  // Half the speed of the plan.
  for (let t = 1; t <= 400; t += 1) state = feed(built, state, t, t * 8).state;
  assert.equal(state.at, 1, "3,200 m on");
  // Then no fixes. Due at the rider's stop at 480 s by the plan; from here it is 288 s more.
  const said: { t: number; text: string }[] = [];
  for (let t = 401; t <= 900; t += 1) {
    const out = feed(built, state, t, null);
    state = out.state;
    for (const text of out.said) said.push({ t, text });
  }
  const off = said.find((s) => s.text.startsWith("S4 should be about now"));
  assert.ok(off && off.t > 640 && off.t < 710, JSON.stringify(said));
});

test("first seen on board between two stops: the timetable counts from where the train is, not from the stop behind it", () => {
  const built = legOf([0, 2000, 4000], [0, 120, 240]);
  const state = feed(built, onBoardStart(0), 100, 500).state;
  assert.equal(Math.round(state.boardedAt! / 1000), 70);
});

test("early for a timed train with no fix underground: not on board by the timetable before the train's own time", () => {
  const { leg } = legOf([0, 2000, 4000], [0, 120, 240]);
  const start = Date.parse("2026-11-03T18:20:00-05:00");
  const leaves = Date.parse("2026-11-03T18:39:00-05:00");
  const boardedBy = (over: Partial<typeof leg>) => {
    let state = onBoardStart(start);
    for (let at = start; state.boardedAt === null; at += 5000) state = onBoardStep({ ...leg, waitS: 300, ...over }, state, at).state;
    return state.boardedAt;
  };
  assert.equal(boardedBy({ departs: "6:39 pm", everyMin: null }), leaves);
  // One that has gone, and a train every few minutes: the planned wait.
  assert.equal(boardedBy({ departs: "6:15 pm", everyMin: null }), start + 300_000);
  assert.equal(boardedBy({ departs: "6:39 pm", everyMin: 6 }), start + 300_000);
});

test("on the other line that goes there too, seen by rough fixes underground: no \"Get off\" by the planned line's timetable", () => {
  const built = legOf([0, 2000, 4000, 6000], [0, 120, 240, 360]);
  // Its way round is 3 km to the side and takes 900 s; a Wi-Fi fix, 300 m out, each minute.
  const aside = (m: number): LonLat => [north(m)[0] + (m > 0 && m < 6000 ? 3000 : 0) / (111_195 * Math.cos((39 * Math.PI) / 180)), north(m)[1]];
  let state = onBoardStart(0);
  const said: { t: number; text: string }[] = [];
  for (let t = 1; t <= 960; t += 1) {
    const fix = t % 60 === 0 ? { point: aside(Math.min(6000, (t * 6000) / 900)), accuracyM: 300, speedMs: null, headingDeg: null, at: t * 1000 } : null;
    const out = onBoardStep(built.leg, state, t * 1000, fix);
    state = out.state;
    for (const text of out.said) said.push({ t, text });
  }
  assert.ok(said.every((s) => s.t >= 900), JSON.stringify(said));
  assert.equal(said.at(-1)?.text, "Get off here: S3.");
});

test("said to be on the bus by mistake: a good fix behind on its way quiets the timetable, and back at the boarding stop it is waited for", () => {
  // Said between the fourth and fifth stops, 300 m apart, then ridden back to the first at 10 mph.
  const { leg, at } = legOf([0, 300, 600, 900, 1200, 1500], [0, 60, 120, 180, 240, 300], true);
  let state = onBoardFrom(leg, at(1000), 0);
  const said: string[] = [];
  const goes = (t: number, m: number) => {
    const out = onBoardStep(leg, state, t * 1000, { point: at(m), accuracyM: 8, speedMs: 4.5, headingDeg: null, at: t * 1000 });
    state = out.state;
    said.push(...out.said);
  };
  let t = 0;
  for (let m = 1000; m > 200; m -= 4.5) goes((t += 1), m);
  assert.deepEqual(said, []);
  assert.ok(state.awayAt, "the timetable says nothing of this rider");
  for (let m = 200; t < 420; m -= 4.5) goes((t += 1), Math.max(0, m));
  assert.deepEqual(said, []);
  assert.equal(state.boardedAt, null);
  // The bus there: followed from its first stop.
  for (let m = 0; m < 1500; m += 9) goes((t += 1), m);
  assert.deepEqual(said, ["Next stop: S5. Press the stop button to get off there.", "Get off here: S5."]);
});
