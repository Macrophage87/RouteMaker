import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { BikesharePlan, RouteResponse } from "./api.ts";
import { requestRoute, describeError } from "./api.ts";
import {
  EBIKE_PAGE,
  WALK_DASH,
  linkParts,
  bikeshareNotes,
  liveMapOf,
  bikeLabel,
  bikeshareOf,
  bikeshareSaid,
  dockMarkers,
  endingChoices,
  hasEndingChoice,
  planHeading,
  routeCredits,
  showsBikeshare,
  totals,
  walkFeatures,
} from "./bikeshare.ts";
import { announceRoute } from "./summary.ts";
import { loadLanguage, setLanguageForTest } from "./i18n.ts";
import { PRESETS } from "./presets.ts";
import { BIKESHARE_HILLS, dialFields, fitDials, offersAssist, offersBike, startDials } from "./dials.ts";
import { decodePlan, encodePlan } from "./planHash.ts";
import { loopView } from "./loop.ts";
import { appSource } from "../testSupport/appSource.mjs";

// Spanish's catalog is fetched on choosing it (lib/i18n.ts loadLanguage), as the app does before it starts.
await loadLanguage("es");

const SRC = new URL("../", import.meta.url);
const read = (path: string) => readFileSync(new URL(path, SRC), "utf8");

function plan(over: Partial<BikesharePlan> = {}): BikesharePlan {
  return {
    bike: "classic",
    ending: "dock",
    start: {
      kind: "dock",
      name: "Columbus Circle / Union Station",
      lon: -77.00493,
      lat: 38.89696,
      station_id: "fx-019",
      availability: "known",
      bikes_available: 5,
      docks_available: 40,
    },
    end: {
      kind: "dock",
      name: "20th & O St NW / Dupont South",
      lon: -77.04478,
      lat: 38.908905,
      station_id: "fx-012",
      availability: "known",
      bikes_available: 0,
      docks_available: 14,
    },
    walk_start: {
      geometry: { type: "LineString", coordinates: [[-77.0063, 38.8973], [-77.00493, 38.89696]] },
      distance_m: 130,
      duration_s: 97,
      to: "Columbus Circle / Union Station",
    },
    walk_end: {
      geometry: { type: "LineString", coordinates: [[-77.04478, 38.908905], [-77.0436, 38.9096]] },
      distance_m: 160,
      duration_s: 120,
      to: "your destination",
    },
    ride_m: 3400,
    ride_s: 940,
    walk_m: 290,
    walk_s: 217,
    total_s: 1157,
    availability: "live",
    endings: [
      { kind: "dock", offered: true, chosen: true, reason: null, reason_text: null, fee: null, fee_text: null, walk_m: 160, text: "End at the dock." },
    ],
    pricing: [],
    pricing_note: null,
    steps: [
      { kind: "walk", text: "Walk 430 ft (130 m) to the dock at Columbus Circle / Union Station, take a classic bike (5 available)." },
      { kind: "ride", text: "Ride 2.1 mi (3.4 km) to the dock at 20th & O St NW / Dupont South (14 free slots)." },
      { kind: "walk", text: "Return the bike, then walk 520 ft (160 m) to your destination." },
    ],
    summary: "Bikeshare, classic bike: about 19 min in all. Walk to the dock.",
    notes: [],
    credit: "Capital Bikeshare",
    ...over,
  };
}

function route(bikeshare: BikesharePlan | null, attribution = ["© OpenStreetMap contributors, ODbL"]): RouteResponse {
  return {
    preset: "bikeshare",
    variant: "standard",
    geometry: { type: "LineString", coordinates: [[-77.00493, 38.89696], [-77.04478, 38.908905]] },
    distance_m: 3400,
    duration_s: 940,
    climb_m: 12,
    descent_m: 8,
    stress_m: { "1": 3400, "2": 0, "3": 0, "4": 0, "5": 0, unknown: 0 },
    attribution,
    bikeshare,
  };
}

// --- The credit (OWNER-DECISIONS 301) ----------------------------------------------------

test("the route panel's credits include the source citation whenever bikeshare data is shown", () => {
  const withPlan = route(plan(), ["© OpenStreetMap contributors, ODbL"]);
  assert.ok(routeCredits(withPlan).includes("Capital Bikeshare"));
  // Even from an API that did not put it in the attribution list.
  assert.equal(routeCredits(withPlan).filter((c) => c === "Capital Bikeshare").length, 1);
  // Once only where the API did.
  const listed = route(plan(), ["© OpenStreetMap contributors, ODbL", "Capital Bikeshare"]);
  assert.equal(routeCredits(listed).filter((c) => c === "Capital Bikeshare").length, 1);
});

test("the credit is the plan's own system's, and docks from OpenStreetMap add nothing to the map's own", () => {
  assert.deepEqual(routeCredits(route(plan({ credit: "POGOH" }))), ["© OpenStreetMap contributors, ODbL", "POGOH"]);
  assert.deepEqual(routeCredits(route(plan({ credit: "OpenStreetMap" }))), ["© OpenStreetMap contributors, ODbL"]);
});

test("a system with no live counts says so with its own note, never that the counts could not be had", () => {
  const note = "We can't show live counts for RVA Bike Share; its map has them. No bike or no space? Press Dock not working.";
  const richmond = plan({ availability: "unknown", counts_published: false, notes: [note, "Why."], note_kinds: ["counts", "detail"] });
  assert.deepEqual(bikeshareNotes(richmond), { shown: [note], detail: ["Why."] });
  assert.deepEqual(bikeshareNotes({ ...richmond, counts_published: true }).shown, ["Bike and dock counts unknown"]);
});

test("only a system with a live map of its own, whose counts we have not, has one to open", () => {
  const without = { availability: "unknown", counts_published: false } as const;
  assert.equal(liveMapOf(plan({ ...without, operator: "rva" }))?.live_map, "https://rvabikes.com/map");
  assert.equal(liveMapOf(plan({ ...without, operator: "hershey" })), null);
  assert.equal(liveMapOf(plan(without)), null, "an older plan");
  assert.equal(liveMapOf(plan({ operator: "cabi" })), null);
});

test("an ordinary route shows no bikeshare credit", () => {
  const ordinary = route(null);
  assert.equal(showsBikeshare(ordinary), false);
  assert.ok(!routeCredits(ordinary).includes("Capital Bikeshare"));
});

test("the plan's own panel prints the plan's credit, and the app's route credit line uses routeCredits", () => {
  const panel = read("BikeshareSummary.tsx");
  assert.match(panel, /\{plan\.credit\}/);
  const app = appSource();
  assert.match(app, /routeCredits\(route\)/);
  assert.doesNotMatch(app, /route\.attribution\.join/);
});

test("a bikeshare + transit trip planned before each system was named still credits Capital Bikeshare", () => {
  const credits = (mode: string, step: string, cited: string[]) => routeCredits({ attribution: ["OpenStreetMap"], bikeshare: null, transit: { mode, steps: [{ mode: step }], credits: cited } } as never);
  assert.deepEqual(credits("bikeshare-transit", "bikeshare", ["WMATA"]), ["OpenStreetMap", "WMATA", "Capital Bikeshare"]);
  for (const cited of ["Capital Bikeshare", "POGOH"]) assert.deepEqual(credits("bikeshare-transit", "bikeshare", ["WMATA", cited]), ["OpenStreetMap", "WMATA", cited]);
  assert.deepEqual(credits("bikeshare-transit", "bikeshare", ["OpenStreetMap"]), ["OpenStreetMap"], "Richmond's");
  assert.deepEqual(credits("bikeshare-transit", "walk", ["WMATA"]), ["OpenStreetMap", "WMATA"], "no share ride");
});

test("the live map link's name has the words it shows, in every language", async () => {
  const codes = ["am", "ar", "bn", "es", "fa", "fr", "hi", "ht", "id", "ja", "ko", "ps", "pt", "ru", "th", "ti", "tr", "vi", "yue", "zh"];
  for (const code of codes) {
    const words = Object.values(await import(`../i18n/${code}.ts`)).find((v): v is Record<string, string> => !!v && typeof v === "object" && "Live map" in v)!;
    assert.ok(words["{service} Live map"].includes(words["Live map"]), code);
  }
});

test("the map's credit is not part of the always-on credits, which would cite data not shown", () => {
  const style = read("lib/mapStyle.ts");
  assert.doesNotMatch(style, /Capital Bikeshare/);
});

// --- Generic wording -------------------------------------------------------------------

test("the ride type and controls say Bikeshare generically, with no operator name or mark", () => {
  const option = PRESETS.find((p) => p.id === "bikeshare");
  assert.equal(option?.label, "Bikeshare");
  const shown = [
    option?.label,
    option?.description,
    ...[bikeLabel("classic"), bikeLabel("ebike")],
    read("BikeshareSummary.tsx"),
    read("DialsPanel.tsx"),
    read("RideTypePicker.tsx"),
    read("MapView.tsx"),
  ].join("\n");
  assert.doesNotMatch(shown, /Capital Bikeshare|Lyft|CaBi|Capital/i);
  // No image, no brand colour: text and shapes only.
  assert.doesNotMatch(read("BikeshareSummary.tsx"), /<img|\.png|\.svg"|logo/i);
});

// --- Walk legs and docks ---------------------------------------------------------------------

test("the e-bike page address in a sentence becomes a named link", () => {
  assert.deepEqual(linkParts(`Check the app: ${EBIKE_PAGE}`), [{ text: "Check the app: " }, { text: "Fees and parking rules", href: "https://capitalbikeshare.com/how-it-works/ebike" }]);
  assert.deepEqual(linkParts("no address"), [{ text: "no address" }]);
});

test("walk legs are drawn as their own dotted line, told apart by pattern", () => {
  const walks = walkFeatures(plan());
  assert.deepEqual(walks.features.map((f) => f.properties.leg), ["start", "end"]);
  assert.equal(walkFeatures(null).features.length, 0);
  assert.equal(walkFeatures(plan({ walk_start: null })).features.length, 1);
  // A dotted line: dots (a near-zero dash) spaced out, which no stress line uses.
  assert.ok(WALK_DASH[0] < 1 && WALK_DASH[1] > 1);
  const map = read("MapView.tsx");
  assert.match(map, /"line-dasharray": WALK_DASH/);
});

test("the docks used are marked, each with its whole text equivalent", () => {
  const markers = dockMarkers(plan());
  assert.equal(markers.length, 2);
  assert.deepEqual(markers.map((m) => m.badge), ["1", "2"]);
  assert.equal(
    markers[0].label,
    "Step 1: take a classic bike at the dock at Columbus Circle / Union Station, 5 classic bikes available",
  );
  assert.equal(
    markers[1].label,
    "Step 2: return the bike at the dock at 20th & O St NW / Dupont South, 14 free slots",
  );
  assert.deepEqual(dockMarkers(null), []);
});

test("a marker says availability is unknown rather than a count it does not have", () => {
  const unknown = plan({
    availability: "unknown",
    start: { ...plan().start, availability: "unknown", bikes_available: null, docks_available: null },
    end: { ...plan().end, availability: "unknown", docks_available: null },
  });
  const [take, back] = dockMarkers(unknown);
  assert.match(take.label, /availability unknown$/);
  assert.match(back.label, /availability unknown$/);
});

test("a free-floating e-bike start is a marker too, an out-of-dock end is not (the End point is there)", () => {
  const floating = plan({
    bike: "ebike",
    start: { kind: "free_bike", name: "an e-bike outside a dock", lon: -77.03, lat: 38.9, availability: "known", bikes_available: null, docks_available: null },
    end: { kind: "outside_dock", name: "your destination", lon: -77.0436, lat: 38.9096, availability: "known", bikes_available: null, docks_available: null },
    ending: "outside_dock",
  });
  const markers = dockMarkers(floating);
  assert.equal(markers.length, 1);
  assert.equal(markers[0].label, "Step 1: take an e-bike parked outside a dock");
});

test("the map's markers are labelled images, not buttons that do nothing", () => {
  const map = read("MapView.tsx");
  assert.match(map, /setAttribute\("role", "img"\)/);
  assert.match(map, /setAttribute\("aria-label", dock\.label\)/);
  assert.match(map, /dock-badge" aria-hidden="true"/);
});

// --- Words for a screen reader ------------------------------------------------------------------------

test("a bikeshare plan is announced as the plan in plain words", () => {
  const said = announceRoute(route(plan()));
  assert.match(said, /^Bikeshare plan: Bikeshare, classic bike: about 19 min in all\./);
  assert.doesNotMatch(said, /Route planned/);
  assert.equal(bikeshareSaid(route(null)), null);
});

test("unknown availability is announced", () => {
  assert.match(announceRoute(route(plan({ availability: "unknown" }))), /Availability is unknown\./);
});

test("the spoken plan is the same English, word for word, and Spanish in Spanish (routing audit D30)", () => {
  const unknown = route(plan({ availability: "unknown", summary: "Bikeshare, classic bike: about 19 min in all." }));
  assert.equal(bikeshareSaid(unknown), "Bikeshare plan: Bikeshare, classic bike: about 19 min in all. Availability is unknown.");
  setLanguageForTest("es");
  try {
    const es = route(plan({ availability: "unknown", summary: "Bikeshare, bicicleta clásica: unos 19 min en total." }));
    assert.equal(bikeshareSaid(es), "Plan de bicicleta compartida: Bikeshare, bicicleta clásica: unos 19 min en total. La disponibilidad es desconocida.");
  } finally {
    setLanguageForTest("en");
  }
});

test("the figures and the legend are in plain words, US units first", () => {
  const rows = totals(plan());
  assert.deepEqual(rows.map((r) => r.label), ["Walking", "Riding", "Total time, without stops"]);
  assert.match(rows[0].value, /mi|ft/);
  // Taking and returning the bike has its own row, so the total is the sum of the rows above it.
  const timed = totals(plan({ walk_s: 300, ride_s: 900, dock_s: 120, total_s: 1320 }));
  assert.deepEqual(timed.map((r) => r.label), ["Walking", "Riding", "At the docks", "Total time, without stops"]);
  assert.deepEqual(timed.slice(2).map((r) => r.value), ["2 min", "22 min"]);
});

test("the notes that change the choice are a short line each, the operator's own words whole; the rest are details", () => {
  const notes = ["Counts, at length.", "The operator reports: Snow plan in effect.", "The walk from the start is long, 1.1 mi (1.8 km).", "Walking, at length.", "A nearer dock had no bikes."];
  const note_kinds = ["counts", "operator", "long_walk", "walk_instead", "detail"];
  const long = plan({ availability: "stale", notes, note_kinds, total_s: 1140, walk_start: { ...plan().walk_start!, distance_m: 1770 }, walk_instead: { distance_m: 700, duration_s: 540 } });
  assert.deepEqual(bikeshareNotes(long), {
    shown: ["Counts may be out of date", "The operator reports: Snow plan in effect.", "Long walk to the bike: 1.1 mi (1.8 km)", "Walking is quicker: 9 min"],
    detail: ["A nearer dock had no bikes."],
  });
  assert.deepEqual(bikeshareNotes({ ...long, availability: "live", total_s: 550 }).shown.at(-1), "Walking takes about as long: 9 min");
  assert.equal(bikeshareNotes(plan({ availability: "unknown", notes: [], note_kinds: [] })).shown[0], "Bike and dock counts unknown");
  // A plan saved before the kinds, and a later trip that could not be planned: as written, in view.
  assert.deepEqual(bikeshareNotes(plan({ notes, note_kinds: undefined, later_note: "Trip 2 is planned at stop 1." })), { shown: [...notes, "Trip 2 is planned at stop 1."], detail: [] });
});

// --- Endings ----------------------------------------------------------------------------------------------

test("an e-bike's ending is a choice only where an out-of-dock ending is offered; why not is said once, and never of a docks-only system", () => {
  const outside = (over: object) => ({ kind: "outside_dock" as const, offered: false, chosen: false, reason: null, reason_text: null, fee: null, fee_text: null, walk_m: null, text: "", ...over });
  const ebike = (over: object, notes: string[] = []) => plan({ bike: "ebike", notes, endings: [plan().endings[0], outside(over)] });
  const barred = { reason: "no_parking_zone" as const, reason_text: "Your destination is in a no-parking area for e-bikes, so end at a dock." };
  assert.equal(hasEndingChoice(ebike(barred)), false);
  assert.equal(endingChoices(ebike(barred)).declined[0].reason, "no_parking_zone");
  assert.equal(endingChoices(ebike(barred, [barred.reason_text])).declined.length, 0, "the notes say it");
  assert.equal(endingChoices(ebike({ reason: "docks_only", reason_text: "POGOH bikes are returned to a dock." })).declined.length, 0);
  assert.equal(hasEndingChoice(ebike({ offered: true })), true);
  // A classic's list never shows an "outside a dock" refusal.
  assert.equal(endingChoices(plan({ endings: [plan().endings[0]] })).declined.length, 0);
});

// --- Dials, request and link ---------------------------------------------------------------------------------

test("Bikeshare is a ride type with its own start, and the bike moves the hills start", () => {
  assert.equal(offersBike("bikeshare"), true);
  assert.equal(offersBike("default"), false);
  assert.equal(offersAssist("bikeshare"), false, "assist is the bike choice, not Cargo Bike's toggle");
  const classic = startDials("bikeshare");
  assert.deepEqual([classic.stress, classic.hills, classic.bike], [80, -60, "classic"]);
  const ebike = startDials("bikeshare", null, null, false, "ebike");
  assert.deepEqual([ebike.stress, ebike.hills, ebike.bike], [80, -20, "ebike"]);
  assert.deepEqual(BIKESHARE_HILLS, { classic: -60, ebike: -20 });
  assert.equal(startDials("default").bike, undefined);
});

test("the request carries the bike, and the ending only for an e-bike", () => {
  assert.equal(dialFields(startDials("bikeshare")).bike, "classic");
  assert.equal("ending" in dialFields({ ...startDials("bikeshare"), ending: "outside_dock" }), false);
  const e = { ...startDials("bikeshare", null, null, false, "ebike"), ending: "outside_dock" as const };
  assert.equal(dialFields(e).ending, "outside_dock");
  assert.equal("bike" in dialFields(startDials("default")), false);
});

test("a link carries the bike and an e-bike's out-of-dock ending, and stays version 2", () => {
  const e = fitDials("bikeshare", { bike: "ebike", ending: "outside_dock" });
  const hash = encodePlan([[-77.0063, 38.8973], [-77.0436, 38.9096]], "bikeshare", e);
  assert.match(hash, /preset=bikeshare/);
  assert.match(hash, /bike=ebike/);
  assert.match(hash, /ending=outside/);
  assert.match(hash, /v=2/);
  const back = decodePlan(hash);
  assert.equal(back.preset, "bikeshare");
  assert.equal(back.dials.bike, "ebike");
  assert.equal(back.dials.ending, "outside_dock");
  assert.equal(back.dials.hills, -20);
  // A classic link has no ending, whatever it says.
  const classic = decodePlan("#p=-77.0063,38.8973;-77.0436,38.9096&preset=bikeshare&bike=classic&ending=outside");
  assert.equal(classic.dials.bike, "classic");
  assert.equal(classic.dials.ending, undefined);
  // An older link, with no bike, is a classic; an unknown bike is too.
  assert.equal(decodePlan("#preset=bikeshare").dials.bike, "classic");
  assert.equal(decodePlan("#preset=bikeshare&bike=tandem").dials.bike, "classic");
  // Another ride type never carries a bike.
  assert.equal(decodePlan("#preset=default&bike=ebike").dials.bike, undefined);
});

test("the API's bikeshare refusals have words of their own", () => {
  const none = describeError(422, { error: "No dock within 1.9 mi (3.0 km) of the start has a classic bike right now.", code: "no_bikeshare" }, null);
  assert.equal(none.kind, "no-route");
  assert.equal(none.title, "No bikeshare plan");
  assert.match(none.message, /^No dock within/);
  const down = describeError(503, { error: "x", code: "bikeshare_unavailable" }, "30");
  assert.equal(down.kind, "bikeshare-unavailable");
  assert.equal(down.title, "Bikeshare data unavailable");
  assert.match(down.message, /Try again in 30 seconds\./);
  assert.equal(down.noAutoResend, undefined);
});

test("a bikeshare answer is accepted as a route, and its fields are kept", async () => {
  const answer = route(plan());
  const result = await requestRoute(
    [[-77.0063, 38.8973], [-77.0436, 38.9096]],
    "bikeshare",
    { fetchImpl: async () => new Response(JSON.stringify(answer), { status: 200 }), dials: startDials("bikeshare") },
  );
  assert.ok(result.ok);
  assert.equal(bikeshareOf(result.ok ? result.route : null)?.bike, "classic");
});

test("Bikeshare offers no loop: it plans a walk, a ride between docks and a walk", () => {
  const A: [number, number] = [-77.0063, 38.8973];
  const B: [number, number] = [-77.0436, 38.9096];
  assert.equal(loopView("bikeshare", false, [A, B]), null);
  assert.notEqual(loopView("default", false, [A, B]), null);
});

test("Bikeshare and Rebalance Ride take stops (v0.22.0): the points panel no longer asks to remove them", () => {
  assert.doesNotMatch(appSource(), /take a start and an end only: remove the stops/);
});

test("the plan's heading names the ride type: Bikeshare plan, or Rebalance Ride", () => {
  assert.equal(planHeading(plan()), "Bikeshare plan: classic bike");
  assert.equal(planHeading(plan({ rebalance: false, bike: "ebike" })), "Bikeshare plan: e-bike");
  assert.equal(planHeading(plan({ rebalance: true })), "Rebalance Ride: classic bike");
});
