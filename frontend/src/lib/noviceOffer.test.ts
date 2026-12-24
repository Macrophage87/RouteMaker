/** Novice and Nervous's transit offer (v0.7.0): where only a busy road connects. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  NOVICE_TRANSIT_CHOICES,
  busiestSaid,
  noviceFlagDetail,
  noviceOfferShown,
  noviceOfferText,
  noviceStretchLines,
  noviceHopOf,
  noviceTransitDials,
  noviceTransitSaid,
  noviceTripLine,
  noviceTripShort,
  noviceTripOf,
  noviceTripPoints,
} from "./noviceOffer.ts";
import type { RouteResponse } from "./api.ts";
import { dialFields, fitDials, startDials } from "./dials.ts";
import { decodePlan, encodePlan } from "./planHash.ts";

const note = { busy_m: 640, busiest: { name: "16th Street Northwest", metres: 640, level: 3 }, over_ceiling: true, transit: true };

test("the offer names the busy road, US units first, and only on Novice and Nervous", () => {
  // Review F7: one short lead line; Stephen 2026-12-11: the busy stretch kept is flagged by its road and length.
  assert.equal(noviceOfferText({ novice: note }, "novice"), "Busy road ahead: 16th Street Northwest, 0.4 mi (0.6 km).");
  assert.equal(noviceOfferText({ novice: { ...note, busiest: { name: null, metres: 640, level: 3 } } }, "novice"), "Busy road ahead: 0.4 mi (0.6 km).");
  // Its detail, on tap: why it stays, and that transit can skip it. Novice has no distance cap (Stephen 2026-12-11,
  // "No cap"), so the calmer way is only too long against the rider's own target distance (`over_ceiling`).
  assert.equal(noviceFlagDetail({ novice: note }, "novice"), "A calmer way here is too far past your target distance.");
  assert.equal(noviceFlagDetail({ novice: { ...note, over_ceiling: false } }, "novice"), "No calmer way was found here.");
  // A crossing's worth of busy road (under about a block) is not flagged; a long calm route is long, not busy.
  const calm = { busy_m: 60, busiest: { name: "Georgia Avenue", metres: 60, level: 4 }, over_ceiling: false, transit: true };
  assert.equal(noviceFlagDetail({ novice: calm }, "novice"), null);
  assert.equal(noviceOfferText({ novice: calm }, "novice"), "Calm route is long here: transit can shorten it.");
  assert.equal(noviceOfferText({ novice: { ...note, transit: false } }, "novice"), null);
  assert.equal(noviceOfferText({ novice: null }, "novice"), null);
  assert.equal(noviceOfferText({ novice: note }, "default"), null);
  assert.equal(busiestSaid({ ...note, busiest: { name: null, metres: 640, level: 5 } }), "a busy road (Avoid) for 0.4 mi (0.6 km)");
  assert.equal(busiestSaid({ ...note, busiest: null }), "busy roads for 0.4 mi (0.6 km)");
  assert.deepEqual(NOVICE_TRANSIT_CHOICES.map((c) => c.preset), ["bike-transit", "bikeshare-transit"]);
  assert.match(noviceTransitSaid("Own bike + transit"), /^Own bike \+ transit, with the bike legs planned for a novice rider\./);
});

test("the transit ride types carry the novice legs in the request and the link; others never do", () => {
  const dials = fitDials("bike-transit", { ...startDials("bike-transit"), noviceLegs: true });
  assert.equal(dials.noviceLegs, true);
  assert.equal(dialFields(dials).novice_legs, true);
  assert.equal(fitDials("default", { ...startDials("default"), noviceLegs: true }).noviceLegs, undefined);
  assert.equal("novice_legs" in dialFields(startDials("bike-transit")), false);
  const hash = encodePlan([[-77.0, 38.9], [-77.1, 38.9]], "bikeshare-transit", fitDials("bikeshare-transit", { noviceLegs: true }));
  assert.match(hash, /novice=1/);
  assert.equal(decodePlan(hash).dials.noviceLegs, true);
});

test("each option's one line: its time door to door and the busy stretch it avoids, or the long way round", () => {
  const avoid = "avoiding 16th Street Northwest (LTS 3) for 0.4 mi (0.6 km)";
  assert.equal(noviceTripLine({ kind: "found", minutes: 34 }, note), `About 34 min door to door, ${avoid}.`);
  assert.equal(noviceTripLine({ kind: "finding" }, note), `Finding a trip, ${avoid}.`);
  assert.equal(noviceTripLine(undefined, note), `Finding a trip, ${avoid}.`);
  assert.equal(noviceTripLine({ kind: "none" }, note), "No trip found just now; it would avoid 16th Street Northwest (LTS 3) for 0.4 mi (0.6 km).");
  // A long way round (past 1.5 times the direct route) with no busy road: the reason is the long way, said as such.
  const long = { busy_m: 0, busiest: null, over_ceiling: false, transit: true };
  assert.equal(noviceTripLine({ kind: "found", minutes: 20 }, long), "About 20 min door to door, avoiding the long way round a calm route takes here.");
  // Review F7: its lead is one short line too.
  assert.equal(noviceOfferText({ novice: long }, "novice"), "Calm route is long here: transit can shorten it.");
  assert.equal(noviceTripShort({ kind: "found", minutes: 34 }), "About 34 min");
  assert.equal(noviceTripShort(undefined), "Finding…");
  assert.equal(noviceTripShort({ kind: "none" }), "None now");
});

test("the trips are asked start to end, on each transit ride type with its novice legs, and read for their minutes", () => {
  assert.deepEqual(noviceTripPoints(["a", "b", "c"]), ["a", "c"]);
  assert.equal(noviceTransitDials("bikeshare-transit").noviceLegs, true);
  assert.deepEqual(noviceTripOf({ ok: true, route: { transit: { minutes: 41 } } as unknown as RouteResponse }), { kind: "found", minutes: 41 });
  assert.deepEqual(noviceTripOf({ ok: true, route: { transit: null } as unknown as RouteResponse }), { kind: "none" });
  const refused = (status: number) => ({ ok: false, error: { kind: "server", status, title: "", message: "" } }) as const;
  assert.deepEqual(noviceTripOf(refused(422)), { kind: "none" });
  // Busy, failed or not reached: not looked for, so never "none" (v0.48.2).
  for (const status of [0, 429, 500, 502, 503, 504]) assert.deepEqual(noviceTripOf(refused(status)), { kind: "unchecked" });
  assert.equal(noviceOfferShown({ novice: note }, "novice"), true);
  assert.equal(noviceOfferShown({ novice: note }, "bike-transit"), false);
});

test("the trips are found unasked as the offer shows (the panel itself: src/NoviceFlag.test.tsx)", () => {
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /choosePreset\(id, \{ \.\.\.chooseRideType\(id, null, dials\), noviceLegs: true \}\);/);
  assert.match(app, /setNoviceHopPick\(hop \? \{ trip: optionsKey\(points, id\), hop \} : null\);/);
  assert.match(app, /noviceHopPick\?\.trip === trip && base\.noviceLegs \? \{ \.\.\.base, noviceHop: noviceHopPick\.hop \} : base/);
  // Found as the offer shows, without a press: both ride types, keyed on the routed points.
  assert.match(app, /const noviceKey = noviceOfferShown\(shown, preset\) \? JSON\.stringify\(routedPoints\) : null;/);
  assert.match(app, /requestRoute\(ends, choice\.preset, \{ dials: noviceTransitDials\(choice\.preset, noviceHopOf\(shown\)\) \}\)/);
  assert.match(app, /noviceTrips: noviceTripsShown,/);
});

test("the transit trips hop past the busy stretch: its ends in the request and the link (v0.11.0)", async () => {
  const { optionSaid, optionText } = await import("./transit.ts");
  const hop: [[number, number], [number, number]] = [[-77.156815, 39.123002], [-77.15778, 39.124309]];
  const route = { novice: { ...note, busiest: { ...note.busiest, from: hop[0], to: hop[1] } } };
  assert.deepEqual(noviceHopOf(route), hop);
  assert.equal(noviceHopOf({ novice: note }), null);
  assert.equal(noviceHopOf(null), null);
  const dials = noviceTransitDials("bike-transit", hop);
  assert.deepEqual(dialFields(dials).novice_hop, hop);
  assert.equal("novice_hop" in dialFields(noviceTransitDials("bike-transit")), false);
  // Never without the novice legs, and never on another ride type.
  assert.equal(fitDials("bike-transit", { ...startDials("bike-transit"), noviceHop: hop }).noviceHop, undefined);
  assert.equal(fitDials("novice", { ...startDials("novice"), noviceLegs: true, noviceHop: hop }).noviceHop, undefined);
  // For the trip the offer was taken on only, and never in the link (as a chosen transit option).
  const hash = encodePlan([[-77.0, 38.9], [-77.1, 38.9]], "bike-transit", dials);
  assert.equal(decodePlan(hash).dials.noviceHop, undefined);
  // The option that hops says so, on screen and heard.
  const option = { label: "Ride, Metro, ride", minutes: 25, legs: [], hop: true };
  assert.equal(optionText(option, 1), "B. Ride, Metro, ride, skips the busy stretch: about 25 min");
  assert.equal(optionSaid(option, 1), "B. Ride, Metro, ride, skips the busy stretch: about 25 min");
  assert.equal(optionText({ ...option, hop: false }, 0), "A. Ride, Metro, ride: about 25 min");
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /noviceTransitDials\(choice\.preset, noviceHopOf\(shown\)\)/);
});

test("more than one busy stretch: one sentence with the whole and how many; each is named, the worst first", () => {
  // The R7 panel, Novice 2.4: "Croom Road, 0.8 mi" on a trip with 4.9 mi of busy road.
  const stretches = [
    { name: "White House Road", metres: 233, level: 4 },
    { name: "Croom Road", metres: 1300, level: 3 },
  ];
  const many = { ...note, busy_m: 7916, busiest: stretches[0], stretches };
  assert.equal(noviceOfferText({ novice: many }, "novice"), "Busy road ahead: 4.9 mi (7.9 km) in 2 stretches.");
  assert.deepEqual(noviceStretchLines({ novice: many }, "novice"), ["White House Road (LTS 4), 0.1 mi (0.2 km)", "Croom Road (LTS 3), 0.8 mi (1.3 km)"]);
  // One stretch, or an answer from before the list: the line as it was, nothing to list.
  assert.deepEqual(noviceStretchLines({ novice: { ...many, stretches: stretches.slice(0, 1) } }, "novice"), []);
  assert.equal(noviceOfferText({ novice: note }, "novice"), "Busy road ahead: 16th Street Northwest, 0.4 mi (0.6 km).");
  assert.deepEqual(noviceStretchLines({ novice: note }, "novice"), []);
  assert.deepEqual(noviceStretchLines({ novice: many }, "default"), []);
});
