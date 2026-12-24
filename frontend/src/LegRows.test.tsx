/** Go's trip of more than one leg, a row a leg (LegRows.tsx), as the rider sees and hears it. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { LegRows } from "./LegRows.tsx";
import type { BikesharePlan, TransitPlan, TransitStep } from "./lib/api.ts";

const step = (over: object) => ({ mode: "ride", text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], ...over }) as unknown as TransitStep;
const transit = (steps: TransitStep[], departure: object | null = null) => ({ transit: { steps, departure } as unknown as TransitPlan });
const at = (min: number) => new Date(Date.now() + min * 60_000).toISOString();
const timed = (over: object = {}) => ({ step: 2, system: "Metro", vehicle: "the Orange Line", board_at: "Metro Center", departs: "", departs_at: at(34), arrive_at: at(23), next: null, next_at: at(40), spare_s: 640, close: false, planned_at: at(0), source: "scheduled", point: null, label: "", ...over });

const RED = { mode: "metro", system: "Metro", lines: ["Red Line"], to: "Metro Center", toward: "Shady Grove", every_min: 6, seconds: 960 };
const TRIP = [
  step({ to: "Takoma" }),
  step({ mode: "enter", text: "About 4 min into the station." }),
  step({ mode: "metro", system: "Metro", lines: ["Orange Line"], to: "Clarendon", toward: "Vienna", departs: "12:46 pm", source: "scheduled" }),
  step({ mode: "exit" }),
  step({ mode: "walk", to: "the stop at M St", seconds: 180 }),
  step({ mode: "bus", system: "Metrobus", lines: ["D80"], to: "the stop at 31 St", toward: "Bay C", every_min: 10 }),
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
  assert.equal(seen[1], "Red Line to Metro Center every 6 min Toward Shady Grove");
  assert.match(seen[2], /^Orange Line to Clarendon \d+:\d\d [AP]M scheduled Toward Vienna · Next after that: \d+:\d\d [AP]M scheduled\.$/);
  assert.equal(seen[3], "Walk to M St 3 min");
  assert.match(seen[4], /^Bus D80 to 31 St every 10 min/);
  assert.equal(seen[5], "Walk to your destination 2 min");
  assert.doesNotMatch(screen.text(), /Cutting it close/);
  await screen.unmount();
});

test("the first train's live times take its direction's place, and a close departure is still warned of", async () => {
  const live = { text: "Live: Red Line toward Shady Grove in 3 min, 11 min.", minutes: [3, 11], source: "live" };
  const screen = await render(<LegRows route={transit([step({ to: "Takoma" }), step({ ...RED, live }), TRIP[2]], timed({ close: true, departs_at: at(5), arrive_at: at(3), spare_s: 120 }))} />);
  assert.equal(rows()[1], "Red Line to Metro Center every 6 min Live: Red Line toward Shady Grove in 3 min, 11 min.");
  assert.match(screen.text(), /Cutting it close\. Departs in/);
  await screen.unmount();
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
