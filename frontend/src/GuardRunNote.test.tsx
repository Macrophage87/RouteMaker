// Below the top of the Traffic slider, a plan that kept a busier position's route because the calmer one was not worth
// its miles, and so rides a long unbroken busy road, says so in one short line with the run's length (the r7 panel of
// 2026-12-11, Default 1: Penn Station to Linthicum at low stress, 4.1 mi of unbroken LTS 3 and nothing said).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { CalmSearch, RouteResponse } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

type Guard = NonNullable<CalmSearch["direct_guard"]>;

function route(guard: Guard | null, stress = 80): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-76.62, 39.31], [-76.65, 39.2]] },
    distance_m: 13519,
    duration_s: 3486,
    stress_spans: [{ from_m: 0, to_m: 13519, tier: 1, facility: null }],
    stress_m: { "1": 6634, "3": 6885 },
    facility_m: { none: 13519 },
    attribution: [],
    description: [],
    preset: "default",
    dials: { stress },
    calm_search: { rate: 0, rounds: 0, excluded: 0, limited: null, fitted_at: guard?.kept_at ?? null, direct_guard: guard },
  } as unknown as RouteResponse;
}

function card(mode: "plan" | "go", shown: RouteResponse) {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-76.62, 39.31], [-76.65, 39.2]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="default"
      go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null, onNoviceTransit: noop, noviceTrips: {} }}
      edited={null}
    />,
  );
}

const KEPT_BUSIER: Guard = { kept_at: 20, ratio: 2, routes: [], busy_run_m: 6654, lts4_run_m: 0 };
const LINE = "Busy road for 4.1 mi (6.7 km) without a break. The calmer route was much longer.";

test("plan: a busier route kept by the guard names its long unbroken busy run", async () => {
  const screen = await card("plan", route(KEPT_BUSIER));
  assert.ok(screen.text().includes(LINE), screen.text());
});

test("plan: a quarter mile of unbroken LTS 4 is said too, by its own length", async () => {
  const screen = await card("plan", route({ ...KEPT_BUSIER, kept_at: 35, busy_run_m: 900, lts4_run_m: 806 }, 70));
  assert.ok(screen.text().includes("Busy road for 0.5 mi (0.8 km) without a break."), screen.text());
});

test("plan: nothing is said where the ride type's own route was kept, the runs are short, or the guard did not weigh", async () => {
  for (const guard of [{ ...KEPT_BUSIER, kept_at: null }, { ...KEPT_BUSIER, busy_run_m: 1500 }, null]) {
    const screen = await card("plan", route(guard));
    assert.ok(!screen.text().includes("without a break"), JSON.stringify(guard));
  }
});

test("go: the sheet stays short below the top of the slider", async () => {
  const screen = await card("go", route(KEPT_BUSIER));
  assert.ok(!screen.text().includes("without a break"));
});
