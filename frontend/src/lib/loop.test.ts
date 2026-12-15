/** Make it a loop (OWNER-DECISIONS 266). */
import assert from "node:assert/strict";
import test from "node:test";
import type { RouteResponse } from "./api.ts";
import { dialFields, fitDials, startDials } from "./dials.ts";
import { LOOP_FIRST_HINT, LOOP_LABEL, LOOP_SAME_M, isRoundTrip, loopNote, loopNoteShort, loopView, planStartDials } from "./loop.ts";
import { readFileSync } from "node:fs";
import { decodePlan, encodePlan } from "./planHash.ts";
import { announceRoute } from "./summary.ts";
import { panelView } from "./dialsPanel.ts";
import type { LonLat } from "./geo.ts";

const A: LonLat = [-77.0, 38.9];
const B: LonLat = [-76.95, 38.92];
const C: LonLat = [-76.9, 38.9];

test("a ride that ends where it starts is a loop, with a place between", () => {
  assert.ok(isRoundTrip([A, B, A]));
  assert.ok(isRoundTrip([A, B, C, [A[0] + 0.0004, A[1]]]), "within 50 m");
  assert.ok(!isRoundTrip([A, B, [A[0] + 0.01, A[1]]]));
  assert.ok(!isRoundTrip([A, A]));
  assert.ok(!isRoundTrip([A]));
  assert.equal(LOOP_SAME_M, 50);
});

test("the toggle is off on a point-to-point ride, on and fixed on a round trip, and absent where it cannot apply", () => {
  const off = loopView("trailmaxxing", undefined, [A, B])!;
  assert.deepEqual([off.checked, off.implied, off.label], [false, false, LOOP_LABEL]);
  assert.equal(LOOP_LABEL, "Make it a loop");
  const chosen = loopView("trailmaxxing", true, [A, B])!;
  assert.deepEqual([chosen.checked, chosen.implied], [true, false]);
  const implied = loopView("default", undefined, [A, B, A])!;
  assert.deepEqual([implied.checked, implied.implied], [true, true]);
  assert.match(implied.hint, /ends where it starts, so it is planned as a loop/);
  assert.match(off.hint, /a different way back/);
  assert.equal(loopView("mass-ride", true, [A, B]), null);
  // With the start alone it can be chosen (OWNER-DECISIONS 374).
  assert.deepEqual([loopView("default", undefined, [A])!.checked, loopView("default", true, [A])!.checked], [false, true]);
  // It shows with no point placed too (OWNER-DECISIONS 389), and says what to place when checked.
  const empty = loopView("default", true, [])!;
  assert.deepEqual([empty.checked, empty.implied], [true, false]);
  assert.equal(empty.hint, "Place the starting point, then a stop or two along the way.");
  assert.equal(empty.hint, LOOP_FIRST_HINT);
  const emptyOff = loopView("default", undefined, [])!;
  assert.deepEqual([emptyOff.checked, emptyOff.implied], [false, false]);
  assert.match(emptyOff.hint, /^Loop or Out and back finishes back at the start/);
  assert.equal(loopView("mass-ride", true, []), null, "never on Mass Ride");
  assert.equal(loopView("mass-ride", undefined, []), null);
});

test("the request and the link carry it when on, and only then", () => {
  const start = startDials("default");
  assert.equal("loop" in dialFields(start), false);
  assert.equal(dialFields({ ...start, loop: true }).loop, true);
  assert.equal("loop" in dialFields({ ...start, loop: false }), false);
  assert.equal(fitDials("default", { loop: true }).loop, true);
  assert.equal("loop" in fitDials("default", {}), false);
  const hash = encodePlan([A, B], "default", { ...start, loop: true });
  assert.match(hash, /loop=1/);
  assert.equal(decodePlan(hash).dials.loop, true);
  assert.doesNotMatch(encodePlan([A, B], "default", start), /loop/);
  assert.equal("loop" in decodePlan("#preset=default&p=-77.0,38.9;-76.9,38.9").dials, false);
  assert.equal("loop" in decodePlan("#preset=default&loop=0").dials, false);
});

test("back to the ride type's settings turns it off", () => {
  const dials = { ...startDials("default"), loop: true };
  assert.deepEqual(panelView("default", dials).reset, startDials("default"));
});

function route(loop: RouteResponse["loop"]): RouteResponse {
  return {
    preset: "default",
    distance_m: 20_000,
    duration_s: 4_000,
    climb_m: 100,
    dials: { stress: 70, hills: 0, when: "weekend", carrying: null },
    loop,
  } as RouteResponse;
}

test("the summary says how much of the way back is the way out, in miles first", () => {
  assert.equal(loopNote(route(undefined)), null);
  assert.equal(loopNote(route(null)), null);
  assert.match(
    loopNote(route({ overlap_pct: 18.4, shared_m: 1500, return_m: 8150 })) ?? "",
    /^18% of the way back, 0\.9 mi \(1\.5 km\), is on roads the way out used\.$/,
  );
  assert.equal(loopNote(route({ overlap_pct: 0, shared_m: 0, return_m: 8000 })), "The way back shares no road with the way out.");
  assert.equal(loopNote(route({ overlap_pct: null, shared_m: null, return_m: null })), null);
});

test("a loop with no other way back says it is an out-and-back", () => {
  const note = loopNote(route({ overlap_pct: 100, shared_m: 8000, return_m: 8000, fallback: "out_and_back" })) ?? "";
  assert.match(note, /no other way back that fits, so this loop returns the way it went out/);
  assert.match(loopNote(route({ overlap_pct: 50, shared_m: 1, return_m: 2, fallback: "time" })) ?? "", /could not look for another way back in time/);
  // The note line shows it short, so a phone's line does not cut it at "so this loop retu…" (the audit's P14).
  assert.equal(loopNoteShort(route({ overlap_pct: 100, shared_m: 8000, return_m: 8000, fallback: "out_and_back" })), "Loop returns the same way: no other fit.");
  // Shorter still, not cut off (the owner, 2026-12-15: "Use fewer words if you can").
  assert.equal(loopNoteShort(route({ overlap_pct: 18.4, shared_m: 1500, return_m: 8150 })), "18% of the way back, 0.9 mi (1.5 km), repeats the way out.");
  assert.equal(loopNoteShort(route({ overlap_pct: 50, shared_m: 1, return_m: 2, fallback: "time" })), "Usual way back: the search ran out of time.");
  assert.equal(loopNoteShort(route({ overlap_pct: 0, shared_m: 0, return_m: 8000 })), null);
});

test("a screen reader hears the loop's note with the route, once", () => {
  const said = announceRoute(route({ overlap_pct: 18.4, shared_m: 1500, return_m: 8150 }));
  assert.match(said, /^Route planned: 12\.4 mi/);
  assert.match(said, /18% of the way back/);
  assert.doesNotMatch(announceRoute(route(null)), /way back/);
});

test("Plan starts as a loop (Stephen 2026-10-20: \"For plan we should do loop as default\"), where the ride type has one", () => {
  const dials = startDials("default");
  assert.equal(planStartDials("default", dials).loop, true);
  const on = { ...dials, loop: true };
  assert.equal(planStartDials("default", on), on, "the same object when it is on already");
  assert.equal(planStartDials("mass-ride", dials), dials, "Mass Ride has no loop");
  assert.equal(planStartDials("bikeshare", dials), dials, "nor a ride type of a start and an end only");
  // Set on coming into Plan with no points (and taken off coming into Go), only on the change of view, so an Undo or a
  // removal that empties the plan never turns it on unseen; Clear and an empty plan's ride type set it in their own edit.
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(
    app,
    /useEffect\(\(\) => \{\s+if \(points\.length > 0\) return;\s+if \(mode === "plan"\) setDials\(\(now\) => planStartDials\(preset, now\)\);\s+else if \(mode === "go"\) setDials\(\(now\) => \(now\.loop \? withLoop\(now, false\) : now\)\);[\s\S]{0,120}\}, \[mode\]\);/,
  );
  assert.match(app, /const startDials = modeRef\.current === "plan" \? planStartDials\(ride\.preset, ride\.dials\) : ride\.dials;/);
});

test("One way, Loop, Out and back (Stephen's pick, 2026-11-13): each sets the dials, and the request and link carry it", async () => {
  const { loopWay, withLoopWay } = await import("./loop.ts");
  const start = startDials("default");
  assert.equal(loopWay(start, false), "one-way");
  const loop = withLoopWay(start, "loop", false);
  assert.deepEqual([loop.loop, loop.outAndBack], [true, undefined]);
  assert.equal(loopWay(loop, false), "loop");
  const back = withLoopWay(start, "out-and-back", false);
  assert.deepEqual([back.loop, back.outAndBack], [true, true]);
  assert.equal(loopWay(back, false), "out-and-back");
  assert.equal(dialFields(back).out_and_back, true);
  assert.equal("out_and_back" in dialFields(loop), false);
  const one = withLoopWay(back, "one-way", false);
  assert.deepEqual([one.loop, one.outAndBack], [undefined, undefined], "One way takes both off");
  // A ride already ending where it starts keeps its points' names: no loop flag set, only Out and back.
  const implied = withLoopWay(start, "out-and-back", true);
  assert.deepEqual([implied.loop, implied.outAndBack], [undefined, true]);
  assert.equal(loopWay(implied, true), "out-and-back");
  assert.equal(loopWay(start, true), "loop");
  assert.equal(withLoopWay(start, "one-way", true), start, "One way changes nothing on a round trip");
  // The link keeps it.
  const hash = encodePlan([A, B], "default", back);
  assert.match(hash, /outback=1/);
  assert.equal(decodePlan(hash).dials.outAndBack, true);
  assert.equal(decodePlan(encodePlan([A, B], "default", loop)).dials.outAndBack, undefined);
  // The hint says what it does; the route note says nothing of a way back it never looked for.
  assert.match(loopView("default", true, [A, B], true)!.hint, /comes back the same way/);
  // Not on Run, whose loops its own planner makes.
  const { loopWays } = await import("./loop.ts");
  assert.deepEqual(loopWays("run").map((w) => w.way), ["one-way", "loop"]);
  assert.equal(loopWays("default").length, 3);
  assert.equal(fitDials("run", { loop: true, outAndBack: true }).outAndBack, undefined);
  assert.equal(loopNote({ loop: { overlap_pct: 100, shared_m: 5000, return_m: 5000, same_way: true } }), null);
});
