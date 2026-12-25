/** Go's bike racks at the end of a route: only on a trip that ends with a bike to lock. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";

/** Go's map has a rack's pin, or has none, with a route of this ride type on screen, a rack 200 ft from its end. */
async function rackPinned(preset: string, expected: boolean, bike = ""): Promise<boolean> {
  const page = await openApp({
    mode: "go",
    hash: `#p=-77.03000,38.91000;-77.02000,38.92000&preset=${preset}&v=2${bike}`,
    answer: (path, body: any) =>
      path === "/api/me" ? { signed_in: false }
      : path === "/api/route" ? plannedRoute(body.points, { preset: body.preset })
      : /bike-parking/.test(path) ? new Promise((resolve) => setTimeout(() => resolve({ source: "", points: [{ id: "dc1", x: -77.02, y: 38.9205 }] }), 300)) // after the map
      : null,
  });
  const { drawn } = (await import("./testSupport/fakeMap.mjs" as string)) as { drawn: Set<HTMLElement> };
  await page.until(() => page.container.querySelector(".go-totals"));
  const pinned = () => [...drawn].some((e) => e.matches(".spot-pin-parking"));
  // A pin is waited for however long the machine takes; none, only by giving one the time to come.
  if (expected) await page.until(pinned);
  else await page.wait(500);
  const found = pinned();
  await page.unmount();
  return found;
}

test("racks are pinned where a bike is locked at the end, not on foot or on a docked share bike", async () => {
  assert.ok(await rackPinned("default", true));
  for (const preset of ["walk-transit", "bikeshare"]) assert.ok(!(await rackPinned(preset, false)), preset);
  assert.ok(await rackPinned("bikeshare", true, "&bike=ebike"), "a share e-bike may be left outside a dock");
});
