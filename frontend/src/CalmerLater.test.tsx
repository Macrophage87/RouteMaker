// The calmer-route search ran out of time, and the server went on looking (core/calmer_later.py; the owner,
// 2026-12-19: "Keep looking after showing route"): where it found a calmer route, Go's note says so in one short line
// with one button that takes it; where it found none, the ran-out note stays.
import { test } from "node:test";
import { act, useCallback, useState } from "react";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import { requestRoute, type CalmerLater, type RouteResponse } from "./lib/api.ts";
import { routeRegionSaid, typedPlaces, useCalmerLater, useCalmerOffer, type PlacesProof } from "./lib/calmerLater.ts";
import type { LonLat } from "./lib/geo.ts";
import { placeFromSearch, type Place } from "./lib/geocode.ts";
import { locate } from "./lib/geolocation.ts";
import { decodePlan, encodePlan } from "./lib/planHash.ts";
import { ViaMarks } from "./lib/pointKinds.ts";
import { forgetFixes } from "./lib/seenFixes.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const RAN_OUT = "The calmer-route search ran out of time. There may be a calmer route.";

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

function summary(shown: RouteResponse, onCalmer: (() => void) | null, mode: "go" | "plan" = "go", peek = false) {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  return (
    <RouteSummary
      route={shown} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.87], [-77.05, 38.72]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="trailmaxxing"
      go={{ onGroupRideNoTrails: noop, peek, full: false, options: null, onNoviceTransit: noop, noviceTrips: {}, onCalmer }}
      edited={null}
    />
  );
}

function card(shown: RouteResponse, onCalmer: (() => void) | null, mode: "go" | "plan" = "go") {
  return render(summary(shown, onCalmer, mode));
}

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

test("go: the calmer route found is the first note, and at peek it stays above Start, one Use it", async () => {
  // 43 miles for 10 as the crow flies: a detour line, which comes before the search's notes in the code.
  const open = await card(route(), () => {});
  const lines = [...open.container.ownerDocument.querySelectorAll(".note-lines li")].map((li) => li.textContent ?? "");
  assert.ok(lines.length > 1, JSON.stringify(lines));
  assert.ok(lines[0].startsWith("Calmer route found."), JSON.stringify(lines));
  await open.unmount();

  // Short enough to ride from the browser, so the sheet has its Start.
  const shown = { ...route(), distance_m: 9200 } as RouteResponse;
  const peek = await render(summary(shown, () => {}, "go", true));
  assert.ok(peek.text().includes("Calmer route found."), peek.text());
  const useIt = peek.all("button", "Use it");
  assert.equal(useIt.length, 1, "one control");
  const start = peek.container.ownerDocument.querySelector(".start-button");
  assert.ok(start, "Start at peek");
  assert.ok(useIt[0].compareDocumentPosition(start) & Node.DOCUMENT_POSITION_FOLLOWING, "above Start");
  await peek.unmount();
  // None found: nothing at peek.
  assert.equal((await render(summary(shown, null, "go", true))).all("button", "Use it").length, 0);
});

test("below the top, the crossing search's line shows in Plan and not on Go's sheet", async () => {
  const below = { ...route(), dials: { stress: 40 }, preset: "default" } as RouteResponse;
  const crossing = "Ran out of time looking for a way round busy crossings.";
  assert.ok((await card(below, null, "plan")).text().includes(crossing));
  assert.ok(!(await card(below, null, "go")).text().includes(crossing));
});

test("plan: the same line and button", async () => {
  const screen = await card(route(), () => {}, "plan");
  assert.ok(screen.text().includes("Calmer route found."));
  assert.ok(screen.button("Use it"));
});

// The app's wiring (App.tsx): the route region says the held line in place of the route's sentence, and the app's
// own region says what announce says.
function Wired({ answer, found, offered, settled }: { answer: RouteResponse; found: RouteResponse | null; offered: boolean; settled: string }) {
  const [shown, setShown] = useState(answer);
  const [held, setHeld] = useState<{ route: RouteResponse; said: string } | null>(null);
  const [said, setSaid] = useState<string[]>([]);
  const say = useCallback((text: string) => setSaid((all) => [...all, text]), []);
  const onCalmer = useCalmerOffer(shown === answer ? found : null, offered, say, (next, line) => {
    setHeld({ route: next, said: line });
    setShown(next);
  });
  const routeSaid = routeRegionSaid(held, shown, shown === answer ? settled : `${settled} (new route)`);
  return (
    <>
      <p role="log" aria-label="app said">{said.join(" | ")}</p>
      <div role="status" aria-label="route region">{routeSaid}</div>
      {summary(shown, onCalmer)}
    </>
  );
}

const region = (name: string) => document.querySelector(`[aria-label="${name}"]`)?.textContent ?? "";

test("go: a calmer route found is said once; Use it says one line, not the new route, and Start takes the focus", async () => {
  // Short enough to ride from the browser, so the sheet has its Start.
  const answer = { ...route(), distance_m: 9200 };
  const better = { ...route(null), distance_m: 9900 };
  const screen = await render(<Wired answer={answer} found={better} offered settled="Route: 43 miles." />);
  assert.equal(region("app said"), "Calmer route found.");
  // Another option picked and the answer's own route back: not said again.
  await screen.rerender(<Wired answer={answer} found={better} offered={false} settled="Route: 43 miles." />);
  assert.equal(screen.all("button", "Use it").length, 0);
  await screen.rerender(<Wired answer={answer} found={better} offered settled="Route: 43 miles." />);
  assert.equal(region("app said"), "Calmer route found.");

  await click(screen.button("Use it"));
  assert.equal(region("route region"), "Calmer route shown.");
  assert.equal(region("app said"), "Calmer route found.", "nothing more said by the app for the tap");
  // The summary has no live region of its own: the route region's line is the only one for the tap.
  const statuses = [...document.querySelectorAll('[role="status"]')].map((el) => el.textContent ?? "").filter((text) => text.trim());
  assert.deepEqual(statuses, ["Calmer route shown."]);
  assert.equal(screen.all("button", "Use it").length, 0);
  assert.ok(document.activeElement?.classList.contains("start-button"), String(document.activeElement?.className));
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

test("a hidden tab asks nothing; seen again, it asks at once and goes on", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let asked = 0;
  const looking: Ask = async () => ((asked += 1), { state: "looking" });
  let state = "visible";
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  const show = (to: string) => act(async () => ((state = to), void document.dispatchEvent(new Event("visibilitychange"))));
  const tick = () => act(async () => t.mock.timers.tick(5_000));
  try {
    const screen = await render(<Asker answer={route("abc")} active ask={looking} />);
    await tick();
    assert.equal(asked, 1);
    await show("hidden");
    for (let i = 0; i < 4; i++) await tick();
    assert.equal(asked, 1, "nothing asked while hidden");
    await show("visible");
    assert.equal(asked, 2, "asked on return");
    await tick();
    assert.equal(asked, 3);
    await show("hidden");
    await show("visible");
    assert.equal(asked, 3, "a glance away with the next ask still to come adds none");
    await screen.unmount();
  } finally {
    delete (document as { visibilityState?: unknown }).visibilityState;
  }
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

test("a trip this long: while the server looks, the note no longer says the search does not run", async () => {
  // The owner, 2026-12-19: "But longer rides are where people want a calmer search".
  const long = (limited: string, later: string | null) => {
    const shown = route(later);
    return { ...shown, calm_search: { ...shown.calm_search!, limited, later } } as RouteResponse;
  };
  const looking = "The calmer-route search keeps going after the route shows.";
  for (const limited of ["span", "long_ride"]) {
    const text = (await card(long(limited, "tok"), null, "plan")).text();
    assert.ok(text.includes(looking), text);
    assert.ok(!text.includes("No calmer-route search"), text);
    assert.match((await card(long(limited, null), null, "plan")).text(), /No calmer-route search o[nv]/);
    const found = (await card(long(limited, "tok"), () => {}, "plan")).text();
    assert.ok(found.includes("Calmer route found.") && !found.includes("trips this long"), found);
  }
});

// The owner, 2026-12-19, "Longer for typed places": the server may keep a look five minutes only where every point was
// picked this visit from a search or the map and none is the rider's location. What the plan sends says which.
const PICKED_A: Place = { name: "Union Market", label: "Union Market, Washington", lon: -77.0, lat: 38.908, kind: "place" };
const PICKED_B: Place = { name: "Mount Vernon", label: "Mount Vernon, Virginia", lon: -77.086, lat: 38.708, kind: "place" };

async function headerFor(points: LonLat[], marks: ViaMarks, extra: Partial<PlacesProof> = {}): Promise<string | undefined> {
  const typed = typedPlaces(points, { isPicked: marks.isPicked, located: [], home: null, follows: false, ...extra });
  let sent: Record<string, string> | undefined;
  await requestRoute(points, "trailmaxxing", {
    typedPlaces: typed,
    fetchImpl: async (_url, init) => {
      sent = init?.headers as Record<string, string>;
      throw new TypeError("offline");
    },
  });
  return sent?.["X-Calmer-Later"];
}

const pick = (marks: ViaMarks, found: Place) => placeFromSearch(found, (p) => void marks.picked(p))!;

test("a plan opened from a link and planned again is the location's: the look keeps two minutes", async () => {
  forgetFixes();
  const marks = new ViaMarks();
  const opened = decodePlan(encodePlan([[-77.0, 38.908], [-77.086, 38.708]], "trailmaxxing"));
  assert.equal(await headerFor(opened.points, marks), "1");
  // A stop picked from search on it: the link's points are still unproven.
  const next = [opened.points[0], pick(marks, PICKED_B), opened.points[1]];
  assert.equal(await headerFor(next, marks), "1");
});

test("a plan of places picked from search keeps five minutes, through a drag and a change of kind", async () => {
  forgetFixes();
  const marks = new ViaMarks();
  const points = [pick(marks, PICKED_A), pick(marks, PICKED_B)];
  assert.equal(await headerFor(points, marks), "typed");
  const dragged = [marks.moved(points[0], [-77.001, 38.909]), marks.withKind(points[1], "via")];
  assert.equal(await headerFor(dragged, marks), "typed");
  // Near Home, a point from the location, or a file's line followed: two.
  assert.equal(await headerFor(points, marks, { home: [-77.0005, 38.9085] }), "1");
  assert.equal(await headerFor(points, marks, { located: [points[1]] }), "1");
  assert.equal(await headerFor(points, marks, { follows: true }), "1");
});

test("a place picked within 150 m of a location fix seen this visit is the location's", async () => {
  forgetFixes();
  const marks = new ViaMarks();
  const points = [pick(marks, PICKED_A), pick(marks, PICKED_B)];
  const geolocation = {
    getCurrentPosition: (ok: (p: { coords: { latitude: number; longitude: number; accuracy: number }; timestamp: number }) => void) =>
      ok({ coords: { latitude: 38.9088, longitude: -77.0008, accuracy: 10 }, timestamp: Date.now() }),
  };
  const found = await locate({ isSecureContext: true, geolocation });
  assert.ok(found.ok);
  assert.equal(await headerFor(points, marks), "1");
  forgetFixes();
  assert.equal(await headerFor(points, marks), "typed");
});

test("the page keeps asking while the server still looks, past two minutes", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  let asks = 0;
  const better = { ...route(null), distance_m: 70100 };
  const ask = async () => (++asks < 56 ? ({ state: "looking" } as CalmerLater) : ({ state: "found", route: better } as CalmerLater));
  const screen = await render(<Asker answer={route("five")} active ask={ask} />);
  for (let i = 0; i < 56; i++) await act(async () => t.mock.timers.tick(5_000));
  assert.equal(asks, 56);
  assert.ok(screen.text().includes("found 70100"), screen.text());
});
