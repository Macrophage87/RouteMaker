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

test("the diamond is split in line colours and ringed in the theme's, as the other swatches are", async () => {
  const screen = await render(<RailStationsLegend />);
  const rows = [...screen.get("list", "Rail stations legend").querySelectorAll("li")];
  const row = (label: string) => rows.find((li) => li.textContent?.trim() === label);
  const ring = (el: Element | undefined | null) => el?.getAttribute("style") ?? "";
  // The owner, 2026-12-20: "Each line should have a color": a few lines' wedges (the T's), not one fallback green.
  const paths = [...(row("Other rail (diamond)")?.querySelectorAll("path") ?? [])];
  assert.deepEqual(paths.slice(0, -1).map((p) => p.getAttribute("fill")), ["#FB1303", "#00E9FF", "#DBDBDB"]);
  assert.equal(paths.at(-1)?.getAttribute("fill"), "none");
  assert.match(ring(paths.at(-1)), /var\(--rail-ring\)/);
  const bus = row("Bus stop (ring)")?.querySelector("circle");
  assert.match(ring(bus), /var\(--rail-ring\)/);
  assert.match(ring(bus), /var\(--bg\)/);
});
