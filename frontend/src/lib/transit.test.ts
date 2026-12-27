import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { RouteResponse, TransitPlan, TransitStep } from "./api.ts";
import { describeError } from "./api.ts";
import { routeCredits } from "./bikeshare.ts";
import { announceRoute } from "./summary.ts";
import { loopView } from "./loop.ts";
import { dialFields, type Dials } from "./dials.ts";
import {
  OPTIONS_LABEL,
  alertHeadline,
  stopName,
  STEPS_LABEL,
  closedName,
  drawOf,
  optionChosenSaid,
  optionFigures,
  optionLegs,
  transitAttribution,
  transitFeatures,
  transitMarkers,
  transitOf,
  transitSaid,
  transitTime,
  transitTimeName,
  withTransitOption,
  tripNotes,
} from "./transit.ts";

const SRC = new URL("../", import.meta.url);
const src = (path: string) => readFileSync(new URL(path, SRC), "utf8");

// The shape POST /api/route answers for Own Bike + 🚆🚌 (core.transit.block), trimmed.
const PLAN: TransitPlan = {
  mode: "bike-transit",
  key: "ride>wmata-rail:eastern-market>federal-triangle>ride",
  direct: false,
  options: [
    { key: "ride>wmata-rail:eastern-market>federal-triangle>ride", label: "Ride, Metro to Federal Triangle (Orange Line), ride", total_s: 1677, minutes: 28, direct: false, chosen: true },
    { key: "direct", label: "Ride the whole way", total_s: 1900, minutes: 32, direct: true, chosen: false },
  ],
  total_s: 1677,
  minutes: 28,
  summary: "About 28 min door to door, scheduled.",
  bike_only_s: 1900,
  comparison: "Riding the whole way: about 32 min. Transit saves about 4 min.",
  riding_quicker: false,
  steps: [
    { mode: "ride", text: "Ride 4 min to Eastern Market.", seconds: 222, wait_s: 0, to: "Eastern Market", lines: [], with_bike: false, route_line: true, coordinates: [] },
    { mode: "enter", text: "About 4 min into the station by the elevator.", seconds: 240, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [] },
    {
      mode: "metro",
      text: "Board the Orange Line (every 10 min, scheduled; about 5 min wait); ride 10 min to Federal Triangle.",
      seconds: 600,
      wait_s: 300,
      to: "Federal Triangle",
      lines: ["Orange Line"],
      system: "Metro",
      departs: null,
      every_min: 10,
      source: "scheduled",
      with_bike: true,
      route_line: false,
      coordinates: [
        [-76.996, 38.8846],
        [-77.0051, 38.8851],
        [-77.0159, 38.8851],
      ],
    },
    { mode: "exit", text: "About 4 min out of the station by the elevator.", seconds: 240, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [] },
    {
      mode: "ride",
      text: "Ride 1 min to your destination.",
      seconds: 75,
      wait_s: 0,
      to: null,
      lines: [],
      with_bike: false,
      route_line: false,
      coordinates: [
        [-77.0281, 38.8932],
        [-77.03, 38.896],
      ],
    },
  ],
  notes: ["Metro: use the elevators and a car's end doors."],
  day_type: "weekday",
  band: "morning rush",
  holiday: false,
  bike_blackout: false,
  scheduled: true,
  credits: ["WMATA GTFS (scheduled times)"],
  departure: null,
};

const ROUTE = { attribution: ["© OpenStreetMap contributors"], bikeshare: null, transit: PLAN } as unknown as RouteResponse;

test("the total is said 'about' and 'scheduled', with riding the whole way beside it", () => {
  assert.equal(transitTime(PLAN), "about 28 min");
  assert.equal(transitOf(ROUTE), PLAN);
  assert.equal(transitOf({ transit: null }), null);
  const said = transitSaid(ROUTE)!;
  assert.match(said, /^Own bike plus train or bus planned: About 28 min door to door, scheduled\. Riding the whole way: about 32 min/);
  // The announcement is brief: the steps are in the panel's list, not read out on arrival.
  assert.ok(!said.includes("Board the Orange Line"));
  assert.equal(announceRoute(ROUTE), said);
  assert.match(transitSaid({ transit: { ...PLAN, bike_blackout: true } })!, /Bikes aren't allowed on Metro today\./);
});

test("the map draws every step past the route's own line, transit dashed apart from walks and rides", () => {
  const features = transitFeatures(PLAN).features;
  assert.deepEqual(
    features.map((f) => f.properties.draw),
    ["transit", "ride"],
  );
  assert.equal(transitFeatures(null).features.length, 0);
  assert.equal(drawOf({ mode: "walk" }), "walk");
  assert.equal(drawOf({ mode: "take" }), "walk");
  assert.equal(drawOf({ mode: "bus" }), "transit");
  assert.equal(drawOf({ mode: "enter" }), null);
});

test("each Metro and bus step has a text marker, so colour is not the only cue", () => {
  const markers = transitMarkers(PLAN);
  assert.equal(markers.length, 1);
  assert.equal(markers[0].badge, "Metro");
  assert.equal(markers[0].label, "Metro, Orange Line, to Federal Triangle");
  assert.deepEqual([markers[0].lon, markers[0].lat], [-77.0051, 38.8851]);
  const bus = transitMarkers({ ...PLAN, steps: [{ ...PLAN.steps[2], mode: "bus", system: "Metrobus", lines: ["B10"], to: "the stop at Union Station" }] });
  assert.equal(bus[0].badge, "Bus");
  assert.equal(bus[0].label, "Bus B10, to the stop at Union Station");
  // MARC and the Light RailLink are named by their system, dashed like Metro.
  const marc = transitMarkers({ ...PLAN, steps: [{ ...PLAN.steps[2], mode: "rail", system: "MARC", lines: ["Penn Line"], to: "Baltimore Penn Station" }] });
  assert.equal(marc[0].badge, "MARC");
  assert.equal(marc[0].label, "MARC, Penn Line, to Baltimore Penn Station");
  const light = transitMarkers({ ...PLAN, steps: [{ ...PLAN.steps[2], mode: "light-rail", system: "Light RailLink", lines: ["Light RailLink"], to: null }] });
  assert.equal(light[0].label, "Light RailLink");
  assert.equal(drawOf({ mode: "rail" }), "transit");
  assert.equal(drawOf({ mode: "subway" }), "transit");
});

test("the options' list is best first, with riding the whole way among them", () => {
  // Stephen, 2026-10-21: ranked by time with busy roads and junctions counted against a trip.
  assert.equal(OPTIONS_LABEL, "Trips, best first, counting busy roads");
  assert.equal(optionChosenSaid(PLAN.options[1]), "Planning Ride the whole way, about 32 min.");
  assert.ok(PLAN.options.some((o) => o.direct));
});

test("a chosen option goes with the request on a transit ride type, for the same trip only", () => {
  const dials = { stress: 40, hills: 0 } as Dials;
  const pick = { trip: "a|b", key: "direct" };
  assert.equal(withTransitOption(dials, "bike-transit", pick, "a|b").transitOption, "direct");
  assert.equal(dialFields(withTransitOption(dials, "bikeshare-transit", pick, "a|b")).transit_option, "direct");
  // Another trip, or another ride type, starts from the quickest.
  assert.equal(withTransitOption(dials, "bike-transit", pick, "a|c").transitOption, undefined);
  assert.equal(withTransitOption({ ...dials, transitOption: "direct" }, "commute", pick, "a|b").transitOption, undefined);
  assert.equal(withTransitOption(dials, "bike-transit", null, "a|b").transitOption, undefined);
});

test("the map's attribution is the plan's own timetables, not WMATA's alone", () => {
  assert.equal(transitAttribution(PLAN), "WMATA GTFS (scheduled times)");
  assert.equal(transitAttribution({ credits: ["MDOT MTA GTFS (scheduled times)"] }), "MDOT MTA GTFS (scheduled times)");
  assert.equal(transitAttribution(null), "");
  assert.doesNotMatch(src("MapView.tsx"), /attribution: "WMATA GTFS/);
});

test("a closed station is said in words, not by colour alone", () => {
  assert.equal(closedName({ name: "Camden Station", reason: "no MARC weekend service" }), "Camden Station, closed: no MARC weekend service");
});

test("the credits carry the schedule's source, and each share ride's system, from the plan", () => {
  assert.deepEqual(routeCredits(ROUTE), ["© OpenStreetMap contributors", "WMATA GTFS (scheduled times)"]);
  const share = { ...ROUTE, transit: { ...PLAN, mode: "bikeshare-transit", credits: [...PLAN.credits, "POGOH"] } } as RouteResponse;
  assert.deepEqual(routeCredits(share), ["© OpenStreetMap contributors", "WMATA GTFS (scheduled times)", "POGOH"]);
  const both = { ...ROUTE, transit: { ...PLAN, credits: ["WMATA GTFS (scheduled times)", "MDOT MTA GTFS (scheduled times)"] } } as RouteResponse;
  assert.deepEqual(routeCredits(both), ["© OpenStreetMap contributors", "WMATA GTFS (scheduled times)", "MDOT MTA GTFS (scheduled times)"]);
});

test("the API's refusals read as sentences: no transit plan, and no schedule installed", () => {
  const none = describeError(422, { error: "No Metro or bus is scheduled between these places at this time.", code: "no_transit" }, null);
  assert.equal(none.title, "No transit plan");
  assert.equal(none.message, "No Metro or bus is scheduled between these places at this time.");
  const down = describeError(503, { error: "Transit times are not available on this server right now.", code: "transit_unavailable" }, "30");
  assert.equal(down.title, "Transit times unavailable");
  assert.equal(down.noAutoResend, true);
});

test("a transit ride type has no loop", () => {
  assert.equal(loopView("bike-transit", true, []), null);
  assert.equal(loopView("bikeshare-transit", false, []), null);
});

test("the panel's steps are a labelled ordered list, with the total, comparison and notes as text", () => {
  const summary = src("TransitSummary.tsx");
  assert.equal(STEPS_LABEL, "Steps, in order");
  assert.match(summary, /<ol className="transit-steps" aria-label=\{STEPS_LABEL\}>/);
  // Go keeps the heading for a screen reader only: its sheet shows the time above (Stephen 2026-11-12).
  assert.match(summary, /<h3 id=\{`\$\{id\}-heading`\} className=\{go \? "visually-hidden" : undefined\}>\n\s*<PresetName id=\{preset\} suffix=\{`: \$\{plan\.summary\.replace/);
  assert.match(summary, /plan\.riding_quicker \? "transit-compare" : "transit-compare hint"/, "riding quicker is a plain line, not a warning box (P11)");
  // The panel's time is the door-to-door total, named for a screen reader (rendered in tripFigures.test.tsx).
  const panel = src("app/RoutePanel.tsx");
  assert.match(panel, /\{!go\.peek && transitFold\}/);
  // Start ride on a transit plan follows its first riding leg (lib/rideTrip.ts; rideTrip.test.ts).
  assert.match(panel, /const rideable = rideableRoute\(route\);/);
  // The map's markers are images with their whole text equivalent, not buttons.
  const map = src("MapView.tsx");
  assert.match(map, /element\.className = "transit-marker";\n\s*element\.setAttribute\("role", "img"\);\n\s*element\.setAttribute\("aria-label", stop\.label\);/);
});

test("the total's name says live where a departure is WMATA's prediction", () => {
  assert.equal(transitTimeName({ scheduled: true, live_times: true }), "Door-to-door time, with live departures");
  assert.equal(transitTimeName({ scheduled: true, live_times: false }), "Door-to-door time, scheduled");
  assert.equal(transitTimeName({ scheduled: true }), "Door-to-door time, scheduled");
  assert.equal(transitTimeName({ scheduled: false }), "Door-to-door time");
});

test("the ride map's train or bus path is edged at 3:1 on the light map whatever the line's colour; the dark map keeps its white casing", async () => {
  const { contrastRatio } = await import("../stressStyle.js");
  const { onBoardPaint, TRANSIT_CASING } = await import("./transit.ts");
  const light = onBoardPaint(false);
  // The light map's earth, its white roads and its park green; WMATA's Yellow, Silver, Orange, Green and Blue.
  for (const ground of ["#e2dfda", "#ffffff", "#f6f6f4"]) {
    assert.ok(contrastRatio(light.casing, ground) >= 3, `casing on ${ground}`);
    assert.ok(typeof light.stopRing === "string" && contrastRatio(light.stopRing, ground) >= 3, `stop ring on ${ground}`);
  }
  for (const line of ["#ffd100", "#919d9d", "#ed8b00", "#00b140", "#0078ae"]) assert.ok(contrastRatio(light.casing, line) >= 3, `casing beside ${line}`);
  assert.equal(onBoardPaint(true).casing, TRANSIT_CASING);
  const map = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  assert.match(map, /"line-color": onBoardPaint\(openedFlavour === "dark"\)\.casing/);
  assert.match(map, /setPaintProperty\("onboard-casing", "line-color", onBoard\.casing\)/);
  assert.match(map, /setPaintProperty\("onboard-stops", "circle-stroke-color", onBoard\.stopRing as never\)/);
});

test("a trip's few figures: the share bike's ride, the time on foot, the busy roads or that they are unknown", () => {
  const legs = [
    { mode: "walk", minutes: 4 },
    { mode: "metro", system: "Metro", lines: ["Red Line"], minutes: 18 },
    { mode: "bikeshare", minutes: 12 },
    { mode: "walk", minutes: 2 },
  ];
  assert.deepEqual(optionFigures({ legs, busy_m: 644, ride_m: 2400 }), ["Ride 12 min", "1.5 mi (2.4 km)", "6 min on foot", "0.4 mi (0.6 km) busy"]);
  assert.equal(optionFigures({ legs, busy_m: 40, ride_m: 2400 }, 3200)[1], "2.0 mi (3.2 km)", "the chosen trip's routed ride over the estimate");
  assert.deepEqual(optionFigures({ legs, busy_m: null }), ["Ride 12 min", "6 min on foot", "busy roads unknown"]);
  // Own bike: its minutes take in the station's, so none are given; walking rides no roads.
  assert.deepEqual(optionFigures({ legs: [{ mode: "ride", minutes: 9 }], busy_m: 40 }), []);
  assert.deepEqual(optionFigures({ legs: legs.slice(0, 2), busy_m: null }), ["4 min on foot"]);
  assert.deepEqual(optionFigures({ legs: [{ mode: "walk", minutes: 30 }], walk: true, busy_m: null }), []);
  assert.deepEqual(optionLegs({ legs }).map((leg) => leg.shown), ["🔴 Red Line"]);
});

test("the notes: what changes the trip is shown, a bike rule goes with the steps, another line's service is left out (P11)", () => {
  const step = (lines: string[]) => ({ lines }) as unknown as TransitPlan["steps"][number];
  const notes = [
    "VRE Manassas Line: no service at this time.",
    "Red Line: no weekend service.",
    "MARC Penn Line: no bikes on board at this time.",
    "Bikes aren't allowed on Metro today (July 4).",
    "Metro: use the elevators and a car's end doors.",
    "Scheduled service: check for track work and service alerts before you go.",
    "Words not known yet.",
  ];
  const note_kinds = ["idle", "idle", "warning", "warning", "rule", "times", "new_kind"];
  const wanted = { shown: [notes[3], notes[6]], steps: [notes[1], notes[2], notes[4]] };
  assert.deepEqual(tripNotes({ notes, note_kinds, steps: [step([]), step(["Red Line"])] }), wanted);
  // A plan saved before the kinds: told by its words, and shown where they are not known.
  assert.deepEqual(tripNotes({ notes, steps: [step(["Red Line"])] }), wanted);
  // Riding the whole way: every line's note says why it is not on the plan.
  assert.deepEqual(tripNotes({ notes: notes.slice(0, 2), steps: [step([])] }).steps, notes.slice(0, 2));
  // A note added after the kinds is shown.
  assert.deepEqual(tripNotes({ notes: ["Work on the trail."], note_kinds: [], steps: [] }).shown, ["Work on the trail."]);
});

test("a line that bars bikes is a warning only on a trip that takes it", () => {
  const note = "MARC Penn Line: no bikes on board at this time.";
  const on = (lines: string[]) => [{ ...PLAN.steps[0], lines }] as TransitStep[];
  for (const note_kinds of [["warning"], ["idle"], undefined]) {
    assert.deepEqual(tripNotes({ notes: [note], note_kinds, steps: on(["Penn Line"]) }), { shown: [note], steps: [] });
    assert.deepEqual(tripNotes({ notes: [note], note_kinds, steps: on(["Red Line"]) }), { shown: [], steps: [note] });
    assert.deepEqual(tripNotes({ notes: [note], note_kinds, steps: on([]) }), { shown: [], steps: [note] });
  }
});

test("an alert's headline: its lines and what it is, or that it is an alert", () => {
  assert.equal(alertHeadline({ lines: ["Red Line", "Blue Line"], kinds: ["single_tracking", "delays"] }), "Red Line, Blue Line: single tracking, delays");
  assert.equal(alertHeadline({ lines: ["Red Line"], kinds: [] }), "Red Line: service alert");
  assert.equal(alertHeadline({ lines: [], kinds: ["not_known"] }), "Service alert");
});

test("a stop's name as a rider reads it", () => {
  assert.equal(stopName("the stop at M St NW+31 St NW"), "M St NW & 31 St NW");
  assert.equal(stopName("Friendship Heights+Bay C"), "Friendship Heights");
});
