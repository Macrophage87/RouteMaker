/**
 * The Layers sheet's bikeshare section with two services (v0.45.0): Capital Bikeshare and Pittsburgh's POGOH, each with
 * its own switch, POGOH off by default; and the map's docks in their operator's colour (lib/bikeshareDocks.ts).
 */
import assert from "node:assert/strict";
import test from "node:test";
import { contrastRatio } from "./stressStyle.js";
import { BikeshareSection } from "./lib/bikeshareSection.ts";
import { DOCK_CLUSTERS, DOCK_POINTS, KNOWN_OPERATORS, dockColour, docksGeoJson, docksLayers, docksSource, parseDocks, readOperatorChoices } from "./lib/bikeshareDocks.ts";
import { click, render } from "./testSupport/render.ts";

const store = () => {
  const kept = new Map<string, string>();
  return { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
};

test("Layers: a switch each for Capital Bikeshare and POGOH, POGOH off by default in a bikeshare ride type", async () => {
  const choices = readOperatorChoices(KNOWN_OPERATORS, store(), true);
  let changed: Record<string, boolean> | null = null;
  const screen = await render(<BikeshareSection operators={KNOWN_OPERATORS} choices={choices} onChange={(next) => (changed = next)} status="" />);
  // One of the two on: the section says "Some on".
  const section = screen.get("checkbox", "Bikeshare and e-bikes");
  assert.equal(section.getAttribute("aria-checked"), "true");
  assert.match(screen.text(), /Some on/);
  await click(screen.button("Bikeshare and e-bikes layers"));
  const cabi = screen.get("checkbox", "Capital Bikeshare") as HTMLInputElement;
  const pogoh = screen.get("checkbox", "POGOH") as HTMLInputElement;
  assert.equal(cabi.checked, true);
  assert.equal(pogoh.checked, false);
  await click(pogoh);
  assert.deepEqual(changed, { cabi: true, pogoh: true });
});

test("outside the bikeshare ride types both services are off by default", async () => {
  const choices = readOperatorChoices(KNOWN_OPERATORS, store(), false);
  assert.deepEqual(choices, { cabi: false, pogoh: false });
  const screen = await render(<BikeshareSection operators={KNOWN_OPERATORS} choices={choices} onChange={() => {}} status="" />);
  assert.equal(screen.get("checkbox", "Bikeshare and e-bikes").getAttribute("aria-checked"), "false");
});

test("POGOH's docks are drawn in its own navy, a white mark readable on it, and its count bubbles keep it", () => {
  const pogoh = KNOWN_OPERATORS.find((o) => o.id === "pogoh")!;
  assert.equal(pogoh.initial, "P");
  assert.ok(contrastRatio(pogoh.colour, "#ffffff") >= 4.5);
  const answer = parseDocks({
    availability: "live",
    as_of: 1,
    docks: [
      { operator: "pogoh", id: "2", name: "Eliza Furnace Trail", lon: -79.95, lat: 40.43, classic: 7, ebikes: 3, docks: 4, closed: false },
      { id: "s1", name: "Union Station", lon: -77, lat: 38.9, classic: 1, ebikes: 0, docks: 1, closed: false },
    ],
    free_bikes: [],
    operators: KNOWN_OPERATORS,
    credit: ["POGOH"],
  })!;
  const geo = docksGeoJson(answer.docks, KNOWN_OPERATORS) as { features: Array<{ properties: { o: number } }> };
  assert.deepEqual(
    geo.features.map((f) => f.properties.o),
    [1, 0],
  );
  assert.deepEqual(dockColour(KNOWN_OPERATORS), ["match", ["get", "o"], 1, pogoh.colour, "#c8102e"]);
  const layers = docksLayers(KNOWN_OPERATORS);
  const paint = (id: string) => layers.find((l) => l.id === id)!.paint as Record<string, unknown>;
  assert.deepEqual(paint(DOCK_CLUSTERS)["circle-color"], dockColour(KNOWN_OPERATORS));
  assert.deepEqual(paint(DOCK_POINTS)["circle-color"], ["case", ["get", "closed"], "#6b7280", dockColour(KNOWN_OPERATORS)]);
  assert.deepEqual((docksSource({}) as { clusterProperties: unknown }).clusterProperties, { o: ["max", ["get", "o"]] });
});
