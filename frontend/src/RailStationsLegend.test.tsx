// The Layers sheet's rail stations key, as the rider sees it: the transit layer's other stations and bus stops
// (lib/transitStops.ts) are named by their shape, so the key does not lean on colour alone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RailStationsLegend } from "./RailStationsLegend.tsx";
import { OTHER_RAIL } from "./lib/transitStops.ts";

test("the key names the other systems' stations and bus stops by their shapes", async () => {
  const screen = await render(<RailStationsLegend />);
  const key = screen.get("list", "Rail stations legend");
  const items = [...key.querySelectorAll("li")].map((li) => li.textContent?.trim());
  assert.ok(items.includes("Other rail (diamond)"), items.join(" | "));
  assert.ok(items.includes("Bus stop (ring)"), items.join(" | "));
  // Metro's and the Penn Line's rows are still there.
  assert.ok(items.some((item) => item?.startsWith("MARC Penn Line")));
});

test("the diamond is the map's other-rail colour and the ring the theme's, as the other swatches are", async () => {
  const screen = await render(<RailStationsLegend />);
  const rows = [...screen.get("list", "Rail stations legend").querySelectorAll("li")];
  const swatch = (label: string) => rows.find((li) => li.textContent?.trim() === label)?.querySelector("path, circle");
  for (const label of ["Other rail (diamond)", "Bus stop (ring)"]) {
    assert.match(swatch(label)?.getAttribute("style") ?? "", /var\(--rail-ring\)/, label);
  }
  // The owner, 2026-12-20: "Pick a color for the other rail infrastructure": the map's diamonds' colour.
  assert.equal(swatch("Other rail (diamond)")?.getAttribute("fill"), OTHER_RAIL);
  assert.match(swatch("Bus stop (ring)")?.getAttribute("style") ?? "", /var\(--bg\)/);
});
