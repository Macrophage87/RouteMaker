/** The figures at the head of a trip that is more than its ride (Go's sheet, Plan's totals), as the rider sees them. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const LINE = [[-77.05, 38.9], [-77.0, 38.9]] as [number, number][];

function route(extra: object): RouteResponse {
  return {
    preset: "default", geometry: { type: "LineString", coordinates: LINE }, distance_m: 7435, duration_s: 2685, climb_m: 0, descent_m: 0, profile: null,
    stress_spans: [{ from_m: 0, to_m: 7435, tier: 1, facility: null }], stress_m: { "1": 7435 }, facility_m: { none: 7435 }, attribution: [], description: [],
    ...extra,
  } as unknown as RouteResponse;
}

function share(extra: object = {}) {
  const dock = (name: string) => ({ kind: "dock", name, lon: -77, lat: 38.9, availability: "known", bikes_available: 24, docks_available: 19 });
  return route({
    preset: "bikeshare",
    bikeshare: {
      bike: "classic", ending: "dock", start: dock("20th & O St NW"), end: dock("Eastern Market Metro"), ride_m: 7435, ride_s: 2685, walk_m: 297, walk_s: 228, total_s: 2913,
      walk_start: { distance_m: 207, duration_s: 160 }, walk_end: { distance_m: 90, duration_s: 68 },
      availability: "live", endings: [], pricing: [], pricing_note: null, steps: [], summary: "", notes: [], credit: "Capital Bikeshare", later: [], trip_total_s: null, later_note: null, ...extra,
    },
  });
}

const noop = () => {};
function card(mode: "plan" | "go", shown: RouteResponse) {
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={LINE} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset={shown.preset} go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      weather={null}
    />,
  );
}

for (const mode of ["go", "plan"] as const) {
  test(`${mode}: a Bikeshare trip's time is door to door, its walks included, and is named so`, async () => {
    const time = async (shown: RouteResponse) => {
      const screen = await card(mode, shown);
      const words = screen.container.querySelector(".total-time")?.textContent ?? "";
      await screen.unmount();
      return words;
    };
    assert.match(await time(share()), /Door-to-door time.*49 min/);
    assert.match(await time(share({ later: [{ stop: 1, steps: [] }], trip_total_s: 4500 })), /Door-to-door time.*1 h 15 min/, "with stops, every trip's");
    assert.match(await time(share({ later_note: "The trip from stop 1 is planned there." })), /To stop 1, not counting breaks.*49 min/);
    assert.match(await time(route({})), /Moving time.*45 min/, "a plain ride's is as it was");
  });
}
