// Own bike + transit where a train or bus takes no bike: the trip is still offered with the bike parked at the station,
// and flagged (the owner, 2026-12-24: "not to outright remove things with the bike ban ... but should be flagged").
// Rendered and read as the rider does (testSupport/render.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render, spokenText } from "./testSupport/render.ts";
import { LegRows } from "./LegRows.tsx";
import { TransitSummary } from "./TransitSummary.tsx";
import type { RouteResponse, TransitOption, TransitPlan, TransitStep } from "./lib/api.ts";
import { rideTripOf, stepText } from "./lib/rideTrip.ts";
import { transitSaid } from "./lib/transit.ts";
import { setLanguageForTest } from "./lib/i18n.ts";

const NOTE = "No bikes on this train: park yours at Paoli.";
const PARK = "Park your bike and go in: about 4 min.";

const step = (over: Partial<TransitStep>): TransitStep => ({ mode: "ride", text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [], ...over });
const option = (over: Partial<TransitOption>): TransitOption => ({ key: "direct", label: "Ride the whole way", total_s: 9000, minutes: 150, direct: true, chosen: false, parked_at: null, parked_note: null, ...over });

function plan(parked: boolean): TransitPlan {
  return {
    mode: "bike-transit",
    key: parked ? "ka1" : "direct",
    direct: !parked,
    options: [
      option({ key: "ka1", label: "Ride, SEPTA Regional Rail to Suburban Station, walk", total_s: 3600, minutes: 60, direct: false, chosen: parked, parked_at: "Paoli", parked_note: NOTE }),
      option({ chosen: !parked }),
    ],
    total_s: 3600,
    minutes: 60,
    summary: "About 60 min door to door, scheduled.",
    bike_only_s: 9000,
    comparison: null,
    riding_quicker: false,
    steps: [
      step({ text: "Ride 6 min to Paoli.", to: "Paoli", route_line: true, seconds: 360 }),
      step({ mode: "enter", text: PARK, parks_bike: true, elevator: false, seconds: 240 }),
      step({ mode: "rail", text: "Board the Paoli/Thorndale Line at 7:12 am.", to: "Suburban Station", system: "SEPTA Regional Rail", lines: ["Paoli/Thorndale Line"], departs: "7:12 am", source: "scheduled", seconds: 1800 }),
      step({ mode: "exit", text: "About 4 min out of the station.", elevator: false, seconds: 240 }),
      step({ mode: "walk", text: "Walk 5 min to your destination.", seconds: 300 }),
    ],
    notes: [],
    day_type: "weekday",
    band: null,
    holiday: false,
    bike_blackout: false,
    scheduled: true,
    credits: [],
  } as unknown as TransitPlan;
}

test("Plan: the parked trip's button is flagged in view and to a screen reader; the ride's is not", async () => {
  const screen = await render(<TransitSummary plan={plan(true)} preset="bike-transit" />);
  const [parked, direct] = [...document.querySelectorAll(".transit-option")];
  assert.ok(spokenText(parked).includes(NOTE));
  assert.ok((parked.textContent ?? "").split(NOTE).length === 2, "said once");
  assert.doesNotMatch(direct.textContent ?? "", /park/i);
  assert.ok(screen.text().includes(PARK));
});

test("Go: the flag is on the first screen, outside the folds, only while that trip is chosen", async () => {
  const sheet = (parked: boolean) => (
    <>
      <LegRows route={{ transit: plan(parked), distance_m: 1700 }} />
      <TransitSummary plan={plan(parked)} preset="bike-transit" go />
    </>
  );
  const chosen = await render(sheet(true));
  const flags = () => [...document.querySelectorAll(".notice")].filter((el) => (el.textContent ?? "").includes(NOTE));
  assert.equal(flags().length, 1);
  assert.equal(flags()[0].closest("details"), null);
  // Above the trip's rows.
  assert.ok(flags()[0].compareDocumentPosition(document.querySelector(".leg-rows")!) & Node.DOCUMENT_POSITION_FOLLOWING);
  // And with its trip in the Trips fold, as Plan's list has it; not with the other.
  const [parked, direct] = [...document.querySelectorAll(".transit-option")];
  assert.ok(spokenText(parked).includes(NOTE));
  assert.doesNotMatch(direct.textContent ?? "", /park/i);
  await chosen.unmount();
  await render(sheet(false));
  assert.equal(flags().length, 0);
});

const read = (selector: string) => [...document.querySelectorAll(selector)].map((e) => (e.textContent ?? "").replace(/\s+/g, " ").trim());

test("Go: parking is a row at the station, with its time; what follows is on foot, in the rows and the steps", async () => {
  const rows = await render(<LegRows route={{ transit: plan(true), distance_m: 1700 }} />);
  assert.deepEqual(read(".leg-rows > li"), ["Ride to Paoli 6 min", "Park your bike and go in 4 min", "Paoli/Thorndale Line to Suburban Station 7:12 AM scheduled", "Walk to your destination 5 min"].map((words) => words.replace("Paoli/", "SEPTA Regional Rail Paoli/")));
  await rows.unmount();
  await render(<TransitSummary plan={plan(true)} preset="bike-transit" go />);
  assert.deepEqual(read(".step-rows > li"), ["Ride 6 min", "Park your bike and go in 4 min", "SEPTA Regional Rail Paoli/Thorndale Line 30 min", "Out of the station 4 min", "Walk 5 min"]);
});

test("at a bus stop or a ferry's dock there is no way in: only Park your bike", async () => {
  for (const mode of ["bus", "ferry"] as const) {
    const trip = plan(true);
    trip.steps[2] = { ...trip.steps[2], mode };
    const screen = await render(<LegRows route={{ transit: trip, distance_m: 1700 }} />);
    assert.equal(read(".leg-rows > li")[1], "Park your bike 4 min");
    await screen.unmount();
  }
});

test("a share bike after parking: its dock, bike and ride are rows, and the option's ride is both bikes'", async () => {
  const trip = plan(true);
  trip.steps.splice(4, 1, step({ mode: "take", to: "17th & JFK", seconds: 120, bike: "classic", counted_now: true }), step({ mode: "bikeshare", to: "Spruce St", seconds: 480, distance_m: 1900 }), step({ mode: "walk", seconds: 60 }));
  Object.assign(trip.options[0], { ride_m: 3600, legs: [{ mode: "ride", minutes: 6 }, { mode: "walk", minutes: 4 }, { mode: "rail", system: "SEPTA Regional Rail", lines: ["Paoli/Thorndale Line"], minutes: 30 }, { mode: "walk", minutes: 6 }, { mode: "bikeshare", minutes: 8 }, { mode: "walk", minutes: 1 }] });
  const rows = await render(<LegRows route={{ transit: trip, distance_m: 1700 }} />);
  assert.deepEqual(read(".leg-rows > li").slice(3), ["Walk to 17th & JFK 2 min Classic bike · check on arrival", "Ride to Spruce St 8 min 1.2 mi (1.9 km)", "Walk to your destination 1 min"]);
  await rows.unmount();
  await render(<TransitSummary plan={trip} preset="bike-transit" go />);
  assert.match(spokenText(document.querySelector(".transit-option")!).replace(/\s+/g, " "), /Ride 14 min\s*, 2\.2 mi \(3\.6 km\)\s*, 11 min on foot/);
});

test("the plan's announcement says to park; the ride screen's boarding card says it too", () => {
  assert.ok(transitSaid({ transit: plan(true) })!.includes(NOTE));
  assert.ok(!transitSaid({ transit: plan(false) })!.includes("park"));
  const route = { geometry: { type: "LineString", coordinates: [[-75.5, 40.04], [-75.48, 40.04]] }, distance_m: 1700, preset: "bike-transit", transit: plan(true) } as unknown as RouteResponse;
  const trip = rideTripOf(route, [[-75.5, 40.04], [-75.17, 39.95]])!;
  assert.equal(trip.boardingNote, "Lock your bike at Paoli, then walk in.");
  assert.ok(trip.finish!.shown.startsWith("Lock your bike at Paoli, then walk in. Board the "));
  assert.doesNotMatch(trip.finish!.shown, /Park your bike/, "said once");
  assert.equal(trip.rest, null, "no ride after the train");
});

test("in another language the park step keeps the server's words, which say it", async () => {
  const words = "Garez votre vélo et entrez : environ 4 min.";
  setLanguageForTest("fr");
  try {
    assert.equal(stepText(step({ mode: "enter", text: words, parks_bike: true })), words);
  } finally {
    setLanguageForTest("en");
  }
});
