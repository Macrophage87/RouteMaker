/** A press that moves Plan's map to one spot leaves no padding on it, or the next route is framed for room it does not have. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const junction = { m: 1609, lon: -77.025, lat: 38.915, severity: "red", reason: "Crossing a 4-lane road, stop sign", crossed_tier: 4, movement: "straight", control: "stop", kind: "crossing", cost_ft: 4000 };
const profile = { interval_m: 1000, m: [0, 1000, 2000, 3000, 4000, 5000], elevation_m: [10, 12, 20, 25, 20, 10], grade_pct: [0, 1, 1, 0, -1, -1], climbs: [] };

test("a junction pressed in the list, or a spot on the chart: the map goes there and keeps no padding", async () => {
  const page = await openApp({
    mode: "plan",
    hash: "#p=-77.03000,38.91000;-77.02000,38.92000&preset=default&v=2",
    answer: (path, body: any) => (path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points, { intersections: [junction], profile }) : null),
  });
  const moves: any[] = [];
  const { easeTo } = page.map;
  page.map.easeTo = (to: any) => (moves.push(to), easeTo.call(page.map, to));
  const row = await page.until(() => page.container.querySelector<HTMLElement>(".junction-list button"));
  await click(row);
  assert.deepEqual(moves.at(-1).center, [junction.lon, junction.lat]);
  assert.deepEqual(Object.values(page.map.getPadding()), [0, 0, 0, 0]);
  const chart = await page.until(() => page.all("slider", /along the route/)[0]);
  const before = moves.length;
  chart.focus();
  chart.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  await page.until(() => moves.length > before);
  assert.deepEqual(Object.values(page.map.getPadding()), [0, 0, 0, 0]);
  await page.unmount();
});
