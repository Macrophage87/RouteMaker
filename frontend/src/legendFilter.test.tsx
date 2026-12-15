// The map key as a filter (beta feedback, 2026-12-15: "could you add a toggle (or slider) for the LTS levels? ... I
// want to toggle to see all the protected routes as a map trace without seeing anything else highlighted";
// stressStyle.js mapLevelFilter). Rendered and looked at as the rider sees it (testSupport/render.ts), and the map's
// filters checked by what they draw.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { click, render } from "./testSupport/render.ts";
import { GoMapKey, StressLegend } from "./lib/stressLegend.ts";
import { mapLevelFilter, setFacilityShown, setLevelShown, showAllOnMap, stressFilters, stressOverlayLayers } from "./stressStyle.js";

afterEach(() => showAllOnMap());

const screenButtons = (root: HTMLElement, name: string) => [...root.querySelectorAll("button")].filter((b) => b.textContent === name).length;
const pressed = (button: HTMLElement) => button.getAttribute("aria-pressed");

test("Go's key: each level is a toggle, pressed while it shows; a tap hides it, and Show all brings it back", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  const calm = screen.button("Calm: comfortable for everyone");
  const busy = screen.button("Busy, fast traffic");
  assert.equal(pressed(calm), "true");
  assert.ok(screen.text().includes("Tap a level to hide or show it"), "one line of hint");
  assert.equal(screen.all("button", "Show all").length, 0, "no Show all while every level shows");

  await click(busy);
  assert.equal(pressed(screen.button("Busy, fast traffic")), "false");
  assert.equal(pressed(screen.button("Calm: comfortable for everyone")), "true", "the other levels stay");
  assert.ok(screen.button("Busy, fast traffic").closest("li")?.classList.contains("legend-hidden"), "the row looks hidden");
  assert.deepEqual(mapLevelFilter().levels, [4]);

  await click(screen.button("Show all"));
  assert.equal(pressed(screen.button("Busy, fast traffic")), "true");
  assert.equal(screen.all("button", "Show all").length, 0, "Show all goes once everything shows");
  assert.deepEqual(mapLevelFilter().levels, []);
  assert.equal(document.activeElement, screen.button("Calm: comfortable for everyone"), "the focus goes to the key, not lost");
});

test("Go's key with the stress layer off has no toggles and no hint", async () => {
  const screen = await render(<GoMapKey levels={false} stations stationColours={["#e51636"]} />);
  assert.equal(screen.all("button").length, 0);
  assert.doesNotMatch(screen.text(), /Tap a level/);
});

test("Plan's legend: a level's row hides it and its half step; Avoid and the bike facilities toggle too", async () => {
  const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
  const lts2 = screen.button(/^LTS 2$/);
  assert.equal(pressed(lts2), "true");
  assert.equal(screen.all("button", /^LTS 2\.5/).length, 0, "the half step is no toggle of its own");
  await click(lts2);
  assert.equal(pressed(screen.button(/^LTS 2$/)), "false");
  const half = [...screen.container.querySelectorAll("li.half-step-row")].find((li) => li.textContent?.startsWith("LTS 2.5"));
  assert.ok(half?.classList.contains("legend-hidden"), "LTS 2.5 follows LTS 2");
  await click(screen.button("Avoid"));
  await click(screen.button("Protected"));
  assert.deepEqual(mapLevelFilter(), { levels: [2, 5], facilities: ["protected"] });
  assert.equal(pressed(screen.button("Protected")), "false");
  await click(screen.button("Show all"));
  assert.deepEqual(mapLevelFilter(), { levels: [], facilities: [] });
});

test("Go and Plan share the state: a level hidden in one shows as hidden in the other", async () => {
  const go = await render(<GoMapKey stations={false} stationColours={[]} />);
  const plan = await render(<StressLegend facilities={new Set()} zoom={15} shown />);
  await click(go.button("For experienced riders"));
  assert.equal(pressed(plan.button(/^LTS 3$/)), "false");
  assert.equal(screenButtons(plan.container, "Show all"), 1, "Plan offers Show all too");
  assert.equal(screenButtons(go.container, "Show all"), 1);
});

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

test("a hidden level draws nothing on the map, its half step, casing and surface marks too; the rest draw as before", () => {
  const halfTwo = { tier: 2, half: true, facility: "none", unpaved: false };
  const unpavedTwo = { tier: 2, facility: "none", unpaved: true };
  const three = { tier: 3, facility: "none" };
  assert.ok(drawnBy(halfTwo).includes("stress-half-2"));
  const before = drawnBy(three);
  setLevelShown(2, false);
  assert.deepEqual(drawnBy(halfTwo), []);
  assert.deepEqual(drawnBy(unpavedTwo), []);
  assert.deepEqual(drawnBy(three), before);
  setLevelShown(2, true);
  assert.ok(drawnBy(halfTwo).includes("stress-half-2"));
});

test("only the protected lanes: every level hidden, the protected rails still draw and nothing else does", () => {
  for (const level of [1, 2, 3, 4, 5]) setLevelShown(level, false);
  setFacilityShown("path", false);
  setFacilityShown("lane", false);
  const protectedLane = drawnBy({ tier: 2, facility: "protected" });
  assert.ok(protectedLane.length > 0 && protectedLane.every((id) => id.includes("protected")), protectedLane.join());
  assert.deepEqual(drawnBy({ tier: 1, trail: true, facility: "path", unpaved: false }), []);
  assert.deepEqual(drawnBy({ tier: 2, facility: "lane" }), []);
  assert.deepEqual(drawnBy({ tier: 1, facility: "none" }), []);
});

test("nothing hidden leaves the map's filters exactly as they were", () => {
  const before = JSON.stringify(stressFilters("weekday_offpeak", false, false, false));
  setLevelShown(3, false);
  assert.notEqual(JSON.stringify(stressFilters("weekday_offpeak", false, false, false)), before);
  showAllOnMap();
  assert.equal(JSON.stringify(stressFilters("weekday_offpeak", false, false, false)), before);
});
