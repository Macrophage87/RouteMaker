// A very long trip's joined route (src/core/long_trip_join.py, fixtures/long-trips/joined.json) in Ride and the
// exports: three made-up stretches, ridden on across the first cut and stopping for the night at the second.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { RouteResponse } from "./api.ts";
import { cueRows } from "./cueSheetPdf.ts";
import { rideModel, secondsAt } from "./navigate.ts";
import { savedAnswer } from "./savedRoutes.ts";

const read = (path: string) => JSON.parse(readFileSync(new URL(`../../../fixtures/${path}`, import.meta.url), "utf8"));
const joined = read("long-trips/joined.json") as RouteResponse;
const stretches = ["downtown-grid", "takoma-mbt-jog", "kenyon-warder"].map((name) => read(`cues/${name}.json`).route as RouteResponse);
const moves = (route: RouteResponse) =>
  rideModel(route)
    .cues.filter((cue) => cue.kind === "turn")
    .map((cue) => cue.text);

test("Ride cues every turn of the stretches, in order, and none at a cut", () => {
  const answer = savedAnswer({ source: "plan", answer: joined })!;
  const model = rideModel(answer);
  assert.deepEqual(moves(answer), stretches.flatMap(moves));
  const at = model.cues.map((cue) => cue.atM);
  assert.deepEqual(at, [...at].sort((a, b) => a - b));
  assert.equal(model.cues.filter((cue) => cue.kind === "stop").length, 1);
  assert.equal(model.cues.filter((cue) => cue.kind === "end").length, 1);
});

test("the night stop is where its stretch ends, and the time runs on to the end", () => {
  const model = rideModel(joined);
  const stop = model.cues.find((cue) => cue.kind === "stop")!;
  const before = stretches[0].distance_m + stretches[1].distance_m;
  assert.ok(Math.abs(stop.atM - before) < 15, `${stop.atM} against ${before}`);
  const last = model.along[model.along.length - 1];
  assert.ok(Math.abs(secondsAt(model, last)! - joined.duration_s) < 1);
});

test("the cue sheet lists the stretches' rows, with no start or finish between them", () => {
  const rows = (route: RouteResponse) => cueRows(route, "sheet").map((row) => row.turn);
  const [a, b, c] = stretches.map(rows);
  // The Note: these made-up stretches meet on streets of two names.
  assert.deepEqual(rows(joined), [...a.slice(0, -1), "Note", ...b.slice(1, -1), "Stop 1", ...c.slice(1)]);
});
