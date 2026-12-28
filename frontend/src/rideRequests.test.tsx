/**
 * What a real ride asks the planner for, through the whole page on a phone: its re-route, the check of its trip, the ride
 * after the train, the next leg at a stop and Roam's Ride here. Each is for now and on its own leg's ride type, whatever
 * the plan's settings were.
 */
import { after, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import type { LonLat } from "./lib/geo.ts";
import { TRIP_CHECK_MS } from "./lib/tripCheck.ts";
import { openApp, type Answer, type Page } from "./testSupport/openApp.ts";
import { click, onComputer, type } from "./testSupport/render.ts";
import { at, bikeshareRoute, lineRoute } from "./testSupport/shareRide.ts";

const real = { geolocation: Object.getOwnPropertyDescriptor(navigator, "geolocation"), now: Date.now, every: globalThis.setInterval };
after(() => {
  Date.now = real.now;
  if (real.geolocation) Object.defineProperty(navigator, "geolocation", real.geolocation);
});

/** The page on a phone, planned for the weekend; `fix`: `seconds` on, the phone there. */
async function phone(points: LonLat[], preset: string, answer: Answer, { more = "", mode = "go" as "go" | "plan" } = {}) {
  onComputer(false);
  let ahead = 0;
  Date.now = () => real.now() + ahead;
  let send: ((position: unknown) => void) | null = null;
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: typeof send) => ((send = ok), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  const page = await openApp({ mode, hash: `#p=${points.map((p) => p.join(",")).join(";")}&preset=${preset}&when=weekend${more}&v=2`, answer });
  const fix = async (p: LonLat, seconds = 5, speed = 4) => {
    await page.until(() => send);
    ahead += seconds * 1000;
    await act(async () => {
      send!({ coords: { longitude: p[0], latitude: p[1], accuracy: 6, heading: null, speed }, timestamp: Date.now() });
      await new Promise((resolve) => setTimeout(resolve, 5));
    });
  };
  return { page, fix, routes: () => page.asked.filter(({ path }) => path === "/api/route").map(({ body }) => body) };
}
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));

const step = (mode: string, over: object = {}) => ({ mode, text: `${mode}.`, seconds: 300, wait_s: 0, to: null, lines: [], system: null, with_bike: true, route_line: false, coordinates: [], turns: [], ...over });
const [STATION, PENN, GOAL] = [at(800), at(8000), at(8000, 3000)];
/** A ride to the station, the train to Penn, and a ride on from there. */
const trainTrip = () => {
  const stops = [STATION, at(4000), PENN].map((point, i) => ({ name: ["First Station", "Second Station", "Penn"][i], point, after_s: i * 300 }));
  const steps = [step("ride", { to: "First Station", route_line: true }), step("metro", { to: "Penn", lines: ["Red Line"], system: "Metro", coordinates: stops.map((s) => s.point), stops }), step("ride", { coordinates: [PENN, GOAL] })];
  const option = { key: "k", chosen: true, total_s: 1500, minutes: 25, label: "Red Line", legs: [] };
  return lineRoute(at(0), STATION, "bike-transit", { transit: { mode: "bike-transit", key: "k", options: [option], steps, total_s: 1500, minutes: 25, summary: "", departure: null, credits: [], notes: [], direct: false } } as never);
};
/** A request for now: no time of the plan's, closures as they are, one way. */
const forNow = (body: any) => {
  assert.equal(body.when, undefined, "not the plan's weekend");
  assert.equal(body.depart_at, undefined);
  assert.equal(body.closures_now, true);
  assert.equal(body.loop, undefined);
};

test("Calmer started: a re-route keeps its traffic setting, and the plan's own stays as it was", async () => {
  const points = [at(0), at(3000)];
  const own = lineRoute(points[0], points[1], "default", { stress_m: { "1": 1000, "3": 2000 } } as never);
  const calmer = { ...own, duration_s: own.duration_s + 120, stress_m: { "1": 3000 } };
  const { page, fix, routes } = await phone(points, "default", (path, body: any) =>
    // Once the route itself is on screen, as from a real server.
    path === "/api/route/neighbours" ? new Promise((resolve) => setTimeout(() => resolve({ stress: 70, options: [{ kind: "calmer", stress: 93, route: calmer }] }), 100))
    : path === "/api/route" ? { ...own, geometry: lineRoute(body.points[0], points[1], "default").geometry }
    : null);
  await page.until(() => routes().length);
  const kept = () => [location.hash, ...Object.entries({ ...localStorage }).filter(([key]) => !/ride-left|corridor|usage/.test(key)).map(String)].join("\n");
  const start = await page.until(() => page.all("button", /^Calmer.*Start ride/)[0]);
  const [planned, before] = [routes().at(-1), kept()];
  assert.equal(planned.when, "weekend");
  assert.notEqual(planned.stress, 93);
  await click(start);
  for (const m of [0, 20, 40]) await fix(at(m));
  assert.equal(routes().at(-1), planned, "choosing it plans nothing");
  for (let m = 40; m <= 400; m += 20) await fix(at(60, m));
  const rerouted = await page.until(() => routes().find((body) => body.ride_replan));
  assert.equal(rerouted.stress, 93);
  forNow(rerouted);
  assert.equal(kept(), before);
  await page.unmount();
});

test("the check of a train trip is for now; Ride the rest is a plain ride's request, for now, with none of the trip's fields", async () => {
  const planner: Answer = (path, body: any) => (path !== "/api/route" ? null : body.preset === "bike-transit" ? trainTrip() : lineRoute(body.points[0], GOAL, body.preset));
  // The two-minute check, run by hand.
  const checks: (() => void)[] = [];
  const held = ((run: () => void, ms?: number, ...rest: unknown[]) => (ms === TRIP_CHECK_MS ? (checks.push(run), 0) : real.every(run, ms, ...rest))) as never;
  globalThis.setInterval = held;
  window.setInterval = held;
  try {
    const { page, fix, routes } = await phone([at(0), GOAL], "bike-transit", planner, { more: "&novice=1" });
    await press(page, /^Start ride/);
    const planned = routes().at(-1);
    assert.deepEqual([planned.when, planned.novice_legs], ["weekend", true]);
    for (const m of [0, 20, 40]) await fix(at(m));
    let asked = routes().length;
    await act(async () => checks.at(-1)!());
    const check = await page.until(() => routes()[asked]);
    assert.deepEqual([check.preset, check.transit_option, check.novice_legs], ["bike-transit", "k", true]);
    forNow(check);
    await page.unmount();

    // Start ride pressed at the last station: only the ride after the train is planned, from there.
    const last = await phone([at(0), GOAL], "bike-transit", planner, { more: "&novice=1" });
    await press(last.page, /^Start ride/);
    asked = last.routes().length;
    await last.fix(at(8000, 60));
    const rest = await last.page.until(() => last.routes()[asked]);
    assert.deepEqual([rest.preset, rest.points.at(-1), rest.candidates], ["default", GOAL, false]);
    assert.deepEqual([rest.transit_option, rest.novice_legs, rest.novice_hop, rest.bike], [undefined, undefined, undefined, undefined]);
    forNow(rest);
    await last.page.unmount();
  } finally {
    globalThis.setInterval = real.every;
    window.setInterval = real.every as never;
  }
});

test("Start the next leg: from the rider, for now, the stops behind counted, the bike kept, the drop-off station chosen kept and the pick-up's not", async () => {
  const [home, stop, second, end] = [at(-40, 260), at(2000, -300), at(3500, -300), at(5000, -300)];
  const station = (id: string, p: LonLat) => ({ station_id: id, name: `${id} Dock`, lon: p[0], lat: p[1], percent_full: 50, distance_m: 100, bikes: 9, ebikes: 2, docks: 9, extra_m: null, on_the_way: null });
  const first = bikeshareRoute();
  const { page, fix, routes } = await phone([home, stop, second, end], "bikeshare", (path, body: any) =>
    path === "/api/route" ? { ...first, bikeshare: { ...first.bikeshare, options: [], endings: [], steps: [], notes: [], note_kinds: [], summary: "", credit: "", total_s: 1200, ride_s: 700, walk_s: 480, ride_m: 2000, walk_m: 600, availability: "live", later: [], later_note: body.points.length > 2 ? "Later." : null } }
    : path === "/api/bikeshare/stations" ? { action: body.action, availability: "live", stations: [body.action === "pickup" ? station("Oak", at(0)) : station("Elm", at(5000))], credit: "" }
    : null, { mode: "plan", more: "&bike=classic" });
  await page.until(() => page.all("button", /^Start ride/)[0]);
  for (const name of [/^Oak Dock/, /^Elm Dock/]) {
    await press(page, name);
  }
  await press(page, "Update route");
  await page.until(() => routes().length > 1);
  const planned = routes().at(-1);
  assert.deepEqual([planned.when, planned.pickup_station, planned.dropoff_station], ["weekend", "Oak", "Elm"]);
  await press(page, /^Start ride/);
  // On foot to the dock, on the bike to the next, and on foot to the stop.
  const rideOne = async () => {
    for (const m of [260, 180, 100, 20]) await fix(at(-40, m), 60, 1.3);
    await fix(at(0), 30, 1);
    for (let m = 50; m <= 2000; m += 50) await fix(at(m), 10, 5);
    for (const m of [-60, -120, -180, -240, -290]) await fix(at(2000, m), 45, 1.3);
  };
  await rideOne();
  for (const [left, done] of [[[second, end], 1], [[end], undefined]] as const) {
    const asked = routes().length;
    await press(page, "Start the next leg");
    const next = await page.until(() => routes()[asked]);
    assert.deepEqual([next.points, next.preset, next.keep_bike, next.stops_done], [[at(2000, -290), ...left], "bikeshare", true, done]);
    assert.deepEqual([next.pickup_station, next.dropoff_station], [undefined, "Elm"]);
    forNow(next);
    // The leg after it (the same trip here); after the last, no stop, so its end is Done.
    await page.until(() => !page.all("button", "Start the next leg").length);
    await rideOne();
  }
  await page.until(() => page.all("button", /^Done/)[0]);
  assert.equal(page.all("button", "Start the next leg").length, 0);
  await page.unmount();
});

test("Roam's Ride here is planned for now", async () => {
  const cafe = { name: "Corner Cafe", label: "Corner Cafe, Washington", kind: "place", lon: at(600)[0], lat: at(600)[1] };
  const { page, fix, routes } = await phone([at(0), at(3000)], "default", (path, body: any) => (path === "/api/route" ? lineRoute(body.points[0], body.points.at(-1), "default") : /^\/api\/(geocode|search)/.test(path) ? { results: [cafe], attribution: [] } : path === "/api/nearest" ? { by: "riding", places: [{ distance_m: 600, time_s: 150 }] } : null));
  await page.until(() => routes().some((body) => body.when === "weekend"));
  await press(page, "New destination");
  await press(page, /^More/);
  await page.wait(500);
  await press(page, /^Roam/);
  await fix(at(0));
  await press(page, /^Nearby/);
  await type(await page.until(() => page.all("searchbox", "Search")[0]), "corner cafe");
  await press(page, "Find");
  const asked = routes().length;
  await press(page, /^Ride here/);
  const detour = await page.until(() => routes()[asked]);
  assert.deepEqual(detour.points, [at(0), at(600)]);
  forNow(detour);
  await page.unmount();
});
