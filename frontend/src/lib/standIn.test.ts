// A reopened route's own answer stands in for the planner only while the plan makes the request it answers (the
// 2026-12-02 review, PL-01 and PL-08).
import { test } from "node:test";
import assert from "node:assert/strict";
import { askedKey, standingIn, type StandIn } from "./standIn.ts";
import { keptPlanKey } from "./offlineRoutes.ts";
import { startDials } from "./dials.ts";
import type { LonLat } from "./geo.ts";

const POINTS: LonLat[] = [
  [-77.03, 38.9],
  [-77.02, 38.91],
  [-77.0, 38.92],
];
const DIALS = startDials("default");
const VIAS = [1];
const link = (vias: number[] = VIAS) => keptPlanKey(POINTS, "default", DIALS, vias);
const opened = (): StandIn<string> => ({ key: link(), answer: "saved line" });
const ask = (dials = DIALS, vias: number[] = VIAS) => askedKey(POINTS, "default", dials, vias, []);

test("the opened plan's first request is answered by the saved line, and that request is kept", () => {
  const taken = standingIn(opened(), link(), ask({ ...DIALS, systemWeightKg: 90 }), undefined);
  assert.equal(taken?.answer, "saved line");
  assert.equal(taken?.asked, ask({ ...DIALS, systemWeightKg: 90 }));
  assert.equal(standingIn(taken, link(), ask({ ...DIALS, systemWeightKg: 90 }), undefined)?.answer, "saved line", "the same request again");
});

test("a via point made a stop plans again", () => {
  const taken = standingIn(opened(), link(), ask(), undefined);
  assert.equal(standingIn(taken, link([]), ask(DIALS, []), undefined), null);
});

test("a change the link does not carry plans again: weight, riding speed, a closure routed through, a barrier gone around", () => {
  const taken = standingIn(opened(), link(), ask(), undefined);
  for (const dials of [
    { ...DIALS, systemWeightKg: 120 },
    { ...DIALS, ridingSpeedKmh: 25 },
    { ...DIALS, closureBypass: ["c1"] },
    { ...DIALS, barrierAvoid: [[-77.01, 38.91]] as [number, number][] },
  ]) {
    assert.equal(keptPlanKey(POINTS, "default", dials, VIAS), link(), "the link is the same");
    assert.equal(standingIn(taken, link(), ask(dials), undefined), null);
  }
});

test("Go's closures in force are not a change: switching modes keeps the saved line", () => {
  const taken = standingIn(opened(), link(), ask(), undefined);
  assert.ok(standingIn(taken, link(), ask({ ...DIALS, closuresNow: true }), undefined));
});

test("a start time: a saved line is planned again, but Use kept route's own request still answers (PL-08)", () => {
  const timed = { ...DIALS, startAt: "2026-12-05T08:00" };
  assert.equal(standingIn(opened(), link(), ask(timed), timed.startAt), null);
  const kept: StandIn<string> = { key: link(), answer: "kept line", once: true, asked: ask(timed) };
  assert.equal(standingIn(kept, link(), ask(timed), timed.startAt)?.answer, "kept line");
});

test("a saved route with a via point: the key it is opened under is the key the page plans it under (PL-02)", async () => {
  const { decodePlan, encodePlan } = await import("./planHash.ts");
  const { ViaMarks, viaIndices } = await import("./pointKinds.ts");
  const hash = `#${encodePlan(POINTS, "default", DIALS, VIAS)}`;
  // The page opens the link (its hash handler) and marks its own pairs.
  const marks = new ViaMarks();
  const page = decodePlan(hash);
  marks.markAt(page.points, page.vias);
  const planned = keptPlanKey(page.points, page.preset, page.dials, viaIndices(page.points, marks.isVia));
  // The saved route's own decoding (openSaved) is other pairs, never marked: its via points come from the link.
  const opened = decodePlan(hash);
  assert.deepEqual(viaIndices(opened.points, marks.isVia), [], "by identity, the decoded pairs carry no mark");
  assert.equal(keptPlanKey(opened.points, opened.preset, opened.dials, opened.vias), planned);
});
