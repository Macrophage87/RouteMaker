// A Novice and Nervous route that still rides a stretch busier than the ride type accepts (Stephen 2026-12-11: "If
// there's no other way, it should be clearly flagged"): one short line with the warnings, in Plan and in Go, naming
// the road and its length; in Plan, why it stays behind a tap (Go stays clean: the line alone); the transit offer
// under it; at Go's peek, counted with the alerts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { NoviceNote, RouteResponse } from "./lib/api.ts";
import { setRidePlaces, setRideSpot } from "./lib/ridePlaces.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const BUSY: NoviceNote = {
  busy_m: 640,
  busiest: { name: "16th Street Northwest", metres: 640, level: 3 },
  over_ceiling: true,
  transit: true,
  walked_m: 0,
  walks: [],
};

function route(novice: NoviceNote | null): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
    distance_m: 4000,
    duration_s: 900,
    stress_spans: [{ from_m: 0, to_m: 4000, tier: 1, facility: null }],
    stress_m: { "1": 3360, "3": 640 },
    facility_m: { none: 4000 },
    attribution: [],
    description: [],
    preset: "novice",
    novice,
  } as unknown as RouteResponse;
}

function card(mode: "plan" | "go", novice: NoviceNote | null, taken: string[] = [], peek = false) {
  const noop = () => {};
  const shown = route(novice);
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return render(
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.9], [-77.0, 38.9]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="novice"
      go={{ onGroupRideNoTrails: noop, peek, full: false, options: null, onNoviceTransit: (id) => void taken.push(id), noviceTrips: { "bike-transit": { kind: "found", minutes: 34 } } }}
      edited={null}
    />,
  );
}

const FLAG = "Busy road ahead: 16th Street Northwest, 0.4 mi (0.6 km).";

for (const mode of ["plan", "go"] as const) {
  test(`${mode}: a busy stretch kept is flagged in one line by its road and length, transit under it`, async () => {
    const taken: string[] = [];
    const screen = await card(mode, BUSY, taken);
    const group = screen.get("group", FLAG);
    const fold = group.querySelector("details");
    if (mode === "plan") {
      // One short line up front; the reason is folded until tapped.
      assert.ok(fold, "the line opens to its detail");
      assert.equal(fold.querySelector("summary")?.textContent, FLAG);
      assert.equal(fold.open, false);
      // Novice has no distance cap (Stephen 2026-12-11, "No cap"): the calmer way is only too long against the
      // rider's own target distance (`over_ceiling`), and the detail says that, never a length cap of the ride type.
      assert.match(fold.textContent ?? "", /A calmer way here is too far past your target distance\./);
      // The transit choices right below say how to skip it; the detail does not say it again.
      assert.doesNotMatch(fold.textContent ?? "", /Transit can skip/);
      assert.doesNotMatch(fold.textContent ?? "", /too long for this ride/);
      await click(fold.querySelector("summary")!);
      assert.equal(fold.open, true);
    } else {
      // Go stays clean: the line alone, no fold to open; the transit choices are its only controls.
      assert.equal(fold, null);
      assert.equal(group.querySelector("p")?.textContent, FLAG);
      assert.doesNotMatch(screen.text(), /too far past your target distance/);
    }
    // The transit offer stays, each way described by the busy stretch it skips.
    const own = screen.button("Own bike + transit");
    const described = document.getElementById(own.getAttribute("aria-describedby") ?? "")?.textContent;
    assert.equal(described, "About 34 min door to door, avoiding 16th Street Northwest (LTS 3) for 0.4 mi (0.6 km).");
    await click(own);
    assert.deepEqual(taken, ["bike-transit"]);
    assert.ok(screen.button("Bikeshare + transit"));
  });

  test(`${mode}: with no calmer way at all the flag says so; a long calm route is not flagged as busy`, async () => {
    const none = await card(mode, { ...BUSY, over_ceiling: false, busiest: { name: null, metres: 640, level: 4 } });
    const line = none.get("group", "Busy road ahead: 0.4 mi (0.6 km).");
    if (mode === "plan") assert.match(line.querySelector("details")?.textContent ?? "", /No calmer way was found here\.$/);
    await none.unmount();
    // A crossing's worth of busy road (under about a block): the long way is the reason, said as such, nothing folded.
    const calm = await card(mode, { ...BUSY, busy_m: 40, busiest: { name: "Georgia Avenue", metres: 40, level: 4 }, over_ceiling: false });
    const group = calm.get("group", "Calm route is long here: transit can shorten it.");
    assert.equal(group.querySelector("details"), null);
    assert.doesNotMatch(calm.text(), /Busy road ahead/);
    assert.ok(calm.button("Own bike + transit"));
    await calm.unmount();
    // Nothing to offer: no line at all.
    const quiet = await card(mode, { ...BUSY, busy_m: 0, busiest: null, over_ceiling: false, transit: false });
    assert.equal(quiet.all("group", /Busy road ahead|Calm route is long/).length, 0);
  });
}

// The R7 panel, Novice 2.4 (Bowie to Jug Bay said "Croom Road, 0.8 mi" on a trip with 4.9 mi of busy road on eight
// roads): the line is one sentence with the whole and how many there are; Plan's fold names each.
const MANY: NoviceNote = {
  ...BUSY,
  busy_m: 7916,
  busiest: { name: "White House Road", metres: 233, level: 4 },
  stretches: [
    { name: "White House Road", metres: 233, level: 4 },
    { name: "Croom Road", metres: 1300, level: 3 },
    { name: null, metres: 154, level: 4 },
  ],
  busy_lts4_m: 387,
};
const MANY_FLAG = "Busy road ahead: 4.9 mi (7.9 km) in 3 stretches.";

test("plan: more than one busy stretch: the line says how many and the whole, the fold names every one", async () => {
  const screen = await card("plan", MANY);
  const fold = screen.get("group", MANY_FLAG).querySelector("details");
  assert.ok(fold);
  assert.equal(fold.querySelector("summary")?.textContent, MANY_FLAG);
  const items = [...fold.querySelectorAll("li")].map((li) => li.textContent);
  assert.deepEqual(items, ["White House Road (LTS 4), 0.1 mi (0.2 km)", "Croom Road (LTS 3), 0.8 mi (1.3 km)", "LTS 4, 510 ft (150 m)"]);
  await screen.unmount();
  // One stretch: the line has said it, so no list and no count.
  const one = await card("plan", BUSY);
  assert.equal(one.get("group", FLAG).querySelector("details")?.querySelectorAll("li").length, 0);
});

test("go: more than one busy stretch: the line alone, one sentence with the whole and how many", async () => {
  const screen = await card("go", MANY);
  const group = screen.get("group", MANY_FLAG);
  assert.equal(group.querySelector("details"), null);
  assert.equal(group.querySelector("p")?.textContent, MANY_FLAG);
  assert.doesNotMatch(group.textContent ?? "", /Croom Road/);
});

test("go, at peek: a busy stretch kept is counted with the alerts; a long calm route is not", async () => {
  const busy = await card("go", BUSY, [], true);
  assert.match(busy.text(), /1 alert/);
  await busy.unmount();
  const calm = await card("go", { ...BUSY, busy_m: 40, busiest: { name: "Georgia Avenue", metres: 40, level: 4 }, over_ceiling: false }, [], true);
  assert.doesNotMatch(calm.text(), /\balerts?\b/);
});

test("with no transit or bikeshare at the start (the owner, 2026-12-23) none is offered: a busy road is still flagged, a long way round says nothing", async () => {
  setRideSpot(() => [-77.05, 38.9]);
  setRidePlaces({ bikeshare: [], rebalance: [], transit: { step: 0.02, rail: {}, bus: {}, walk: {} } });
  try {
    const busy = await card("go", BUSY);
    assert.ok(busy.get("group", FLAG));
    assert.equal(busy.container.querySelector(".novice-trips"), null);
    const long = await card("go", { ...BUSY, busy_m: 0, busiest: null });
    assert.equal(long.container.querySelector(".novice-offer"), null);
  } finally {
    setRidePlaces(null);
    setRideSpot(() => null);
  }
});
