// The Layers sheet's rail stations key, as the rider sees it. Every other rail line has its own colour now, so
// the key leaves those stations to the map (the owner, 2026-12-20: "There's going to be a bunch, so a legend
// might not be necessary"); bus stops keep their row, named by their shape so the key does not lean on colour alone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RailStationsLegend } from "./RailStationsLegend.tsx";

test("the key keeps Metro, the Penn Line and bus stops, and drops the other rail row", async () => {
  const screen = await render(<RailStationsLegend />);
  const key = screen.get("list", "Rail stations legend");
  const items = [...key.querySelectorAll("li")].map((li) => li.textContent?.trim() ?? "");
  assert.ok(items.includes("Bus stop (ring)"), items.join(" | "));
  assert.ok(items.some((item) => item.startsWith("MARC Penn Line")), items.join(" | "));
  assert.ok(items.some((item) => / line$/.test(item)), items.join(" | "));
  assert.ok(!items.some((item) => /other rail|diamond/i.test(item)), items.join(" | "));
});

test("the bus stop ring follows the theme's ring and background", async () => {
  const screen = await render(<RailStationsLegend />);
  const rows = [...screen.get("list", "Rail stations legend").querySelectorAll("li")];
  const bus = rows.find((li) => li.textContent?.trim() === "Bus stop (ring)")?.querySelector("circle");
  const style = bus?.getAttribute("style") ?? "";
  assert.match(style, /var\(--rail-ring\)/);
  assert.match(style, /var\(--bg\)/);
});
