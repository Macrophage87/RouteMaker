// Go's options as Start buttons (the owner, 2026-12-14: "When there's multiple routes such as default, have a separate
// button for those, which state the costs and benefits of those, basically a 'Start more direct route' or 'Start
// calmer route'"): under Start ride, one secondary button per option, its gain and cost shown under its name and read as
// its description; a press chooses that route and starts the ride on it. Plan keeps its routes to choose from.
import { test } from "node:test";
import assert from "node:assert/strict";
import { useState } from "react";
import { click, render } from "./testSupport/render.ts";
import { RouteSection, type RouteActionsProps, type RouteSectionProps } from "./app/RoutePanel.tsx";
import { useChooseThenStart } from "./lib/chooseThenStart.ts";
import { candidateRoute } from "./lib/candidates.ts";
import type { RouteResponse } from "./lib/api.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

function route(duration_s: number, distance_m: number, extra: Partial<RouteResponse> = {}): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.03, 38.9], [-77.0, 38.92]] },
    distance_m,
    duration_s,
    climb_m: 10,
    stress_spans: [{ from_m: 0, to_m: distance_m, tier: 1, facility: null }],
    stress_m: { "1": distance_m },
    facility_m: { none: distance_m },
    attribution: [],
    description: [],
    preset: "default",
    ...extra,
  } as unknown as RouteResponse;
}

const DIRECT_LINE = "4 min faster, 0.6 mi (1.0 km) more on busier streets";
const CALMER_LINE = "0.9 mi (1.4 km) less on busy streets, 3 min longer";
const OWN = route(1800, 8000);
const DIRECT = route(1560, 7400, { neighbour: { kind: "direct", stress: 60, line: DIRECT_LINE } });
const CALMER = route(1980, 8600, { neighbour: { kind: "calmer", stress: 100, line: CALMER_LINE } });
const WITH_OPTIONS: RouteResponse = { ...OWN, candidates: [DIRECT, CALMER] };

/** The route section as App passes it, holding the choice as App does: `started` gets the route each Start rode. */
function Section({ mode, answer, started }: { mode: "go" | "plan"; answer: RouteResponse; started: RouteResponse[] }) {
  const [choice, setChoice] = useState(0);
  const shown = candidateRoute(answer, choice) as RouteResponse;
  const startRide = () => started.push(shown);
  const startChoice = useChooseThenStart(setChoice, startRide);
  const noop = () => {};
  const actions: Omit<RouteActionsProps, "shown" | "routedPoints" | "federalRoute"> = {
    routedLoop: false, linkNote: "", shareImage: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  const props = {
    stale: false, routeHeadingRef: { current: null }, status: { kind: "ok" }, announcement: "", slow: false, preset: "default", dials: {},
    points: [[-77.03, 38.9], [-77.0, 38.92]], cancelLong: noop, planButtonRef: { current: null }, confirmLong: noop, errorRef: { current: null }, retry: noop,
    shown, answer, choice, aroundAvoid: false, setAroundAvoid: noop, routedPoints: [], federalRoute: [], narrow: true,
    setJunctionFocus: noop, setScrubPoint: noop, choose: setChoice, startRide, startChoice, broadcastRide: null, startRideRef: { current: null },
    rideSize: undefined, setDials: noop, waterStatus: "off", waterAlong: null, addWaterStop: noop, climbsOn: false, climbsStatus: "loading", climbsAlong: null,
    mode, actions, stations: null, go: { onGroupRideNoTrails: noop, peek: false, full: false, options: null },
    transitControls: { onPick: noop, announce: noop, onMissed: noop, onRideRest: noop }, light: [], arriveMs: null, weather: null, edited: null,
  } as unknown as RouteSectionProps;
  return (
    <>
      <p data-testid="shown">{`Shown: ${shown.duration_s}`}</p>
      <RouteSection {...props} />
    </>
  );
}

test("go: each option is a secondary Start under Start ride, its gain and cost shown and read as its description", async () => {
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={[]} />);
  assert.ok(screen.button("Start ride").classList.contains("start-button"));
  const direct = screen.button("Start more direct route");
  const calmer = screen.button("Start calmer route");
  for (const [button, line] of [[direct, DIRECT_LINE], [calmer, CALMER_LINE]] as const) {
    assert.ok(button.classList.contains("secondary"), "visibly secondary, not a second big Start");
    assert.ok(!button.classList.contains("start-button"));
    assert.ok(button.textContent?.includes(line), "the line is shown in the button");
    assert.equal(document.getElementById(button.getAttribute("aria-describedby") ?? "")?.textContent, line, "and is its description");
  }
  // The options are no longer radios in Go: with none of the router's own routes, no routes to choose from at all.
  assert.equal(screen.all("radio").length, 0);
  assert.equal(screen.all("button", /routes$/).length, 0, "no Routes chip for options that are buttons now");
});

test("go: Start more direct route chooses that route and starts the ride on it in one press", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={started} />);
  await click(screen.button("Start more direct route"));
  assert.equal(started.length, 1);
  assert.equal(started[0].duration_s, DIRECT.duration_s, "the ride is on the More direct route");
  assert.equal(started[0].neighbour?.kind, "direct");
  assert.match(screen.text(), /Shown: 1560/, "and it is the route chosen and shown");
  // Start ride itself rides the route chosen, as before.
  await click(screen.button("Start ride"));
  assert.equal(started[1].duration_s, DIRECT.duration_s);
});

test("go: no option Starts where there are no options", async () => {
  const screen = await render(<Section mode="go" answer={OWN} started={[]} />);
  assert.ok(screen.button("Start ride"));
  assert.equal(screen.all("button", /^Start .* route$/).length, 0);
});

test("go: the router's own routes stay a choice, behind the Routes chip, beside the option Starts", async () => {
  const other = route(1900, 8200);
  const screen = await render(<Section mode="go" answer={{ ...OWN, candidates: [other, DIRECT] }} started={[]} />);
  assert.ok(screen.button("2 routes"));
  assert.ok(screen.button("Start more direct route"));
  // The radios are behind the chip (hidden until it is pressed); More direct is not among them.
  await click(screen.button("2 routes"));
  const radios = screen.all("radio");
  assert.equal(radios.length, 2);
  assert.ok(!radios.some((radio) => /More direct/.test(radio.closest("label")?.textContent ?? "")));
});

test("plan: the options stay in the routes to choose from, with no option Starts", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="plan" answer={WITH_OPTIONS} started={started} />);
  assert.equal(screen.all("button", /^Start .* route$/).length, 0);
  const radios = screen.all("radio");
  assert.equal(radios.length, 3);
  assert.ok(screen.get("radio", /^More direct/));
  await click(screen.get("radio", /^More direct/));
  assert.equal(started.length, 0, "choosing in Plan starts nothing");
});
