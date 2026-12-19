// The calmer-route search ran out of time, and the server went on looking (core/calmer_later.py; the owner,
// 2026-12-19: "Keep looking after showing route"): where it found a calmer route, Go's note says so in one short line
// with one button that takes it; where it found none, the ran-out note stays.
import { test } from "node:test";
import { act } from "react";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { CalmerLater, RouteResponse } from "./lib/api.ts";
import { useCalmerLater } from "./lib/calmerLater.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const RAN_OUT = "The calmer-route search ran out of time, so there may be a calmer route than this one.";

function route(later: string | null = "tok"): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.87], [-77.05, 38.72]] },
    distance_m: 69200,
    duration_s: 15000,
    stress_spans: [{ from_m: 0, to_m: 69200, tier: 1, facility: null }],
    stress_m: { "1": 68000, "3": 1200 },
    facility_m: { none: 69200 },
    attribution: [],
    description: [],
    preset: "trailmaxxing",
    dials: { stress: 100 },
    calm_search: { rate: 0, rounds: 2, excluded: 0, limited: "time", later },
  } as unknown as RouteResponse;
}

function summary(shown: RouteResponse, onCalmer: (() => void) | null, mode: "go" | "plan" = "go", calmerShown = false) {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return (
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.87], [-77.05, 38.72]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="trailmaxxing"
      go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null, onNoviceTransit: noop, noviceTrips: {}, onCalmer, calmerShown }}
      edited={null}
    />
  );
}

function card(shown: RouteResponse, onCalmer: (() => void) | null, mode: "go" | "plan" = "go") {
  return render(summary(shown, onCalmer, mode));
}

const said = () => [...document.querySelectorAll('[role="status"]')].map((el) => el.textContent).join(" | ");

test("go: until a calmer route is found, the ran-out note stays and there is no button", async () => {
  const screen = await card(route(), null);
  assert.ok(screen.text().includes(RAN_OUT), screen.text());
  assert.ok(!screen.text().includes("Calmer route found"));
  assert.equal(screen.all("button", "Use it").length, 0);
});

test("go: a calmer route found takes the ran-out note's place, and Use it takes it", async () => {
  let taken = 0;
  const screen = await card(route(), () => (taken += 1));
  assert.ok(screen.text().includes("Calmer route found."), screen.text());
  assert.ok(!screen.text().includes("ran out of time"), screen.text());
  await click(screen.button("Use it"));
  assert.equal(taken, 1);
});

test("below the top, the crossing search's line shows in Plan and not on Go's sheet", async () => {
  const below = { ...route(), dials: { stress: 40 }, preset: "default" } as RouteResponse;
  const crossing = "The search for a way round busy crossings ran out of time.";
  assert.ok((await card(below, null, "plan")).text().includes(crossing));
  assert.ok(!(await card(below, null, "go")).text().includes(crossing));
});

test("plan: the same line and button", async () => {
  const screen = await card(route(), () => {}, "plan");
  assert.ok(screen.text().includes("Calmer route found."));
  assert.ok(screen.button("Use it"));
});

test("go: a calmer route found is said, and Use it moves the focus to the route and says it is shown", async () => {
  let taken = 0;
  const screen = await card(route(), () => (taken += 1));
  assert.ok(said().includes("Calmer route found."), said());
  await click(screen.button("Use it"));
  assert.equal(taken, 1);
  assert.ok(document.activeElement?.classList.contains("summary"), String(document.activeElement?.className));
  await screen.rerender(summary(route(null), null, "go", true));
  assert.ok(said().includes("Calmer route shown."), said());
  assert.ok(!said().includes("Calmer route found."));
});

type Ask = (token: string) => Promise<CalmerLater>;

const keepGoing = () => {};

function Asker({ answer, active, ask, stop = keepGoing }: { answer: RouteResponse; active: boolean; ask: Ask; stop?: (token: string) => void }) {
  const found = useCalmerLater(answer, active, ask, stop);
  return <p>{found ? `found ${found.distance_m}` : "nothing yet"}</p>;
}

test("the page asks about the look named in the answer, and only while it is active", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  const asked: string[] = [];
  const better = { ...route(null), distance_m: 70100 };
  let answers: CalmerLater[] = [{ state: "looking" }, { state: "found", route: better }];
  const ask = async (token: string) => {
    asked.push(token);
    return answers.shift() ?? { state: "none" };
  };
  const answer = route("abc");
  const idle = await render(<Asker answer={answer} active={false} ask={ask} />);
  await act(async () => t.mock.timers.tick(30_000));
  assert.deepEqual(asked, [], "no asking during a ride");
  await idle.unmount();

  const screen = await render(<Asker answer={answer} active ask={ask} />);
  assert.ok(screen.text().includes("nothing yet"));
  for (let i = 0; i < 2; i++) {
    await act(async () => t.mock.timers.tick(5_000));
  }
  assert.deepEqual(asked, ["abc", "abc"]);
  assert.ok(screen.text().includes("found 70100"), screen.text());

  // An answer with no look named is never asked about.
  answers = [];
  asked.length = 0;
  const none = await render(<Asker answer={route(null)} active ask={ask} />);
  await act(async () => t.mock.timers.tick(30_000));
  assert.ok(none.text().includes("nothing yet"));
  assert.deepEqual(asked, []);
});

test("a look still running when the answer changes is stopped; one that answered is not", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const stopped: string[] = [];
  const stop = (token: string) => stopped.push(token);
  const looking: Ask = async () => ({ state: "looking" });
  const screen = await render(<Asker answer={route("abc")} active ask={looking} stop={stop} />);
  await act(async () => t.mock.timers.tick(5_000));
  await screen.rerender(<Asker answer={route("def")} active ask={looking} stop={stop} />);
  assert.deepEqual(stopped, ["abc"]);

  // Answered none: nothing left running to stop.
  const none: Ask = async () => ({ state: "none" });
  await screen.rerender(<Asker answer={route("ghi")} active ask={none} stop={stop} />);
  assert.deepEqual(stopped, ["abc", "def"]);
  await act(async () => t.mock.timers.tick(5_000));
  await screen.rerender(<Asker answer={route(null)} active ask={none} stop={stop} />);
  assert.deepEqual(stopped, ["abc", "def"]);
});
