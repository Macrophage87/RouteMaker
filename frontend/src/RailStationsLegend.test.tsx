// The Layers sheet's rail stations key, as the rider sees it: the transit layer's other stations and bus stops
// (lib/transitStops.ts) are named by their shape, so the key does not lean on colour alone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RailStationsLegend } from "./RailStations.tsx";

test("the key names the other systems' stations and bus stops by their shapes", async () => {
  const screen = await render(<RailStationsLegend />);
  const key = screen.get("list", "Rail stations legend");
  const items = [...key.querySelectorAll("li")].map((li) => li.textContent?.trim());
  assert.ok(items.includes("Other rail (diamond)"), items.join(" | "));
  assert.ok(items.includes("Bus stop (ring, closer in)"), items.join(" | "));
  // Metro's and the Penn Line's rows are still there.
  assert.ok(items.some((item) => item?.startsWith("MARC Penn Line")));
});
