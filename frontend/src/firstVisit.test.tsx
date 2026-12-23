/** Go's first look for the rider, in a place only GET /api/coverage says the map covers (no areas kept from a visit before). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, type Page } from "./testSupport/openApp.ts";
import { click, press, type } from "./testSupport/render.ts";

type Box = [number, number, number, number];
const DC: Box = [-78.05, 38.2, -76.02, 39.72];
const PITTSBURGH: Box = [-80.6, 39.4, -78.05, 41];
const ring = ([w, s, e, n]: Box) => [[w, s], [e, s], [e, n], [w, n], [w, s]];
// Transit in reach round Pittsburgh's Downtown, and no bikeshare there.
const row = { [String(Math.floor(40.44 / 0.02))]: [Math.floor(-80.02 / 0.02), 6] };
const AREAS = {
  type: "Feature",
  properties: { ride_types: { bikeshare: [[-77.2, 38.8, -76.9, 39]], transit: { step: 0.02, rail: row, bus: row, walk: row } } },
  geometry: { type: "MultiPolygon", coordinates: [DC, PITTSBURGH].map((box) => [ring(box)]) },
};
const OUTSIDE = /Your location is outside the area this map covers/;
const DOWNTOWN: [number, number] = [-79.9959, 40.4406];
const OAKLAND = { name: "Carnegie Library", label: "Carnegie Library, Pittsburgh", kind: "library", lon: -79.9498, lat: 40.4427 };

/** The rider at `at`, the location on. */
const standing = ([longitude, latitude]: [number, number]) => {
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition: (ok: (p: unknown) => void) => void setTimeout(() => ok({ coords: { latitude, longitude, accuracy: 8 }, timestamp: Date.now() }), 5), watchPosition: () => 1, clearWatch: () => {} },
  });
};

/** The site, its areas held until `areas` settles: with them, or (null) with a failure. */
const site = (areas: Promise<unknown>) => async (path: string) => {
  if (path === "/api/coverage") return areas;
  if (path.startsWith("/api/geocode")) return { results: [OAKLAND], attribution: [] };
  return null;
};
const held = () => {
  let give: (value: unknown) => void = () => {};
  const areas = new Promise<unknown>((resolve) => (give = resolve));
  return { areas, give };
};
/** The start line's words, and Go's notice. */
const startLine = () => document.querySelector(".go-start-line")?.textContent ?? "";
const notices = () => [...document.querySelectorAll(".go-notice")].map((n) => n.textContent).join(" ");
/** Types a place into the start box (0) or Where to? (1) and picks what is found. */
const pick = async (page: Page, box: 0 | 1) => {
  const input = document.querySelector<HTMLInputElement>(box === 0 ? ".go-start-search input" : ".go-new-body input")!;
  await type(input, "carnegie library");
  await page.until(() => [...(input.closest(box === 0 ? ".go-start-search" : ".go-new-body")?.querySelectorAll('[role="option"]') ?? [])].find((o) => /Carnegie Library/.test(o.textContent ?? "")));
  await press(input, "ArrowDown");
  await press(input, "Enter");
};
const routed = (page: Page) => page.asked.filter((r) => r.path === "/api/route").map((r) => r.body.points.map((p: any) => (Array.isArray(p) ? [p[0], p[1]] : [p.lon, p.lat])));

test("a first visit beyond the home area: the start waits for the areas, then is the rider's location, with that place's ride types", async () => {
  standing(DOWNTOWN);
  const { areas, give } = held();
  const page = await openApp({ mode: "go", answer: site(areas) });
  await page.wait(300);
  assert.equal(startLine(), "Start: finding your location…");
  assert.doesNotMatch(page.text(), OUTSIDE, "not said before the site has said where the map is");
  give(AREAS);
  await page.until(() => startLine() === "Start: your current location");
  assert.doesNotMatch(page.text(), OUTSIDE);
  assert.ok(Math.abs(page.map.center.lng - DOWNTOWN[0]) < 0.01, "the map is at the rider");
  await click(page.button("Ride type Everyday"));
  const tiles = await page.until(() => document.querySelector("#sheet-ride .ride-tile")?.parentElement?.closest("#sheet-ride")?.textContent);
  assert.doesNotMatch(tiles, /Bikeshare/, "Pittsburgh's ride types, not DC's");
  await page.unmount();
});

test("a start typed while the areas are awaited is kept, not refused, and the location found does not replace it", async () => {
  standing(DOWNTOWN);
  const { areas, give } = held();
  const page = await openApp({ mode: "go", answer: site(areas) });
  await click(page.button("Change start"));
  await pick(page, 0);
  await page.until(() => /Carnegie Library/.test(startLine()));
  give(AREAS);
  await page.wait(300);
  assert.match(startLine(), /Carnegie Library/);
  assert.equal(notices(), "");
  await page.unmount();
});

test("a destination picked while the areas are awaited is routed from the location once they come", async () => {
  standing(DOWNTOWN);
  const { areas, give } = held();
  const page = await openApp({ mode: "go", answer: site(areas) });
  await pick(page, 1);
  await page.wait(200);
  assert.deepEqual(routed(page), []);
  give(AREAS);
  await page.until(() => routed(page).length > 0);
  assert.deepEqual(routed(page)[0], [DOWNTOWN, [OAKLAND.lon, OAKLAND.lat]]);
  await page.unmount();
});

test("areas slower than the wait: the start is asked for, then found by itself when they come, the destination picked with it", async () => {
  standing(DOWNTOWN);
  const { areas, give } = held();
  const page = await openApp({ mode: "go", answer: site(areas) });
  await pick(page, 1);
  await page.until(() => /none yet/.test(startLine()));
  assert.deepEqual(routed(page), []);
  give(AREAS);
  await page.until(() => routed(page).length > 0);
  assert.deepEqual(routed(page)[0], [DOWNTOWN, [OAKLAND.lon, OAKLAND.lat]]);
  await page.unmount();
});

test("the areas not to be had: judged by the ones built in", async () => {
  standing(DOWNTOWN);
  const page = await openApp({ mode: "go", answer: site(Promise.resolve(null)) });
  await page.wait(300);
  assert.match(notices(), OUTSIDE, "at once: nothing is waited for");
  await page.unmount();
  standing([-77.03, 38.9]);
  const home = await openApp({ mode: "go", answer: site(new Promise(() => {})) });
  await home.wait(300);
  assert.equal(startLine(), "Start: your current location", "in the home area nothing waits");
  await home.unmount();
});

test("somewhere the map does not cover is still said, once the areas are known", async () => {
  standing([-73.98, 40.75]);
  const { areas, give } = held();
  const page = await openApp({ mode: "go", answer: site(areas) });
  give(AREAS);
  await page.until(() => OUTSIDE.test(notices()));
  await page.unmount();
});
