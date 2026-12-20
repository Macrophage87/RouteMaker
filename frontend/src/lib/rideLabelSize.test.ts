// The ride map's other labels, larger in a ride by the street names' share (the accessibility review, 2026-10-29).
import { test } from "node:test";
import assert from "node:assert/strict";
import { MTB_LABEL, MTB_LABEL_LAYER_ID } from "../stressStyle.js";
import { applyRideLabelSizes, RIDE_LABEL_SCALE, RIDE_SCALED_LABEL_LAYERS, scaledTextSize } from "./rideLabelSize.ts";
import { STEEP_GRADE_LAYER, steepGradeLayer } from "./steepGrades.ts";
import { MILES_LAYER, milesLayer } from "./trailMiles.ts";
import { CLIMBS_MARKER_LAYER, climbMarkerLayer } from "./climbs.ts";

const sizeOf = (layer: Record<string, unknown>) => (layer.layout as Record<string, unknown>)["text-size"];

test("grades, mile markers, mountain-bike names and climbs go up by the street names' share (20 / 15)", () => {
  assert.equal(RIDE_LABEL_SCALE, 20 / 15);
  assert.deepEqual([...RIDE_SCALED_LABEL_LAYERS].sort(), [STEEP_GRADE_LAYER, MILES_LAYER, MTB_LABEL_LAYER_ID, CLIMBS_MARKER_LAYER].sort());
  assert.equal(scaledTextSize(sizeOf(steepGradeLayer()), RIDE_LABEL_SCALE), 17);
  assert.equal(scaledTextSize(sizeOf(milesLayer()), RIDE_LABEL_SCALE), 16);
  assert.equal(scaledTextSize(MTB_LABEL.size, RIDE_LABEL_SCALE), 20);
  // A zoom curve keeps its stops; only its sizes go up.
  const climb = sizeOf(climbMarkerLayer()) as unknown[];
  assert.deepEqual(scaledTextSize(climb, RIDE_LABEL_SCALE), [...climb.slice(0, 4), 12, climb[5], 15]);
  assert.deepEqual(scaledTextSize(["step", ["zoom"], 10, 14, 13], 2), ["step", ["zoom"], 20, 14, 26]);
  assert.deepEqual(scaledTextSize(["get", "size"], 2), ["get", "size"], "anything else is left as it is");
});

test("the map sets them in a ride and puts each back after, as layers come and go", () => {
  // A stand-in map with the grades and a climbs' zoom curve on it; the mile markers come later.
  const sizes = new Map<string, unknown>([
    [STEEP_GRADE_LAYER, 13],
    [CLIMBS_MARKER_LAYER, sizeOf(climbMarkerLayer())],
  ]);
  let sets = 0;
  const map = {
    getLayer: (id: string) => (sizes.has(id) ? { id } : undefined),
    getLayoutProperty: (id: string) => sizes.get(id),
    setLayoutProperty: (id: string, _name: string, value: unknown) => void (sets++, sizes.set(id, value)),
  };
  const base: Record<string, unknown> = {};
  applyRideLabelSizes(map, true, base);
  assert.equal(sizes.get(STEEP_GRADE_LAYER), 17);
  assert.deepEqual(sizes.get(CLIMBS_MARKER_LAYER), scaledTextSize(sizeOf(climbMarkerLayer()), RIDE_LABEL_SCALE));
  // A layer that comes during the ride goes up too; the ones up already are left alone.
  sizes.set(MILES_LAYER, 12);
  sets = 0;
  applyRideLabelSizes(map, true, base);
  assert.equal(sizes.get(MILES_LAYER), 16);
  assert.equal(sets, 1);
  // After the ride each is back at its own size.
  applyRideLabelSizes(map, false, base);
  assert.deepEqual(Object.fromEntries(sizes), { [STEEP_GRADE_LAYER]: 13, [CLIMBS_MARKER_LAYER]: sizeOf(climbMarkerLayer()), [MILES_LAYER]: 12 });
});
