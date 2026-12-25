// Go's ride types in the whole App (the owner's pick, 2026-12-23): one button, one popup, two taps; what makes no
// sense at the trip's start left out; Settings, the climb figure and Start ride in reach. The place is never sent.
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { choose, click, type } from "./testSupport/render.ts";

const BOX = { type: "Polygon", coordinates: [[[-80, 37], [-76, 37], [-76, 40], [-80, 40], [-80, 37]]] };
/** Bikeshare and transit round DC alone. */
const RIDE_TYPES = { bikeshare: [[-77.3, 38.7, -76.8, 39.1]], transit: { step: 0.02, bus: {}, rail: { "1945": [-3853, 12] }, walk: { "1945": [-3853, 12] } } };
const site = (own: Answer = () => undefined): Answer => async (path, body: any) =>
  (await own(path, body)) ??
  (path === "/api/coverage" ? { type: "Feature", geometry: BOX, properties: { ride_types: RIDE_TYPES } } : path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points, { preset: body.preset, climb_m: 90 }) : null);

const IN_DC = "#p=-77.03000,38.91000;-77.02000,38.92000&preset=default&v=2";
const IN_WINCHESTER = "#p=-78.16000,39.18000;-78.17000,39.19000&preset=default&v=2";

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
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  await page.until(() => page.asked.some((r) => r.path === "/api/coverage") && !tileNames().includes("Bikeshare"));
  assert.deepEqual(tileNames(), ["Everyday", "Calm", "Direct", "E-bike", "Cargo", "Walk"]);
  // Whatever the page asks in the background, and whenever: only the two ends' own names go by place.
  const byPlace = page.asked.map((r) => r.path).filter((path) => /39\.1[89]|78\.1[67]/.test(path));
  assert.deepEqual(byPlace.filter((path) => !path.startsWith("/api/reverse?")), [], "the popup asks nothing about the place");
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

// The e-bike ride types (the owner, 2026-12-25: "Those should be separate settings and icons in go"): tiles of their own,
// planned, linked and kept as the regular type with its motor on.
const EBIKE_TRIP = IN_DC.replace("preset=default", "preset=bike-transit") + "&stress=70&hills=50&assist=1";
const dials = () => Object.fromEntries([...new URLSearchParams(window.location.hash.slice(1))].filter(([key]) => ["preset", "assist", "bike", "hills"].includes(key)));
const kept = () => Object.fromEntries(Object.keys(localStorage).map((key) => [key, localStorage.getItem(key)!]));
const planned = (page: Page) => page.asked.filter((r) => r.path === "/api/route").at(-1)!.body;

test("an older link with the motor on opens as the e-bike type; the tiles beside it turn the motor off and on", async () => {
  const page = await openApp({ mode: "go", hash: EBIKE_TRIP, answer: site() });
  await press(page, "Ride type Own e-bike plus train or bus");
  await page.until(() => popup(page));
  assert.equal(page.button("My e-bike with transit").getAttribute("aria-pressed"), "true");
  assert.equal(page.button("My bike with transit").getAttribute("aria-pressed"), "false");
  await press(page, "My bike with transit");
  await page.until(() => page.all("button", "Ride type Own bike plus train or bus")[0]);
  await page.until(() => dials().assist === undefined);
  await page.until(() => planned(page).preset === "bike-transit" && !planned(page).assist);
  await press(page, "Ride type Own bike plus train or bus");
  await page.until(() => popup(page));
  await press(page, "Bikeshare e-bike with transit");
  await page.until(() => dials().preset === "bikeshare-transit" && dials().bike === "ebike");
  await page.until(() => planned(page).bike === "ebike");
  assert.deepEqual([planned(page).preset, planned(page).hills], ["bikeshare-transit", -20]);
});

test("Go starts on an e-bike type and a starred one survive a reload; My Go keeps the ride type an older app knows", async () => {
  const page = await openApp({ mode: "go", hash: IN_DC, stored: { "routemaker.favorite-rides": '["rebalance:ebike"]' }, answer: site() });
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  assert.ok(tileNames().includes("Rebalance e-bike"), "a starred type is on the first view");
  await click(page.container.querySelector("#sheet-ride .ride-popup-foot button:last-child")!);
  await page.until(() => page.all("dialog", "Ride settings: Everyday")[0]);
  await choose(page.get("combobox", "Go starts on"), "bike-transit:ebike");
  const stored = kept();
  assert.equal(JSON.parse(stored["routemaker.my-go"]).ride, "bike-transit");
  await page.unmount();
  const again = await openApp({ mode: "go", stored, answer: site() });
  await press(again, "Ride type Own e-bike plus train or bus");
  await again.until(() => popup(again));
  assert.equal(again.button("My e-bike with transit").getAttribute("aria-pressed"), "true");
  assert.ok(tileNames().includes("Rebalance e-bike"));
  await again.unmount();
  // As stored before these types: the regular one, no motor.
  const old = await openApp({ mode: "go", stored: { "routemaker.my-go": '{"home":null,"ride":"bike-transit"}' }, answer: site() });
  await old.until(() => old.all("button", "Ride type Own bike plus train or bus")[0]);
});

test("a slider moved in Go stays where it is when the account's settings arrive late", async () => {
  let reads = 0;
  const answer = site((path, body) => {
    if (path === "/api/me") return { signed_in: true };
    if (path === "/api/me/go") return { home: null, ride: "gravel" };
    if (path !== "/api/me/settings" || body) return undefined;
    reads += 1;
    return reads === 1 ? new Response("", { status: 503 }) : { settings: { v: 1, climbs: true } };
  });
  const page = await openApp({ answer });
  await press(page, "Ride type Gravel");
  await page.until(() => popup(page));
  await click(page.container.querySelector("#sheet-ride .ride-popup-foot button:last-child")!);
  const hills = await page.until(() => page.container.querySelector<HTMLInputElement>('[data-dial="hills"] input'));
  const moved = "3";
  await type(hills, moved);
  await act(async () => void hills.dispatchEvent(new window.Event("pointerup", { bubbles: true }) as unknown as Event));
  assert.equal(hills.value, moved);
  window.dispatchEvent(new window.Event("focus"));
  await page.until(() => reads > 1);
  await page.wait(200);
  assert.equal(page.container.querySelector<HTMLInputElement>('[data-dial="hills"] input')!.value, moved);
});

test("a star pressed is saved to the account", async () => {
  const page = await openApp({ mode: "go", hash: IN_DC, answer: site((path) => (path === "/api/me" ? { signed_in: true } : path === "/api/me/settings" ? { settings: null } : path === "/api/me/go" ? { home: null, ride: null } : undefined)) });
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  await press(page, "More rides");
  await press(page, "Favorite Rebalance e-bike");
  await page.until(() => page.asked.some((r) => r.path === "/api/me/settings" && JSON.stringify(r.body ?? "").includes('"favorites":["rebalance:ebike"]')));
});

test("the e-bike type is named when a change re-plans the trip and when its link is shared", async (t: TestContext) => {
  const sent: string[] = [];
  Object.defineProperty(navigator, "share", { configurable: true, value: async ({ text }: { text: string }) => void sent.push(text) });
  t.after(() => delete (navigator as any).share);
  const page = await openApp({ mode: "go", hash: IN_DC, answer: site() });
  await page.until(() => page.all("button", /Start ride/)[0]);
  await press(page, "Ride type Everyday");
  await page.until(() => popup(page));
  await press(page, "Bikeshare e-bike");
  await page.until(() => /Re-planned for Bikeshare e-bike/.test(page.text()));
  await page.unmount();
  const plan = await openApp({ mode: "plan", hash: IN_DC.replace("preset=default", "preset=bikeshare") + "&stress=80&hills=-20&bike=ebike", answer: site() });
  await press(plan, "Share");
  await press(plan, "Share route");
  await plan.until(() => sent.length > 0);
  assert.match(sent[0], /Ride type: Bikeshare e-bike\./);
});

test("Plan's sentence names a type that is a ride already once", async () => {
  const page = await openApp({ mode: "plan", hash: IN_DC.replace("default", "mass-ride"), answer: site() });
  await page.until(() => /Mass Ride,/.test(page.text()));
  assert.doesNotMatch(page.text(), /Mass Ride ride/);
});
