/** Start ride on a computer simulates the ride (lib/startOnComputer.ts, sim/simRide.tsx); on a phone it rides. */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, onComputer, press as pressKey } from "./testSupport/render.ts";
import { RIDE_RESUME_KEY } from "./lib/rideResume.ts";
import type { SimRider } from "./sim/simRide.tsx";

const START = [-77.05, 38.9];
const CORNER = [-77.05, 38.91];
const END = [-77.03, 38.91];
const stretch = (from_m: number, to_m: number, street: string, movement: string | null) => ({ kind: "stretch", from_m, to_m, from_mi: from_m / 1609, to_mi: to_m / 1609, street, tier: 1, facility: "none", turn: movement && { movement, onto: street, control: null, severity: null }, severity: null, text: `${street}.` });
/** North, then right onto Second Street, with the turn 1,112 m along. */
const turning = () =>
  plannedRoute([START, CORNER, END], {
    distance_m: 2843,
    stress_spans: [{ from_m: 0, to_m: 2843, tier: 1, facility: null }],
    stress_m: { "1": 2843 },
    facility_m: { none: 2843 },
    description: [stretch(0, 1112, "First Street", null), stretch(1112, 2843, "Second Street", "right")],
  });

const dom = window as unknown as { open: typeof open; routemakerSim?: SimRider };
let located = 0;
const geolocation = { watchPosition: () => ++located, clearWatch() {}, getCurrentPosition: () => void ++located };

/** A computer or a phone, with a location of its own that is counted as it is read. */
function device(computer: boolean) {
  onComputer(computer);
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: geolocation });
  Object.assign(window, { isSecureContext: true });
  located = 0;
}

const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const kept = () => JSON.stringify(Object.entries({ ...localStorage }).sort());
const key = (name: string) => pressKey(document.body, name);
const says = (page: Page, words: RegExp) => page.until(() => words.test(page.container.textContent ?? ""));

async function planned(mode: "go" | "plan", stored: Record<string, string> = {}, answer = (path: string): unknown => (path === "/api/route" ? turning() : null)) {
  const page = await openApp({ mode, stored, hash: `#p=${START.join(",")};${END.join(",")}&preset=default&v=2`, answer });
  await page.until(() => page.all("button", /^(Start|Simulate) ride/)[0]);
  await page.wait(300);
  return page;
}

/** Simulate ride pressed where the browser opens no window: the ride in this one. */
async function simulated(answer?: (path: string) => unknown, stored?: Record<string, string>) {
  device(true);
  dom.open = () => null;
  const page = await planned("plan", stored, answer);
  const before = kept();
  const asked = page.asked.length;
  located = 0;
  await press(page, "Simulate ride");
  await page.until(() => page.all("button", "Next turn")[0]);
  await says(page, /Second Street/);
  return { page, before, sent: () => page.asked.slice(asked).map(({ path }) => path) };
}

for (const mode of ["go", "plan"] as const) {
  test(`${mode}: the button says Simulate ride on a computer and Start ride on a phone`, async () => {
    device(true);
    const computer = await planned(mode);
    assert.ok(computer.all("button", "Simulate ride").length);
    assert.equal(computer.all("button", "Start ride").length, 0);
    await computer.unmount();
    device(false);
    const phone = await planned(mode);
    assert.ok(phone.all("button", "Start ride").length);
    assert.equal(phone.all("button", "Simulate ride").length, 0);
    await phone.unmount();
  });
}

test("on a computer the press opens a phone-size window and hands it the route, once; this page stays as it was", async () => {
  device(true);
  const opened: unknown[][] = [];
  dom.open = ((...how: unknown[]) => (opened.push(how), {})) as typeof open;
  const page = await planned("plan");
  const before = kept();
  await press(page, "Simulate ride");
  assert.equal(opened.length, 1);
  assert.equal(opened[0][0], "/", "no route in the address");
  assert.match(String(opened[0][2]), /popup,width=\d+,height=\d+/);
  assert.equal(page.all("button", "Start anyway").length, 0);
  assert.ok(page.all("button", "Simulate ride").length, "still planning");
  assert.equal(kept(), before);

  const { takeSimRide } = await import("./lib/simWindow.ts");
  assert.equal(takeSimRide(), null, "not in the planner's own window");
  const held = Object.getOwnPropertyDescriptor(window, "opener");
  Object.defineProperty(window, "opener", { configurable: true, value: window });
  window.name = String(opened[0][1]);
  assert.match(takeSimRide() ?? "", /Second Street/);
  assert.equal(takeSimRide(), null, "a reload finds none");
  window.name = "";
  if (held) Object.defineProperty(window, "opener", held);
  await page.unmount();
});

test("a phone's Start ride is a real ride, from the phone's own location", async () => {
  device(false);
  const page = await planned("go");
  await press(page, "Start ride");
  await page.until(() => located > 0);
  assert.ok(localStorage.getItem(RIDE_RESUME_KEY), "kept for Resume");
  assert.equal(page.container.textContent?.includes("Simulated"), false);
  await page.unmount();
});

test("a simulated ride leaves nothing behind: not kept, not counted, the location never read, another ride left is still there", async () => {
  // A ride left on this device, as a phone's own reload leaves it.
  device(false);
  const real = await planned("go");
  await press(real, "Start ride");
  await real.until(() => located > 0);
  const left = localStorage.getItem(RIDE_RESUME_KEY) ?? "";
  await real.unmount();

  const { page, before, sent } = await simulated(undefined, { [RIDE_RESUME_KEY]: left });
  assert.match(before, /Second Street/);
  assert.match(page.container.textContent ?? "", /Simulated ride/);
  assert.equal(page.all("button", /311|Share live/).length, 0);
  for (let i = 0; i < 4; i++) {
    await press(page, "Next turn");
    await page.wait(1100);
  }
  await says(page, /Arrived/);
  // A setting changed on the way goes with the ride.
  localStorage.setItem("routemaker.ride.bigText", "large");
  await press(page, /^(End ride|Done)/);
  await page.until(() => page.all("button", "Simulate ride")[0]);
  assert.equal(kept(), before);
  assert.equal(located, 0);
  assert.deepEqual(sent().filter((path) => /usage|broadcast|group|closures\/report|report311\/|ride-|places-named/.test(path)), []);
  // Only the question the ride left already asks: no summary and no survey.
  const dialogs = page.all("dialog").map((dialog) => dialog.textContent ?? "");
  assert.deepEqual(dialogs.filter((words) => !/^Resume your ride/.test(words)), []);
  assert.equal(navigator.geolocation, geolocation, "the page has its own location back");
  await page.unmount();
});

test("what a simulated ride's page would send is not sent, only what it asks", async () => {
  const { page, sent } = await simulated();
  assert.equal((await fetch("/api/usage", { method: "POST" })).status, 503);
  assert.equal((await fetch(new Request("http://localhost/api/rides/live", { method: "PUT" }))).status, 503);
  await fetch("/api/closures/map");
  await fetch("/api/closures/check", { method: "POST" });
  assert.deepEqual(sent().filter((path) => /usage|rides\/live/.test(path)), []);
  assert.ok(sent().includes("/api/closures/map"));
  assert.ok(sent().includes("/api/closures/check"));
  await press(page, /^End ride/);
  await page.unmount();
});

test("Pause holds the rider where they are, Next turn goes to 300 ft before the turn, on the route; P and N do the same", async () => {
  const { page } = await simulated();
  await press(page, "Pause");
  assert.ok(page.all("button", "Play")[0]);
  // Not the arrival time, which the clock moves on.
  const card = () => page.container.querySelector(".cue-card")?.textContent?.replace(/arriving about .*/, "");
  await page.wait(1100);
  const at = card();
  await page.wait(2200);
  assert.equal(card(), at);
  await press(page, "Next turn");
  await says(page, /300 ft/);
  await page.wait(1100);
  assert.doesNotMatch(page.container.textContent ?? "", /Off the planned route/);
  await key("p");
  await page.until(() => page.all("button", "Pause")[0]);
  await key("n");
  await key("n");
  await key("n");
  await says(page, /Arrived/);
  assert.doesNotMatch(page.container.textContent ?? "", /Off the planned route/);
  await press(page, /^(End ride|Done)/);
  await page.unmount();
});

test("a window out of sight pauses, and stays paused till Play", async () => {
  const { page } = await simulated();
  const seen = (state: string) => Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  seen("hidden");
  document.dispatchEvent(new Event("visibilitychange"));
  await page.until(() => page.all("button", "Play")[0]);
  seen("visible");
  document.dispatchEvent(new Event("visibilitychange"));
  await page.wait(200);
  assert.ok(page.all("button", "Play")[0]);
  Reflect.deleteProperty(document, "visibilityState");
  await press(page, /^End ride/);
  await page.unmount();
});

test("the single-key switch turns P and N off", async () => {
  const { page } = await simulated(undefined, { "routemaker.planKeys": "off" });
  await key("p");
  assert.ok(page.all("button", "Pause")[0]);
  await press(page, /^End ride/);
  await page.unmount();
});

test("a turn missed is re-routed, and the rider goes along the new way", async () => {
  // Straight on past the corner, the new way goes round by Third Street.
  const past = [-77.05, 38.9125];
  const round = plannedRoute([past, [-77.05, 38.915], [-77.03, 38.915], END], {
    distance_m: 2570,
    stress_spans: [{ from_m: 0, to_m: 2570, tier: 1, facility: null }],
    description: [stretch(0, 278, "First Street", null), stretch(278, 2009, "Third Street", "right"), stretch(2009, 2565, "Fourth Street", "right")],
  });
  let plans = 0;
  const { page } = await simulated((path) => (path === "/api/route" ? (plans++ ? round : turning()) : null));
  await press(page, "Next turn");
  dom.routemakerSim?.missNextTurn();
  for (let waited = 0; waited < 60 && !/Third Street/.test(page.container.textContent ?? ""); waited++) await page.wait(1000);
  assert.match(page.container.textContent ?? "", /Third Street/);
  await page.wait(3000);
  await press(page, "Pause");
  await press(page, "Next turn");
  await page.wait(1100);
  assert.match(page.container.textContent ?? "", /300 ft/);
  assert.doesNotMatch(page.container.textContent ?? "", /Off the planned route/);
  await press(page, /^End ride/);
  await page.unmount();
});

test("a walk cannot be simulated, nor a trip by train or share bike: the button says so and opens nothing", async () => {
  device(true);
  dom.open = () => assert.fail("no window");
  const steps = [{ mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] }];
  const walk = { mode: "walk", key: "w", options: [], steps, total_s: 300, minutes: 5, summary: "Walk.", bike_only_s: null, departure: null, credits: [], notes: [] };
  const page = await planned("go", {}, (path) => (path === "/api/route" ? { ...turning(), transit: walk } : null));
  await says(page, /Only bike routes can be simulated\./);
  await press(page, "Simulate ride");
  await page.wait(300);
  assert.equal(page.all("button", "Next turn").length, 0);
  await page.unmount();
});
