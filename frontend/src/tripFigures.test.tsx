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
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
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

/** The walk, a train and more walks; the route's line is the first walk alone. With no train, a walk the whole way. */
const walkTrip = (train: boolean) =>
  route({
    preset: train ? "walk-transit" : "walk", distance_m: 67, duration_s: 27, climb_m: 0,
    transit: {
      mode: train ? "walk-transit" : "walk", minutes: 41, total_s: 2459, scheduled: train, direct: !train, summary: "About 41 min door to door.", credits: [], notes: [], options: [], comparison: "", riding_quicker: false, day_type: "weekday",
      steps: [
        { mode: "walk", text: "Walk 1 min to Brookland-CUA.", seconds: 27, lines: [], to: "Brookland-CUA", route_line: true, coordinates: [] },
        ...(train ? [{ mode: "metro", system: "Metro", text: "Board the Red Line.", seconds: 780, lines: ["Red Line"], to: "Farragut North", route_line: false, coordinates: LINE }] : []),
      ],
    },
  });

for (const mode of ["go", "plan"] as const) {
  test(`${mode}: a walk to the train does not give its first walk's length and stress as the trip's`, async () => {
    const seen = async (shown: RouteResponse) => {
      const screen = await card(mode, shown);
      const words = [...screen.container.querySelectorAll(".totals")].map((e) => e.textContent).join(" ");
      const bars = screen.container.querySelectorAll(".stress-main").length;
      await screen.unmount();
      return { words, bars };
    };
    const trip = await seen(walkTrip(true));
    assert.match(trip.words, /41 min/);
    assert.doesNotMatch(trip.words, /220 ft|Distance/);
    assert.equal(trip.bars, 0);
    const walked = await seen(walkTrip(false));
    assert.match(walked.words, /Distance.*220 ft/, "a walk the whole way keeps its own");
  });
}

test("a walk step's icon is the walker, not a head and shoulders", async () => {
  const screen = await card("plan", walkTrip(true));
  const icon = screen.container.querySelector(".transit-step.transit-walk svg")!;
  const { ICON_PATHS } = await import("./lib/iconPaths.ts");
  const drawing = (paths: string) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.innerHTML = paths;
    return svg.innerHTML;
  };
  assert.equal(icon.innerHTML, drawing(ICON_PATHS.walk));
  assert.notEqual(icon.innerHTML, drawing(ICON_PATHS.user));
});

test("an option with no ride says so in Start's place, and it and a Mass Ride show no stress bar", async () => {
  const bars = (screen: Awaited<ReturnType<typeof card>>) => screen.container.querySelectorAll(".stress-main").length;
  const plain = await card("go", route({}));
  assert.equal(bars(plain), 1);
  await plain.unmount();
  const trip = walkTrip(true).transit!;
  const none = await card("go", route({ transit: { ...trip, mode: "bikeshare-transit", steps: trip.steps.map((step) => ({ ...step, route_line: false })) } }));
  assert.equal(bars(none), 0);
  assert.equal(none.container.querySelector(".no-bike-line")?.textContent, "No bike on this option.");
  assert.equal(none.container.querySelector(".start-button"), null);
  await none.unmount();
  const mass = await card("go", route({ stress_spans: [{ from_m: 0, to_m: 7435, tier: 2, facility: "none", rpm: 90 }] }));
  assert.equal(bars(mass), 0);
});
