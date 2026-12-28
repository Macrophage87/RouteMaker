/** Go's bike racks at the end of a route: only on a trip that ends with a bike to lock. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const stop = (name: string, lon: number, kind = "dock") => ({ kind, name, lon, lat: 38.91, availability: "known", bikes_available: 4, docks_available: 4, walk_m: 60, walk_s: 60, extra_m: 0, on_the_way: true, way_text: "" });
const pair = (ending: string, chosen: boolean) => ({
  rank: 1, chosen, pickup: stop("P St", -77.03), dropoff: ending === "dock" ? stop("20th St", -77.021) : stop("your destination", -77.02, "outside_dock"),
  pickup_station: "p", dropoff_station: ending === "dock" ? "d" : null, ending, ride_m: 2000, total_s: 900, estimated: !chosen, cost_m: 0, text: ending,
});
/** An e-bike's plan with this ending, the other one listed after it (or, for an option asked for again, alone). */
const sharePlan = (ending: string, alone = false) => ({
  bike: "ebike", ending, start: stop("P St", -77.03), end: pair(ending, true).dropoff, walk_start: null, walk_end: null, ride_m: 2000, ride_s: 600, walk_m: 0, walk_s: 0, dock_s: 90, total_s: 900,
  availability: "live", endings: [], pricing: [], pricing_note: null, steps: [], summary: "", notes: [], note_kinds: [], credit: "Capital Bikeshare",
  options: [pair(ending, true), ...(alone ? [] : [pair(ending === "dock" ? "outside_dock" : "dock", false)])],
});

/**
 * Go's map has a rack's pin, or has none, with a route of this ride type on screen, a rack 200 ft from its end. The
 * racks come once the map is there, or before it (`mapLate`, a slow phone's).
 */
async function rackPinned(preset: string, expected: boolean, { share = null as object | null, mapLate = false } = {}): Promise<boolean> {
  let send = () => {};
  const mapThere = new Promise<void>((resolve) => (send = resolve));
  const page = await openApp({
    mode: "go",
    mapLate,
    hash: `#p=-77.03000,38.91000;-77.02000,38.92000&preset=${preset}&v=2${share ? "&bike=ebike" : ""}`,
    answer: (path, body: any) =>
      path === "/api/me" ? { signed_in: false }
      : path === "/api/route" ? plannedRoute(body.points, { preset: body.preset, ...(share ? { bikeshare: share } : {}) })
      : /bike-parking/.test(path) ? (mapLate ? Promise.resolve() : mapThere).then(() => ({ source: "", points: [{ id: "dc1", x: -77.02, y: 38.9205 }] }))
      : null,
  });
  const { drawn } = (await import("./testSupport/fakeMap.mjs" as string)) as { drawn: Set<HTMLElement> };
  send();
  await page.until(() => page.container.querySelector(".go-totals"));
  const pinned = () => [...drawn].some((e) => e.matches(".spot-pin-parking"));
  if (mapLate) {
    await page.until(() => page.asked.some(({ path }) => /bike-parking/.test(path)));
    await page.wait(500);
    assert.ok(!pinned(), "no map yet");
    await page.loadMap();
  }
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
  assert.ok(await rackPinned("bikeshare", true, { share: sharePlan("outside_dock") }), "a share e-bike left outside a dock is locked to a rack");
  assert.ok(!(await rackPinned("bikeshare", false, { share: sharePlan("dock") })), "an e-bike returned to its dock needs none");
});

test("racks that came before the map are pinned once it is there", async () => {
  assert.ok(await rackPinned("default", true, { mapLate: true }));
});

test("Go's options list offers leaving an e-bike at the destination; picked, it is planned and the list stays", async () => {
  const page = await openApp({
    mode: "go",
    hash: "#p=-77.03000,38.91000;-77.02000,38.92000&preset=bikeshare&v=2&bike=ebike",
    answer: (path, body: any) =>
      path === "/api/me" ? { signed_in: false }
      : path === "/api/route" ? plannedRoute(body.points, { preset: "bikeshare", bikeshare: sharePlan(body.ending ?? "dock", !!body.pickup_station) })
      : null,
  });
  const options = () => [...page.container.querySelectorAll<HTMLButtonElement>(".go-bike-option")];
  await page.until(() => options().length === 2);
  assert.deepEqual(options().map((o) => o.getAttribute("aria-pressed")), ["true", "false"]);
  assert.match(options()[1].textContent ?? "", /Leave at your destination, extra fee/);
  assert.equal(page.container.querySelectorAll(".bikeshare-endings").length, 0, "one control, not two");
  await click(options()[1]);
  await page.until(() => options()[1]?.getAttribute("aria-pressed") === "true");
  const sent = page.asked.filter(({ path }) => path === "/api/route").at(-1)!.body;
  assert.deepEqual([sent.ending, sent.pickup_station, sent.dropoff_station], ["outside_dock", "p", undefined]);
  assert.equal(options().length, 2);
  await page.unmount();
});

test("Choose a station is offered where the plan's system has live counts, and not where it has none", async () => {
  for (const counted of [true, false]) {
    const page = await openApp({
      mode: "plan",
      hash: "#p=-77.03000,38.91000;-77.02000,38.92000&preset=bikeshare&v=2&bike=ebike",
      answer: (path, body: any) =>
        path === "/api/me" ? { signed_in: false }
        : path === "/api/route" ? plannedRoute(body.points, { preset: "bikeshare", bikeshare: { ...sharePlan("dock"), counts_published: counted, availability: counted ? "live" : "unknown" } })
        : null,
    });
    await page.until(() => page.container.querySelector(".bikeshare"));
    assert.equal(page.container.querySelectorAll(".stations-fold").length, counted ? 1 : 0);
    await page.unmount();
  }
});

/** A trip whose first option is an e-bike parked outside a dock (no station id), with both endings listed after it. */
const looseBikePlan = (ending: string, alone: boolean) => {
  const plan = sharePlan(ending, true);
  const loose = { ...pair("dock", !alone), pickup: stop("e-bike", -77.0301, "free_bike"), pickup_station: null, text: "loose" };
  return { ...plan, options: alone ? [pair(ending, true)] : [loose, pair("dock", false), pair("outside_dock", false)] };
};

test("Go: the e-bike parked outside a dock can be picked again after Leave at your destination", async () => {
  const page = await openApp({
    mode: "go",
    hash: "#p=-77.03000,38.91000;-77.02000,38.92000&preset=bikeshare&v=2&bike=ebike",
    answer: (path, body: any) =>
      path === "/api/me" ? { signed_in: false }
      : path === "/api/route" ? plannedRoute(body.points, { preset: "bikeshare", bikeshare: looseBikePlan(body.ending ?? "dock", !!body.pickup_station) })
      : null,
  });
  const options = () => [...page.container.querySelectorAll<HTMLButtonElement>(".go-bike-option")];
  const picked = (index: number) => page.until(() => options()[index]?.getAttribute("aria-pressed") === "true");
  await page.until(() => options().length === 3);
  await click(options()[2]);
  await picked(2);
  await click(options()[0]);
  await picked(0);
  assert.doesNotMatch(page.text(), /cannot be planned again/);
  await page.unmount();
});

test("Go: ending at a rack still offers both endings", async () => {
  const page = await openApp({
    mode: "go",
    hash: "#p=-77.03000,38.91000;-77.04000,38.93000&preset=bikeshare&v=2&bike=ebike",
    answer: (path, body: any) =>
      path === "/api/me" ? { signed_in: false }
      : path === "/api/route" ? plannedRoute(body.points, { preset: "bikeshare", bikeshare: sharePlan(body.ending ?? "dock", !!body.pickup_station) })
      : /bike-parking/.test(path) ? { source: "", points: [{ id: "dc1", x: -77.02, y: 38.9205 }] }
      : null,
  });
  const options = () => [...page.container.querySelectorAll<HTMLButtonElement>(".go-bike-option")];
  await page.until(() => options().length === 2);
  // The destination pressed on the map, then left there.
  page.map.fire("click", { point: { x: 0, y: 0 }, lngLat: { lng: -77.02, lat: 38.92 }, originalEvent: new MouseEvent("click") });
  await click(await page.until(() => page.all("button", "Ride here")[0]));
  await page.until(() => page.asked.filter(({ path }) => path === "/api/route").at(-1)!.body.points.at(-1)[0] === -77.02);
  await page.until(() => options().length === 2);
  await click(options()[1]);
  const here = await page.until(() => page.all("button", /bike rack/i).find((b) => /^End at/.test(b.textContent ?? "")));
  const before = page.asked.filter(({ path }) => path === "/api/route").length;
  await click(here);
  await page.until(() => page.asked.filter(({ path }) => path === "/api/route").length > before);
  await page.until(() => options().length === 2);
  const sent = page.asked.filter(({ path }) => path === "/api/route").at(-1)!.body;
  assert.equal(sent.ending, "outside_dock");
  assert.deepEqual(sent.points.at(-1), [-77.02, 38.9205]);
  await page.unmount();
});
