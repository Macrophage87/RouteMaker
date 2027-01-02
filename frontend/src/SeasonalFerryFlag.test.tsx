// A seasonal ferry on the route (reported 2027-01-02: Burlington to South Hero sailed the summer's bike ferry in January
// and nothing said so): one line with the warnings, in Plan and in Go; at Go's peek, one that may not run counts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

type Seasonal = NonNullable<NonNullable<RouteResponse["ferries"]>["seasonal"]>;

function route(seasonal?: Seasonal): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-73.3, 44.57], [-73.31, 44.63]] },
    distance_m: 14_810,
    duration_s: 3000,
    stress_spans: [{ from_m: 0, to_m: 14_810, tier: 1, facility: null }],
    stress_m: { "1": 14_810 },
    facility_m: { none: 14_810 },
    attribution: [],
    description: [],
    preset: "road-bike",
    ferries: { count: 1, distance_m: 300, needed: true, left_out: false, seasonal },
  } as unknown as RouteResponse;
}

function card(mode: "plan" | "go", shown: RouteResponse, peek = false) {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-73.3, 44.57], [-73.31, 44.63]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="road-bike"
      go={{ onGroupRideNoTrails: noop, peek, full: false, options: null }}
      edited={null}
    />,
  );
}

const OFF = "Local Motion Bike Ferry may not be running that day. Check before you go.";
const ON = "Local Motion Bike Ferry is seasonal. Check its dates.";
const boat = (running: boolean | null): Seasonal => [{ name: "Local Motion Bike Ferry", running }];

for (const mode of ["plan", "go"] as const) {
  test(`${mode}: a seasonal ferry is named, out of its season as one that may not be running`, async () => {
    for (const [seasonal, line] of [[boat(false), OFF], [boat(true), ON], [boat(null), ON], [[{ name: null, running: false }], "Ferry may not be running that day."]] as const) {
      const screen = await card(mode, route(seasonal as Seasonal));
      assert.ok(screen.text().includes(line), screen.text());
      await screen.unmount();
    }
    // A ferry all year, and an answer from before this.
    for (const quiet of [route([]), route()]) {
      const screen = await card(mode, quiet);
      assert.doesNotMatch(screen.text(), /seasonal|may not be running/);
      await screen.unmount();
    }
  });
}

test("go, at peek: one that may not be running is counted with the alerts", async () => {
  const off = await card("go", route(boat(false)), true);
  assert.match(off.text(), /1 alert/);
  await off.unmount();
  const on = await card("go", route(boat(true)), true);
  assert.doesNotMatch(on.text(), /\balerts?\b/);
});
