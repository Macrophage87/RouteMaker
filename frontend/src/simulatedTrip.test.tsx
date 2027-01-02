/**
 * A simulated trip on a computer (sim/simRide.tsx): bike, foot, trains, a bus and share bikes from Start to the
 * destination. The ride screen is the real one and finds every handoff from the fixes and the clock it is given.
 * The town is made up: stations on one street, First, Second and Third, about a mile apart.
 */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { haversineM, type LonLat } from "./lib/geo.ts";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { dom, press, says, simulating, slideToEnd } from "./testSupport/simulatedRide.ts";

const at = (east: number, north = 0): LonLat => [-77.05 + east / 86_500, 38.9 + north / 111_195];
const HOME = at(0);
const FIRST = at(800);
const SECOND = at(2400);
const THIRD = at(4000);
const GOAL = at(4000, 900);
const lengthM = (points: LonLat[]) => points.slice(1).reduce((m, point, i) => m + haversineM(points[i], point), 0);

/** The line ridden or walked, along `street`. */
function way(points: LonLat[], street: string, extra: object = {}) {
  const m = Math.round(lengthM(points));
  const stretch = { kind: "stretch", from_m: 0, to_m: m, from_mi: 0, to_mi: m / 1609, street, tier: 1, facility: "none", turn: null, severity: null, text: `${street}.` };
  return plannedRoute(points, { distance_m: m, stress_spans: [{ from_m: 0, to_m: m, tier: 1, facility: null }], description: [stretch], ...extra });
}
const step = (mode: string, seconds: number, over: object = {}) => ({ mode, text: `${mode}.`, seconds, wait_s: 0, to: null, lines: [], system: null, with_bike: false, route_line: false, coordinates: [], turns: [], ...over });
const stops = [["First Station", FIRST, 0], ["Second Station", SECOND, 180], ["Third Station", THIRD, 360]].map(([name, point, after_s]) => ({ name, point, after_s }));
const vehicle = (mode: string, line: string, over: object = {}) => step(mode, 360, { text: `Board the ${line}.`, wait_s: 240, to: "Third Station", lines: [line], system: mode === "bus" ? "Metrobus" : "Metro", coordinates: [FIRST, SECOND, THIRD], stops, toward: "Eastville", every_min: 8, ...over });
const enter = step("enter", 120, { text: "About 2 min into the station." });
const exit = step("exit", 120, { text: "About 2 min out of the station." });
const trip = (mode: string, steps: object[], over: object = {}) => ({ mode, key: "k", options: [], steps, total_s: 1500, minutes: 25, summary: "About 25 min.", bike_only_s: null, departure: null, credits: [], notes: [], direct: false, ...over });

const byBike = (...middle: object[]) =>
  way([HOME, FIRST], "First Street", {
    preset: "bike-transit",
    transit: trip("bike-transit", [step("ride", 150, { to: "First Station", with_bike: true, route_line: true }), ...middle, step("ride", 170, { text: "Ride 3 min to your destination.", with_bike: true, coordinates: [THIRD, GOAL] })]),
  });
const metro = vehicle("metro", "Red Line", { with_bike: true });
const dock = (name: string, point: LonLat) => ({ kind: "dock", name, lon: point[0], lat: point[1], station_id: name, availability: "known", bikes_available: 9, classic_available: 9, ebikes_available: 0, docks_available: 9 });
const onFoot = (from: LonLat, to: LonLat, name: string) => ({ geometry: { type: "LineString", coordinates: [from, to] }, distance_m: lengthM([from, to]), duration_s: lengthM([from, to]) / 1.34, to: name, turns: [] });

/** The trip simulated; `after`: what a plan made on the way answers (else straight there by bike, on Last Street). */
async function simulateTrip(route: object, preset: string, points = [HOME, GOAL], after: (body: any) => unknown = (body) => way(body.points, "Last Street", { preset: body.preset }), stored: Record<string, string> = {}) {
  let plans = 0;
  const { page, sent } = await simulating(async () => {
    const page = await openApp({ mode: "plan", stored, hash: `#p=${points.map((p) => p.join(",")).join(";")}&preset=${preset}&v=2`, answer: (path, body) => (path === "/api/route" ? (plans++ ? after(body) : route) : path.startsWith("/api/transit/") ? { live: true } : null) });
    await page.until(() => page.all("button", "Simulate ride")[0]);
    await page.wait(300);
    return page;
  });
  return { page, sent, planned: () => page.asked.filter(({ path }) => path === "/api/route").map(({ body }) => body).slice(1) };
}

const words = (page: Page) => page.container.querySelector("section.ride")?.textContent ?? "";
/** Next step till the ride screen says each of `seen` in turn, and no more presses than `most` between two of them. */
async function stepsThrough(page: Page, seen: RegExp[], most = 5) {
  for (const look of seen) {
    for (let i = 0; !look.test(words(page)); i++) {
      assert.ok(i < most, `after ${most} steps still no ${look} in: ${words(page)}`);
      await press(page, "Next step");
      // A plan asked for on the way.
      await page.wait(300);
    }
  }
}
const done = async (page: Page) => {
  await page.until(() => !page.all("button", /^(Pause|Next step)$/).length);
  await press(page, /^Done/);
  await page.until(() => page.all("button", "Simulate ride")[0]);
  await page.unmount();
};

test("own bike and Metro: to the station, the wait, on board, off, and the ride on from there to the end; the clock then the page's own again", async () => {
  const real = { Date, setInterval, clearInterval, fetch };
  const { page, planned } = await simulateTrip(byBike(enter, metro, exit), "bike-transit");
  const pageFetch = globalThis.fetch;
  assert.notEqual(Date, real.Date);
  const began = Date.now();
  await stepsThrough(page, [/Ride to|First Street/, /Red Line toward Eastville/, /Get off at Third Station2 stops left/, /1 stop left/, /out of the station/, /Last Street|The end of the route/, /Arrived/]);
  // Its own time: the ride there, the wait and the train, far longer than the test took.
  assert.ok(Date.now() - began > 10 * 60_000, `${(Date.now() - began) / 1000} s`);
  // The ride after the train starts by itself, planned from where it left the rider.
  const [rest] = planned();
  assert.ok(haversineM(rest.points[0], THIRD) < 60);
  assert.deepEqual(planned().length, 1);
  assert.notEqual(pageFetch, real.fetch);
  await done(page);
  assert.equal(Date, real.Date);
  assert.equal(setInterval, real.setInterval);
  assert.equal(clearInterval, real.clearInterval);
  assert.ok(Math.abs(Date.now() - performance.timeOrigin - performance.now()) < 5000);
});

test("underground without a single fix, the timetable alone takes the ride on to the street", async () => {
  const { page } = await simulateTrip(byBike(enter, metro, exit), "bike-transit");
  dom.routemakerSim?.loseWifi();
  await stepsThrough(page, [/Red Line toward Eastville/, /Get off at Third Station/, /The end of the route/, /Arrived/], 8);
  await done(page);
});

test("a train missed: the ride waits for the next one", async () => {
  const { page } = await simulateTrip(byBike(enter, metro, exit), "bike-transit");
  dom.routemakerSim?.missNextTrain();
  await stepsThrough(page, [/Red Line toward Eastville/]);
  const came = Date.now();
  await stepsThrough(page, [/Get off at Third Station/, /Arrived/], 8);
  assert.ok(Date.now() - came > 12 * 60_000);
  await done(page);
});

test("a bus ridden past the stop: the ride notices by itself, and says so; its next stop too, though skipped through", async () => {
  const steps = [step("walk", 600, { text: "Walk 10 min to First Station.", to: "First Station", route_line: true }), vehicle("bus", "D80"), step("walk", 600, { text: "Walk 11 min to your destination.", coordinates: [THIRD, GOAL] })];
  const { page } = await simulateTrip(way([HOME, FIRST], "First Street", { preset: "walk-transit", transit: trip("walk-transit", steps) }), "walk-transit", [HOME, GOAL], undefined, { "routemaker.ride": JSON.stringify({ output: "neither", verbosity: "full", chosen: true }) });
  dom.routemakerSim?.ridePastStop();
  await stepsThrough(page, [/D80 toward Eastville/, /Next stop: Third Station\. Press the stop button to get off there\./, /Get off here: Third Station/, /You may have passed Third Station/, /Arrived/], 8);
  await done(page);
});

test("ridden past the stop when asked for on the way, not only before boarding; the row has the simulated time", async () => {
  const steps = [step("walk", 600, { text: "Walk 10 min to First Station.", to: "First Station", route_line: true }), vehicle("bus", "D80", { with_bike: true }), step("walk", 600, { text: "Walk 11 min to your destination.", coordinates: [THIRD, GOAL] })];
  const { page } = await simulateTrip(way([HOME, FIRST], "First Street", { preset: "walk-transit", transit: trip("walk-transit", steps) }), "walk-transit", [HOME, GOAL], undefined, { "routemaker.ride": JSON.stringify({ output: "neither", verbosity: "full", chosen: true }) });
  await stepsThrough(page, [/D80 toward Eastville/, /Get off at Third Station/]);
  dom.routemakerSim?.ridePastStop();
  const row = () => page.container.querySelector(".sim-clock")?.textContent;
  const before = row();
  assert.match(before ?? "", /^\d{1,2}:\d\d\s[AP]M$/);
  // Off the bus, the bike first; then carried past it.
  await stepsThrough(page, [/Get off here: Third Station\. Take your bike off the rack\./, /You may have passed Third Station/], 8);
  assert.notEqual(row(), before);
  await stepsThrough(page, [/Arrived/], 8);
  await done(page);
});

test("Pause while waiting stops the time too, and Play goes on from there", async () => {
  const { page } = await simulateTrip(byBike(enter, metro, exit), "bike-transit");
  await stepsThrough(page, [/Red Line toward Eastville/]);
  await press(page, "Pause");
  const paused = Date.now();
  const card = words(page);
  await page.wait(3500);
  assert.equal(Date.now(), paused);
  assert.equal(words(page), card);
  await press(page, "Play");
  await page.wait(1100);
  assert.ok(Date.now() - paused >= 1000 && Date.now() - paused < 5000);
  // Next step still goes on from a pause, and stays paused there.
  await press(page, "Pause");
  await stepsThrough(page, [/Get off at Third Station/]);
  assert.ok(page.all("button", "Play")[0]);
  await slideToEnd(page);
  await page.unmount();
});

test("what is live now is not asked once the simulated clock has moved on; a plan made then leaves then", async () => {
  const { page, planned } = await simulateTrip(byBike(enter, metro, exit), "bike-transit");
  assert.equal((await fetch("/api/transit/next-vehicle?x=1")).status, 200);
  await stepsThrough(page, [/Get off at Third Station/], 8);
  assert.equal((await fetch("/api/transit/next-vehicle?x=1")).status, 503);
  assert.equal((await fetch("/api/transit/station-times?x=1")).status, 503);
  const plan = async (body: object) => (await fetch("/api/route", { method: "POST", body: JSON.stringify(body) }), planned().at(-1));
  assert.match((await plan({ points: [HOME, GOAL], preset: "bike-transit" })).depart_at, /^\d{4}-\d\d-\d\dT\d\d:\d\d-0[45]:00$/);
  assert.equal((await plan({ points: [HOME, GOAL], preset: "default" })).depart_at, undefined);
  await slideToEnd(page);
  await page.unmount();
});

test("own bike on a bus's rack: the stop, the bus, and the ride from its last stop by itself; no Ride the rest to press before it", async () => {
  const { page, planned } = await simulateTrip(byBike(vehicle("bus", "D80", { with_bike: true })), "bike-transit");
  for (const look of [/D80 toward Eastville/, /Get off at Third Station/, /1 stop left/]) {
    await stepsThrough(page, [look]);
    assert.equal(page.all("button", "Ride the rest").length, 0, `${look}`);
  }
  assert.equal(planned().length, 0);
  await stepsThrough(page, [/Last Street|The end of the route/, /Arrived/]);
  assert.equal(planned().length, 1);
  await done(page);
});

test("Bikeshare: the walk to the dock, the bike, the ride, the dock and the walk to the door", async () => {
  const [from, to] = [at(0, 150), at(4000, 150)];
  const share = { bike: "classic", ending: "dock", start: dock("Oak Dock", HOME), end: dock("Elm Dock", THIRD), walk_start: onFoot(from, HOME, "Oak Dock"), walk_end: onFoot(THIRD, to, "your destination"), ride_m: 4000, ride_s: 900, walk_m: 300, walk_s: 220, total_s: 1120, availability: "live", endings: [], steps: [], summary: "Bikeshare.", options: [], notes: [], credit: "" };
  const { page } = await simulateTrip(way([HOME, THIRD], "First Street", { preset: "bikeshare", bikeshare: share }), "bikeshare", [from, to]);
  await stepsThrough(page, [/Walk to the dock at Oak Dock/, /Take a bike/, /To the end/, /Dock at Elm Dock/, /Walk .*finish/]);
  // A walk is left: End ride is a slide till the door.
  assert.equal(page.all("button", /^Done/).length, 0);
  await stepsThrough(page, [/Arrived/]);
  await done(page);
});

test("Bikeshare and Metro: the share bike to the station, docked, the train, and the walk", async () => {
  const steps = [
    step("take", 60, { text: "Walk 1 min to the bikeshare dock at Oak Dock and take a classic bike.", to: "Oak Dock", coordinates: [at(0, 80), HOME] }),
    step("bikeshare", 160, { text: "Ride the bikeshare bike 3 min and dock it at Elm Dock.", to: "Elm Dock", route_line: true }),
    step("walk", 60, { text: "Walk 1 min to First Station.", to: "First Station", coordinates: [at(720), FIRST] }),
    enter,
    vehicle("metro", "Red Line"),
    exit,
    step("walk", 220, { text: "Walk 4 min to your destination.", coordinates: [THIRD, at(4000, 300)] }),
  ];
  const { page } = await simulateTrip(way([HOME, at(720)], "First Street", { preset: "bikeshare-transit", transit: trip("bikeshare-transit", steps) }), "bikeshare-transit", [at(0, 80), at(4000, 300)]);
  await stepsThrough(page, [/Oak Dock/, /Take a bike/, /Elm Dock/, /Walk to First Station.*Red Line toward Eastville/, /into the station\..*Red Line toward Eastville/, /Get off at Third Station/, /1 stop left/, /Walk .*(finish|destination)/, /Arrived/]);
  await done(page);
});

test("a trip with a stop: Next step is dimmed where the ride waits for a press of its own, and the next leg goes from the stop", async () => {
  const [stop, end] = [at(4000, 200), GOAL];
  const leg = (from: LonLat, to: LonLat) => [step("walk", 60, { text: "Walk.", route_line: true, coordinates: [from, to] })];
  const steps = [step("walk", 600, { text: "Walk 10 min to First Station.", to: "First Station", route_line: true }), enter, vehicle("metro", "Red Line"), exit, step("walk", 150, { text: "Walk 3 min to your destination.", coordinates: [THIRD, stop] })];
  const route = way([HOME, FIRST], "First Street", { preset: "walk-transit", transit: trip("walk-transit", [...steps, ...leg(stop, end)], { key: "k+l", stop_steps: [5] }) });
  const { page, planned } = await simulateTrip(route, "walk-transit", [HOME, stop, end], (body) => way(body.points, "Last Street", { preset: "walk-transit", transit: trip("walk-transit", leg(body.points[0], body.points[1]), { direct: true }) }));
  await stepsThrough(page, [/Red Line toward Eastville/, /Get off at Third Station/, /Start the next leg/], 6);
  await stepsThrough(page, [/You have reached your stop\./], 6);
  for (let i = 0; i < 6 && page.button("Next step").getAttribute("aria-disabled") !== "true"; i += 1) await press(page, "Next step");
  assert.equal(page.button("Next step").getAttribute("aria-disabled"), "true");
  await press(page, "Next step");
  assert.equal(planned().length, 0, "the rider's own press");
  await press(page, "Start the next leg");
  await says(page, /Last Street|The end of the route/);
  assert.equal(planned().length, 1);
  assert.ok(haversineM(planned()[0].points[0], stop) < 30);
  await stepsThrough(page, [/Arrived/]);
  await done(page);
});

test("a walk all the way is simulated at walking pace", async () => {
  const { page } = await simulateTrip(way([HOME, FIRST], "First Street", { preset: "walk", transit: trip("walk", [step("walk", 600, { route_line: true })], { direct: true }) }), "walk", [HOME, FIRST]);
  const began = Date.now();
  await stepsThrough(page, [/The end of the route/, /Arrived/]);
  assert.ok(Math.abs(Date.now() - began - (800 / 1.34) * 1000) < 30_000);
  await done(page);
});

test("the last walk is a few feet, or none at all: Next step still goes to the end of it", async () => {
  // Across the pavement from the station's street end; then a destination that is the station.
  for (const goal of [at(4000, 15), THIRD]) {
    const walk = step("walk", 15, { text: "Walk to your destination.", coordinates: [THIRD, goal] });
    const steps = [step("walk", 600, { text: "Walk 10 min to First Station.", to: "First Station", route_line: true }), enter, vehicle("metro", "Red Line"), exit, walk];
    const { page } = await simulateTrip(way([HOME, FIRST], "First Street", { preset: "walk-transit", transit: trip("walk-transit", steps) }), "walk-transit", [HOME, goal]);
    await stepsThrough(page, [/Get off at Third Station/, /Arrived/], 8);
    await done(page);
  }
});

test("own bike, the destination at the station itself: the ride planned from there is over as it starts", async () => {
  const steps = [step("ride", 150, { to: "First Station", with_bike: true, route_line: true }), enter, metro, exit, step("ride", 5, { text: "Ride 1 min to your destination.", with_bike: true, coordinates: [THIRD, THIRD] })];
  const { page } = await simulateTrip(way([HOME, FIRST], "First Street", { preset: "bike-transit", transit: trip("bike-transit", steps) }), "bike-transit", [HOME, THIRD], () => way([THIRD, THIRD], "Last Street", { preset: "bike-transit" }));
  await stepsThrough(page, [/Get off at Third Station/, /Arrived/], 8);
  await done(page);
});

test("off a train by a street door on its track, the trip's end 150 ft on: Next step goes on to it", async () => {
  const track = Array.from({ length: 81 }, (_, i) => at(800 + i * 40));
  const steps = [step("ride", 150, { to: "First Station", with_bike: true, route_line: true }), enter, vehicle("metro", "Red Line", { with_bike: true, coordinates: track }), exit, step("ride", 15, { text: "Ride 1 min to your destination.", with_bike: true, coordinates: [at(3970), at(3970, 45)] })];
  const { page } = await simulateTrip(way([HOME, FIRST], "First Street", { preset: "bike-transit", transit: trip("bike-transit", steps) }), "bike-transit", [HOME, at(3970, 45)]);
  await stepsThrough(page, [/Get off at Third Station/]);
  for (let i = 0; !/Arrived/.test(words(page)); i++) {
    assert.ok(i < 6 && page.button("Next step").getAttribute("aria-disabled") !== "true", `stands still: ${words(page)}`);
    await press(page, "Next step");
    await page.wait(300);
  }
  await done(page);
});
