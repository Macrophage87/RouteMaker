/** Start ride on a computer simulates the ride (lib/startOnComputer.ts, sim/simRide.tsx); on a phone it rides. */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, onComputer, press as pressKey, type } from "./testSupport/render.ts";
import { RIDE_RESUME_KEY } from "./lib/rideResume.ts";
import { NEXT_TURN_M, SimRider, nextTurnM } from "./sim/simRide.tsx";
import type { RideModel } from "./lib/navigate.ts";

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
/** End ride slid to its end, as on a real ride: no button ends it before the arrival. */
async function slideToEnd(page: Page) {
  assert.equal(page.all("button", /^(End ride|Done)/).length, 0, "nothing one tap ends");
  const slide = await page.until(() => page.container.querySelector<HTMLInputElement>("input[aria-label='End ride: slide to end']"));
  for (const to of ["25", "50", "75", "100"]) await type(slide, to);
  // The ride is over: the planner is back, and the page has its own location.
  await page.until(() => page.all("button", "Simulate ride")[0]);
  assert.equal(navigator.geolocation, geolocation);
}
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
  assert.equal(window.name, "", "the ordinary app again: Simulate ride there opens a window, not over itself");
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
  // Before the turn, before the end and at it.
  for (let i = 0; i < 3; i++) {
    await press(page, "Next turn");
    await page.wait(1100);
  }
  await says(page, /Arrived/);
  // There is nothing left to pause or skip to, and N starts nothing again.
  await page.until(() => !page.all("button", /^(Pause|Play|Next turn)$/).length);
  assert.match(page.container.textContent ?? "", /Simulated/);
  await key("n");
  await page.wait(1100);
  assert.match(page.container.textContent ?? "", /Arrived/);
  // A setting changed on the way goes with the ride.
  localStorage.setItem("routemaker.ride.bigText", "large");
  await press(page, /^Done/);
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
  await slideToEnd(page);
  await page.unmount();
});

test("Pause holds the rider where they are, Next turn goes to 300 ft before the turn, on the route; P and N do the same", async () => {
  const { page } = await simulated();
  await press(page, "Pause");
  assert.ok(page.all("button", "Play")[0]);
  // Not the arrival time, nor the minutes to sunset (the top row's, or the line under it), which the clock moves on.
  const card = () => {
    const now = page.container.querySelector(".cue-card")!.cloneNode(true) as Element;
    for (const light of now.querySelectorAll(".ride-top, .ride-light-below")) light.remove();
    return now.textContent!.replace(/arriving about .*/, "");
  };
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
  await press(page, /^Done/);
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
  await slideToEnd(page);
  await page.unmount();
});

test("the single-key switch turns P and N off", async () => {
  const { page } = await simulated(undefined, { "routemaker.planKeys": "off" });
  assert.equal(page.container.querySelectorAll("[aria-keyshortcuts=P], [aria-keyshortcuts=N]").length, 0);
  await key("p");
  assert.ok(page.all("button", "Pause")[0]);
  await slideToEnd(page);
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
  await slideToEnd(page);
  await page.unmount();
});

test("a saved route kept fixed is simulated fixed, as Start rides it", async () => {
  device(true);
  dom.open = (() => ({})) as unknown as typeof open;
  const handed = () => JSON.parse(JSON.parse((window as unknown as { routemakerSimulatedRide: string }).routemakerSimulatedRide).ride);
  const plain = await planned("plan");
  await press(plain, "Simulate ride");
  assert.notEqual(handed().fixed, true);
  await plain.unmount();
  const row = { id: 7, name: "Commute", source: "plan", distance_m: 2843, preset: "default", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", tags: [], fixed: true, archived_at: null };
  const inputs = { hash: "#p=-77.05,38.9;-77.03,38.91&preset=default&v=2", points: [START, END], preset: "default", dials: {} };
  const line = [START, CORNER, END];
  const page = await planned("go", {}, (path) =>
    path === "/api/me" ? { signed_in: true } : path === "/api/me/routes" ? { routes: [row] } : path === "/api/me/routes/7" ? { gpx: "", line, inputs, answer: turning(), ...row } : path === "/api/route" ? turning() : null,
  );
  await press(page, "New destination");
  await press(page, "Load route");
  await press(page, /^Commute/);
  await page.wait(1000);
  await press(page, "Simulate ride");
  assert.equal(handed().fixed, true);
  await page.unmount();
});

test("weather notices stay off a simulated ride; closures are still asked about", async () => {
  const alert = { id: "a", event: "Special Weather Statement", severity: "Moderate", onset: null, ends: null, area: "District of Columbia", instruction: "", url: "https://forecast.weather.gov/" };
  const { page, sent } = await simulated((path) => (path === "/api/route" ? turning() : path === "/api/weather/check" ? { alerts: [alert], rain: null, storm: null, gale: null, unchecked: [] } : null));
  await page.until(() => sent().some((path) => path.startsWith("/api/weather/check")));
  await page.wait(500);
  assert.equal(page.container.querySelectorAll(".ride-notes .weather-alert").length, 0);
  assert.equal(page.all("button", "Dismiss").length, 0);
  assert.ok(sent().some((path) => path.startsWith("/api/closures")));
  await slideToEnd(page);
  await page.unmount();
});

const cue = (kind: "turn" | "stop" | "end", atM: number, joined = false) => ({ kind, atM, joined, movement: kind === "turn" ? "left" : null });
const line = (lengthM: number, ...cues: ReturnType<typeof cue>[]) => ({ lengthM, cues }) as unknown as RideModel;
/** Every place Next turn lands, from the start. */
const landings = (model: RideModel) => {
  const at: number[] = [];
  for (let to = nextTurnM(model, 0); to !== null; to = nextTurnM(model, to)) at.push(Math.round(to));
  return at;
};

test("Next turn lands before each turn and stop, then the end, never past the end nor on from an arrival", () => {
  const before = (m: number) => Math.round(m - NEXT_TURN_M);
  assert.deepEqual(landings(line(3000, cue("turn", 500), cue("stop", 1500), cue("turn", 2000), cue("end", 3000))), [before(500), before(1500), before(2000), before(3000), 2992]);
  // Close together: just past the one before; one closer still was seen with it.
  assert.deepEqual(landings(line(3000, cue("stop", 500), cue("turn", 505), cue("turn", 560))), [before(500), 517, before(3000), 2992]);
  // A turn just before the end.
  assert.deepEqual(landings(line(1000, cue("turn", 995))), [before(995), 992]);
  assert.equal(nextTurnM(line(1000, cue("turn", 995)), 985), null, "arriving already");
});

test("the rider goes at 12 mph by the clock, however late the page's timers, and does not leap after a long gap", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "setTimeout"] });
  let clock = 0;
  t.mock.method(performance, "now", () => clock);
  const rider = new SimRider([-77.05, 38.9]);
  const start = { lengthM: 3000, cues: [], coordinates: [[-77.05, 38.9], [-77.05, 38.927]], along: Float64Array.from([0, 3000]) } as unknown as RideModel;
  rider.follow(start);
  let lat = 0;
  rider.geolocation.watchPosition(({ coords }) => (lat = coords.latitude));
  const metres = () => ((lat - 38.9) * 3000) / 0.027;
  const passes = (ms: number) => {
    clock += ms;
    t.mock.timers.tick(1000);
  };
  const near = (m: number) => assert.ok(Math.abs(metres() - m) < 0.1, `${metres()} is not ${m}`);
  passes(1000);
  near(5.36);
  passes(2500);
  near(5.36 * 3.5);
  passes(60_000);
  near(5.36 * 8.5);
  rider.setPaused(true);
  passes(1000);
  rider.setPaused(false);
  passes(1000);
  near(5.36 * 9.5);
  rider.stop();
});

test("a walk cannot be simulated, nor a trip by train or share bike: the button says so and opens nothing", async () => {
  device(true);
  dom.open = () => assert.fail("no window");
  const steps = [{ mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] }];
  const walk = { mode: "walk", key: "w", options: [], steps, total_s: 300, minutes: 5, summary: "Walk.", bike_only_s: null, departure: null, credits: [], notes: [] };
  const train = { ...walk, mode: "bike-transit", steps: [{ ...steps[0], mode: "ride" }] };
  for (const mode of ["go", "plan"] as const) {
    for (const route of [{ transit: walk, preset: "walk" }, { preset: "run" }, { transit: train, preset: "bike-transit" }]) {
      const page = await planned(mode, {}, (path) => (path === "/api/route" ? { ...turning(), ...route } : null));
      const about = `${mode} ${route.preset}`;
      const button = await page.until(() => page.all("button", "Simulate ride")[0]);
      assert.equal(button.getAttribute("aria-disabled"), "true", about);
      const why = document.getElementById(button.getAttribute("aria-describedby") ?? "");
      assert.equal(why?.textContent, "Bike routes only.", about);
      assert.equal(why?.closest(".visually-hidden"), null, `${about}: seen, not only said`);
      await click(button);
      await page.wait(300);
      assert.equal(page.all("button", "Next turn").length, 0);
      await page.unmount();
    }
  }
});

test("Own bike + transit's Ride the whole way is a bike route: it is simulated", async () => {
  device(true);
  let opened = 0;
  dom.open = (() => ({ n: ++opened })) as unknown as typeof open;
  const whole = { mode: "bike-transit", key: "ride", direct: true, options: [], steps: [{ mode: "ride", text: "Ride 20 min to your destination.", seconds: 1200, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], turns: [] }], total_s: 1200, minutes: 20, summary: "About 20 min.", bike_only_s: 1200, departure: null, credits: [], notes: [] };
  const page = await planned("plan", {}, (path) => (path === "/api/route" ? { ...turning(), preset: "bike-transit", transit: whole } : null));
  const button = await page.until(() => page.all("button", "Simulate ride")[0]);
  assert.equal(button.getAttribute("aria-disabled"), null);
  await click(button);
  assert.equal(opened, 1);
  await page.unmount();
});
