// The steep round's result is said to the rider (round 8, the r7 panel of 2026-12-11, Cargo 1: Woodley Park to
// Meridian Hill Park ended on 850 ft at 11% and nothing in the route's notes said so).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse, SteepRound } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

function route(steep: SteepRound | null): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.92], [-77.036, 38.92]] },
    distance_m: 3050,
    duration_s: 900,
    preset: "cargo",
    stress_spans: [{ from_m: 0, to_m: 3050, tier: 1, facility: null }],
    stress_m: { "1": 3050 },
    facility_m: { none: 3050 },
    attribution: [],
    description: [],
    steep_round: steep,
  } as unknown as RouteResponse;
}

function card(steep: SteepRound | null, mode: "plan" | "go" = "plan") {
  const noop = () => {};
  const shown = route(steep);
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.92], [-77.036, 38.92]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="cargo" go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      weather={null} weatherLead={null}
    />,
  );
}

const ROUND = { very_steep_m: 258, rounds: 2, taken: false, limited: "no_way_round" };

test("a very steep climb the round could not get round is said with the route, with its grade and length", async () => {
  const screen = await card({ ...ROUND, left: { from_m: 2792, to_m: 3050, direction: "up", grade_pct: 11 } });
  const text = screen.text();
  assert.match(text, /Very steep climb on this route: up to 11% for 0\.2 mi \(0\.3 km\)\. No gentler way was found\. You may need to walk it\./);
});

test("a very steep descent says to take it slowly, not to walk", async () => {
  const screen = await card({ ...ROUND, very_steep_m: 240, left: { from_m: 4110, to_m: 4350, direction: "down", grade_pct: 11 } });
  const text = screen.text();
  assert.match(text, /Very steep descent on this route: up to 11% for 0\.1 mi \(0\.2 km\)\. No gentler way was found\. Take it slowly\./);
  assert.doesNotMatch(text, /walk it/);
});

test("nothing is said where the round took a way round, or did not run", async () => {
  for (const steep of [{ very_steep_m: 0, rounds: 1, taken: true, limited: null, left: null }, null]) {
    const screen = await card(steep);
    assert.doesNotMatch(screen.text(), /No gentler way was found/);
  }
});
