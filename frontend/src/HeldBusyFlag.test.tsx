// A Trailmaxxing route that still rides a heavy-traffic road it could not get round (the r7 panel, 2026-12-11:
// Columbia to Ellicott City rode 0.28 mi of a 40 mph LTS 4 road and nothing said so): flagged in one short line with
// the warnings, in Plan and in Go, naming the road and its length; at Go's peek, counted with the alerts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { HeldBusyNote, RouteResponse } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const HELD: HeldBusyNote = {
  lts4_m: 405,
  busiest: { name: "Long Gate Parkway", metres: 205, level: 4 },
  limited: "ceiling",
  over_ceiling: true,
  ceiling_m: 23_700,
};

function route(held: HeldBusyNote | null, provisional = false): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-76.85, 39.2], [-76.8, 39.27]] },
    distance_m: 14_810,
    duration_s: 3000,
    stress_spans: [{ from_m: 0, to_m: 14_810, tier: 1, facility: null }],
    stress_m: { "1": 14_405, "4": 405 },
    facility_m: { none: 14_810 },
    attribution: [],
    description: [],
    preset: "trailmaxxing",
    held_busy: held,
    provisional,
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
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-76.85, 39.2], [-76.8, 39.27]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="trailmaxxing"
      go={{ onGroupRideNoTrails: noop, peek, full: false, options: null }}
      edited={null}
    />,
  );
}

const FLAG = "Busy road ahead: Long Gate Parkway, 0.1 mi (0.2 km).";

for (const mode of ["plan", "go"] as const) {
  test(`${mode}: a heavy-traffic road a Trailmaxxing route keeps is flagged in one line by its road and length`, async () => {
    const screen = await card(mode, route(HELD));
    assert.ok(screen.text().includes(FLAG), screen.text());
    await screen.unmount();
    // A road with no name: its length alone.
    const unnamed = await card(mode, route({ ...HELD, busiest: { name: null, metres: 451, level: 4 } }));
    assert.ok(unnamed.text().includes("Busy road ahead: 0.3 mi (0.5 km)."), unnamed.text());
    await unnamed.unmount();
    // Nothing held, and Go's first route (the full plan decides it): no line.
    for (const quiet of [route(null), route(HELD, true)]) {
      const none = await card(mode, quiet);
      assert.doesNotMatch(none.text(), /Busy road ahead/);
      await none.unmount();
    }
  });
}

test("go, at peek: the flag is counted with the alerts", async () => {
  const held = await card("go", route(HELD), true);
  assert.match(held.text(), /1 alert/);
  await held.unmount();
  const none = await card("go", route(null), true);
  assert.doesNotMatch(none.text(), /\balerts?\b/);
});
