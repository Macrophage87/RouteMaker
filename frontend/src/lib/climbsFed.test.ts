// The Climbs layer's sources hold only the climbs shown (the memory audit of 2026-12-23, finding 3): what the map draws
// is checked by its own filters, run on the real file, against what it drew when the sources held every climb.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import {
  CLIMB_CATEGORIES,
  CLIMBS_LINE_SOURCE_ID,
  CLIMBS_SOURCE_ID,
  addClimbs,
  climbLines,
  climbsFilter,
  climbSummits,
  feedClimbs,
  fedClimbs,
  parseClimbs,
  type Climb,
} from "./climbs.ts";

const climbs = parseClimbs(JSON.parse(readFileSync(new URL("../climb-data/climbs.json", import.meta.url), "utf8"))) as Climb[];

/** The ids the map draws from `data` with the layer's filter at zoom 14. */
function drawn(data: { features: Array<{ properties: Record<string, unknown>; geometry: { type: string } }> }, filter: unknown[]): string[] {
  const f = spec.featureFilter(filter as never, "layers[climbs].filter");
  return data.features
    .filter((feature) => f.filter({ zoom: 14 } as never, { type: 2, properties: feature.properties, geometry: [] } as never))
    .map((feature) => feature.properties.id as string)
    .sort();
}

test("climbs: at every 'Show climbs from', with busy roads' and trails' climbs hidden or not, the map draws the same climbs", () => {
  assert.ok(climbs.length > 1000, "the real file");
  for (const from of CLIMB_CATEGORIES) {
    for (const busy of [true, false]) {
      for (const trails of [true, false]) {
        const filter = climbsFilter(from, busy, trails);
        const fed = fedClimbs(climbs, true, from);
        const all = drawn(climbLines(climbs), filter);
        assert.ok(from === "HC" || all.length > 0, `from ${from}: some drawn`);
        assert.deepEqual(drawn(climbLines(fed), filter), all, `from ${from}`);
        assert.deepEqual(drawn(climbSummits(fed) as never, filter), drawn(climbSummits(climbs) as never, filter), `from ${from}`);
      }
    }
  }
});

test("climbs: at the default Category 4 the sources hold no Category 5 climb, and nothing while the layer is off", () => {
  const fed = fedClimbs(climbs, true, "4");
  assert.ok(fed.length > 0 && fed.length < climbs.length / 2);
  assert.ok(fed.every((c) => c.category !== "5"));
  assert.equal(fedClimbs(climbs, false, "4").length, 0);
});

test("climbs: added holding only the shown climbs, then fed again in place on both sources", () => {
  const sources = new Map<string, { data: { features: unknown[] }; setData(d: { features: unknown[] }): void }>();
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, source: { data: unknown }) => {
      const s = { data: source.data as { features: unknown[] }, setData: (d: { features: unknown[] }) => void (s.data = d) };
      sources.set(id, s);
    },
    addLayer: () => {},
    getLayer: () => undefined,
    hasImage: () => true,
    addImage: () => {},
    setLayoutProperty: () => {},
  };
  const some = [climbs.find((c) => c.category === "5")!, climbs.find((c) => c.category === "3")!];
  addClimbs(map, some, true, 2, undefined, "4");
  for (const id of [CLIMBS_LINE_SOURCE_ID, CLIMBS_SOURCE_ID]) assert.equal(sources.get(id)!.data.features.length, 1, id);
  feedClimbs(map, fedClimbs(some, true, "5"));
  for (const id of [CLIMBS_LINE_SOURCE_ID, CLIMBS_SOURCE_ID]) assert.equal(sources.get(id)!.data.features.length, 2, id);
  feedClimbs(map, fedClimbs(some, false, "5"));
  for (const id of [CLIMBS_LINE_SOURCE_ID, CLIMBS_SOURCE_ID]) assert.equal(sources.get(id)!.data.features.length, 0, id);
});
