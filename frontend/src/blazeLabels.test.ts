// THE BLAZES (Stephen, 2026-12-21: "make the text of the trail in the blaze color"): a trail's name is drawn in its
// blaze's color where the tiles carry one, on a halo it reads 4.5:1 or more against, on the light map and the dark;
// with no blaze the name keeps its own color.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { BLAZE_LABEL, MTB_LABEL, ROAD_LABEL, TRAIL_LABEL, contrastRatio, mtbLabelLayers, trailLabelLayers, trailLabelPaint } from "./stressStyle.js";

function evaluate(expression: unknown, property: "text-color" | "text-halo-color", properties: Record<string, unknown>): string {
  const compiled = spec.expression.createExpression(expression as never, spec.latest.paint_symbol[property] as never, `layers[0].paint.${property}` as never);
  assert.equal(compiled.result, "success");
  const value = (compiled.value as { evaluate: (g: unknown, f: unknown) => { toString(): string } }).evaluate({ zoom: 14 }, { properties, type: 2 });
  return String(value).toLowerCase();
}

const BLAZES = Object.keys(BLAZE_LABEL.light);

test("a trail's name is in its blaze's shade, 4.5:1 or more on its halo, on the light map and the dark, with the switch or not", () => {
  assert.deepEqual(BLAZES, ["red", "orange", "yellow", "green", "blue", "purple", "white", "black", "brown", "pink"]);
  for (const dark of [false, true]) {
    for (const strong of [false, true]) {
      const paint = trailLabelPaint(strong, dark);
      for (const blaze of BLAZES) {
        const colour = evaluate(paint["text-color"], "text-color", { blaze, trail_name: "Ridge Trail" });
        const halo = evaluate(paint["text-halo-color"], "text-halo-color", { blaze });
        assert.equal(colour, (dark ? BLAZE_LABEL.dark : BLAZE_LABEL.light)[blaze as keyof typeof BLAZE_LABEL.light]);
        const ratio = contrastRatio(colour, halo);
        assert.ok(ratio >= 4.5, `${dark ? "dark" : "light"} ${blaze} ${ratio.toFixed(2)}:1 on ${halo}`);
      }
    }
  }
});

test("a light blaze is on a dark halo on the light map; the others keep the names' white halo", () => {
  const paint = trailLabelPaint(false, false);
  assert.equal(evaluate(paint["text-halo-color"], "text-halo-color", { blaze: "white" }), BLAZE_LABEL.darkHalo);
  assert.equal(evaluate(paint["text-halo-color"], "text-halo-color", { blaze: "yellow" }), BLAZE_LABEL.darkHalo);
  assert.equal(evaluate(paint["text-halo-color"], "text-halo-color", { blaze: "red" }), ROAD_LABEL.halo);
  const dark = trailLabelPaint(false, true);
  assert.equal(evaluate(dark["text-halo-color"], "text-halo-color", { blaze: "white" }), ROAD_LABEL.darkHalo);
  assert.equal(evaluate(dark["text-halo-color"], "text-halo-color", { blaze: "black" }), BLAZE_LABEL.lightHalo);
});

test("with no blaze, or one the map does not know, a trail's name keeps its own purple and halo", () => {
  for (const strong of [false, true]) {
    for (const properties of [{}, { blaze: "teal" }]) {
      const light = trailLabelPaint(strong, false);
      assert.equal(evaluate(light["text-color"], "text-color", properties), strong ? TRAIL_LABEL.strongColor : TRAIL_LABEL.color);
      assert.equal(evaluate(light["text-halo-color"], "text-halo-color", properties), ROAD_LABEL.halo);
      const dark = trailLabelPaint(strong, true);
      assert.equal(evaluate(dark["text-color"], "text-color", properties), strong ? TRAIL_LABEL.darkStrongColor : TRAIL_LABEL.darkColor);
      assert.equal(evaluate(dark["text-halo-color"], "text-halo-color", properties), ROAD_LABEL.darkHalo);
    }
  }
  const [layer] = trailLabelLayers("s", "weekday_offpeak", false) as { paint: Record<string, unknown> }[];
  assert.deepEqual(layer.paint, trailLabelPaint(false));
});

test("a mountain-bike trail's name is in its blaze, else the street names' grey, never its level's color", () => {
  const [label] = mtbLabelLayers("stress", "weekday_offpeak", false) as { paint: Record<string, unknown> }[];
  const colour = (properties: Record<string, unknown>) => evaluate(label.paint["text-color"], "text-color", properties);
  const halo = (properties: Record<string, unknown>) => evaluate(label.paint["text-halo-color"], "text-halo-color", properties);
  assert.equal(colour({ mtb_level: 2, blaze: "red" }), BLAZE_LABEL.light.red);
  // A blue (level 2) trail with no blaze must not read as a blue blaze.
  assert.equal(colour({ mtb_level: 2 }), ROAD_LABEL.color);
  assert.notEqual(colour({ mtb_level: 2 }), colour({ mtb_level: 2, blaze: "blue" }));
  assert.equal(halo({ blaze: "yellow" }), BLAZE_LABEL.darkHalo);
  assert.equal(halo({ blaze: "blue" }), MTB_LABEL.halo);
  for (const blaze of BLAZES) assert.ok(contrastRatio(colour({ blaze }), halo({ blaze })) >= 4.5, blaze);
});
