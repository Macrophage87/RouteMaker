/** Walk's answer has no climb: the API sends 0 up, 0 down and no elevation profile (core/api.py `_unrouted_line`). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteProfile, RouteResponse } from "./lib/api.ts";
import { compareRows } from "./lib/compareRoutes.ts";
import { summaryLine } from "./lib/cueSheetPdf.ts";
import { exportDescription } from "./lib/gpxText.ts";
import { replannedSaid } from "./lib/progressive.ts";
import { figuresLine } from "./lib/savedRoutes.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";
import { announceRoute } from "./lib/summary.ts";

const LEVEL: RouteProfile = { interval_m: 30, m: [0, 4000], elevation_m: [5, 5], grade_pct: [0, 0], climbs: [] } as unknown as RouteProfile;

function route(extra: Partial<RouteResponse> = {}): RouteResponse {
  return {
    preset: "default",
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
    distance_m: 4000,
    duration_s: 900,
    climb_m: 0,
    descent_m: 0,
    profile: null,
    stress_spans: [{ from_m: 0, to_m: 4000, tier: 1, facility: null }],
    stress_m: { "1": 4000 },
    facility_m: { none: 4000 },
    attribution: [],
    description: [],
    ...extra,
  } as unknown as RouteResponse;
}
const walk = route();
const ride = route({ climb_m: 16.5, descent_m: 12, duration_s: 600, geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.02, 38.91], [-77.0, 38.9]] } });

function card(mode: "plan" | "go", shown: RouteResponse) {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.9], [-77.0, 38.9]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="default" go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      weather={null}
    />,
  );
}

for (const mode of ["plan", "go"] as const) {
  test(`${mode}: a walk's climb, not known, is left out; a ride's, and a level route's 0 ft, are shown`, async () => {
    const totals = async (shown: RouteResponse) => {
      const screen = await card(mode, shown);
      const words = [...screen.container.querySelectorAll(".totals")].map((e) => e.textContent).join(" ");
      await screen.unmount();
      return words;
    };
    const walked = await totals(walk);
    assert.match(walked, /2\.5 mi/);
    assert.doesNotMatch(walked, /Climb|Descent|\bft\b/);
    assert.match(await totals(ride), /Climb.*54 ft/);
    assert.match(await totals(route({ profile: LEVEL })), /Climb.*0 ft/);
  });
}

test("a change to or from Walk is not called flatter or hillier", () => {
  assert.doesNotMatch(replannedSaid(ride, walk).shown, /flatter|hillier/);
  assert.doesNotMatch(replannedSaid(walk, ride).shown, /flatter|hillier/);
  assert.match(replannedSaid(ride, route({ profile: LEVEL })).shown, /flatter/);
});

test("the announcement, the comparison, a saved row, the GPX and the cue sheet leave a walk's climb out", () => {
  assert.match(announceRoute(walk), /15 minutes moving time\./);
  assert.doesNotMatch(announceRoute(walk), /climb/);
  assert.ok(!compareRows(ride, walk).some((row) => row.label === "Climb"));
  assert.equal(figuresLine({ distance_m: 4000, figures: { climb_m: 0, quiet_pct: null } } as never), "2.5 mi (4.0 km)");
  assert.doesNotMatch(exportDescription(walk), /climb|descent/);
  assert.doesNotMatch(summaryLine(walk), /[Cc]limb/);
});
