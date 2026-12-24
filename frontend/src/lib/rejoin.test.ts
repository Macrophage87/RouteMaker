// The way back to the planned route when a re-plan finds none (lib/rejoin.ts; the owner, 2026-10-17).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { DescriptionEntry, RouteResponse, RouteResult, StressSpan } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { REPLAN_REJOIN, REPLAN_REJOIN_AHEAD, UTURN_START, replanKept, replanPoints, replanTold, rideModel, uturnStep } from "./navigate.ts";
import { LEFT_AHEAD_M, LEFT_BEHIND_M, REJOIN_AHEAD_M, WAY_BACK_STEP_M, joinRoutes, leftStretch, rejoinTargets, rejoinsFirst, ridesChosenRoute, startsWayBack, steadyPoint, triesWayBack, wayBackRoute, wayBackShown } from "./rejoin.ts";
import { usableSpans } from "./routeColours.ts";

const M_PER_DEG = 111_195;
const LAT = 38.9;
const KX = M_PER_DEG * Math.cos((LAT * Math.PI) / 180);

/** A point `east` and `north` metres from the origin. */
function at(east: number, north: number): LonLat {
  return [-77.05 + east / KX, LAT + north / M_PER_DEG];
}

function stretch(from: number, to: number, street: string, extra: Partial<DescriptionEntry> = {}): DescriptionEntry {
  return { kind: "stretch", from_m: from, to_m: to, from_mi: from / 1609.344, to_mi: to / 1609.344, street, tier: 1, facility: null, turn: null, text: street, ...extra };
}

function span(from: number, to: number, tier: number): StressSpan {
  return { from_m: from, to_m: to, tier, facility: null };
}

function route(coordinates: LonLat[], description: DescriptionEntry[], spans: StressSpan[], extra: Partial<RouteResponse> = {}): RouteResponse {
  const distance = description.length ? description[description.length - 1].to_m : 0;
  return {
    preset: "standard",
    variant: "standard",
    geometry: { type: "LineString", coordinates },
    distance_m: distance,
    duration_s: distance / 5,
    climb_m: 0,
    descent_m: 0,
    stress_m: {} as RouteResponse["stress_m"],
    attribution: [],
    leg_ends: [coordinates.length - 1],
    description,
    stress_spans: spans,
    ...extra,
  } as RouteResponse;
}

/** East 1,000 m on A Street, then left (north) 1,000 m on B Street. */
function planned(): RouteResponse {
  return route(
    [at(0, 0), at(500, 0), at(1000, 0), at(1000, 500), at(1000, 1000)],
    [
      stretch(0, 1000, "A Street"),
      stretch(1000, 2000, "B Street", { turn: { movement: "left", onto: "B Street", control: "signal", severity: null } }),
    ],
    [span(0, 1000, 1), span(1000, 2000, 3)],
  );
}

/** The way back: from 200 m north of A Street, south on a side street, then left onto A Street. */
function leg(to: number): RouteResponse {
  return route(
    [at(600, 200), at(600, 0), at(to, 0)],
    [
      stretch(0, 200, "Side Street"),
      stretch(200, 200 + (to - 600), "A Street", { turn: { movement: "left", onto: "A Street", control: "stop", severity: null } }),
    ],
    [span(0, 200, 2), span(200, 200 + (to - 600), 1)],
  );
}

const close = (a: number, b: number, tol = 2) => assert.ok(Math.abs(a - b) <= tol, `${a} is not about ${b}`);

test("the way back aims a little past the line's nearest point ahead of the rider, then further along, never past the end", () => {
  const model = rideModel(planned());
  // Off A Street at 300 m along, now 200 m north of its 600 m mark.
  const targets = rejoinTargets(model, 300, at(600, 200));
  assert.deepEqual(targets.map((t) => Math.round(t.atM)), [600 + REJOIN_AHEAD_M, 1200, 2000]);
  close(targets[1].point[0], at(1000, 200)[0], 1e-6);
  // Nothing ahead: nothing to aim for.
  assert.deepEqual(rejoinTargets(model, model.lengthM, at(600, 200)), []);
});

test("the way back never aims past a stop not yet reached, so none is skipped", () => {
  const withStop = route(
    planned().geometry.coordinates,
    [...(planned().description ?? []), { ...stretch(1500, 1500, "Stop 1"), kind: "via", via: 1, street: null }],
    planned().stress_spans ?? [],
  );
  const targets = rejoinTargets(rideModel(withStop), 300, at(1200, 1600));
  assert.ok(targets.length > 0);
  assert.ok(targets.every((t) => t.atM <= 1500.01), JSON.stringify(targets));
});

test("joined: where the route turns round at a signal is the way back's own, else the planned route's while still ahead", () => {
  const turning = { ...planned(), turns_at_m: 900 };
  // Joined at 700 m, 300 m of way back first: the planned turn is 500 m along.
  close(joinRoutes(leg(700), turning, 700, new Map()).turns_at_m ?? -1, 500);
  assert.equal(joinRoutes(leg(700), { ...turning, turns_at_m: 200 }, 700, new Map()).turns_at_m, null, "behind the join: gone");
  close(joinRoutes({ ...leg(700), turns_at_m: 150 }, planned(), 700, new Map()).turns_at_m ?? -1, 150);
  assert.equal(joinRoutes(leg(700), planned(), 700, new Map()).turns_at_m, null);
});

test("joined: planned on the phone where either part still ridden was", () => {
  assert.equal(joinRoutes({ ...leg(700), offline: true }, planned(), 700, new Map()).offline, true);
  assert.equal(joinRoutes(leg(700), { ...planned(), offline: true }, 700, new Map()).offline, true);
  assert.equal(joinRoutes(leg(700), planned(), 700, new Map()).offline, false);
  assert.equal(joinRoutes(leg(2000), { ...planned(), offline: true }, 2000, new Map()).offline, false, "nothing of the planned route left");
});

test("joined: the way back, its turn onto the route, then the planned route from there with its own turns", () => {
  const joined = joinRoutes(leg(700), planned(), 700, new Map());
  const line = joined.geometry.coordinates;
  assert.deepEqual(line[0], at(600, 200));
  assert.deepEqual(line[line.length - 1], at(1000, 1000));
  close(joined.distance_m, 300 + 1300);
  const model = rideModel(joined);
  close(model.lengthM, 1600);
  const turns = model.cues.filter((c) => c.kind === "turn");
  assert.deepEqual(turns.map((c) => c.street), ["A Street", "B Street"]);
  close(turns[0].atM, 200);
  // B Street's left turn: 300 m of A Street ridden after joining it at 700 m.
  close(turns[1].atM, 600);
  // Joined part way along A Street: the planned route's turn onto it is not said again.
  const a = (joined.description ?? []).filter((e) => e.street === "A Street");
  assert.equal(a[a.length - 1].turn, null);
  // A stretch the planned route turned onto, joined part way: its turn and its words both go.
  const turnedOnto = joinRoutes(leg(1200), planned(), 1200, new Map());
  const b = (turnedOnto.description ?? []).find((e) => e.street === "B Street");
  assert.equal(b?.turn, null);
  assert.equal(b?.text, "Continue on B Street.");
  assert.equal(model.cues[model.cues.length - 1].kind, "end");
});

test("joined: the planned route's time marks are not stretched over the joined line; its time is spread evenly", () => {
  const joined = joinRoutes(leg(700), { ...planned(), time_marks: [[0, 0], [0.5, 100], [0.5, 115], [1, 300]] }, 700, new Map());
  assert.equal(joined.time_marks, null);
  assert.equal(rideModel(joined).timeline, undefined);
});

test("joined: the stress sections meet end to end over the whole line, the way back's then the planned route's", () => {
  const joined = joinRoutes(leg(700), planned(), 700, new Map());
  assert.ok(usableSpans(joined.stress_spans));
  const spans = joined.stress_spans ?? [];
  assert.deepEqual(spans.map((s) => s.tier), [2, 1, 1, 3]);
  close(spans[spans.length - 1].to_m, 1600);
  close(spans[2].from_m, 300);
  close(spans[3].from_m, 600);
});

test("joined: the stops ahead keep their places and take their numbers in the new plan's points", () => {
  // Start, stop 1 at 500 m (passed), stop 2 at 1,500 m, end.
  const points: LonLat[] = [at(0, 0), at(500, 0), at(1000, 500), at(1000, 1000)];
  const description: DescriptionEntry[] = [
    stretch(0, 1000, "A Street"),
    { ...stretch(500, 500, "Stop 1"), kind: "via", via: 1, street: null },
    stretch(1000, 2000, "B Street", { turn: { movement: "left", onto: "B Street", control: "signal", severity: null } }),
    { ...stretch(1500, 1500, "Stop 2"), kind: "via", via: 2, street: null },
  ];
  const plan = route(planned().geometry.coordinates, description, planned().stress_spans ?? []);
  const model = rideModel(plan);
  const kept = replanKept(model, 600, points, false);
  assert.deepEqual(kept, [2, 3]);
  assert.deepEqual(replanPoints(model, 600, at(600, 200), points, false).slice(1), [points[2], points[3]]);
  const joined = joinRoutes(leg(700), plan, 700, new Map(kept.map((old, i) => [old, i + 1] as const)));
  const vias = (joined.description ?? []).filter((e) => e.kind === "via");
  assert.deepEqual(vias.map((v) => v.via), [1]);
  const stops = rideModel(joined).cues.filter((c) => c.kind === "stop");
  assert.deepEqual(stops.map((c) => c.text), ["Stop 1."]);
  close(stops[0].atM, 1100);
});

test("D17 joined: a stop ahead keeps its own side of the street under its new number", () => {
  const description: DescriptionEntry[] = [
    stretch(0, 1000, "A Street"),
    { ...stretch(500, 500, "Stop 1"), kind: "via", via: 1, street: null },
    stretch(1000, 2000, "B Street", { turn: { movement: "left", onto: "B Street", control: "signal", severity: null } }),
    { ...stretch(1500, 1500, "Stop 2"), kind: "via", via: 2, street: null },
  ];
  const plan = route(planned().geometry.coordinates, description, planned().stress_spans ?? [], { leg_ends: [2, 3, 4], leg_arrival_sides: ["right", "left", null] });
  assert.deepEqual(rideModel(plan).cues.filter((c) => c.kind === "stop").map((c) => c.text), ["Stop 1. Destination on your right.", "Stop 2. Destination on your left."]);
  // Stop 2 is the new plan's point 1 (replanKept [2, 3]).
  const joined = joinRoutes(leg(700), plan, 700, new Map([[2, 1], [3, 2]]));
  assert.deepEqual(joined.leg_arrival_sides, ["left", null]);
  const stops = rideModel(joined).cues.filter((c) => c.kind === "stop");
  assert.deepEqual(stops.map((c) => c.text), ["Stop 1. Destination on your left."]);
  // An older answer without sides: none.
  assert.equal(joinRoutes(leg(700), { ...plan, leg_arrival_sides: undefined }, 700, new Map([[2, 1]])).leg_arrival_sides, null);
});

test("joined at the very end: the way back alone, with its own arrival side", () => {
  const joined = joinRoutes({ ...leg(1000), arrival_side: "left" }, { ...planned(), arrival_side: "right" }, 2000, new Map());
  assert.deepEqual(joined.geometry.coordinates, leg(1000).geometry.coordinates);
  assert.equal(joined.arrival_side, "left");
  assert.ok(usableSpans(joined.stress_spans));
});

test("the way back tries the next point when one cannot be reached, and stops at no signal or a slow-down", async () => {
  const plan = planned();
  const model = rideModel(plan);
  const asked: LonLat[][] = [];
  const noRoute: RouteResult = { ok: false, error: { kind: "no-route", status: 422, title: "", message: "" } };
  const found = await wayBackRoute(plan, model, 300, at(600, 200), [1], async (points) => {
    asked.push(points);
    // Across to B Street, 200 m up it.
    return asked.length === 1 ? noRoute : { ok: true, route: route([at(600, 200), at(1000, 200)], [stretch(0, 400, "Cut Through")], [span(0, 400, 2)]) };
  });
  assert.equal(asked.length, 2);
  assert.deepEqual(asked[0][0], at(600, 200));
  assert.ok("route" in found);
  // Joined at the second target, 1,200 m along: then the last 800 m of B Street.
  close(rideModel(found.route).lengthM, 400 + 800);

  let tries = 0;
  const none = await wayBackRoute(plan, model, 300, at(600, 200), [1], async () => {
    tries += 1;
    return { ok: false, error: { kind: "network", status: 0, title: "", message: "" } };
  });
  assert.deepEqual(none, { failed: "network" });
  assert.equal(tries, 1);
  // Ended or kept to the planned route: no more tries.
  let after = 0;
  const cancelled = await wayBackRoute(plan, model, 300, at(600, 200), [1], async () => {
    after += 1;
    return noRoute;
  }, () => after >= 1);
  assert.deepEqual(cancelled, { failed: "no-route" });
  assert.equal(after, 1);
  assert.equal(startsWayBack("rate-limited"), true, "a long re-plan refused for the long ride's slot");
  assert.equal(startsWayBack("network"), false);
  assert.equal(triesWayBack("network"), false);
  assert.equal(triesWayBack("rate-limited"), false);
  assert.equal(triesWayBack("timed-out"), true);
  assert.equal(triesWayBack("no-route"), true);
});

test("the stoker's level hears that a way back was found, as it hears a new route", () => {
  assert.equal(replanTold(false, "stoker", REPLAN_REJOIN), "say");
  assert.equal(replanTold(false, "quiet", REPLAN_REJOIN), "quiet");
});

test("Ride mode: a re-plan that finds no route asks for the way back, not for a detour, and confirms a long ride", () => {
  const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");
  const replan = ride.slice(ride.indexOf("const replan = useCallback("), ride.indexOf("// No good fix for a minute"));
  // Its one request (askRoute, shared with the way to a ride's start) confirms a long ride and leaves out closed roads.
  const askRoute = ride.slice(ride.indexOf("const askRoute = "), ride.indexOf("const replan = useCallback("));
  assert.match(askRoute, /confirmLong: true/);
  assert.match(askRoute, /blocked: blockedRef\.current/);
  // The way back asked after no route to the end, past the stretch left: rendered in RideMode.test.tsx.
  assert.match(replan, /if \(!result\.ok && !backFirst && !via && !check && !upgrade && startsWayBack\(result\.error\.kind\) && !voided\(\)\)/);
  // The no-signal timer runs until the way back settles.
  assert.ok(replan.lastIndexOf("window.clearTimeout(timer);") > replan.lastIndexOf("await wayBackRoute("));
  assert.match(replan, /setReplanNote\(note\);\s*tell\(note\);/);
});

// ---- D15: on a route the rider chose over the first, the way back first (the owner, 2026-10-27) -----------------

test("D15: a route ranked 2 or lower, or Go's More direct or Calmer, is one the rider chose; the first is not", () => {
  assert.equal(ridesChosenRoute({ rank: 2 }), true);
  assert.equal(ridesChosenRoute({ rank: 3 }), true);
  assert.equal(ridesChosenRoute({ rank: 1 }), false);
  assert.equal(ridesChosenRoute({ rank: null }), false);
  assert.equal(ridesChosenRoute({}), false);
  assert.equal(ridesChosenRoute({ rank: 1, neighbour: { kind: "direct", stress: 60, line: "" } }), true);
  // A way back keeps the chosen route's rank, so the next re-route rejoins it too.
  const chosen = { ...planned(), rank: 2 };
  const joined = joinRoutes(leg(700), chosen, 700, new Map([[1, 1]]));
  assert.equal(ridesChosenRoute(joined), true);
});

test("D15: only an automatic re-route on a chosen route tries the way back first", () => {
  const none = { asked: false, detour: false, check: false, restart: false, skip: false };
  assert.equal(rejoinsFirst({ rank: 2 }, none), true);
  assert.equal(rejoinsFirst({ rank: 1 }, none), false, "the first route: a new plan first, as before (2026-10-17)");
  for (const key of ["asked", "detour", "check", "restart", "skip"] as const) assert.equal(rejoinsFirst({ rank: 2 }, { ...none, [key]: true }), false, key);
});

test("D15: its note says a route was found, the stoker hears it, and a way back that turns round is never held", () => {
  assert.equal(REPLAN_REJOIN_AHEAD, "New route found. It rejoins your route ahead.");
  assert.equal(replanTold(false, "stoker", REPLAN_REJOIN_AHEAD), "say");
  assert.equal(replanTold(false, "quiet", REPLAN_REJOIN_AHEAD), "quiet");
  const turned = uturnStep({ ...UTURN_START, inARow: 2 }, { kind: "rerouted", turned: true, aheadOnly: true, stopped: false, note: REPLAN_REJOIN_AHEAD, now: 0 });
  assert.equal(turned.state.held, false);
  assert.equal(turned.note, REPLAN_REJOIN_AHEAD);
});

test("D15: Ride mode asks for the way back before the new plan on a chosen route, and not twice", () => {
  const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");
  const replan = ride.slice(ride.indexOf("const replan = useCallback("), ride.indexOf("// No good fix for a minute"));
  const first = replan.indexOf("if (backFirst) {");
  assert.ok(first > 0);
  assert.ok(first < replan.indexOf("await ask(points)"), "the way back is asked before the plan to the end");
  // A loop rejoins first too (the hunt, 2026-11-08, V1): its own flag, kept from the plan the ride began with.
  assert.match(replan, /rejoinsFirst\(routeRef\.current, \{ asked, detour: !!via, check, restart: !!done, skip: skip !== undefined \|\| !!back \|\| !!order \}, loopRide\)/);
  assert.match(replan, /note = REPLAN_REJOIN_AHEAD;/);
  // No plan to the end after a way back refused for want of signal.
  assert.match(replan, /if \(!found && failed !== "network" && !voided\(\)\)/);
});

test("the way back joins past a road the rider marked closed, never on it (v0.8.2)", () => {
  const model = rideModel(planned());
  // Nearest ahead is about 600 m along; the rider marked closed up to 900 m.
  const targets = rejoinTargets(model, 300, at(600, 200), 900);
  assert.ok(targets.length > 0);
  assert.ok(targets.every((t) => t.atM >= 900 + REJOIN_AHEAD_M - 1));
  // Closed to the end: nowhere to join.
  assert.deepEqual(rejoinTargets(model, 300, at(600, 200), model.lengthM), []);
});

test("joined: the mountain-bike trails move with the sections, the way back's then the planned route's past the join (#1025 review)", () => {
  const plan = { ...planned(), trail_levels: [{ from_m: 100, to_m: 400, level: 1 }, { from_m: 200, to_m: 900, level: 2 }, { from_m: 1000, to_m: 1500, level: 3 }] };
  const joined = joinRoutes({ ...leg(700), trail_levels: [{ from_m: 0, to_m: 100, level: 0 }] }, plan, 700, new Map());
  const trails = joined.trail_levels ?? [];
  // Behind the join: gone. Across it: from the join. Past it: shifted as the sections are.
  assert.deepEqual(trails.map((t) => t.level), [0, 2, 3]);
  close(trails[1]!.from_m, 300);
  close(trails[1]!.to_m, 500);
  close(trails[2]!.from_m, 600);
  close(trails[2]!.to_m, 1100);
});

test("joined: the blazed stretches move as the trails do, and an answer without them has none", () => {
  const plan = { ...planned(), trail_blazes: [{ from_m: 100, to_m: 400, blaze: "red" }, { from_m: 200, to_m: 900, blaze: "white" }, { from_m: 1000, to_m: 1500, blaze: "blue" }] };
  const blazes = joinRoutes({ ...leg(700), trail_blazes: [{ from_m: 0, to_m: 100, blaze: "yellow" }] }, plan, 700, new Map()).trail_blazes ?? [];
  assert.deepEqual(blazes.map((b) => b.blaze), ["yellow", "white", "blue"]);
  close(blazes[1]!.from_m, 300);
  close(blazes[2]!.to_m, 1100);
  assert.deepEqual(joinRoutes(leg(700), planned(), 700, new Map()).trail_blazes ?? [], []);
});

// The hunt, round 2, R2-7: a way back planned along a dirt trail (on_dirt) has dirt_trails; the planned route has none.
// Before, the joined route took the planned route's (unset), so riding the trail never set dirt_ridden (rodeDirt).
test("joined: either part's dirt trail or dirt closed is the joined route's", () => {
  assert.equal(joinRoutes({ ...leg(700), dirt_trails: true }, planned(), 700, new Map()).dirt_trails, true);
  assert.equal(joinRoutes(leg(700), { ...planned(), dirt_trails: true }, 700, new Map()).dirt_trails, true);
  assert.equal(joinRoutes({ ...leg(700), dirt_closed: true }, planned(), 700, new Map()).dirt_closed, true);
  assert.equal(joinRoutes(leg(700), planned(), 700, new Map()).dirt_trails, false);
  // Joined at the end: none of the planned route is ridden, so none of its dirt.
  assert.equal(joinRoutes(leg(700), { ...planned(), dirt_trails: true }, 2000, new Map()).dirt_trails, false);
});

// No signal off the route (backlog 2026-11-12, area 06 item 4a): the way back is said and drawn from the phone.
test("the way back shows off the route with no signal, Keep the planned route or a fixed route, never on it", () => {
  assert.equal(wayBackShown(true, false, false, true), true);
  assert.equal(wayBackShown(true, true, false, false), true);
  assert.equal(wayBackShown(true, false, true, false), true);
  // Off the route with a re-plan under way or found: the new route is the way, no line back.
  assert.equal(wayBackShown(true, false, false, false), false);
  // Back on the route: nothing, whatever the note.
  assert.equal(wayBackShown(false, true, true, true), false);
});

test("the way back's point moves on the map only once it has moved WAY_BACK_STEP_M", () => {
  const a: LonLat = [-77.0, LAT];
  const near: LonLat = [-77.0 + (WAY_BACK_STEP_M / 2) / (M_PER_DEG * Math.cos((LAT * Math.PI) / 180)), LAT];
  const far: LonLat = [-77.0 + (WAY_BACK_STEP_M * 2) / (M_PER_DEG * Math.cos((LAT * Math.PI) / 180)), LAT];
  assert.equal(steadyPoint(a, near), a);
  assert.equal(steadyPoint(a, far), far);
  assert.equal(steadyPoint(null, far), far);
  assert.equal(steadyPoint(a, null), null);
});

test("Ride says the way back with No signal, and draws it on the map", () => {
  const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");
  // Both the timeout's and a failed answer's No signal carry the way back.
  assert.equal(ride.match(/tell\(noSignalSaid\(modelRef\.current, rideRef\.current, noSignal\)\)/g)?.length, 1);
  assert.match(ride, /tell\(failed === "network" \? noSignalSaid\(modelRef\.current, rideRef\.current, noSignal\) : said\)/);
  // With the street the line is on there, where it has a name (backlog 2026-11-12, area 08 item 1).
  assert.match(ride, /return back\.street \? `\$\{where\} \$\{t\("It is on \{street\}\.", \{ street: back\.street \}\)\}` : where;/);
  assert.match(ride, /wayBackShown\(ride\.off, keepPlanned, fixedRef\.current, replanNote === REPLAN_NO_SIGNAL \|\| replanNote === NO_WAY_ROUND_SAID\)/);
  assert.match(ride, /\{backShown && back && \(/);
  // The way back sent to the map (RideView.wayBackTo): rendered in RideNextStop.test.tsx.
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /wayBackTo=\{riding \? \(rideView\?\.wayBackTo \?\? null\) : null\}/);
  const map = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  assert.match(map, /id: "ride-way-back",/);
});

test("an automatic re-route keeps off the stretch just left: from a little behind the rider's place to LEFT_AHEAD_M on", () => {
  const model = rideModel(planned());
  const left = leftStretch(model, 300);
  assert.ok(left);
  close(left.untilM, 300 + LEFT_AHEAD_M);
  close(left.line[0][0], at(300 - LEFT_BEHIND_M, 0)[0], 1e-6);
  close(left.line[left.line.length - 1][0], at(300 + LEFT_AHEAD_M, 0)[0], 1e-6);
  // Round the corner: its vertex is kept, so the stretch follows the line.
  const corner = leftStretch(model, 900);
  assert.ok(corner);
  assert.deepEqual(corner.line[1], at(1000, 0));
  close(corner.line[corner.line.length - 1][1], at(1000, 900 + LEFT_AHEAD_M - 1000)[1], 1e-6);
  // At the end: nothing left.
  assert.equal(leftStretch(model, model.lengthM + LEFT_BEHIND_M), null);
});

test("the stretch left ends at a stop not yet reached, and its line is never longer than the API takes", () => {
  const withStop = route(
    planned().geometry.coordinates,
    [...(planned().description ?? []), { ...stretch(400, 400, "Stop 1"), kind: "via", via: 1, street: null }],
    planned().stress_spans ?? [],
  );
  const left = leftStretch(rideModel(withStop), 300);
  assert.ok(left);
  close(left.untilM, 400);
  const dense = Array.from({ length: 400 }, (_, i) => at(i, 0));
  const many = leftStretch(rideModel(route(dense, [stretch(0, 399, "A Street")], [span(0, 399, 1)])), 100);
  assert.ok(many && many.line.length <= 50, String(many?.line.length));
});

test("the way back of an automatic re-route joins the line past the stretch left, never past the next stop", () => {
  const model = rideModel(planned());
  // Turned off A Street at 300 m, now 50 m north of it.
  const left = leftStretch(model, 300);
  assert.ok(left);
  const targets = rejoinTargets(model, 300, at(320, 50), -Infinity, undefined, left.untilM);
  assert.equal(Math.round(targets[0].atM), Math.round(300 + LEFT_AHEAD_M + REJOIN_AHEAD_M));
  const withStop = route(
    planned().geometry.coordinates,
    [...(planned().description ?? []), { ...stretch(450, 450, "Stop 1"), kind: "via", via: 1, street: null }],
    planned().stress_spans ?? [],
  );
  const capped = rejoinTargets(rideModel(withStop), 300, at(320, 50), -Infinity, undefined, 300 + LEFT_AHEAD_M);
  assert.ok(capped.length > 0 && capped.every((t) => t.atM <= 450.01), JSON.stringify(capped));
});
