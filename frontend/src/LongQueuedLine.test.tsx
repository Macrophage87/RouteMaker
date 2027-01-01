// A long trip waiting its turn under load (Stephen, 2026-12-22: "If you wanted to plan a trip from Florida to Maine,
// you'd be willing to wait a couple minutes"): the route panel says it is busy and that long trips wait their turn,
// not when the next try is, and not an error. Plan says it in its popup of steps (PlanProgress.test.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteSection, type RouteSectionProps, type Status } from "./app/RoutePanel.tsx";
import { waitingSaid } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";

function panel(status: Extract<Status, { kind: "waiting" }>) {
  const noop = () => {};
  const props = {
    stale: false, routeHeadingRef: { current: null }, status, announcement: waitingSaid(status.seconds, status.queued === true),
    slow: false, preset: "default", dials: startDials("default"), points: [[-77.0063, 38.8973], [-76.6158, 39.3074]],
    cancelLong: noop, planButtonRef: { current: null }, confirmLong: noop, errorRef: { current: null }, retry: noop,
    shown: null, answer: null, choice: 0, mode: "go", go: {}, stations: null,
  } as unknown as RouteSectionProps;
  return render(<RouteSection {...props} />);
}

test("a long trip waiting its turn is said as busy, long trips waiting their turn, in Go's route panel", async () => {
  const screen = await panel({ kind: "waiting", seconds: 5, queued: true });
  const said = screen.container.querySelector(".status-shown")?.textContent ?? "";
  assert.equal(said, "Busy; long trips wait their turn.");
  assert.ok(!screen.all("alert").length, "not an error");
});

test("any other wait says when the planner tries again", async () => {
  const screen = await panel({ kind: "waiting", seconds: 5 });
  const said = screen.container.querySelector(".status-shown")?.textContent ?? "";
  assert.equal(said, "The planner is busy; trying again in 5 seconds.");
});
