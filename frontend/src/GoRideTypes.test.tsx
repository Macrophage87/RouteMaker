// Go's ride types in the whole App (the owner's pick, 2026-12-23): one button, one popup, two taps; what makes no
// sense at the trip's start left out; Settings, the climb figure and Start ride in reach. The place is never sent.
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { choose, click } from "./testSupport/render.ts";

const BOX = { type: "Polygon", coordinates: [[[-80, 37], [-76, 37], [-76, 40], [-80, 40], [-80, 37]]] };
/** Bikeshare and transit round DC alone. */
const RIDE_TYPES = { bikeshare: [[-77.3, 38.7, -76.8, 39.1]], transit: { step: 0.02, bus: {}, rail: { "1945": [-3853, 12] }, walk: { "1945": [-3853, 12] } } };
const site = (own: Answer = () => undefined): Answer => async (path, body: any) =>
  (await own(path, body)) ??
  (path === "/api/coverage" ? { type: "Feature", geometry: BOX, properties: { ride_types: RIDE_TYPES } } : path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points, { preset: body.preset, climb_m: 90 }) : null);

const IN_DC = "#p=-77.03000,38.91000;-77.02000,38.92000&preset=default&v=2";
const IN_WINCHESTER = "#p=-78.16000,39.18000;-78.17000,39.19000&preset=default&v=2";

/** The page checks now and then that the stress tiles answer: always this tile, whatever the place. */
const STRESS_CHECK = "/tiles/stress/12/1171/1566.pbf";

const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const preset = () => new URLSearchParams(window.location.hash.slice(1)).get("preset");
const popup = (page: Page) => page.all("dialog", /^(Ride type|More rides)$/)[0];
const tileNames = () => [...document.querySelectorAll("#sheet-ride .ride-tile")].map((b) => b.getAttribute("aria-label") ?? b.querySelector(".ride-tile-name")?.textContent);

test("two taps choose a ride type: the button, then the tile, which closes the popup", async () => {
  const page = await openApp({ mode: "go", hash: IN_DC, answer: site() });
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  assert.ok(tileNames().includes("Bikeshare") && tileNames().includes("Walk with transit"));
  await press(page, "Calm");
  assert.equal(popup(page), undefined, "closed");
  await page.until(() => page.all("button", "Ride type Calm")[0]);
  await page.until(() => preset() === "novice");
});

test("where there is no bikeshare or transit they are not offered, and nothing asks the server about the place", async () => {
  const page = await openApp({ mode: "go", hash: IN_WINCHESTER, answer: site() });
  // The two ends' own names, asked for as the link opens: under load they come late.
  await page.until(() => page.asked.filter((r) => r.path.startsWith("/api/reverse")).length >= 2);
  await page.wait(200);
  const asked = page.asked.length;
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  assert.deepEqual(tileNames(), ["Everyday", "Calm", "Direct", "E-bike", "Cargo", "Walk"]);
  assert.deepEqual(page.asked.slice(asked).map((r) => r.path).filter((path) => path !== STRESS_CHECK), [], "the popup asks for nothing");
  assert.deepEqual(page.asked.filter((r) => r.path.startsWith("/api/coverage")).map((r) => r.path), ["/api/coverage"], "the same answer for everyone");
});

test("a link's own ride type stays though it is not offered there, and the popup shows it chosen", async () => {
  const page = await openApp({ mode: "go", hash: IN_WINCHESTER.replace("default", "bikeshare"), answer: site() });
  await press(page, "Ride type Bikeshare");
  await page.until(() => popup(page));
  assert.equal(page.button("Bikeshare").getAttribute("aria-pressed"), "true");
  assert.equal(preset(), "bikeshare");
});

test("Settings opens the sliders with Go starts on, and Start ride for the route they planned", async () => {
  const page = await openApp({ mode: "go", hash: IN_DC, answer: site() });
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  await press(page, "More rides");
  assert.ok(page.all("dialog", "More rides")[0]);
  await click(page.container.querySelector("#sheet-ride .ride-popup-foot button:last-child")!);
  const settings = await page.until(() => page.all("dialog", "Ride settings: Everyday")[0]);
  assert.equal(document.activeElement?.textContent, "Ride settings: Everyday", "read from its title");
  assert.ok(settings.querySelector('[data-dial="hills"] input'));
  await page.until(() => [...settings.querySelectorAll("button")].find((b) => b.textContent === "Start ride"));
  await choose(page.get("combobox", "Go starts on"), "cargo");
  assert.equal(JSON.parse(localStorage.getItem("routemaker.my-go")!).ride, "cargo");
  assert.equal(preset(), "default", "what Go starts on is not this trip's");
  await press(page, "Done");
  assert.equal(page.all("dialog").length, 0, "back on the route");
});

test("the climb figure opens the settings at the Hills slider", async () => {
  const page = await openApp({ mode: "go", hash: IN_DC, answer: site() });
  await click(await page.until(() => page.container.querySelector(".go-climb")));
  await page.until(() => document.activeElement?.closest('[data-dial="hills"]'));
});

test("a trip that cannot be planned still has the ride type button under it", async () => {
  const page = await openApp({ mode: "go", hash: IN_DC, answer: site((path) => (path === "/api/route" ? new Response(JSON.stringify({ detail: "no" }), { status: 422 }) : undefined)) });
  await page.until(() => page.all("alert")[0]);
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
});
