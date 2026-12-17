// A ride's survey spots, one card after another (lib/surveySpots.ts surveyRun; the owner, 2026-12-16): "x of y".
import { test } from "node:test";
import assert from "node:assert/strict";
import { surveyRun, surveyRunNext, surveyRunProgress, type SurveySpot } from "./surveySpots.ts";

const at = (id: string): SurveySpot => ({ id, road: id, lon: -77, lat: 38.9 });

test("a ride's spots: 1 of N at the start, counting up after each Done or Skip, then no card", () => {
  let run = surveyRun([at("a"), at("b"), at("c")]);
  assert.equal(run.spot?.id, "a");
  assert.deepEqual(surveyRunProgress(run), { at: 1, of: 3 });
  run = surveyRunNext(run);
  assert.equal(run.spot?.id, "b");
  assert.deepEqual(surveyRunProgress(run), { at: 2, of: 3 });
  run = surveyRunNext(run);
  assert.equal(run.spot?.id, "c");
  assert.deepEqual(surveyRunProgress(run), { at: 3, of: 3 });
  run = surveyRunNext(run);
  assert.equal(run.spot, null);
});

test("a spot picked on the map is 1 of 1, and no spots open no card", () => {
  assert.deepEqual(surveyRunProgress(surveyRun([at("a")])), { at: 1, of: 1 });
  const none = surveyRun([]);
  assert.equal(none.spot, null);
  assert.equal(surveyRunNext(none).spot, null);
});
