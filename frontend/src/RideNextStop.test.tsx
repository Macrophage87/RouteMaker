// A ride with stops, as the rider sees it (trip chaining: an alleycat's checkpoints ridden in the rider's own order).
// RideMode rendered, its fixes from its position watch and its requests to a fake planner that routes straight through
// the points it is sent, each intermediate point a stop of the answer.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { RideMode } from "./RideMode.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { haversineM } from "./lib/geo.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import type { RideView } from "./rideStart.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` metres due east of -77.05, 38.9, and `north` metres north of that. */
const along = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];

/** The fake planner's answer: straight lines through `points` at 5 m/s, each point between the ends a stop. */
function through(points: readonly LonLat[]): RouteResponse {
  const coordinates: LonLat[] = [points[0]];
  const legEnds: number[] = [];
  const description: unknown[] = [];
  let m = 0;
  for (let i = 1; i < points.length; i += 1) {
    const [a, b] = [points[i - 1], points[i]];
    const length = haversineM(a, b);
    const steps = Math.max(1, Math.ceil(length / 50));
    for (let k = 1; k <= steps; k += 1) coordinates.push([a[0] + ((b[0] - a[0]) * k) / steps, a[1] + ((b[1] - a[1]) * k) / steps]);
    description.push({ kind: "stretch", from_m: m, to_m: m + length, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" });
    m += length;
    legEnds.push(coordinates.length - 1);
    if (i < points.length - 1) description.push({ kind: "via", via: i, from_m: m, to_m: m, street: null, tier: 1, facility: null, turn: null, text: `Stop ${i}.` });
  }
  return {
    preset: "default",
    variant: "standard",
    geometry: { type: "LineString", coordinates },
    distance_m: m,
    duration_s: m / 5,
    climb_m: 0,
    descent_m: 0,
    stress_m: {},
    attribution: [],
    leg_ends: legEnds,
    description,
    stress_spans: [{ from_m: 0, to_m: m, tier: 1, facility: null }],
    steps: [],
  } as unknown as RouteResponse;
}

const NAMES = new Map<string, string>();
const key = (p: LonLat) => `${p[0].toFixed(7)},${p[1].toFixed(7)}`;
const name = (p: LonLat) => NAMES.get(key(p));

/** A ride through `points`, with what it asked the planner and what it drew. */
async function rideThrough(points: LonLat[], names: Record<number, string> = {}, order?: (stops: LonLat[]) => number[]) {
  NAMES.clear();
  for (const [i, n] of Object.entries(names)) NAMES.set(key(points[Number(i)]), n);
  const routes: LonLat[][] = [];
  const orders: LonLat[][] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as { points: LonLat[] };
    if (String(url) === "/api/stop-order" && order) {
      orders.push(body.points);
      const o = order(body.points);
      return new Response(JSON.stringify({ order: o, changed: o.some((v, i) => v !== i), by: "straight_line", exact: true, before_s: null, after_s: null, before_m: 1, after_m: 1 }), { status: 200 });
    }
    if (String(url) !== "/api/route") return new Response("{}", { status: 404 });
    routes.push(body.points);
    return new Response(JSON.stringify(through(body.points)), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const views: RideView[] = [];
  const screen = await render(
    <RideMode
      route={through(points)}
      points={points}
      loop={false}
      preset="default"
      dials={startDials("default")}
      prefs={readRidePrefs(null)}
      onPrefs={() => {}}
      follow
      onFollow={() => {}}
      headingUp={false}
      onHeadingUp={() => {}}
      textSize="normal"
      onTextSize={() => {}}
      onView={(view) => views.push(view)}
      onEnd={() => {}}
      geoEnv={geo as never}
      stopName={name}
    />,
  );
  const realNow = Date.now;
  let at = realNow();
  Date.now = () => at;
  const fix = async (point: LonLat, heading: number | null, speed = 5) => {
    at += 3_000;
    await act(async () => {
      send?.({ coords: { longitude: point[0], latitude: point[1], accuracy: 5, heading, speed }, timestamp: at });
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
  };
  const settle = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 80))));
  const done = () => {
    globalThis.fetch = realFetch;
    Date.now = realNow;
  };
  return { screen, routes, orders, views, fix, settle, done };
}

/** The "Next:" line's words (its distance follows in the same row). */
const nextOf = (screen: { container: Element }) => screen.container.querySelector(".ride-togo-next dt")?.textContent ?? null;

test("on a route with stops, the next stop is named with its distance, and the map draws its leg over the rest", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000), along(3000)], { 1: "Sculpture Garden", 2: "Botanic Garden" });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    const row = r.screen.container.querySelector(".ride-togo-next");
    assert.ok(row, "one row, in the distances under the cue");
    assert.match(row.textContent ?? "", /Next: Sculpture Garden.*\d+(\.\d+)? (mi|ft)/);
    assert.equal(r.screen.all("button", /Next/).length, 0, "no new control");
    const view = r.views[r.views.length - 1];
    assert.ok(view.legFocus, "a leg in focus");
    assert.ok(Math.abs(view.legFocus.toM - 1000) < 5, "to the next stop");
    assert.ok(view.legFocus.fromM <= 300 && view.legFocus.fromM >= 250, "from the rider");
    // Past the first stop, the second is next.
    for (let m = 315; m <= 1200; m += 15) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
  } finally {
    r.done();
  }
});

test("a stop with no name is its number of the plan's; a ride to one place shows no Next line and no leg in focus", async () => {
  const stops = await rideThrough([along(0), along(1000), along(2000), along(3000)]);
  try {
    for (let m = 0; m <= 150; m += 15) await stops.fix(along(m), 90);
    assert.equal(nextOf(stops.screen), "Next: Stop 1 of 2");
  } finally {
    stops.done();
  }
  const one = await rideThrough([along(0), along(3000)]);
  try {
    for (let m = 0; m <= 150; m += 15) await one.fix(along(m), 90);
    assert.equal(nextOf(one.screen), null);
    assert.ok(one.views.every((view) => !view.legFocus), "drawn as before");
    assert.match(one.screen.text(), /To the end/);
  } finally {
    one.done();
  }
});

// Stops 1 to 3 along the line, 1 km apart, the end at 4 km; the rider goes north round stops 1 and 2 and down to stop 3.
const JUMP = [along(0), along(1000), along(2000), along(3000), along(4000)];
const JUMP_NAMES = { 1: "Sculpture Garden", 2: "Union Market", 3: "Botanic Garden" };
/** Best order puts stop 2 before stop 1 (the start and the end stay). */
const twoFirst = (stops: LonLat[]) => (stops.length === 4 ? [0, 2, 1, 3] : stops.map((_, i) => i));

/** To stop 3 the long way round; then `stay` (stopped 36 s there) or not; then away north until a re-route asks. */
async function jumpToStop3(r: Awaited<ReturnType<typeof rideThrough>>, stay: boolean) {
  for (let m = 0; m <= 150; m += 15) await r.fix(along(m), 90);
  for (let n = 30; n <= 600; n += 30) await r.fix(along(150, n), 0);
  for (let m = 300; m <= 3000; m += 150) await r.fix(along(m, 600), 90);
  for (let n = 540; n >= 60; n -= 60) await r.fix(along(3000, n), 180);
  // By it: riding past at 4 m/s, or stopped over half a minute.
  if (stay) for (let i = 0; i < 12; i += 1) await r.fix(along(3000, 10), null, 0);
  else for (const n of [20, 0, -20]) await r.fix(along(3000, n), 180, 4);
  await r.settle();
  const before = r.routes.length;
  for (let i = 0; i < 24 && r.routes.length === before; i += 1) {
    await r.fix(along(3000, 60 + i * 30), 0);
    await r.settle();
  }
  assert.ok(r.routes.length > before, "a re-route after it");
}

test("lingering at a later stop counts it, the jumped ones stay, and the re-route asks for the quickest order of what is left", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    await jumpToStop3(r, true);
    assert.equal(r.orders.length, 1, "Best order asked once");
    const asked = r.orders[0];
    assert.equal(asked.length, 4, "here, stops 1 and 2, the end");
    assert.deepEqual(asked.slice(1), [JUMP[1], JUMP[2], JUMP[4]]);
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [JUMP[2], JUMP[1], JUMP[4]], "planned in the quickest order, the end last");
    // Placed on the new route where it starts.
    await r.fix(last[0], 270);
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Union Market");
  } finally {
    r.done();
  }
});

test("riding past a later stop without stopping does not count it: the re-route keeps it, in the plan's order", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    await jumpToStop3(r, false);
    assert.equal(r.orders.length, 0, "no new order asked");
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [JUMP[1], JUMP[2], JUMP[3], JUMP[4]]);
  } finally {
    r.done();
  }
});
