// Sidewalks left to the route (the owner, 2026-11-30: "Sidewalks should generally only be shown when routed on";
// stressStyle.js hiddenSidewalk).
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { render } from "./testSupport/render.ts";
import { stressFilters, stressOverlayLayers } from "./stressStyle.js";
import { SIDEWALKS_NOTE, StressLegend } from "./lib/stressLegend.ts";

function drawsWith(filter: unknown, properties: Record<string, unknown>, zoom = 15): boolean {
  const compiled = spec.featureFilter(filter as never, "filter").filter;
  return compiled({ zoom } as never, { type: 2, properties, geometry: [] } as never);
}

/** The ids of the overlay layers that would draw a feature at street zoom. */
function drawnBy(properties: Record<string, unknown>): string[] {
  const filters = stressFilters("weekday_offpeak", false, false, false) as Record<string, unknown>;
  return (stressOverlayLayers("stress") as Array<{ id: string }>)
    .filter((layer) => filters[layer.id] !== undefined && drawsWith(filters[layer.id], properties))
    .map((layer) => layer.id);
}

const SIDEWALK = { sidewalk: true, trail: true, roadside: true, facility: "path", unpaved: false };

test("a sidewalk is not drawn on the stress map at any level, half steps too", () => {
  for (const tier of [1, 2, 3, 4, 5]) {
    for (const half of [undefined, true]) assert.deepEqual(drawnBy({ ...SIDEWALK, tier, half }), [], `LTS ${tier}${half ? ".5" : ""}`);
  }
});

test("a sidewalk that joins the bike network stays, so a trail does not stop dead", () => {
  for (const overview of [1, 4]) {
    const drawn = drawnBy({ ...SIDEWALK, tier: 3, overview });
    assert.ok(drawn.includes("stress-3"), `overview ${overview}: ${drawn.join(", ")}`);
  }
  assert.deepEqual(drawnBy({ ...SIDEWALK, tier: 3, overview: 2 }), [], "a bit that joins nothing");
});

test("a road or path that is not a sidewalk is drawn as before", () => {
  for (const tier of [1, 3, 5]) assert.ok(drawnBy({ tier, facility: "none" }).includes(`stress-${tier}`));
  assert.ok(drawnBy({ tier: 1, trail: true, facility: "path", unpaved: false, roadside: true }).includes("stress-1"));
});

test("the traffic stress legend says where sidewalks show", async () => {
  const view = await render(<StressLegend facilities={new Set()} zoom={15} shown />);
  assert.ok(view.text().includes(SIDEWALKS_NOTE), view.text());
  assert.ok(![...view.container.querySelectorAll("li")].some((item) => item.textContent?.startsWith("Sidewalk")), "no Sidewalk row");
});
