/** Gravel and Mountain Goat answered on the standard map say so on the route card (residual C-1, 2026-12-10; the fix review of #1622). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

type Preset = "gravel" | "mountain-goat";

function route(preset: Preset, variant: string): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
    distance_m: 4000,
    duration_s: 900,
    stress_spans: [{ from_m: 0, to_m: 4000, tier: 1, facility: null }],
    stress_m: { "1": 4000 },
    facility_m: { none: 4000 },
    attribution: [],
    preset,
    variant,
  } as unknown as RouteResponse;
}

function card(shown: RouteResponse, preset: Preset) {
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
      onEnding={noop} water={null} climbs={null} actions={actions} mode="plan" preset={preset} go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      edited={null}
    />,
  );
}

for (const preset of ["gravel", "mountain-goat"] as const) {
  test(`${preset} answered on the standard map says the off-road map isn't available`, async () => {
    const screen = await card(route(preset, "standard"), preset);
    assert.match(screen.text(), /off-road map isn't available, so this route keeps to the usual trails/);
  });

  for (const variant of ["offroad", "weekend"]) {
    test(`${preset} answered on the ${variant} map says nothing of the off-road map`, async () => {
      const screen = await card(route(preset, variant), preset);
      assert.doesNotMatch(screen.text(), /off-road map/i);
    });
  }
}
