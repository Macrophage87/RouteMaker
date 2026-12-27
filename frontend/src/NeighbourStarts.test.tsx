// Go's More direct and Calmer as Start buttons (the owner, 2026-12-14: "have a separate button for those, which state the costs and
// benefits of those", then "Too many words. Do a "Direct <start icon>" then show - 4 min, + 4 mi busy" and "Let's do
// more direct and calmer to make it clearer"): above Start ride, one solid button per option, its short name and the
// start icon, its signed figures under it and read as its description; a press chooses that route and starts the ride
// on it, and does nothing while a start is under way. Plan keeps its routes to choose from. Since 2026-12-16 ("just show
// the 2 most consequential differences") Go's Starts are the two options that change the most, Less waiting among them,
// shown in the options' own order (the 2026-12-17 review).
import { test } from "node:test";
import assert from "node:assert/strict";
import { useState } from "react";
import { click, nameOf, render } from "./testSupport/render.ts";
import { NeighbourStarts, RouteSection, type RouteActionsProps, type RouteSectionProps } from "./app/RoutePanel.tsx";
import { LANGUAGES, loadLanguage, setLanguageForTest, t } from "./lib/i18n.ts";
import { useChooseThenStart } from "./lib/chooseThenStart.ts";
import { candidateRoute } from "./lib/candidates.ts";
import { startDials } from "./lib/dials.ts";
import { keptNeighbours, rideDials, withNeighbours } from "./lib/neighbours.ts";
import type { NeighbourOption, RouteResponse } from "./lib/api.ts";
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
const CALMER_LINE = "0.6 mi (1.0 km) less on busy streets, 3 min longer";
// The rider's own route has 0.6 mi (966 m) busy; More direct has twice that, Calmer none.
const OWN = route(1800, 8000, { stress_m: { "1": 7034, "3": 966 } });
const DIRECT = route(1560, 7400, { stress_m: { "1": 5468, "3": 1932 }, neighbour: { kind: "direct", stress: 60, line: DIRECT_LINE, start: true } });
const CALMER = route(1980, 8600, { neighbour: { kind: "calmer", stress: 100, line: CALMER_LINE, start: true } });
const WITH_OPTIONS: RouteResponse = { ...OWN, candidates: [DIRECT, CALMER] };
const FEWER = route(1830, 8100, { neighbour: { kind: "fewer_turns", stress: 80, line: "5 fewer turns" } });

/** The route section as App passes it, holding the choice as App does: `started` gets the route each Start rode. */
/**
 * `holds`: each Start is left under way, as a closure check still running or a question it asked leaves it (App's
 * startPending), so a second press comes while the first is pending. `busy`: the ride opening (App's startBusy). `waits`: a new
 * destination still being planned (App's oldRoute).
 */
function Section({ mode, answer, started, holds = false, busy = false, waits = false }: { mode: "go" | "plan"; answer: RouteResponse; started: RouteResponse[]; holds?: boolean; busy?: boolean; waits?: boolean }) {
  const [choice, setChoice] = useState(0);
  const [pending, setPending] = useState(false);
  const shown = candidateRoute(answer, choice) as RouteResponse;
  const startRide = () => {
    started.push(shown);
    if (holds) setPending(true);
  };
  const startChoice = useChooseThenStart(setChoice, startRide, () => pending);
  const noop = () => {};
  const actions: Omit<RouteActionsProps, "shown" | "routedPoints" | "federalRoute"> = {
    routedLoop: false, linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  const props = {
    stale: false, routeHeadingRef: { current: null }, status: { kind: "ok" }, announcement: "", slow: false, preset: "default", dials: {},
    points: [[-77.03, 38.9], [-77.0, 38.92]], cancelLong: noop, planButtonRef: { current: null }, confirmLong: noop, errorRef: { current: null }, retry: noop,
    shown, answer, choice, aroundAvoid: false, setAroundAvoid: noop, routedPoints: [], federalRoute: [], narrow: true,
    setJunctionFocus: noop, setScrubPoint: noop, choose: setChoice, startRide, startChoice, startBusy: busy, startWaits: waits ? "planning" : undefined, broadcastRide: null, startRideRef: { current: null },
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

const MINUS = "\u2212";
const DIRECT_SHORT = `${MINUS}4 min, +0.6 mi busy`;
const CALMER_SHORT = `${MINUS}0.6 mi busy, +3 min`;
// Each Start's name: the name shown on it, then Start ride's own words, where the start icon is (WCAG 2.5.3).
const DIRECT_NAME = "More direct Start ride";
const CALMER_NAME = "Calmer Start ride";

/** What a sighted rider reads on a button: its text, leaving out what is only for a screen reader. */
function seen(el: Element): string {
  const copy = el.cloneNode(true) as Element;
  for (const hidden of copy.querySelectorAll(".visually-hidden, [aria-hidden='true']")) hidden.remove();
  return copy.textContent ?? "";
}

test("go: each option is a solid Start above Start ride: its short name and the start icon, then its signed figures, read as its description", async () => {
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={[]} />);
  const startRide = screen.button("Start ride");
  assert.ok(startRide.classList.contains("start-button"));
  const direct = screen.button(DIRECT_NAME);
  const calmer = screen.button(CALMER_NAME);
  for (const [button, name, figures] of [[direct, "More direct", DIRECT_SHORT], [calmer, "Calmer", CALMER_SHORT]] as const) {
    assert.ok(!button.classList.contains("start-button"), "not a second big blue Start");
    assert.equal(seen(button), `${name}${figures}`, "the short name, then the figures: no trail, no kind of road, no km");
    assert.ok(nameOf(button).startsWith(name), "its name starts with the name shown");
    assert.ok(button.querySelector("svg[aria-hidden='true']"), "the start icon, hidden from a screen reader");
    assert.equal(document.getElementById(button.getAttribute("aria-describedby") ?? "")?.textContent, figures, "the figures are its description");
    // Above Start ride, so Start ride does not move when they come in after the route (the review's B3).
    assert.ok(button.compareDocumentPosition(startRide) & Node.DOCUMENT_POSITION_FOLLOWING, `${name} comes before Start ride`);
  }
  assert.ok(direct.classList.contains("neighbour-start-direct") && calmer.classList.contains("neighbour-start-calmer"), "grey and green");
  assert.doesNotMatch(screen.text(), /Trailmaxxed|heavy-traffic/);
  // The options are no longer radios in Go: with none of the router's own routes, no routes to choose from at all.
  assert.equal(screen.all("radio").length, 0);
  assert.equal(screen.all("button", /routes$/).length, 0, "no Routes chip for options that are buttons now");
});

test("go: More direct's Start chooses that route and starts the ride on it in one press", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={started} />);
  await click(screen.button(DIRECT_NAME));
  assert.equal(started.length, 1);
  assert.equal(started[0].duration_s, DIRECT.duration_s, "the ride is on the More direct route");
  assert.equal(started[0].neighbour?.kind, "direct");
  assert.match(screen.text(), /Shown: 1560/, "and it is the route chosen and shown");
  // Start ride itself rides the route chosen, as before.
  await click(screen.button("Start ride"));
  assert.equal(started[1].duration_s, DIRECT.duration_s);
});

test("go: a second press while the first start is pending changes neither the route nor starts a second ride (B1)", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={started} holds />);
  await click(screen.button(DIRECT_NAME));
  assert.equal(started.length, 1);
  await click(screen.button(CALMER_NAME));
  assert.equal(started.length, 1, "no second ride");
  assert.match(screen.text(), /Shown: 1560/, "the route the first start goes on is still the one chosen");
});

test("go: while the ride opens, a press does nothing, and only the button pressed is marked busy (B2)", async () => {
  const started: RouteResponse[] = [];
  const answer = WITH_OPTIONS;
  const screen = await render(<Section mode="go" answer={answer} started={started} />);
  await click(screen.button(CALMER_NAME));
  assert.equal(started.length, 1);
  await screen.rerender(<Section mode="go" answer={answer} started={started} busy />);
  const calmer = screen.button(CALMER_NAME);
  const direct = screen.button(DIRECT_NAME);
  assert.equal(calmer.getAttribute("aria-busy"), "true", "the one pressed");
  assert.equal(direct.getAttribute("aria-busy"), null, "not the other");
  assert.equal(direct.getAttribute("aria-disabled"), "true");
  assert.equal(screen.button("Start ride").getAttribute("aria-busy"), null, "Start ride is not the one opening the ride");
  await click(direct);
  assert.equal(started.length, 1, "nothing started while busy");
  assert.match(screen.text(), /Shown: 1980/, "and the route chosen is unchanged");
  // The ride opened (or did not): nothing is marked busy any more.
  await screen.rerender(<Section mode="go" answer={answer} started={started} />);
  assert.equal(screen.button(CALMER_NAME).getAttribute("aria-busy"), null);
  assert.equal(screen.button("Start ride").getAttribute("aria-busy"), null);
});

test("go: while a new destination is planned, no Start starts the route on screen, and Start ride's place says so", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={started} waits />);
  for (const name of [DIRECT_NAME, CALMER_NAME, "Planning the route…"]) {
    assert.equal(screen.button(name).getAttribute("aria-disabled"), "true", name);
    await click(screen.button(name));
  }
  assert.equal(started.length, 0);
  assert.match(screen.text(), /Shown: 1800/, "nor is another route chosen");
});

test("go: Start ride on the rider's own route is the one marked busy while the ride opens", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="go" answer={WITH_OPTIONS} started={started} />);
  await click(screen.button("Start ride"));
  await screen.rerender(<Section mode="go" answer={WITH_OPTIONS} started={started} busy />);
  assert.equal(screen.button("Start ride").getAttribute("aria-busy"), "true");
  assert.equal(screen.button(CALMER_NAME).getAttribute("aria-busy"), null);
  assert.equal(screen.button(DIRECT_NAME).getAttribute("aria-busy"), null);
});

test("go: Fewer turns and All paved stay rows of the routes chip, not Starts", async () => {
  // As App passes them in Go (lib/neighbours.ts withNeighbours): the rows first, More direct and Calmer last.
  const screen = await render(<Section mode="go" answer={{ ...OWN, candidates: [FEWER, DIRECT, CALMER] }} started={[]} />);
  assert.deepEqual(screen.all("button", / Start ride$/).map(nameOf), [DIRECT_NAME, CALMER_NAME]);
  await click(screen.button("2 routes"));
  assert.equal(screen.all("radio").length, 2);
  await click(screen.get("radio", /^Fewer turns/));
  assert.match(screen.text(), /Shown: 1830/, "its row chooses it");
});

test("go: with More direct or Calmer the route chosen (a ride on it ended), the routes chip shows that row checked (S1)", async () => {
  const answer = { ...OWN, candidates: [FEWER, DIRECT, CALMER] };
  const screen = await render(<Section mode="go" answer={answer} started={[]} />);
  await click(screen.button(CALMER_NAME));
  assert.match(screen.text(), /Shown: 1980/);
  // The ride ended; Go is back with Calmer still the route on the map.
  await click(screen.button("4 routes"));
  const checked = screen.all("radio").filter((radio) => (radio as HTMLInputElement).checked);
  assert.equal(checked.length, 1, "one route checked, never none");
  assert.match(nameOf(checked[0]), /^Calmer/);
  // Back on the rider's own route, the chip holds its rows alone again.
  await click(screen.get("radio", /^Your setting|^Route 1/));
  assert.match(screen.text(), /Shown: 1800/);
  assert.equal(screen.all("radio").length, 2, "the chip, still open, holds the router's route and Fewer turns");
});

test("every language: each Start's name holds the name shown on it, first (WCAG 2.5.3 Label in Name)", async () => {
  try {
    for (const lang of LANGUAGES) {
      setLanguageForTest(lang);
      await loadLanguage(lang);
      const screen = await render(<NeighbourStarts answer={WITH_OPTIONS} choice={0} onStart={() => {}} busy={false} startLabel={t("Start ride")} />);
      const buttons = screen.all("button");
      assert.equal(buttons.length, 2, lang);
      for (const [button, english] of [[buttons[0], "More direct"], [buttons[1], "Calmer"]] as const) {
        const shown = seen(button.querySelector(".neighbour-start-name")!).trim();
        assert.equal(shown, t(english), `${lang}: the name shown is ${english}'s, in the language`);
        assert.ok(nameOf(button).startsWith(shown), `${lang}: "${nameOf(button)}" starts with "${shown}"`);
        assert.ok(nameOf(button).includes(t("Start ride")), `${lang}: and says it starts the ride`);
      }
      await screen.unmount();
    }
  } finally {
    setLanguageForTest("en");
  }
});

test("go: options that come after the route is shown each start their own route, at that option's setting (S4)", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="go" answer={OWN} started={started} />);
  assert.equal(screen.all("button", / Start ride$/).length, 0);
  await screen.rerender(<Section mode="go" answer={WITH_OPTIONS} started={started} />);
  await click(screen.button(CALMER_NAME));
  assert.equal(started[0].duration_s, CALMER.duration_s, "Calmer's own route");
  assert.match(screen.text(), /Shown: 1980/);
  // A ride's re-routes keep to the route chosen: Calmer's own traffic setting, from the route the ride started on.
  const dials = startDials("default");
  assert.equal(rideDials(dials, started[0]).stress, 100);
  await click(screen.button(DIRECT_NAME));
  assert.equal(started[1].duration_s, DIRECT.duration_s);
  assert.equal(rideDials(dials, started[1]).stress, 60);
});

test("go: no option Starts where there are no options", async () => {
  const screen = await render(<Section mode="go" answer={OWN} started={[]} />);
  assert.ok(screen.button("Start ride"));
  assert.equal(screen.all("button", / Start ride$/).length, 0);
});

test("go: the router's own routes stay a choice, behind the Routes chip, beside the option Starts", async () => {
  const other = route(1900, 8200);
  const screen = await render(<Section mode="go" answer={{ ...OWN, candidates: [other, DIRECT] }} started={[]} />);
  assert.ok(screen.button("2 routes"));
  assert.ok(screen.button(DIRECT_NAME));
  // The radios are behind the chip (hidden until it is pressed); More direct is not among them.
  await click(screen.button("2 routes"));
  const radios = screen.all("radio");
  assert.equal(radios.length, 2);
  assert.ok(!radios.some((radio) => /More direct/.test(radio.closest("label")?.textContent ?? "")));
});

test("plan: the options stay in the routes to choose from, by name, with no option Starts", async () => {
  const started: RouteResponse[] = [];
  const screen = await render(<Section mode="plan" answer={WITH_OPTIONS} started={started} />);
  assert.equal(screen.all("button", / Start ride$/).length, 0);
  const radios = screen.all("radio");
  assert.equal(radios.length, 3);
  assert.ok(screen.get("radio", /^More direct/));
  assert.ok(screen.get("radio", /^Calmer/), "Calmer, not Trailmaxxed");
  await click(screen.get("radio", /^More direct/));
  assert.equal(started.length, 0, "choosing in Plan starts nothing");
});

test("go: of four options the two most consequential are the Starts, in the options' own order; the others are rows of the routes chip", async () => {
  // The rider's own route waits 5 min at junctions and rides 0.6 mi busy, over 16 turns.
  const turns = (n: number) => Array.from({ length: n }, (_, i) => ({ kind: "stretch", from_m: i * 100, to_m: i * 100 + 100, street: `Street ${i}`, tier: 1, facility: "none", turn: { movement: "left" } }));
  const own = route(1800, 8000, { stress_m: { "1": 7034, "3": 966 }, junction_delay_s: 300, description: turns(16) } as Partial<RouteResponse>);
  const like = (extra: Partial<RouteResponse>) => ({ ...own, ...extra }) as RouteResponse;
  const options: NeighbourOption[] = [
    // 4 min of 30 faster, for 0.6 mi more busy riding.
    { kind: "direct", stress: 60, route: like({ duration_s: 1560, distance_m: 7400, stress_m: { "1": 5468, "3": 1932 } }) },
    // All the busy riding off, 3 min longer.
    { kind: "calmer", stress: 100, route: like({ duration_s: 1980, distance_m: 8600, stress_m: { "1": 8600 } }) },
    // 4 of 16 turns fewer.
    { kind: "fewer_turns", stress: 80, route: like({ duration_s: 1830, distance_m: 8100, description: turns(12) as never }) },
    // All 5 min waiting off, 4 min more riding: a minute faster. It ranks first, but shows after Calmer.
    { kind: "less_waiting", stress: 80, route: like({ duration_s: 1740, distance_m: 8200, junction_delay_s: 0 }) },
  ];
  const answer = withNeighbours(own, keptNeighbours(own, options, "default", undefined, 0, true), true)!;
  const screen = await render(<Section mode="go" answer={answer} started={[]} />);
  assert.deepEqual(screen.all("button", / Start ride$/).map(nameOf), [CALMER_NAME, "Less waiting Start ride"]);
  assert.equal(seen(screen.button("Less waiting Start ride")), `Less waiting${MINUS}5 min waiting, ${MINUS}1 min`);
  await click(screen.button("3 routes"));
  assert.ok(screen.get("radio", /^More direct/));
  assert.ok(screen.get("radio", /^Fewer turns/));
  assert.equal(screen.all("radio", /^(Calmer|Less waiting)/).length, 0, "a Start is not a row too");
});
