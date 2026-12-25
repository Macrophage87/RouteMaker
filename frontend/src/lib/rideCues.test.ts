// What Ride's voice and card do with a cue beyond its words: what is kept until said, a walk's small line, the end held for a turn.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { END_HELD_MS, nextAction, rideModel, startState, step, type RideEvent, type RideState } from "./navigate.ts";
import { keptUntilSaid, walkBeside } from "./rideCues.ts";

const M = 111_195;
const KX = M * Math.cos((38.9 * Math.PI) / 180);
const at = (east: number, north = 0): LonLat => [-77 + east / KX, 38.9 + north / M];
const entry = (kind: string, from_m: number, to_m: number, extra: Record<string, unknown> = {}) => ({ kind, from_m, to_m, from_mi: 0, to_mi: 0, street: "A Street", tier: 1, facility: null, text: "A Street.", turn: null, ...extra });
const turned = (from_m: number, to_m: number, street: string, movement: string) => entry("stretch", from_m, to_m, { street, text: `${movement === "left" ? "Left" : "Right"} onto ${street}.`, turn: { movement, onto: street, control: null, severity: null } });
/** 400 m east on A Street, then `north` m up B Street. */
const model = (north: number, extra: unknown[] = []) =>
  rideModel({ geometry: { type: "LineString", coordinates: [at(0), at(400), at(400, north)] }, distance_m: 400 + north, duration_s: 100, leg_ends: [2], stress_spans: [], steps: [], description: [entry("stretch", 0, 400), turned(400, 400 + north, "B Street", "left"), ...extra] } as unknown as RouteResponse);
type Model = ReturnType<typeof model>;

/** Fixes a second apart at `points`. */
function ride(m: Model, points: LonLat[], from: RideState = startState(), t0 = 0, accuracyM = 5) {
  let state = from;
  const events: RideEvent[] = [];
  points.forEach((point, i) => {
    const out = step(m, state, { point, accuracyM, speedMs: 4, headingDeg: null, at: t0 + (i + 1) * 1000 }, "full");
    state = out.state;
    events.push(...out.events);
  });
  return { state, events };
}
const east = (from: number, to: number, by = 4) => Array.from({ length: Math.floor((to - from) / by) + 1 }, (_, i) => at(from + i * by));

test("a walk's words said late give what is left of it, and near its end nothing", () => {
  const { events } = ride(model(300, [entry("walk", 0, 150)]), east(0, 40));
  const walk = events.find((e) => e.cue?.kind === "walk")!;
  assert.ok(walk, events.map((e) => e.spoken).join(" | "));
  assert.equal(walk.respoken!(50), "Walk your bike for 350 feet.");
  assert.equal(walk.respoken!(145), null);
});

test("a ride begun inside a walk is told so, with what is left", () => {
  const { events } = ride(model(300, [entry("walk", 0, 200)]), east(100, 160));
  assert.ok(events.some((e) => /^Walk your bike for \d+ feet\.$/.test(e.spoken)), events.map((e) => e.spoken).join(" | "));
});

test("the turn leads the card where a walk starts by it, the walk on the small line until its end", () => {
  const m = model(300, [entry("walk", 390, 500)]);
  const cue = nextAction(m, 100)!;
  assert.equal(cue.kind, "turn");
  assert.match(walkBeside(m, 100, cue)!.text, /^Walk your bike for 360 ft/);
  const inside = walkBeside(m, 450, nextAction(m, 450)!)!;
  assert.equal(inside.inside, true);
  assert.match(inside.text, /^Walk your bike for 160 ft/);
  assert.equal(walkBeside(m, 505, nextAction(m, 505)!), null);
  // Far from any turn the walk leads, as before.
  assert.equal(nextAction(model(300, [entry("walk", 200, 230)]), 100)!.kind, "walk");
});

test("in the last metre before a corner the card keeps its turn", () => {
  const m = model(300);
  for (const progress of [398, 399, 399.5, 400, 403]) assert.equal(nextAction(m, progress)!.street, "B Street", String(progress));
});

test("a busy road crossed, a walk and a stop reached are kept until said; a turn is not", () => {
  const event = (kind: string, more: object = {}) => ({ cue: { kind }, urgent: false, ...more }) as unknown as RideEvent;
  assert.equal(keptUntilSaid(event("crossing")), true);
  assert.equal(keptUntilSaid(event("walk")), true);
  assert.equal(keptUntilSaid(event("stop", { urgent: true, phase: "arrive" })), true);
  assert.equal(keptUntilSaid(event("turn")), false);
  assert.equal(keptUntilSaid(event("turn", { urgent: true, phase: "now" })), false);
});

test("not arrived with the last turn still ahead; arrived once it is made", () => {
  const m = model(12);
  const before = ride(m, east(200, 396));
  assert.equal(before.state.arrived, false);
  const after = ride(m, [at(400, 3), at(400, 7)], before.state, 60_000);
  assert.equal(after.state.arrived, true);
});

test("never stranded at the end: a rider who stops short of the last turn arrives after a while, on rough fixes too", () => {
  const m = model(12);
  const before = ride(m, [...east(200, 396), at(396), at(396)]).state;
  assert.ok(before.endHeldAt);
  const still = (accuracyM: number, ms: number) => step(m, before, { point: at(396), accuracyM, speedMs: 0, headingDeg: null, at: before.endHeldAt! + ms }, "full");
  assert.equal(still(5, END_HELD_MS - 1000).state.arrived, false);
  for (const accuracy of [5, 200]) {
    const out = still(accuracy, END_HELD_MS);
    assert.equal(out.state.arrived, true, String(accuracy));
    assert.match(out.events[0].spoken, /You have arrived/);
  }
});
