import { test } from "node:test";
import assert from "node:assert/strict";
import {
  STILL_PLANNING_AFTER_MS,
  announceRoute,
  calmSearchNote,
  climbsRiddenNote,
  detourNotice,
  detourLineShort,
  detourShort,
  detourView,
  othersSaid,
  paceText,
  seekNote,
  tolerateNote,
  stillPlanningSaid,
} from "./summary.ts";
import type { HillClimb, RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { appSource } from "../testSupport/appSource.mjs";

const GEORGETOWN: LonLat = [-77.0629, 38.905];
const ROSSLYN: LonLat = [-77.0707, 38.8966];

/** The numbers in a sentence, in order: what these tests hold, not the wording. */
const numbers = (text: string | null) => (text ?? "").match(/\d+(?:\.\d+)?/g) ?? [];

test("the pace is the answer's own distance over time, in mph and then km/h", () => {
  // 5 km in 20 min is 9.3 mph, 15 km/h.
  assert.equal(paceText({ distance_m: 5000, duration_s: 1200, preset: "default" }), "about 9 mph (15 km/h)");
  // 4 km in 26 min is 5.7 mph, 9.2 km/h.
  assert.deepEqual(numbers(paceText({ distance_m: 4000, duration_s: 1560, preset: "default" })), ["6", "9"]);
});

test("Mass Ride's pace says what it is on top of the same figures", () => {
  const plain = paceText({ distance_m: 4000, duration_s: 1560, preset: "default" }) ?? "";
  const mass = paceText({ distance_m: 4000, duration_s: 1560, preset: "mass-ride" }) ?? "";
  assert.notEqual(mass, plain);
  assert.ok(mass.endsWith(plain), mass);
});

test("no pace without both a distance and a time", () => {
  for (const [distance_m, duration_s] of [[0, 0], [5000, 0], [0, 1200], [-5, 1200], [5000, -1], [Number.NaN, 1200]]) {
    assert.equal(paceText({ distance_m, duration_s, preset: "default" }), null, `${distance_m} m in ${duration_s} s`);
  }
});

test("a detour notice gives distances, not a ratio", () => {
  const text = detourNotice({ distance_m: 141_100, preset: "mass-ride" }, [GEORGETOWN, ROSSLYN]) ?? "";
  const [routeMi, routeKm, straight] = numbers(text);
  assert.deepEqual([routeMi, routeKm], ["87.7", "141.1"]);
  assert.match(text, /^This route is 87\.7 mi \(141\.1 km\) for points /);
  assert.match(straight, /^0\.\d$/);
  assert.doesNotMatch(text, /×|\dx\b/);
});

test("the Mass Ride cause is the preset's rule, not a finding about a crossing", () => {
  const mass = detourNotice({ distance_m: 141_100, preset: "mass-ride" }, [GEORGETOWN, ROSSLYN]) ?? "";
  assert.match(mass, /roadways/);
  assert.match(mass, /sidepath/);
  assert.doesNotMatch(mass, /no roadway crossing is nearby/);
  const other = detourNotice({ distance_m: 141_100, preset: "default" }, [GEORGETOWN, ROSSLYN]) ?? "";
  assert.doesNotMatch(other, /Mass Ride/);
});

test("no notice when the route is not a detour", () => {
  assert.equal(detourNotice({ distance_m: 1500, preset: "mass-ride" }, [GEORGETOWN, ROSSLYN]), null);
});

test("the announcement carries distance, moving time and climb", () => {
  const route = { distance_m: 5000, duration_s: 1200, climb_m: 31 } as RouteResponse;
  const said = announceRoute(route);
  const figures = numbers(said);
  for (const figure of ["5.0", "20", "31"]) assert.ok(figures.includes(figure), `${figure} missing from ${said}`);
});

// The direct-route notice (OWNER-DECISIONS 164: "just warn people"). The API decides
// the level (src/routemaker/detour.py); these hold what the words say.
const MI = 1609.344;
const direct = (
  extraMi: number,
  directMi: number,
  level: "note" | "warning" | "strong" | null,
  avoidedMi?: number,
  stress = 100,
) => ({
  distance_m: (directMi + extraMi) * MI,
  preset: "default" as const,
  dials: { stress, hills: 0, when: "weekend" as const, carrying: null, assist: false, avoid_gravel: false },
  detour: {
    basis: "direct_route" as const,
    reference_m: directMi * MI,
    ratio: Math.round(((directMi + extraMi) / directMi) * 100) / 100,
    extra_m: extraMi * MI,
    level,
    avoided_m: avoidedMi === undefined ? null : avoidedMi * MI,
  },
});

test("a strong warning reads like the owner's example, miles first", () => {
  const view = detourView(direct(18, 11.25, "strong"), [GEORGETOWN, ROSSLYN]);
  assert.equal(view?.level, "strong");
  assert.match(view?.text ?? "", /^This calm route is 2\.6× the direct distance, \+18\.0 mi \(29\.0 km\)\./);
  assert.match(view?.text ?? "", /more than twice as far/);
});

test("a warning is a level of its own, and a note says what the extra distance buys", () => {
  const warning = detourView(direct(6, 10, "warning"), [GEORGETOWN, ROSSLYN]);
  assert.equal(warning?.level, "warning");
  assert.match(warning?.text ?? "", /^This calm route is 1\.6× the direct distance, \+6\.0 mi \(9\.7 km\)\./);
  assert.match(warning?.text ?? "", /That is more than 1\.5 times the direct route\./);
  const note = detourView(direct(1.2, 4, "note", 0.8), [GEORGETOWN, ROSSLYN]);
  assert.equal(note?.level, "note");
  assert.equal(
    note?.text,
    "This calm route is 1.3× the direct distance, +1.2 mi (1.9 km), to avoid 0.8 mi (1.3 km) of busy roads (LTS 3-4).",
  );
});

test("a ratio that rounds to the threshold it is beyond keeps a second decimal", () => {
  // Review r2: "1.5× ... more than 1.5 times" when the ratio was 1.52.
  const warning = detourView(direct(5.2, 10, "warning"), [GEORGETOWN, ROSSLYN]);
  assert.match(warning?.text ?? "", /^This calm route is 1\.52× the direct distance/);
  assert.match(warning?.text ?? "", /more than 1\.5 times/);
  const strong = detourView(direct(10.4, 10, "strong"), [GEORGETOWN, ROSSLYN]);
  assert.match(strong?.text ?? "", /^This calm route is 2\.04× the direct distance/);
  // Elsewhere, one decimal.
  assert.match(detourView(direct(4.4, 10, "note"), [GEORGETOWN, ROSSLYN])?.text ?? "", /is 1\.4×/);
  assert.match(detourView(direct(5.2, 10, "note"), [GEORGETOWN, ROSSLYN])?.text ?? "", /is 1\.5×/);
});

test("Go's detour line is one line at the notice's level, with no slider to move (the owner's P1)", () => {
  const strong = detourShort(direct(18, 11.25, "strong", 0.8), [GEORGETOWN, ROSSLYN]);
  assert.deepEqual(strong, { level: "strong", text: "2.6× as far, to skip 0.8 mi (1.3 km) of busy roads." });
  const warning = detourShort(direct(6, 10, "warning"), [GEORGETOWN, ROSSLYN]);
  assert.deepEqual(warning, { level: "warning", text: "1.6× as far as the direct route." });
  assert.doesNotMatch(warning?.text ?? "", /slider/);
  // Silent where Plan is; the straight-line notice (no direct route to compare) keeps its words.
  assert.equal(detourShort(direct(0.1, 10, null), [GEORGETOWN, ROSSLYN]), null);
  assert.equal(detourShort({ distance_m: 141_100, preset: "default" }, [GEORGETOWN, ROSSLYN])?.text, detourNotice({ distance_m: 141_100, preset: "default" }, [GEORGETOWN, ROSSLYN]));
  // Plan keeps the slider's advice.
  assert.match(detourView(direct(6, 10, "warning"), [GEORGETOWN, ROSSLYN])?.text ?? "", /Move the Traffic slider down/);
  const panel = appSource();
  assert.match(panel, /const detour = goMode \? detourShort\(route, points\) : detourView\(route, points\);/);
});

test("a calmer-route search that stopped short says so in plain words", () => {
  const route = (limited: string | null, stress = 100, preset: "default" | "mass-ride" = "default") => ({
    ...direct(1, 10, null, undefined, stress),
    preset,
    calm_search: { rate: 10, rounds: 1, excluded: 2, limited },
  });
  assert.match(calmSearchNote(route("time")) ?? "", /^The calmer-route search ran out of time/);
  assert.match(calmSearchNote(route("untraceable")) ?? "", /could not read this route/);
  assert.match(calmSearchNote(route("span")) ?? "", /over 37 mi \(60 km\) in a straight line/);
  assert.match(calmSearchNote(route("long_ride")) ?? "", /long rides/);
  assert.match(calmSearchNote(route("ceiling")) ?? "", /stopped at the longest distance it allows, so a calmer, longer route may exist/);
  // Plain words, not the router's internals (the a11y review's N2).
  for (const limited of ["untraceable", "span", "long_ride", "split"]) {
    assert.match(calmSearchNote(route(limited)) ?? "", /so this is the usual route for this ride type\.$/, limited);
    assert.doesNotMatch(calmSearchNote(route(limited)) ?? "", /router/, limited);
  }
  // Nothing to say: it ran to its end, or ended where the router had no more; and seeking
  // climbs at the top no longer stops it (OWNER-DECISIONS 298(3)).
  for (const limited of [null, "no_route", "excludes", "rounds", "points", "mass_ride", "seeking"]) {
    assert.equal(calmSearchNote(route(limited)), null, String(limited));
  }
  // At the old top or below, the crossing search's own short line (the hunt, 2026-11-08, S6: this was null, so a
  // search skipped or cut short there was never said); never on a Mass Ride; nothing from an older API.
  assert.equal(calmSearchNote(route("time", 80)), "The search for a way round busy crossings ran out of time.");
  assert.equal(calmSearchNote(route("time", 100, "mass-ride")), null);
  assert.equal(calmSearchNote({ preset: "default", dials: direct(1, 10, null).dials }), null);
});

test("below the top, a crossing search skipped or cut short is said in one short line, and a full one says nothing", () => {
  const route = (limited: string | null, stress: number) => ({
    ...direct(1, 10, null, undefined, stress),
    preset: "default" as const,
    calm_search: { rate: 0, rounds: 1, excluded: 0, limited },
  });
  // Before (S6): null at every stress up to 80, whatever the search did.
  for (const stress of [10, 40, 70, 80]) {
    assert.equal(calmSearchNote(route("time", stress)), "The search for a way round busy crossings ran out of time.", String(stress));
    assert.equal(calmSearchNote(route("span", stress)), "The search for a way round busy crossings does not run on trips this long.", String(stress));
  }
  assert.equal(calmSearchNote(route("long_ride", 40)), "The search for a way round busy crossings does not run on trips this long.");
  assert.equal(calmSearchNote(route("no_route", 40)), "No way round the busy crossings was found.");
  assert.match(calmSearchNote(route("untraceable", 40)) ?? "", /could not read this route\.$/);
  // One sentence, no wall of text; and none at all on Go's sheet, which Plan's English line would crowd.
  assert.equal((calmSearchNote(route("time", 40)) ?? "").split(". ").length, 1);
  assert.equal(calmSearchNote(route("time", 40), true), null);
  assert.match(calmSearchNote(route("time", 100), true) ?? "", /^The calmer-route search ran out of time/, "above the top, as before");
  // That the route sheet passes Go's mode: rendered in CalmerLater.test.tsx.
  // Ran to its end, or the hills seek: nothing (OWNER-DECISIONS 298(3)).
  for (const limited of [null, "seeking", "excludes", "points", "mass_ride"]) assert.equal(calmSearchNote(route(limited, 40)), null, String(limited));
});

test("at Default or below the route is not called calm", () => {
  // Review r1: the detour probe also runs at Default for a route twice the
  // straight line, and that route was not asked to be calm.
  const view = detourView(direct(6, 5, "strong", undefined, 70), [GEORGETOWN, ROSSLYN]);
  assert.match(view?.text ?? "", /^This route is 2\.2× the direct distance/);
  const top = detourView(direct(6, 5, "strong", undefined, 80), [GEORGETOWN, ROSSLYN]);
  assert.match(top?.text ?? "", /^This route is/);
  const calm = detourView(direct(6, 5, "strong", undefined, 81), [GEORGETOWN, ROSSLYN]);
  assert.match(calm?.text ?? "", /^This calm route is/);
});

test("no notice within the allowance, and none where the API says there is nothing to say", () => {
  assert.equal(detourView(direct(1, 10, null), [GEORGETOWN, ROSSLYN]), null);
  assert.equal(detourView({ distance_m: 141_100, preset: "default", detour: null }, [GEORGETOWN, ROSSLYN]), null);
});

test("without the direct route the old straight-line notice is what is said", () => {
  const fallback = {
    distance_m: 141_100,
    preset: "default" as const,
    detour: { basis: "straight_line" as const, reference_m: 1000, ratio: 141, extra_m: 140_100, level: "warning" as const },
  };
  assert.match(detourNotice(fallback, [GEORGETOWN, ROSSLYN]) ?? "", /^This route is 87\.7 mi \(141\.1 km\) for points /);
  // An API older than the field has none, and gets the same.
  assert.equal(detourNotice({ distance_m: 141_100, preset: "default" }, [GEORGETOWN, ROSSLYN]), detourNotice(fallback, [GEORGETOWN, ROSSLYN]));
  assert.equal(detourView(fallback, [GEORGETOWN, ROSSLYN])?.level, "warning");
});

test("Mass Ride keeps its own words even if a direct-route block were sent", () => {
  const mass = { ...direct(60, 20, "strong"), preset: "mass-ride" as const };
  const text = detourNotice({ ...mass, distance_m: 141_100 }, [GEORGETOWN, ROSSLYN]) ?? "";
  assert.match(text, /roadways/);
});

// The announcement carries the detour's tier and the very high stress junctions
// (a11y review of integrate-2, 4.1.3; OWNER-DECISIONS 220).
const announced = (extra: Partial<RouteResponse>, points: LonLat[] = [GEORGETOWN, ROSSLYN]) =>
  announceRoute({ distance_m: 5000, duration_s: 1200, climb_m: 31, preset: "default", ...extra } as RouteResponse, points);
const junction = (severity: "orange" | "red") => ({
  m: 100, lon: -77, lat: 38.9, severity, reason: "r", crossed_tier: 4, movement: "straight", control: "none", kind: "crossing", cost_ft: 100,
}) as NonNullable<RouteResponse["intersections"]>[number];

test("the announcement says the detour's tier and how much longer, in words a screen reader reads well", () => {
  const strong = announced(direct(18, 11.25, "strong") as Partial<RouteResponse>);
  assert.match(strong, /^Route planned: /);
  assert.match(strong, / Strong warning: 2\.6 times the direct distance, 18\.0 mi \(29\.0 km\) longer\.$/);
  assert.doesNotMatch(strong, /×/, "not 'multiplication sign'");
  const warning = announced(direct(6, 10, "warning") as Partial<RouteResponse>);
  assert.match(warning, / Warning: 1\.6 times the direct distance, 6\.0 mi \(9\.7 km\) longer\.$/);
  const note = announced(direct(1.2, 4, "note", 0.8) as Partial<RouteResponse>);
  assert.match(note, / Note: 1\.3 times the direct distance, 1\.2 mi \(1\.9 km\) longer\.$/);
  // At the threshold the ratio keeps its second decimal, as the notice does.
  assert.match(announced(direct(10, 10, "strong") as Partial<RouteResponse>), /Strong warning: 2\.00 times/);
});

test("the straight-line notice is announced too, by its first sentence", () => {
  const said = announced({ distance_m: 141_100 });
  assert.match(said, / Warning: this route is 87\.7 mi \(141\.1 km\) for points [\d.]+ mi \([\d.]+ km\) apart in straight lines\.$/);
  const mass = announced({ distance_m: 141_100, preset: "mass-ride" });
  assert.match(mass, /Warning: this route is /);
  assert.doesNotMatch(mass, /Mass Ride keeps to roadways/, "the advice stays in the summary");
});

test("the announcement counts the very high stress junctions, and only those", () => {
  assert.match(announced({ intersections: [junction("red"), junction("orange"), junction("red")] }), / 2 very high stress junctions\.$/);
  assert.match(announced({ intersections: [junction("red")] }), / 1 very high stress junction\.$/);
  assert.doesNotMatch(announced({ intersections: [junction("orange")] }), /junction/);
  assert.doesNotMatch(announced({ intersections: null }), /junction/);
  assert.doesNotMatch(announced({}), /junction/);
});

test("a plain route is still one sentence, and the warnings come in order: figures, detour, junctions", () => {
  const plain = announced({ distance_m: 5000, detour: null });
  assert.equal(plain.split(". ").length, 1, plain);
  const both = announced({ ...(direct(6, 10, "warning") as Partial<RouteResponse>), intersections: [junction("red")] });
  assert.ok(both.indexOf("Warning:") > both.indexOf("climb"));
  assert.ok(both.indexOf("very high stress") > both.indexOf("Warning:"));
  // Concise: nothing else of the notice (its advice) is said.
  assert.doesNotMatch(both, /Move the Traffic slider/);
});

// ---- the a11y review of the release: SF1, N4, and the seek note (OWNER-DECISIONS 298(3)) ----

test("a slow plan is said once, after a few seconds, and why only where it is a calm route at the top", () => {
  assert.equal(STILL_PLANNING_AFTER_MS, 3000);
  assert.equal(stillPlanningSaid("trailmaxxing", { stress: 100 }), "Still planning. Calm routes at this setting can take up to half a minute.");
  assert.equal(stillPlanningSaid("default", { stress: 81 }), "Still planning. Calm routes at this setting can take up to half a minute.");
  assert.equal(stillPlanningSaid("default", { stress: 80 }), "Still planning.");
  assert.equal(stillPlanningSaid("mass-ride", { stress: 100 }), "Still planning.");
  assert.equal(stillPlanningSaid("default", undefined), "Still planning.");
});

test("a route chosen from several is said as chosen, not planned, and an arrival says how many others there are", () => {
  const route = { distance_m: 5000, duration_s: 1200, climb_m: 31, preset: "default", intersections: [{ severity: "red" }] } as unknown as RouteResponse;
  assert.match(announceRoute(route), /^Route planned: 3\.1 miles \(5\.0 kilometers\), 20 minutes moving time, climb 102 feet \(31 meters\)\. 1 very high stress junction\.$/);
  assert.equal(
    announceRoute(route, [], { chosen: { rank: 2, of: 3 } }),
    "Route 2 of 3 chosen: 3.1 miles (5.0 kilometers), 20 minutes moving time, climb 102 feet (31 meters). 1 very high stress junction.",
  );
  assert.equal(
    announceRoute(route, [], { others: 2 }),
    "Route planned: 3.1 miles (5.0 kilometers), 20 minutes moving time, climb 102 feet (31 meters). 1 very high stress junction. 2 other routes to choose from, under Routes to choose from.",
  );
  assert.equal(announceRoute(route, [], { others: 0 }), announceRoute(route));
  assert.doesNotMatch(announceRoute(route, [], { chosen: { rank: 1, of: 2 }, others: 1 }), /to choose from/, "a choice is not an arrival");
  assert.equal(othersSaid(1), "1 other route to choose from, under Routes to choose from.");
});

test("the seek note says what the hills search did, and at the top of the traffic slider that it only breaks ties", () => {
  const seek = (over: object) => ({ candidates: 4, chosen: 2, extra_climb_m: 60, extra_distance_m: 900, limited: null, ...over }) as never;
  assert.equal(seekNote(null), null);
  assert.equal(seekNote(undefined), null);
  assert.equal(
    seekNote(seek({ limited: "calm_first", candidates: 1, chosen: 0, extra_climb_m: 0, extra_distance_m: 0 })),
    "At this Traffic setting, looking for climbs only chooses between equally calm routes, preferring the one that climbs more.",
  );
  assert.match(seekNote(seek({ limited: "two_points" })) ?? "", /just a start and an end; this one has stops/);
  assert.match(seekNote(seek({ limited: "long_ride" })) ?? "", /within 31 mi \(50 km\) of each other/);
  assert.match(seekNote(seek({ limited: "timed_out" })) ?? "", /took too long/);
  assert.equal(seekNote(seek({ chosen: 0 })), "None of the 3 alternatives climbed more within the distance allowed; this is the fastest route.");
  assert.equal(seekNote(seek({})), "Chose a route with 197 ft (60 m) more climbing for 0.6 mi (0.9 km) more distance, from 4 routes compared.");
});

test("the seek note names the climbs ridden and says when the server had no climbs map (FOLLOWUP-HILL-SEEK, 205)", () => {
  const seek = (over: object) => ({ candidates: 4, chosen: 2, extra_climb_m: 60, extra_distance_m: 900, limited: null, ...over }) as never;
  const climb = (text: string) => ({ text }) as HillClimb;
  const cat4 = "Category 4 climb, 0.8 miles (1.3 km) at 6.2%, 262 ft (80 m) gained";
  const cat5 = "Category 5 climb, 0.5 miles (0.8 km) at 5.4%, 141 ft (43 m) gained";
  assert.equal(
    seekNote(seek({ climbs: [climb(cat4)], climb_seek: { near: 3, asked: 2, found: 2, limited: null } })),
    `Chose a route with 197 ft (60 m) more climbing for 0.6 mi (0.9 km) more distance, from 4 routes compared. It rides 1 climb: ${cat4}.`,
  );
  assert.equal(climbsRiddenNote([climb(cat4), climb(cat5)]), `It rides 2 climbs: ${cat4}; ${cat5}.`);
  assert.equal(climbsRiddenNote([]), "");
  // An older answer, or a route with no categorised climb, says what it said before.
  assert.equal(seekNote(seek({ climbs: [] })), seekNote(seek({})));
  assert.equal(
    seekNote(seek({ chosen: 0, climbs: [], climb_seek: { near: 0, asked: 0, found: 0, limited: "no_climbs" } })),
    "None of the 3 alternatives climbed more within the distance allowed; this is the fastest route. The Climbs layer is not available on this server, so only the router's own routes were compared.",
  );
  assert.equal(
    seekNote(seek({ climbs: [climb(cat4)], climb_seek: { near: 5, asked: 1, found: 1, limited: "time" } })),
    `Chose a route with 197 ft (60 m) more climbing for 0.6 mi (0.9 km) more distance, from 4 routes compared. It rides 1 climb: ${cat4}. Looking for routes through nearby climbs took too long; only some were compared.`,
  );
});

test("the fine-with-hills note says what was compared and chosen (FOLLOWUP-HILLS-TOLERATE, 242)", () => {
  const tolerate = (over: object) =>
    ({ candidates: 3, chosen: 1, weight: 1, discount_s: 400, extra_climb_m: 30, extra_distance_m: -800, limited: null, ...over }) as never;
  assert.equal(tolerateNote(null), null);
  assert.equal(tolerateNote(undefined), null);
  assert.match(tolerateNote(tolerate({ limited: "calm_first" })) ?? "", /calmest route decides; climbing counts as the time it takes/);
  assert.match(tolerateNote(tolerate({ limited: "two_points" })) ?? "", /just a start and an end; this one has stops/);
  assert.match(tolerateNote(tolerate({ limited: "long_ride" })) ?? "", /within 16 mi \(25 km\) of each other/);
  assert.match(tolerateNote(tolerate({ limited: "timed_out" })) ?? "", /took too long/);
  assert.equal(
    tolerateNote(tolerate({ chosen: 0 })),
    "None of the 2 alternatives were quicker with climbing counted for less, or they were busier; this is the usual route.",
  );
  assert.match(tolerateNote(tolerate({ chosen: 0, candidates: 2 })) ?? "", /^The one alternative was not quicker/);
  // The router answered with its own route alone: nothing was compared, so no "None of the 0".
  assert.equal(tolerateNote(tolerate({ chosen: 0, candidates: 1 })), "The router offered no other route to compare; this is the usual route.");
  assert.equal(
    tolerateNote(tolerate({})),
    "Chose a more direct route, 0.5 mi (0.8 km) shorter, with 98 ft (30 m) more climbing, from 3 routes compared.",
  );
  // A longer pick is not called "more direct".
  assert.equal(
    tolerateNote(tolerate({ extra_distance_m: 300 })),
    "Chose a route that is quicker with climbing counted for less, 0.2 mi (0.3 km) longer, with 98 ft (30 m) more climbing, from 3 routes compared.",
  );
  assert.match(tolerateNote(tolerate({ extra_climb_m: -12 })) ?? "", /shorter, with no more climbing,/);
});

test("a point the planner moved into the Zoo's bike racks is said with the route and shown (291(4); spec review S4)", async () => {
  const { movedPointsNote } = await import("./summary.ts");
  const note = "This point is inside the National Zoo, where bicycles are not ridden beyond the bike racks by the Harvard Street entrance. The route goes to the racks.";
  const route = {
    distance_m: 5000,
    duration_s: 1200,
    climb_m: 31,
    preset: "default",
    moved_points: [{ index: 1, asked: [-77.049, 38.9296], routed: [-77.0466, 38.9306], reason: "zoo_racks", note }],
  } as unknown as RouteResponse;
  const points: LonLat[] = [[-77.03, 38.9], [-77.049, 38.9296]];
  assert.equal(movedPointsNote(route, points), `End: ${note}`);
  assert.ok(announceRoute(route, points).includes(`End: ${note}`), announceRoute(route, points));
  assert.equal(movedPointsNote({ moved_points: [] } as never), null);
  assert.equal(movedPointsNote({} as never), null);
  // A stop or the end on a road not open to the public (point_notes, 2026-10-29), said the same way, in point order.
  const closed = "This end point is not typically open to the public, make sure you're authorized to go here.";
  const noted = { ...route, point_notes: [{ index: 2, reason: "not_public", note: closed }] } as unknown as RouteResponse;
  assert.equal(movedPointsNote(noted, [...points, [-77.02, 38.91]]), `Stop 1: ${note} End: ${closed}`);
  assert.ok(announceRoute(noted, [...points, [-77.02, 38.91]]).includes(`End: ${closed}`));
  assert.equal(movedPointsNote({ point_notes: [] } as never), null);
  // Named as the points list names them: a via point is not numbered with the stops, and a loop has no end.
  const { VIA_MARKS } = await import("./pointKinds.ts");
  const four: LonLat[] = [[-77.03, 38.9], [-77.031, 38.91], [-77.032, 38.92], [-77.033, 38.93]];
  VIA_MARKS.markAt(four, [1]);
  const notes = [1, 2, 3].map((index) => ({ index, reason: "not_public", note: "N." }));
  assert.equal(movedPointsNote({ point_notes: notes } as never, four), "Via point: N. Stop 1: N. End: N.");
  assert.equal(movedPointsNote({ point_notes: notes, loop: {} } as never, four), "Via point: N. Stop 1: N. Stop 2: N.");
  const { readFileSync } = await import("node:fs");
  const app = appSource();
  // UI-CLEANUP (the owner's choice 5): one line with an icon, its full words in Info.
  assert.match(app, /if \(moved\) lines\.push\(\{ key: "moved", className: "notice moved-points", icon: "pin", text: moved \}\);/);
});

test("a ride that stops short of the destination says to walk the bike the rest (walk_in; the owner, 2026-10-17)", async () => {
  const { walkInNote } = await import("./summary.ts");
  const walk = (m: number) => ({ geometry: { type: "LineString", coordinates: [[-77.04, 38.88], [-77.041, 38.881]] }, distance_m: m, duration_s: m / 1.3, to: "" });
  const route = { distance_m: 5000, duration_s: 1200, climb_m: 10, preset: "default", walk_in: { start: null, end: walk(90) } } as unknown as RouteResponse;
  assert.match(walkInNote(route) ?? "", /^Walk your bike the last 300 ft \(90 m\) to your destination\.$/);
  assert.ok(announceRoute(route, [[-77.03, 38.9], [-77.041, 38.881]]).includes("Walk your bike the last"));
  const both = { walk_in: { start: walk(40), end: walk(90) } } as unknown as RouteResponse;
  assert.match(walkInNote(both) ?? "", /^Walk your bike .* to where the ride starts\. Walk your bike the last/);
  assert.equal(walkInNote({ walk_in: null } as never), null);
  assert.equal(walkInNote({} as never), null);
  // The note line's short words (the audit's P14: the sentence was cut at "to your destin…").
  const { walkInShort } = await import("./summary.ts");
  assert.equal(walkInShort(route), "Walk the last 300 ft (90 m)");
  assert.equal(walkInShort(both), "Walk 130 ft (40 m) to the start · Walk the last 300 ft (90 m)");
  assert.equal(walkInShort({ walk_in: null } as never), null);
});

test("a Novice route says the busy stretches it walks past on the sidewalk, and draws them (v0.11.0; the owner, 2026-10-21)", async () => {
  const { noviceWalksNote } = await import("./summary.ts");
  const { routeWalkFeatures } = await import("./bikeshare.ts");
  const walk = (road: string | null, m: number) => ({ from_m: 1000, to_m: 1300, road, ride_m: 300, geometry: { type: "LineString", coordinates: [[-77.15, 39.12], [-77.151, 39.121]] }, distance_m: m, duration_s: m / 1.3, text: "" });
  const novice = (walks: unknown[]) => ({ busy_m: 0, busiest: null, over_ceiling: false, transit: false, walked_m: 300, walks });
  const one = { distance_m: 5000, duration_s: 1200, climb_m: 10, preset: "novice", novice: novice([walk("Redland Road", 320)]) } as unknown as RouteResponse;
  assert.equal(noviceWalksNote(one), "Walk your bike on the sidewalk along Redland Road, 0.2 mi (0.3 km).");
  assert.ok(announceRoute(one, [[-77.15, 39.12], [-77.16, 39.13]]).includes("Walk your bike on the sidewalk along Redland Road"));
  const two = { novice: novice([walk("Redland Road", 320), walk(null, 480)]) } as unknown as RouteResponse;
  assert.match(noviceWalksNote(two) ?? "", /^Walk your bike on the sidewalk past 2 busy stretches, 0\.5 mi/);
  assert.equal(noviceWalksNote({ novice: novice([]) } as never), null);
  assert.equal(noviceWalksNote({ novice: null } as never), null);
  assert.equal(noviceWalksNote({} as never), null);
  assert.deepEqual(routeWalkFeatures(two).features.map((f) => f.properties.leg), ["past", "past"]);
  const app = appSource();
  assert.match(app, /if \(pastBusy\) lines\.push\(\{ key: "novice-walks"/);
});

test("the detour line under the route says it in few words; the whole notice stays in Details (the owner, 2026-12-15)", () => {
  assert.equal(detourLineShort(direct(1.2, 4, "note", 0.8), [GEORGETOWN, ROSSLYN]), "1.3× as far, to skip 0.8 mi (1.3 km) of busy roads.");
  assert.equal(
    detourLineShort(direct(18, 11.25, "strong"), [GEORGETOWN, ROSSLYN]),
    "2.6× as far as the direct route. Lower Traffic for a shorter route.",
  );
  // Go's line is already detourShort's.
  assert.equal(detourLineShort(direct(18, 11.25, "strong"), [GEORGETOWN, ROSSLYN], true), null);
  const straight = detourLineShort({ distance_m: 141_100, preset: "default" }, [GEORGETOWN, ROSSLYN]) ?? "";
  assert.match(straight, /^[\d.]+× the straight line between points\. Moving a point may help\.$/);
  assert.match(detourLineShort({ distance_m: 141_100, preset: "mass-ride" }, [GEORGETOWN, ROSSLYN]) ?? "", /Mass Ride keeps off trails/);
  assert.equal(detourLineShort({ distance_m: 1500, preset: "default" }, [GEORGETOWN, ROSSLYN]), null);
});
