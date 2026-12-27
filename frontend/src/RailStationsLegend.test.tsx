// The Layers sheet's rail stations key, as the rider sees it. Every other rail line has its own colour now, so
// the key leaves those stations to the map (the owner, 2026-12-20: "There's going to be a bunch, so a legend
// might not be necessary"); bus stops keep their row, drawn as the map's bus (the owner, 2026-12-21: "add a bus icon at the bus stops instead
// of a circle, so it's not confused with intersections").
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { RailStationsLegend } from "./RailStationsLegend.tsx";
import { stopFeatures } from "./lib/transitStops.ts";

test("the key keeps Metro, the Penn Line and bus stops, and drops the other rail row", async () => {
  const screen = await render(<RailStationsLegend />);
  const key = screen.get("list", "Rail stations legend");
  const items = [...key.querySelectorAll("li")].map((li) => li.textContent?.trim() ?? "");
  assert.ok(items.includes("Bus stop"), items.join(" | "));
  assert.ok(items.some((item) => item.startsWith("MARC Penn Line")), items.join(" | "));
  assert.ok(items.some((item) => / line$/.test(item)), items.join(" | "));
  assert.ok(!items.some((item) => /other rail|diamond/i.test(item)), items.join(" | "));
});

test("the bus stop's tile follows the theme's ring, its bus the background, and it is no ring", async () => {
  const screen = await render(<RailStationsLegend />);
  const rows = [...screen.get("list", "Rail stations legend").querySelectorAll("li")];
  const swatch = rows.find((li) => li.textContent?.trim() === "Bus stop")?.querySelector("svg");
  assert.ok(swatch);
  assert.equal(swatch.querySelector("circle"), null);
  assert.match(swatch.querySelector("rect")?.getAttribute("style") ?? "", /var\(--rail-ring\)/);
  assert.match(swatch.querySelector("g")?.getAttribute("style") ?? "", /var\(--bg\)/);
});

test("a commuter bus stop has its own row, the same bus on the commuter tile", async () => {
  // The owner, 2026-12-23: "Commuter busses and metro busses should have different colors. Only show the commuter bus
  // at full zoom".
  const screen = await render(<RailStationsLegend />);
  const rows = [...screen.get("list", "Rail stations legend").querySelectorAll("li")];
  const row = rows.find((li) => li.textContent?.trim() === "Commuter bus stop (closest zoom)");
  assert.ok(row, rows.map((li) => li.textContent).join(" | "));
  const swatch = row.querySelector("svg");
  assert.match(swatch?.querySelector("rect")?.getAttribute("style") ?? "", /var\(--commuter-tile\)/);
  assert.match(swatch?.querySelector("g")?.getAttribute("style") ?? "", /var\(--bg\)/);
});

test("a ferry dock has its row only once the map has drawn one", async () => {
  const screen = await render(<RailStationsLegend />);
  const labels = () => [...screen.get("list", "Rail stations legend").querySelectorAll("li")].map((li) => li.textContent?.trim());
  assert.ok(!labels().includes("Ferry dock"));
  await act(async () => void stopFeatures([{ system: "Harbor Ferry", name: "Pier 1", lon: -74, lat: 40.7, bus: false, ferry: true }], []));
  assert.ok(labels().includes("Ferry dock"));
});

test("a trolley stop has its row only once the map has drawn one", async () => {
  const screen = await render(<RailStationsLegend />);
  const labels = () => [...screen.get("list", "Rail stations legend").querySelectorAll("li")].map((li) => li.textContent?.trim());
  const trolley = { system: "SEPTA Trolley", name: "Walnut St", lon: -75.2, lat: 39.9, bus: false, street: true };
  // One at a station of the L's draws no trolley.
  await act(async () => void stopFeatures([trolley, { ...trolley, system: "SEPTA L", street: undefined }], []));
  assert.ok(!labels().includes("Trolley stop"));
  await act(async () => void stopFeatures([trolley], []));
  assert.ok(labels().includes("Trolley stop"));
});
