// The intuitiveness review of v0.30.0 in Plan (Stephen, 2026-11-21): one stress table with each level's share and
// distance, one-line directions with the full sentences a tick away, and Save route signed out keeping the route on
// this device. Rendered and looked at as the rider sees it (testSupport/render.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render, onComputer } from "./testSupport/render.ts";
import { FacilityBreakdown } from "./FacilityBreakdown.tsx";
import { PlanTips } from "./app/Planner.tsx";
import { RouteDescription } from "./RouteDescription.tsx";
import { SaveRoute } from "./SaveRoute.tsx";
import { RouteSummary, StressFigure, type PlanEdited, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse, StressSpan } from "./lib/api.ts";
import { stressSegments } from "./lib/stressBar.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const span = (from_m: number, to_m: number, tier: number): StressSpan => ({ from_m, to_m, tier, facility: null });
const SPANS = [span(0, 3000, 1), span(3000, 4000, 3)];

const LEFT = "0.0 mi (0.0 km), for 1.9 mi (3.0 km): Start on Calm Street, low stress (LTS 1).";
const RIGHT = "1.9 mi (3.0 km), for 0.6 mi (1.0 km): Right onto Busy Avenue at a signal (Higher stress junction), moderate stress (LTS 3).";

function route(): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
    distance_m: 4000,
    duration_s: 900,
    stress_spans: SPANS,
    stress_m: { "1": 3000, "3": 1000 },
    facility_m: { none: 4000 },
    attribution: [],
    description: [
      { kind: "stretch", from_m: 0, to_m: 3000, street: "Calm Street", tier: 1, turn: null, text: LEFT },
      {
        kind: "stretch",
        from_m: 3000,
        to_m: 4000,
        street: "Busy Avenue",
        tier: 3,
        turn: { movement: "right", onto: "Busy Avenue", control: "signal", severity: "orange" },
        text: RIGHT,
      },
    ],
  } as unknown as RouteResponse;
}

test("Plan's stress bar has no LTS percentages line under it; the fold's one table has each level's share and distance", async () => {
  const bar = await render(<StressFigure segments={stressSegments(route().stress_m ?? {})} />);
  assert.doesNotMatch(bar.text(), /LTS 1: 75%/, "the bar's text line is gone");
  await bar.unmount();
  const table = await render(<FacilityBreakdown route={route()} part="figures" />);
  assert.match(table.text(), /75% · 1\.9 mi/);
  assert.match(table.text(), /25% · 0\.6 mi/);
});

test("Directions: one line a step, its turn, street and length, busy levels in words; Full detail gives the sentences", async () => {
  try {
    localStorage.clear();
  } catch {
    // no storage: the default view
  }
  await render(<RouteDescription route={route()} fold />);
  (document.querySelector("details.route-description") as HTMLDetailsElement).open = true;
  const steps = [...document.querySelectorAll(".description-list > li")].map((li) => li.textContent?.trim());
  assert.deepEqual(steps, ["Calm Street · 1.9 mi", "Right onto Busy Avenue · 0.6 mi · LTS 3, busy junction"]);
  await click(document.querySelector(".description-view input")!);
  const full = [...document.querySelectorAll(".description-list > li")].map((li) => li.textContent?.trim());
  assert.deepEqual(full, [LEFT, RIGHT]);
});

test("Signed out, Save route keeps the route on this device and offers Sign in to sync; no sign-in wall", async () => {
  let kept = 0;
  const screen = await render(
    <SaveRoute
      label="Save route"
      bar
      defaultName={() => "A to B"}
      onSave={null}
      signIn={() => {}}
      keepHere={async () => {
        kept++;
        return { said: "Kept for offline: A to B, with its map.", kept: true };
      }}
    />,
  );
  await click(screen.button("Save route"));
  await new Promise((done) => setTimeout(done, 0));
  assert.equal(kept, 1);
  assert.match(screen.text(), /Kept for offline: A to B/);
  assert.ok(screen.get("link", "Sign in to sync").querySelector("svg.discord-logo"), "a button with Discord's mark");
  assert.equal(document.querySelector(".save-route-form"), null, "no form of sign-in and GPX buttons");
});

test("A keep that fails says so, with no Sign in to sync on it", async () => {
  const screen = await render(
    <SaveRoute label="Save route" bar defaultName={() => "A to B"} onSave={null} signIn={() => {}} keepHere={async () => ({ said: "The route could not be kept.", kept: false })} />,
  );
  await click(screen.button("Save route"));
  await new Promise((done) => setTimeout(done, 0));
  assert.match(screen.text(), /could not be kept/);
  assert.equal(screen.all("link", "Sign in to sync").length, 0);
});

function card(edited: PlanEdited | null, over: Partial<RouteResponse> = {}, mode: "plan" | "go" = "plan") {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown: route(), routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop, 
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={{ ...route(), ...over }} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.9], [-77.0, 38.9]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="default" go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      edited={edited}
    />,
  );
}

test("Plan's route card after an edit: Update route kept for while the map bar is away, the figures marked as before the change", async () => {
  let updated = 0;
  const screen = await card({ label: "Update route", onUpdate: () => updated++, busy: false, why: null });
  assert.equal(screen.all("button", /^Start/).length, 0, "no Start for a route that no longer matches the plan");
  assert.equal(screen.all("button", "Download GPX").length, 0);
  assert.match(screen.text(), /Figures from before your change/);
  await click(screen.button("Update route"));
  assert.equal(updated, 1);
  await screen.unmount();
  const routing = await card({ label: "Routing…", onUpdate: null, busy: true, why: null });
  assert.equal(routing.button("Routing…").getAttribute("aria-disabled"), "true", "kept while routing, so the focus stays");
  await routing.unmount();
  const fresh = await card(null);
  assert.ok(fresh.all("button", /^Start/).length > 0, "Start is back once the route is current");
});

test("Plan's 'quiet' share is never 100% with a busy road on the route, however short", async () => {
  const nearly = { stress_m: { "1": 20_000, "3": 30 } };
  const plan = await card(null, nearly);
  assert.match(plan.text(), /99% quiet/);
  assert.doesNotMatch(plan.text(), /100%\s?quiet/);
  await plan.unmount();
  const calm = await card(null, { stress_m: { "1": 20_000 } });
  assert.match(calm.text(), /100% quiet/);
  await calm.unmount();
});

test("In Plan amber is for something to act on: a mild detour is a plain line, a long one stays a notice; a loop repeating 0% says nothing", async () => {
  const line = (key: string) => document.querySelector(`.${key}`);
  const detour = (level: string, ratio: number) => ({ basis: "direct_route", level, ratio, reference_m: 3000, extra_m: 1000, avoided_m: 500 });
  const loop = (overlap_pct: number) => ({ overlap_pct, shared_m: 50, same_way: false, fallback: false });
  const mild = await card(null, { detour: detour("note", 1.3), loop: loop(0.3) } as unknown as Partial<RouteResponse>);
  assert.equal(line("detour")?.closest(".notice"), null);
  assert.match(mild.text(), /1\.3× as far/);
  assert.doesNotMatch(mild.text(), /repeats the way out/);
  await mild.unmount();
  const long = await card(null, { detour: detour("strong", 2.3), loop: loop(12) } as unknown as Partial<RouteResponse>);
  assert.ok(line("detour")?.closest(".notice"));
  assert.match(long.text(), /12% of the way back/);
  await long.unmount();
  const go = await card(null, { detour: detour("note", 1.3), loop: loop(0.3) } as unknown as Partial<RouteResponse>, "go");
  assert.ok(line("detour")?.closest(".notice"), "Go's as it was");
  assert.match(go.text(), /0% of the way back/);
  await go.unmount();
});

test("Plan's card says the route in Go's plain words under the stress bar", async () => {
  const line = () => document.querySelector(".stress-plain")?.textContent?.trim();
  const plan = await card(null);
  const said = line();
  assert.match(said ?? "", /busy road/i);
  await plan.unmount();
  const go = await card(null, {}, "go");
  assert.equal(line(), said, "the same words");
  await go.unmount();
});

test("Start, GPX and Share are one row under the route's figures, after the stress figure (UI-CLEANUP, the owner's choice 8)", async () => {
  const screen = await card(null);
  const row = document.querySelector(".route-actions-row")!;
  const figure = document.querySelector(".stress-bar")!;
  assert.ok(row && figure, "the row and the stress figure are shown");
  assert.ok(figure.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING, "the row comes after the figure");
  const buttons = [...row.querySelectorAll("button")].map((b) => b.getAttribute("aria-label") ?? b.textContent?.trim());
  assert.ok(buttons[0]?.startsWith("Start"), String(buttons));
  assert.equal(buttons[1], "Download GPX");
  await screen.unmount();
});

test("Plan's tips, for the map's Help: the how-to for the plan as it is, the accessibility mode's switch and the keyboard shortcuts", async (t) => {
  onComputer();
  t.after(() => onComputer(false));
  let toggled = 0;
  let keys = 0;
  const tips = (points: number) => <PlanTips points={points} loopVias={false} accessMode={false} coverageShown toggleAccessMode={() => toggled++} announce={() => {}} onKeys={() => keys++} />;
  const planned = await render(tips(2));
  const fold = planned.container.querySelector("details")!;
  assert.equal(fold.open, false, "closed until asked for");
  assert.equal(fold.querySelector("summary")!.textContent, "Tips");
  assert.match(fold.textContent!, /Drag a marker to move it/);
  assert.doesNotMatch(fold.textContent!, /Bike routes from Virginia and West Virginia to Maine/, "what it covers is for an empty plan");
  assert.equal(fold.querySelector("button.access-toggle, .plan-keys-open"), null, "the buttons need no extra tap");
  await click(planned.button("Accessibility mode"));
  await click(planned.button("Keyboard shortcuts"));
  assert.deepEqual([toggled, keys], [1, 1]);
  await planned.unmount();
  const empty = await render(tips(0));
  assert.match(empty.container.textContent!, /set a start, then an end/);
  assert.match(empty.container.textContent!, /Bike routes from Virginia and West Virginia to Maine/);
  assert.doesNotMatch(empty.container.textContent!, /Make it a loop/);
  await empty.unmount();
});
