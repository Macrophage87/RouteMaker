/**
 * Go's sheet on a trip with two bike rides: each ride's own stress bar, strip and words in its row, never one figure for
 * both (the owner, 2026-12-24: "should the bars for each ride be shown separately?"). A trip of one ride is as it was.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse, StressSpan } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const lineFrom = (lon: number): LonLat[] => Array.from({ length: 101 }, (_, i) => [lon + i * 0.0002, 38.9]);
const FIRST = lineFrom(-77.1);
const SECOND = lineFrom(-77.0);
const span = (from_m: number, to_m: number, tier: number, facility: StressSpan["facility"] = "none"): StressSpan => ({ from_m, to_m, tier, facility });

const step = (over: object) => ({ mode: "ride", text: "", seconds: 600, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [], ...over });
const TRAIN = step({ mode: "metro", system: "Metro", lines: ["Red Line"], to: "Metro Center", every_min: 6, source: "scheduled" });
/** The route's own line: calm, half of it a path. */
const OWN = step({ to: "Takoma", route_line: true });
/** The later ride, with its sections: half on a busy road, no path. */
const LATER = step({ distance_m: 1700, coordinates: SECOND, climb_m: 3, descent_m: 3, stress_spans: [span(0, 850, 1), span(850, 1700, 4)] });

function trip(steps: object[]): RouteResponse {
  return {
    preset: "bike-transit", geometry: { type: "LineString", coordinates: FIRST }, distance_m: 1700, duration_s: 600, climb_m: 3, descent_m: 3, profile: null, leg_ends: [100],
    stress_spans: [span(0, 850, 1, "path"), span(850, 1700, 2)], stress_m: { "1": 850, "2": 850 }, facility_m: { path: 850, none: 850 }, attribution: [], description: [],
    transit: { mode: "bike-transit", minutes: 40, total_s: 2400, scheduled: true, direct: false, summary: "", credits: [], notes: [], options: [], comparison: "", riding_quicker: false, day_type: "weekday", steps },
  } as unknown as RouteResponse;
}

const noop = () => {};
function card(shown: RouteResponse, { mode = "go", peek = false, onWorst = noop as (line: LonLat[]) => void, options = null as never } = {}) {
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[FIRST[0], SECOND[100]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode as "go" | "plan"} preset={shown.preset} go={{ onGroupRideNoTrails: noop, peek, full: false, options, onWorst }}
      weather={null}
    />,
  );
}

const figures = () => [...document.querySelectorAll(".stress-main")];
const rowOf = (title: string) => [...document.querySelectorAll(".leg-rows > li")].find((li) => li.querySelector("strong")?.textContent === title)!;
/** A figure's name: its caption, by its own id. */
const named = (el: Element) => document.getElementById(el.getAttribute("aria-labelledby") ?? "")?.textContent;
const plain = (el: Element) => el.querySelector('.stress-plain [aria-hidden="true"]')?.textContent;
const label = (el: Element) => el.querySelector(".stress-bar")?.getAttribute("aria-label") ?? "";

test("two rides: a bar, strip and words in each ride's row, each its own ride's, and none for both", async () => {
  const screen = await card(trip([OWN, TRAIN, LATER]));
  assert.equal(figures().length, 2);
  const [first, last] = [rowOf("Ride to Takoma"), rowOf("Ride to your destination")];
  assert.ok(first.contains(figures()[0]) && last.contains(figures()[1]));
  assert.match(label(first), /^Ride to Takoma: LTS 1, .*: 50 percent; LTS 2, .*: 50 percent$/);
  assert.match(label(last), /^Ride to your destination: LTS 1, .*: 50 percent; LTS 4, .*: 50 percent$/);
  assert.equal(plain(first), "All calm · 0.5 mi (0.8 km) on paths");
  assert.equal(plain(last), "Some busy roads · busy road for 0.5 mi (0.8 km)");
  assert.equal(first.querySelectorAll(".calm-ways").length, 1);
  assert.equal(last.querySelectorAll(".calm-ways").length, 0, "no path on it: no strip");
  assert.deepEqual(figures().map(named), ["Ride to Takoma, Traffic stress", "Ride to your destination, Traffic stress"]);
  assert.doesNotMatch(screen.text(), /stress are for the first ride/);
});

test("a tap on a ride's bar shows that ride's worst stretch; a calm ride's is no button", async () => {
  const shown: LonLat[][] = [];
  await card(trip([OWN, TRAIN, LATER]), { onWorst: (line) => shown.push(line) });
  assert.equal(rowOf("Ride to Takoma").querySelector("button"), null);
  await click(rowOf("Ride to your destination").querySelector("button")!);
  const lons = shown[0].map((p) => p[0]);
  assert.ok(Math.min(...lons) > SECOND[45][0] && Math.max(...lons) <= SECOND[100][0], "the second half of the second ride");
});

test("your own bike parked, then a share bike: each ride has its bar", async () => {
  await card(trip([OWN, step({ mode: "enter", parks_bike: true, seconds: 240 }), TRAIN, step({ mode: "take", to: "Braddock Rd", bike: "classic" }), { ...LATER, mode: "bikeshare", to: "King St" }]));
  assert.equal(figures().length, 2);
  assert.match(label(rowOf("Ride to King St")), /LTS 4/);
  assert.doesNotMatch(label(rowOf("Ride to Takoma")), /LTS 4/);
});

test("a ride whose roads are not known says so, and gets no other ride's figure", async () => {
  await card(trip([OWN, TRAIN, step({ to: null })]));
  assert.equal(figures().length, 1);
  assert.ok(rowOf("Ride to Takoma").contains(figures()[0]));
  assert.equal(rowOf("Ride to your destination").querySelector(".leg-hint")?.textContent?.trim(), "busy roads unknown");
});

test("a ride too short to route: no word of its roads, and the other ride's bar stays, at peek too", async () => {
  const yards = step({ to: null, coordinates: [[-77.03, 38.9], [-77.0299, 38.9]] });
  const rows = await card(trip([OWN, TRAIN, yards]));
  assert.equal(figures().length, 1);
  assert.ok(rowOf("Ride to Takoma").contains(figures()[0]));
  assert.doesNotMatch(rows.text(), /busy roads unknown/i);
  await rows.unmount();
  await card(trip([OWN, TRAIN, yards]), { peek: true });
  assert.match(label(figures()[0]), /^LTS 1, .*: 50 percent; LTS 2/);
});

test("riding the whole way being quicker is right under the time; the reminder to check alerts under the bar", async () => {
  const shown = trip([OWN, TRAIN, step({ mode: "walk" })]);
  const quicker = { ...shown, transit: { ...shown.transit!, riding_quicker: true, bike_only_s: 720 } };
  const screen = await card(quicker);
  const line = document.querySelector(".go-quicker")!;
  assert.equal(line.textContent, "Quicker to ride: 12 min");
  assert.equal(line.previousElementSibling, document.querySelector(".go-head"));
  const reminder = [...document.querySelectorAll("p")].find((p) => /^Check service alerts/.test(p.textContent ?? ""))!;
  assert.equal(reminder.previousElementSibling, figures()[0]);
  await screen.unmount();
  const slower = await card(shown);
  assert.doesNotMatch(slower.text(), /Quicker to ride/);
});

test("what changes a Bikeshare choice is above its options", async () => {
  const dock = { kind: "dock", name: "P St", lon: -77, lat: 38.9, availability: "known", bikes_available: 3, docks_available: 9, walk_s: 60, walk_m: 80 };
  const option = { rank: 1, chosen: true, pickup: dock, dropoff: dock, pickup_station: "p", dropoff_station: "q", ending: "dock", ride_m: 1700, total_s: 900, estimated: false, text: "" };
  const bikeshare = { bike: "classic", start: dock, end: dock, walk_start: null, walk_end: null, ride_m: 1700, ride_s: 600, walk_m: 0, walk_s: 0, dock_s: 90, total_s: 900, availability: "stale", endings: [], steps: [], notes: [], note_kinds: [], options: [option], summary: "", credit: "" };
  await card({ ...trip([]), preset: "bikeshare", transit: null, bikeshare } as unknown as RouteResponse, { options: { list: [option], picked: 0, onPick: noop } as never });
  const notes = document.querySelector(".bikeshare-notes")!;
  assert.equal(notes.textContent, "Counts may be out of date");
  assert.ok(notes.compareDocumentPosition(document.querySelector(".go-bike-options")!) & Node.DOCUMENT_POSITION_FOLLOWING);
});

test("one ride: one bar under the rows, as before", async () => {
  await card(trip([OWN, TRAIN, step({ mode: "walk" })]));
  assert.equal(figures().length, 1);
  assert.equal(document.querySelector(".leg-rows .stress-main"), null);
  assert.match(label(figures()[0]), /^LTS 1/);
  assert.equal(named(figures()[0]), "Traffic stress along the route");
});

test("at peek: one bar of both rides, its tap to the worst of them, and none where a ride's roads are not known", async () => {
  const shown: LonLat[][] = [];
  const both = await card(trip([OWN, TRAIN, LATER]), { peek: true, onWorst: (line) => shown.push(line) });
  assert.equal(figures().length, 1);
  assert.match(label(figures()[0]), /^LTS 1, .*: 50 percent; LTS 2, .*: 25 percent; LTS 4, .*: 25 percent$/);
  await click(figures()[0].querySelector("button")!);
  assert.ok(shown[0].every((p) => p[0] >= SECOND[0][0]), "on the second ride");
  await both.unmount();
  await card(trip([OWN, TRAIN, step({ to: null })]), { peek: true });
  assert.equal(figures().length, 0);
});

test("Plan: each ride's bar in its row, as in Go", async () => {
  await card(trip([OWN, TRAIN, LATER]), { mode: "plan" });
  assert.equal(figures().length, 2);
  assert.ok(rowOf("Ride to your destination").contains(figures()[1]));
});

test("Plan says when to leave for the first timed train; Go, and a trip whose first train has no time, do not", async () => {
  const timed = { ...TRAIN, departs: "3:48 pm", source: "live", every_min: 12, wait_s: 660 };
  const seen = async (mode: "go" | "plan", steps: object[]) => {
    const screen = await card(trip(steps), { mode } as never);
    const found = /Leave by\s([\d:]+)/.exec(screen.text())?.[1] ?? null;
    await screen.unmount();
    return found;
  };
  assert.equal(await seen("plan", [OWN, timed, LATER]), "3:38");
  assert.equal(await seen("go", [OWN, timed, LATER]), null);
  assert.equal(await seen("plan", [OWN, TRAIN, timed, LATER]), null, "a change's own train is not one to leave for");
});

test("a walk has no stress bar and no quiet share: its streets are not rated", async () => {
  const walk = { ...trip([]), preset: "walk", transit: undefined, stress_spans: [], stress_m: { "1": 0, unknown: 1700 }, facility_m: { path: 0, unknown: 1700 } } as unknown as RouteResponse;
  for (const mode of ["go", "plan"]) {
    const screen = await card(walk, { mode } as never);
    assert.equal(figures().length, 0);
    assert.doesNotMatch(screen.text(), /All calm|% quiet|not rated/i);
    await screen.unmount();
  }
});
