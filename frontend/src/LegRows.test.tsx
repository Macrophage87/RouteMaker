/** Go's trip of more than one leg, a row a leg (LegRows.tsx), as the rider sees and hears it. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { LegRows } from "./LegRows.tsx";
import type { BikesharePlan, TransitPlan, TransitStep } from "./lib/api.ts";

const step = (over: object) => ({ mode: "ride", text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], ...over }) as unknown as TransitStep;
const transit = (steps: TransitStep[], departure: object | null = null) => ({ transit: { steps, departure, notes: [], options: [], live: null } as unknown as TransitPlan, distance_m: 90 });
const at = (min: number) => new Date(Date.now() + min * 60_000).toISOString();
const timed = (over: object = {}) => ({ step: 2, system: "Metro", vehicle: "the Orange Line", board_at: "Metro Center", departs: "", departs_at: at(34), arrive_at: at(23), next: null, next_at: at(40), spare_s: 640, close: false, planned_at: at(0), source: "scheduled", point: null, label: "", ...over });

const RED = { mode: "metro", system: "Metro", lines: ["Red Line"], to: "Metro Center", toward: "Shady Grove", every_min: 6, seconds: 960, source: "scheduled" };
const TRIP = [
  step({ to: "Takoma" }),
  step({ mode: "enter", text: "About 4 min into the station." }),
  step({ mode: "metro", system: "Metro", lines: ["Orange Line"], to: "Clarendon", toward: "Vienna", departs: "12:46 pm", source: "scheduled" }),
  step({ mode: "exit" }),
  step({ mode: "walk", to: "the stop at M St NW+17 St NW", seconds: 180 }),
  step({ mode: "bus", system: "Metrobus", lines: ["D80"], to: "the stop at 31 St", toward: "Friendship Heights, Bay C", every_min: 10 }),
  step({ mode: "walk", seconds: 120 }),
];

const rows = () => [...document.querySelectorAll("ol.leg-rows > li")].map((li) => (li.textContent ?? "").replace(/\s+/g, " ").trim());

test("a transit trip: a named list of where each leg goes and its time, the first train named even where a later one is timed", async () => {
  const screen = await render(<LegRows route={transit([TRIP[0], step(RED), ...TRIP.slice(2)], timed())} />);
  const list = document.querySelector("ol.leg-rows")!;
  assert.equal(list.getAttribute("role"), "list");
  assert.equal(list.getAttribute("aria-label"), "Your trip");
  const seen = rows();
  assert.equal(seen.length, 6, "no row for a station's way out");
  assert.equal(seen[0], "Ride to Takoma 1 min");
  assert.equal(seen[1], "Red Line to Metro Center every 6 min scheduled Toward Shady Grove");
  assert.match(seen[2], /^Orange Line to Clarendon \d+:\d\d [AP]M scheduled Toward Vienna · Next \d+:\d\d [AP]M$/);
  const parts = [...document.querySelectorAll(".leg-rows > li")][2].querySelectorAll(".leg-hint > bdi");
  assert.deepEqual([...parts].map((part) => part.textContent!.split(/\s/)[0]), ["Toward", "Next"], "each part keeps its own order on a right-to-left page");
  assert.equal(seen[3], "Walk to M St NW & 17 St NW 3 min");
  assert.match(seen[4], /^Bus D80 to 31 St every 10 min Toward Friendship Heights$/);
  assert.equal(seen[5], "Walk to your destination 2 min");
  assert.doesNotMatch(screen.text(), /Leave within|Tight change/);
  await screen.unmount();
});

test("a live train: its own time, the one after it from WMATA's minutes, no second sentence", async () => {
  const read = new Date("2026-12-24T12:12:00-05:00").toISOString();
  const route = transit([step({ to: "Takoma" }), step({ ...RED, departs: "12:20 pm", source: "live", live: { text: "Live: Red Line toward Shady Grove in 8 min, 14 min.", minutes: [8, 14], source: "live" } }), TRIP[2]]);
  (route.transit as { live: unknown }).live = { warnings: [], alerts: [], alert_items: [], credit: "", as_of: read };
  const screen = await render(<LegRows route={route} />);
  assert.equal(rows()[1], "Red Line to Metro Center 12:20 PM live Toward Shady Grove · Next 12:26 PM");
  await screen.unmount();
});

test("a frequent live train (the API sends no departure for one): how often it runs, never that none follows, and in Plan when to leave", async () => {
  const orange = step({ ...TRIP[2], departs: "3:48 pm", source: "live", every_min: 12, wait_s: 660 });
  const steps = [step({ to: "Takoma", seconds: 120 }), step({ mode: "enter", seconds: 125 }), orange];
  const plan = await render(<LegRows route={transit(steps)} leaveBy />);
  assert.match(rows()[1], /3:48 PM live Toward Vienna · every 12 min · Leave by 3:43 PM$/, "4 min 5 s before it, to the minute before");
  await plan.unmount();
  const go = await render(<LegRows route={transit(steps)} />);
  assert.match(rows()[1], /every 12 min$/);
  await go.unmount();
  const soon = await render(<LegRows route={transit([...steps.slice(0, 2), { ...orange, wait_s: 120 }])} leaveBy />);
  assert.match(soon.text(), /Leave by/, "little to spare, and no countdown to say so");
  await soon.unmount();
  const close = await render(<LegRows route={transit(steps, timed({ close: true, spare_s: 120 }))} leaveBy />);
  assert.match(close.text(), /Leave within/);
  assert.doesNotMatch(close.text(), /Leave by/);
  await close.unmount();
});

test("lines on the same tracks: the train taken is named, and the next one's line where it is another", async () => {
  const read = new Date("2026-12-24T12:12:00-05:00").toISOString();
  const shared = step({ ...TRIP[2], lines: ["Orange Line", "Silver Line"], line: "Silver Line", toward: "Ashburn", departs: "12:20 pm", source: "live", every_min: 6, live: { text: "", minutes: [8, 14], lines: ["Silver Line", "Orange Line"], source: "live" } });
  const route = transit([step({ to: "Takoma" }), shared]);
  (route.transit as { live: unknown }).live = { warnings: [], alerts: [], alert_items: [], credit: "", as_of: read };
  const live = await render(<LegRows route={route} />);
  assert.equal(rows()[1], "Silver Line to Clarendon 12:20 PM live Toward Ashburn · Next 12:26 PM (Orange Line)");
  await live.unmount();
  const timetabled = { ...TRIP[2], system: "VRE", lines: ["Manassas Line", "Fredericksburg Line"], line: "Manassas Line" };
  const rail = await render(<LegRows route={transit([step({ to: "Takoma" }), TRIP[1], timetabled as TransitStep], timed({ next_line: "Fredericksburg Line" }))} />);
  assert.match(rows()[1], /^\S*\s?Manassas Line to Clarendon .* \(.*Fredericksburg Line\)$/);
  await rail.unmount();
});

test("the last of WMATA's live times is not called the last train; a timetable's is", async () => {
  const steps = [step({ to: "Takoma" }), TRIP[1], TRIP[2]];
  const live = await render(<LegRows route={transit(steps, timed({ source: "live", next_at: null }))} />);
  assert.match(rows()[1], /live Toward Vienna$/);
  await live.unmount();
  const timetabled = await render(<LegRows route={transit(steps, timed({ next_at: null }))} />);
  assert.match(rows()[1], /scheduled Toward Vienna · No later one within the hour\.$/);
  await timetabled.unmount();
});

test("cutting it close: how soon to leave for the first train, or that the change is tight", async () => {
  const close = { close: true, departs_at: at(5), arrive_at: at(3), spare_s: 120 };
  const first = await render(<LegRows route={transit([step({ to: "Takoma" }), TRIP[1], TRIP[2]], timed(close))} />);
  assert.match(first.text(), /Leave within 0[12]:\d\d for the Orange Line/);
  await first.unmount();
  const change = await render(<LegRows route={transit([step({ to: "Takoma" }), step(RED), TRIP[2]], timed(close))} />);
  assert.match(change.text(), /Tight change: 0[12]:\d\d/);
  await change.unmount();
});

test("the dock's bike, and a ride's length only where the time's line above has none", async () => {
  const share = (metres: number) => ({ ...transit([step(RED), step({ mode: "take", to: "Braddock Rd", bike: "classic", counted_now: true }), step({ mode: "bikeshare", to: "King St", route_line: true, seconds: 780 })]), distance_m: metres });
  const long = await render(<LegRows route={share(2000)} />);
  assert.deepEqual(rows().slice(1), ["Walk to Braddock Rd 1 min Classic bike · check on arrival", "Ride to King St 13 min"]);
  await long.unmount();
  const short = await render(<LegRows route={share(90)} />);
  assert.equal(rows()[2], "Ride to King St 13 min 300 ft (90 m)");
  await short.unmount();
});

const dock = (name: string) => ({ kind: "dock", name, lon: -77, lat: 38.9, availability: "known", bikes_available: 24, docks_available: 19 });
const share = (over: object = {}) => ({ bikeshare: { bike: "classic", start: dock("20th & O St NW"), end: dock("Eastern Market Metro"), ride_s: 2685, walk_start: { duration_s: 160 }, walk_end: { duration_s: 68 }, later: [], ...over } as unknown as BikesharePlan });

test("a Bikeshare trip: the walk to the dock with its bikes, the ride with the free slots, the walk after", async () => {
  const screen = await render(<LegRows route={share()} />);
  assert.deepEqual(rows(), ["Walk to 20th & O St NW 3 min 24 classic bikes available", "Ride to Eastern Market Metro 45 min 19 free slots", "Walk to your destination 1 min"]);
  await screen.unmount();
  const stops = await render(<LegRows route={share({ later: [{ stop: 1, total_s: 1200, steps: [] }] })} />);
  assert.deepEqual(rows().slice(2), ["Walk to Stop 1 1 min", "From stop 1 20 min"], "with a stop: to it, then on from it");
  await stops.unmount();
});

test("no rows for a trip of one leg, nor for a plain ride: the time above says it", async () => {
  for (const route of [transit([step({})]), {}, share({ walk_start: null, walk_end: null, end: { ...dock(""), kind: "outside_dock" } })]) {
    const screen = await render(<LegRows route={route} />);
    assert.equal(document.querySelector(".leg-rows"), null);
    await screen.unmount();
  }
});

test("a bus in Central time leaves by its stop's clock, named on a phone that keeps Eastern", async () => {
  const stops = [[-87.2169, 30.4213], [-87.25, 30.45]].map((point, i) => ({ name: `Stop ${i}`, point, after_s: i * 600 }));
  const bus = { mode: "bus", system: "ECAT", lines: ["48"], to: "Stop 1", departs: "7:42 am", source: "scheduled", stops };
  const screen = await render(<LegRows route={transit([step({ to: "Stop 0" }), step(bus)])} />);
  assert.match(rows()[1], /7:42 AM CT scheduled/);
  await screen.unmount();
  const eastern = { ...bus, stops: stops.map((stop) => ({ ...stop, point: [-77.03, 38.9] })) };
  const before = await render(<LegRows route={transit([step({ to: "Stop 0" }), step(eastern)])} />);
  assert.match(rows()[1], /7:42 AM scheduled/);
  await before.unmount();
});
