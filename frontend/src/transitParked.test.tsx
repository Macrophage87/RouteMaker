// Own bike + transit where a train or bus takes no bike: the trip is still offered with the bike parked at the station,
// and flagged (the owner, 2026-12-24: "not to outright remove things with the bike ban ... but should be flagged").
// Rendered and read as the rider does (testSupport/render.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render, spokenText } from "./testSupport/render.ts";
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
      step({ text: "Ride 6 min to Paoli.", to: "Paoli", route_line: true }),
      step({ mode: "enter", text: PARK, parks_bike: true }),
      step({ mode: "rail", text: "Board the Paoli/Thorndale Line at 7:12 am.", to: "Suburban Station", system: "SEPTA Regional Rail" }),
      step({ mode: "exit", text: "About 4 min out of the station." }),
      step({ mode: "walk", text: "Walk 5 min to your destination." }),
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
  const chosen = await render(<TransitSummary plan={plan(true)} preset="bike-transit" go />);
  const flags = () => [...document.querySelectorAll(".notice")].filter((el) => (el.textContent ?? "").includes(NOTE));
  assert.equal(flags().length, 1);
  assert.equal(flags()[0].closest("details"), null);
  await chosen.unmount();
  await render(<TransitSummary plan={plan(false)} preset="bike-transit" go />);
  assert.equal(flags().length, 0);
});

test("the plan's announcement says to park; the ride screen's boarding card says it too", () => {
  assert.ok(transitSaid({ transit: plan(true) })!.includes(NOTE));
  assert.ok(!transitSaid({ transit: plan(false) })!.includes("park"));
  const route = { geometry: { type: "LineString", coordinates: [[-75.5, 40.04], [-75.48, 40.04]] }, distance_m: 1700, preset: "bike-transit", transit: plan(true) } as unknown as RouteResponse;
  const trip = rideTripOf(route, [[-75.5, 40.04], [-75.17, 39.95]])!;
  assert.equal(trip.boardingNote, PARK);
  assert.ok(trip.finish!.shown.startsWith(PARK));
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
