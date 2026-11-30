// The grey sidewalks (the owner, 2026-11-30: "for sidewalks rated higher, don't show the LTS colors, even though they
// are calculated as such maybe make them grey?"; stressStyle.js SIDEWALK_GREY_MIN_TIER).
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { baseSurfaces } from "./testSupport/baseSurfaces.ts";
import { render } from "./testSupport/render.ts";
import {
  DARK_MAP,
  SIDEWALK_CASING_LAYER_ID,
  SIDEWALK_GREY,
  SIDEWALK_GREY_MIN_TIER,
  SIDEWALK_LAYER_ID,
  contrastRatio,
  currentTiers,
  sidewalkGrey,
  stressFilters,
  stressOverlayLayers,
  tiersFor,
  DEFAULT_PALETTE,
} from "./stressStyle.js";
import { SIDEWALK_LEGEND, StressLegend } from "./lib/stressLegend.ts";

type Layer = { id: string; filter: unknown; paint: Record<string, unknown> };

function drawsWith(filter: unknown, properties: Record<string, unknown>, zoom = 15): boolean {
  const compiled = spec.featureFilter(filter as never, "filter").filter;
  return compiled({ zoom } as never, { type: 2, properties, geometry: [] } as never);
}

/** The ids of the overlay layers that would draw a feature at street zoom. */
function drawnBy(properties: Record<string, unknown>): string[] {
  const filters = stressFilters("weekday_offpeak", false, false, false) as Record<string, unknown>;
  return (stressOverlayLayers("stress") as Layer[])
    .filter((layer) => filters[layer.id] !== undefined && drawsWith(filters[layer.id], properties))
    .map((layer) => layer.id);
}

const SIDEWALK_IDS = [SIDEWALK_CASING_LAYER_ID, SIDEWALK_LAYER_ID];

test("a sidewalk at LTS 3 and above draws grey, and in no level's colours or a facility's rails", () => {
  for (const tier of [3, 4, 5]) {
    for (const half of [undefined, true]) {
      const drawn = drawnBy({ tier, half, sidewalk: true, trail: true, roadside: true, facility: "path", unpaved: false });
      assert.deepEqual(drawn.sort(), [...SIDEWALK_IDS].sort(), `LTS ${tier}${half ? ".5" : ""}`);
    }
  }
});

test("a sidewalk below LTS 3 keeps its level's colours: a rater rated it a side path", () => {
  assert.equal(SIDEWALK_GREY_MIN_TIER, 3);
  for (const tier of [1, 2]) {
    const drawn = drawnBy({ tier, half: tier === 2 ? true : undefined, sidewalk: true, trail: true, roadside: true, facility: "path", unpaved: false });
    assert.ok(drawn.includes(`stress-${tier}`), `LTS ${tier}: ${drawn.join(", ")}`);
    assert.ok(!drawn.some((id) => SIDEWALK_IDS.includes(id)), `LTS ${tier}`);
  }
});

test("a road or path that is not a sidewalk keeps its level at every tier", () => {
  for (const tier of [3, 4, 5]) {
    const drawn = drawnBy({ tier, facility: "none" });
    assert.ok(drawn.includes(`stress-${tier}`));
    assert.ok(!drawn.some((id) => SIDEWALK_IDS.includes(id)));
  }
});

test("the grey sidewalk is 3:1 or more off every light base-map surface on its white edge, and off the dark map's lightest", () => {
  for (const [name, surface] of Object.entries(baseSurfaces())) {
    const seen = Math.max(contrastRatio(SIDEWALK_GREY.line, surface), Math.min(contrastRatio(SIDEWALK_GREY.casing, surface), contrastRatio(SIDEWALK_GREY.line, SIDEWALK_GREY.casing)));
    assert.ok(seen >= 3, `${name} ${surface}: ${seen.toFixed(2)}`);
  }
  assert.ok(contrastRatio(SIDEWALK_GREY.darkLine, DARK_MAP.topSurface) >= 3);
});

test("the grey sidewalk follows the dark map and the accessibility switch's wider lines", () => {
  const plain = sidewalkGrey(tiersFor(DEFAULT_PALETTE, false, false));
  const strong = sidewalkGrey(tiersFor(DEFAULT_PALETTE, true, false));
  const dark = sidewalkGrey(tiersFor(DEFAULT_PALETTE, false, true));
  assert.equal(plain.line, SIDEWALK_GREY.line);
  assert.equal(dark.line, SIDEWALK_GREY.darkLine);
  assert.ok(strong.width >= plain.width);
  // Never heavier than a road: LTS 1's width, the thinnest level.
  assert.equal(plain.width, Math.min(...currentTiers().map((tier: { width: number }) => tier.width)));
});

test("the traffic stress legend has a Sidewalk row that says what the grey is", async () => {
  const view = await render(<StressLegend facilities={new Set()} zoom={15} shown />);
  const row = [...view.container.querySelectorAll("li")].find((item) => item.textContent?.startsWith("Sidewalk"));
  assert.ok(row, "no Sidewalk row");
  assert.equal(row.textContent, `Sidewalk${SIDEWALK_LEGEND}`);
  assert.match(SIDEWALK_LEGEND, /grey/);
  assert.match(SIDEWALK_LEGEND, /sidewalk at LTS 3 or above/);
});
