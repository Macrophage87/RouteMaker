// The Layers sheet's rail stations key, as the rider sees it: the transit layer's other stations and bus stops
// (lib/transitStops.ts) are named by their shape, so the key does not lean on colour alone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RailStationsLegend } from "./RailStationsLegend.tsx";

test("the key names the other systems' stations and bus stops by their shapes", async () => {
  const screen = await render(<RailStationsLegend />);
  const key = screen.get("list", "Rail stations legend");
  const items = [...key.querySelectorAll("li")].map((li) => li.textContent?.trim());
  assert.ok(items.includes("Other rail (diamond)"), items.join(" | "));
  assert.ok(items.includes("Bus stop (ring)"), items.join(" | "));
  // Metro's and the Penn Line's rows are still there.
  assert.ok(items.some((item) => item?.startsWith("MARC Penn Line")));
});

test("the diamond and the ring follow the theme, as the other swatches do", async () => {
  const screen = await render(<RailStationsLegend />);
  const rows = [...screen.get("list", "Rail stations legend").querySelectorAll("li")];
  const swatch = (label: string) => rows.find((li) => li.textContent?.trim() === label)?.querySelector("path, circle");
  for (const label of ["Other rail (diamond)", "Bus stop (ring)"]) {
    const style = swatch(label)?.getAttribute("style") ?? "";
    assert.match(style, /var\(--rail-ring\)/, label);
    assert.match(style, /var\(--bg\)/, label);
    assert.equal(swatch(label)?.getAttribute("fill"), null, label);
  }
});
