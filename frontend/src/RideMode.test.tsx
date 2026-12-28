// Ride mode as the rider sees it, rendered (testSupport/render.ts) on a made-up route with no GPS fix yet.
import { test } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { ROAD_CLOSED_NAME } from "./lib/roadClosed.ts";
import { REPLAN_NO_SIGNAL, REPLAN_OFFLINE, REPLAN_REJOIN, REPLAN_REJOIN_AHEAD } from "./lib/navigate.ts";
import { CORRIDOR_GRAPH_VERSION, GRAPH_DEG } from "./lib/offlineRouter.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { leftRide, type LeftRide } from "./lib/rideResume.ts";
import { RIDE_MORE_NAME, RideMode } from "./RideMode.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { findShell, rideGeoEnv } from "./lib/nativeShell.ts";
import { rideCueLog } from "./lib/cueRecorder.ts";
import { mapLevelFilter, setFacilityShown, setLevelShown, setMtbLevelShown, setShown } from "./stressStyle.js";

const LINE: LonLat[] = Array.from({ length: 50 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);
const ROUTE = {
  geometry: { type: "LineString", coordinates: LINE },
  distance_m: 2150,
  duration_s: 500,
  preset: "default",
  stress_spans: [{ from_m: 0, to_m: 2150, tier: 2, facility: null }],
  description: [],
  steps: [],
} as unknown as RouteResponse;
const noWatch = { isSecureContext: true, geolocation: { watchPosition: () => 1, clearWatch: () => {}, getCurrentPosition: () => {} } };

function ride(over: { onSheetHeight?: (px: number) => void } = {}) {
  return (
    <RideMode
      route={ROUTE}
      points={[LINE[0], LINE[LINE.length - 1]]}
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
      onView={() => {}}
      onEnd={() => {}}
      geoEnv={noWatch as never}
      onSheetHeight={over.onSheetHeight}
    />
  );
}

test("the bottom panel's height reaches the map (onSheetHeight) and the page (--ride-sheet-h), and goes with the ride", async () => {
  const proto = window.HTMLElement.prototype as unknown as { getBoundingClientRect: () => DOMRect };
  const measured = proto.getBoundingClientRect;
  proto.getBoundingClientRect = function (this: HTMLElement) {
    const box = measured.call(this);
    return this.classList.contains("ride-controls") ? ({ ...box.toJSON?.(), top: 580, bottom: 700, height: 120, left: 0, right: 360, width: 360 } as DOMRect) : box;
  };
  try {
    const heights: number[] = [];
    const screen = await render(<div className="app">{ride({ onSheetHeight: (px) => heights.push(px) })}</div>);
    assert.ok(screen.container.querySelector(".ride-controls"), "the bottom panel shows");
    assert.equal(heights[heights.length - 1], 120);
    assert.equal(document.documentElement.style.getPropertyValue("--ride-sheet-h"), "120px");
    await screen.unmount();
    assert.equal(document.documentElement.style.getPropertyValue("--ride-sheet-h"), "");
  } finally {
    proto.getBoundingClientRect = measured;
  }
});

// The turn card at a rated junction (the owner, 2026-11-15: a plain arrow, the card bordered in the move's stress colour).
test("a hard move at a rated junction: the turn card is bordered in its level's colour and says the level; an unrated turn's card is plain", async () => {
  const { ratedDotFill } = await import("./lib/intersectionMarkers.ts");
  const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() };
  const withFix = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const turn = (rated_level?: number) => ({ movement: "left", onto: "Big Road", control: "signal", severity: rated_level ? "red" : null, ...(rated_level ? { rated_level } : {}) });
  const routeWith = (rated_level?: number) =>
    ({
      ...ROUTE,
      description: [
        { kind: "stretch", from_m: 0, to_m: 1000, street: "Side Street", tier: 2, text: "Start on Side Street.", turn: null },
        { kind: "stretch", from_m: 1000, to_m: 2150, street: "Big Road", tier: 2, text: "Left onto Big Road.", turn: turn(rated_level) },
      ],
    }) as unknown as RouteResponse;
  const shown = async (route: RouteResponse) => {
    const screen = await render(<RideMode {...ride().props} route={route} geoEnv={withFix as never} />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    return screen.container.querySelector<HTMLElement>(".cue-next");
  };
  const rated = await shown(routeWith(4));
  assert.ok(rated, "the turn card is shown");
  assert.ok(rated.classList.contains("cue-next-rated"));
  assert.equal(rated.style.getPropertyValue("--cue-rated"), ratedDotFill(4));
  assert.match(rated.textContent ?? "", /LTS 4\./);
  const plain = await shown(routeWith());
  assert.ok(plain, "the turn card is shown");
  assert.ok(!plain.classList.contains("cue-next-rated"));
  assert.doesNotMatch(plain.textContent ?? "", /LTS 4/);
});

// ---- A re-route and the next via point (lib/replanning.ts viaSkipLimitS, NEAR_VIA_M), ridden through RideMode itself:
// the fixes from its position watch, its requests to a fake planner (the v0.31.0 release review).

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` metres along the line (due east from -77.05, 38.9) and `north` metres off it. */
const along = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
const viaStretch = (from: number, to: number) => ({ kind: "stretch", from_m: from, to_m: to, from_mi: from / 1609.344, to_mi: to / 1609.344, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" });
const viaEntry = (m: number, via: number) => ({ ...viaStretch(m, m), kind: "via", via, street: null, text: `Point ${via}.` });
/** A route of `metres` at 5 m/s, due east from `from`, its via point (if any) `viaM` along it. */
function easterly(from: LonLat, metres: number, viaM?: number): RouteResponse {
  return {
    preset: "default",
    variant: "standard",
    geometry: { type: "LineString", coordinates: Array.from({ length: metres / 50 + 1 }, (_, i) => [from[0] + (i * 50) / KX, from[1]]) },
    distance_m: metres,
    duration_s: metres / 5,
    climb_m: 0,
    descent_m: 0,
    stress_m: {},
    attribution: [],
    leg_ends: viaM === undefined ? [metres / 50] : [viaM / 50, metres / 50],
    description: viaM === undefined ? [viaStretch(0, metres)] : [viaStretch(0, metres), viaEntry(viaM, 1)],
    stress_spans: [{ from_m: 0, to_m: metres, tier: 1, facility: null }],
    steps: [],
  } as unknown as RouteResponse;
}

/**
 * The planned ride: 4,000 m due east, a via point at 2,000 m. The fake planner's way through the via point reaches it
 * 420 s (7 minutes) later than the planned route would from the rider's place; its way without it goes straight on.
 */
async function viaRide(over: { noRouteToEnd?: boolean; turnsAtM?: number; offline?: boolean; loop?: boolean; held?: Promise<void>; network?: boolean | object; left?: LeftRide; closures?: object[]; known?: string[]; trails?: boolean; fixed?: boolean } = {}) {
  const points = over.left?.points ?? [along(0), VIA_MARKS.via(along(2000)), along(4000)];
  const planned = over.left?.route ?? { ...easterly(along(0), 4000, 2000), ...(over.offline ? { offline: true, phone_plan: true } : {}) };
  if (over.trails) planned.trail_levels = [{ from_m: 0, to_m: 3000, level: 2 }];
  // Set while the phone has no signal.
  const signal = { lost: false };
  const asked: LonLat[][] = [];
  const bodies: { points: LonLat[]; left_line?: LonLat[]; ahead_only?: boolean; mtb_done?: boolean; blocked?: unknown }[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (over.network && String(url) === "/api/offline/network" && !signal.lost) return new Response(JSON.stringify(over.network === true ? STREETS : over.network), { status: 200 });
    if (over.closures && /closures\/stamp$/.test(String(url))) return new Response(JSON.stringify({ stamp: "s" }), { status: 200 });
    if (over.closures && /closures\/check$/.test(String(url))) return new Response(JSON.stringify({ closures: over.closures }), { status: 200 });
    if (String(url) !== "/api/route") return new Response("{}", { status: 404 });
    const body = JSON.parse(String(init?.body)) as { points: LonLat[]; left_line?: LonLat[] };
    asked.push(body.points);
    bodies.push(body);
    if (signal.lost) throw new TypeError("Failed to fetch");
    if (over.held) await over.held;
    const from = body.points[0];
    // No route from here to the end: only a way back to a point on the line is answered.
    if (over.noRouteToEnd && same(body.points[body.points.length - 1], points[2])) return new Response(JSON.stringify({ detail: "No route found." }), { status: 422 });
    // Through the via point: 200 s to it on the planned line from 1,000 m, 620 s on this one.
    const answer = body.points.length === 3 ? easterly(from, 5100, 3100) : easterly(from, 3000);
    // A busy road's re-route that turns round at the signal ahead (the API's `turns_at_m`).
    if (over.turnsAtM !== undefined) answer.turns_at_m = over.turnsAtM;
    return new Response(JSON.stringify(answer), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const element = ride();
  const screen = await render(<RideMode {...element.props} route={planned} points={points} loop={over.left?.loop ?? over.loop === true} replans={over.left?.replans ?? null} fixed={over.fixed} keepLeft={!!over.network} knownClosures={over.known} geoEnv={geo as never} />);
  // The phone's clock, moved on 3 s a fix, so the fixes' own times (rideWatch.ts fixTime) and the ride's clocks agree.
  const realNow = Date.now;
  let at = realNow();
  Date.now = () => at;
  const fix = async (point: LonLat, heading: number, accuracy = 5) => {
    at += 3_000;
    await act(async () => {
      send?.({ coords: { longitude: point[0], latitude: point[1], accuracy, heading, speed: 5 }, timestamp: at });
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
  };
  const settle = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 60))));
  /** Rides the line east from `fromM` to `toM`, a fix every 15 m. */
  const rideEast = async (fromM: number, toM: number) => {
    for (let m = fromM; m <= toM; m += 15) await fix(along(m), 90);
  };
  /** Leaves the line northward at `m` until off route (OFF_FIXES fixes over OFF_MS) and a re-route is asked for. */
  const goNorth = async (m: number) => {
    for (let n = 15; n <= 240 && !asked.length; n += 15) await fix(along(m, n), 0);
    await settle();
  };
  /** Turns off the line at `m` with no signal, until the rough way back found on the phone is ridden. */
  const roughBack = async (m: number) => {
    signal.lost = true;
    for (let n = 15; n <= 240 && !screen.text().includes(REPLAN_OFFLINE); n += 15) await fix(along(m, n), 0);
    await settle();
    assert.ok(screen.text().includes(REPLAN_OFFLINE), "on the rough way back");
  };
  /** The signal returns; the points of the first plan then asked for. */
  const signalBack = async () => {
    signal.lost = false;
    const before = asked.length;
    await act(async () => void window.dispatchEvent(new Event("online")));
    await settle();
    return asked[before];
  };
  const loseSignal = () => void (signal.lost = true);
  const done = () => {
    globalThis.fetch = realFetch;
    Date.now = realNow;
  };
  return { screen, asked, bodies, fix, rideEast, goNorth, roughBack, signalBack, loseSignal, settle, done, via: points[1] };
}

/** The streets kept with the route: A Street along the planned line, B Street 200 m north, joined every 200 m, all LTS 1. */
const STREETS = (() => {
  const nodes: number[] = [];
  const edges: number[] = [];
  const cols = 27;
  for (const north of [0, 200]) for (let c = 0; c < cols; c += 1) nodes.push(...along(c * 200, north).map((d) => Math.round(d / GRAPH_DEG)));
  for (let c = 0; c < cols; c += 1) {
    if (c + 1 < cols) edges.push(c, c + 1, 200, 2, 0, 0, cols + c, cols + c + 1, 200, 2, 0, 1);
    edges.push(c, cols + c, 200, 2, 0, 2);
  }
  return { v: CORRIDOR_GRAPH_VERSION, nodes, edges, names: ["A Street", "B Street", "Cross Street"], level_factor: [1, 1, 1, 1, 1, 1.5, 5, 8, 20, 30, 40] };
})();

function same(a: LonLat, b: LonLat): boolean {
  return Math.abs(a[0] - b[0]) < 1e-9 && Math.abs(a[1] - b[1]) < 1e-9;
}
/** Metres along the line (due east) of a point on it. */
const eastM = (p: LonLat) => (p[0] + 77.05) * KX;

test("an automatic off-route re-route keeps the via point in its one request, though it takes 7 minutes longer", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1000);
    await r.goNorth(1000);
    assert.equal(r.asked.length, 1, "one request");
    assert.equal(r.asked[0].length, 3, "from here, through the via point, to the end");
    assert.ok(same(r.asked[0][1], r.via));
    assert.match(r.screen.text(), /New route found\./);
    assert.doesNotMatch(r.screen.text(), /Skipping via point/);
  } finally {
    r.done();
  }
});

test("Road closed, 7 minutes longer to the via point: planned again without it, and the note says so", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1000);
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.settle();
    assert.equal(r.asked.length, 2, "asked through the via point, then without it");
    assert.equal(r.asked[0].length, 3);
    assert.equal(r.asked[1].length, 2, "from here to the end");
    assert.match(r.screen.text(), /Skipping via point\./);
  } finally {
    r.done();
  }
});

// The owner, 2026-12-16: "people will make turns due to current conditions, like a right turn at a red light ... It
// shouldn't just try putting back on the route."
test("turned off the route: the re-route asks to keep off the stretch of the line just left, about 250 m from the turn", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1000);
    await r.goNorth(1000);
    const left = r.bodies[0].left_line;
    assert.ok(left && left.length >= 2, "the stretch left is sent");
    assert.ok(left.every((p) => Math.abs(p[1] - 38.9) < 1e-6), "along the planned line");
    const from = eastM(left[0]);
    const to = eastM(left[left.length - 1]);
    assert.ok(from > 900 && from <= 1000, String(from));
    assert.ok(Math.abs(to - from - 270) < 30, String(to - from));
  } finally {
    r.done();
  }
});

test("Road closed's re-route sends no stretch left: turning round is its point", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1000);
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.settle();
    assert.ok(r.bodies.length > 0);
    assert.ok(r.bodies.every((b) => b.left_line === undefined));
  } finally {
    r.done();
  }
});

test("no route to the end after turning off: the way back joins the line past the stretch left, before the via point", async () => {
  const r = await viaRide({ noRouteToEnd: true });
  try {
    await r.rideEast(0, 1000);
    await r.goNorth(1000);
    await r.settle();
    const back = r.bodies.slice(1);
    assert.ok(back.length > 0, "a way back was asked for");
    // Through its target to a point a little further on: the target is the via point's or past the stretch left.
    const target = back[0].points[1];
    assert.ok(eastM(target) >= 1000 - 20 + 270 + 100 - 20, String(eastM(target)));
    assert.ok(eastM(target) <= 2000 + 1, String(eastM(target)));
    assert.ok(back[0].left_line, "the way back keeps off the stretch left too");
    assert.ok(r.screen.text().includes(REPLAN_REJOIN));
  } finally {
    r.done();
  }
});

// A route found on the phone with no signal is ridden only until the planner can be asked again.
test("on a rough route as the signal returns: the server's route is taken, though fixes come on the line before it", async () => {
  let answer = () => {};
  const r = await viaRide({ offline: true, held: new Promise((resolve) => (answer = resolve)) });
  try {
    await r.rideEast(0, 600);
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.rideEast(615, 660);
    answer();
    await r.settle();
    assert.match(r.screen.text(), /New route found\./);
    // Now on the server's route: the next return of the signal asks for nothing.
    const asked = r.asked.length;
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.settle();
    assert.equal(r.asked.length, asked);
  } finally {
    answer();
    r.done();
  }
});

// The re-route asked for off the line is no longer wanted once the rider is back on it, whoever made the route they ride.
for (const offline of [false, true]) {
  test(`back on ${offline ? "a rough" : "the planned"} route before an automatic re-route is answered: the ride goes on as it is`, async () => {
    let answer = () => {};
    const r = await viaRide({ offline, held: new Promise((resolve) => (answer = resolve)) });
    try {
      await r.rideEast(0, 1000);
      await r.goNorth(1000);
      assert.equal(r.asked.length, 1, "asked off the line");
      for (let n = 60; n >= 0; n -= 15) await r.fix(along(1000, n), 180);
      await r.rideEast(1015, 1060);
      answer();
      await r.settle();
      assert.doesNotMatch(r.screen.text(), /New route found|No signal|Finding/);
      assert.match(r.screen.text(), /To the end1\.8 mi/, "the 4 km line still ridden, not the 5.1 km one answered");
    } finally {
      answer();
      r.done();
    }
  });
}

test("on the line, a re-route the rider asked for is still taken", async () => {
  let answer = () => {};
  const r = await viaRide({ held: new Promise((resolve) => (answer = resolve)) });
  try {
    await r.rideEast(0, 1000);
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.rideEast(1015, 1060);
    answer();
    await r.settle();
    assert.match(r.screen.text(), /New route found\./);
  } finally {
    answer();
    r.done();
  }
});

for (const off of [false, true]) {
  test(`on a loop planned on the phone, the signal back ${off ? "as the rider turns off it" : "on the line"}: the server plans the whole way, not only back to the phone's line`, async () => {
    const r = await viaRide({ offline: true, loop: true });
    try {
      await r.rideEast(0, 600);
      if (off) await r.goNorth(600);
      else {
        await act(async () => void window.dispatchEvent(new Event("online")));
        await r.settle();
      }
      assert.equal(r.asked.length, 1);
      assert.ok(same(r.asked[0][r.asked[0].length - 1], along(0)), "to the loop's end");
      assert.match(r.screen.text(), /New route found\./);
    } finally {
      r.done();
    }
  });
}

// The way back keeps a loop as planned (lib/rejoin.ts rejoinsFirst); only a loop still as the phone planned it is planned whole.
const rejoined = (r: { screen: { text: () => string } }, asked: LonLat[] | undefined) => {
  assert.ok(asked, "asked again");
  assert.ok(!same(asked[asked.length - 1], along(0)), "back to the line, not to the loop's end");
  assert.ok(r.screen.text().includes(REPLAN_REJOIN_AHEAD));
};

test("a loop the server planned, on a rough way back as the signal returns: it is rejoined, also once resumed after a reload", async () => {
  let left: LeftRide | null = null;
  const r = await viaRide({ loop: true, network: true });
  try {
    await r.rideEast(0, 1000);
    await r.roughBack(1000);
    left = leftRide(VIA_MARKS, Date.now());
    rejoined(r, await r.signalBack());
  } finally {
    r.done();
    await r.screen.unmount();
  }
  assert.ok(left?.route.offline, "kept on the rough way back");
  const again = await viaRide({ left, network: true });
  try {
    for (let i = 0; i < 3; i += 1) await again.fix(left.route.geometry.coordinates[0] as LonLat, 0);
    rejoined(again, await again.signalBack());
  } finally {
    again.done();
  }
});

test("a loop planned on the phone, on a rough way back as the signal returns: the server plans the whole of it", async () => {
  const r = await viaRide({ offline: true, loop: true, network: true });
  try {
    await r.rideEast(0, 1000);
    await r.roughBack(1000);
    const asked = await r.signalBack();
    assert.ok(asked && same(asked[asked.length - 1], along(0)), "to the loop's end");
    assert.match(r.screen.text(), /New route found\./);
  } finally {
    r.done();
  }
});

test("a loop planned on the phone and since planned by the server, on a rough way back as the signal returns: it is rejoined", async () => {
  const r = await viaRide({ offline: true, loop: true, network: true });
  try {
    await r.rideEast(0, 600);
    const whole = await r.signalBack();
    assert.ok(whole && same(whole[whole.length - 1], along(0)), "planned whole by the server first");
    await r.rideEast(615, 1000);
    await r.roughBack(1000);
    rejoined(r, await r.signalBack());
  } finally {
    r.done();
  }
});

// The fallback map kept on the phone (lib/regionPack.ts), beside the network fetched with the route: whichever the
// phone has finds the way back, and the kept map, the larger to hold, is read only once it is needed.
const { level_factor: LEVEL_FACTOR, ...PACK } = { ...STREETS, shapes: Array.from({ length: STREETS.edges.length / 6 }, () => 0) };
const packText = (edges = PACK.edges) => JSON.stringify({ v: PACK.v, nodes: PACK.nodes, edges, shapes: PACK.shapes, names: PACK.names });
/** Keeps `text` as the phone's one kept map while `ride` runs, `reads.count` the times it is read from the database. */
async function withPack(text: string | null, ride: (reads: { count: number }) => Promise<void>) {
  const reads = { count: 0 };
  const later = (request: { result?: unknown; onsuccess?: () => void }) => (setImmediate(() => request.onsuccess?.()), request);
  const store = { get: () => ((reads.count += 1), later({ result: new Uint8Array(gzipSync(text ?? "")).buffer })) };
  const db = { transaction: () => ({ objectStore: () => store }), close: () => {} };
  const had = Object.getOwnPropertyDescriptor(globalThis, "indexedDB");
  Object.defineProperty(globalThis, "indexedDB", { configurable: true, value: { open: () => later({ result: db }) } });
  if (text) localStorage.setItem("routemaker.regionPacks", JSON.stringify([{ id: "dc-nova", name: "Washington", buildId: "b", bytes: 1, sha256: "s", levelFactor: LEVEL_FACTOR, key: "dc-nova" }]));
  try {
    await ride(reads);
  } finally {
    // The connection is held for the page's life (lib/keptDatabase.ts): lost, so the next test opens its own.
    (db as { onclose?: () => void }).onclose?.();
    localStorage.removeItem("routemaker.regionPacks");
    if (had) Object.defineProperty(globalThis, "indexedDB", had);
    else delete (globalThis as { indexedDB?: unknown }).indexedDB;
  }
}
const elsewhere = { ...STREETS, nodes: STREETS.nodes.map((v, i) => (i % 2 ? v + 100_000 : v)) };
for (const { has, network, pack, early, read, found } of [
  { has: "only the network fetched with the route", network: true, pack: null, early: 0, read: 0, found: true },
  { has: "only the kept map", network: false, pack: packText(), early: 1, read: 1, found: true },
  { has: "only a kept map laid out another way", network: false, pack: JSON.stringify(PACK, null, 1), early: 1, read: 1, found: true },
  { has: "both", network: true, pack: packText(), early: 0, read: 0, found: true },
  { has: "both, the rider off the network fetched", network: elsewhere, pack: packText(), early: 0, read: 1, found: true },
  { has: "neither", network: false, pack: null, early: 0, read: 0, found: false },
]) {
  test(`off the route with no signal, the phone holding ${has}: ${found ? "the way back is found" : "no signal is said"}, the kept map read ${read === 1 ? "once" : "never"}`, () =>
    withPack(pack, async (reads) => {
      const r = await viaRide({ network });
      try {
        await r.rideEast(0, 1000);
        await act(async () => void window.dispatchEvent(new Event("offline")));
        await r.settle();
        assert.equal(reads.count, early, "as the signal goes");
        if (found) await r.roughBack(1000);
        else {
          r.loseSignal();
          await r.goNorth(1000);
          assert.ok(r.screen.text().includes(REPLAN_NO_SIGNAL));
        }
        assert.equal(reads.count, read);
      } finally {
        r.done();
        await r.screen.unmount();
      }
    }));
}

// The phone's own way back as a failsafe (lib/plannerOut.ts; Stephen, 2026-12-28), not only for a signal lost.
for (const { how, answer } of [
  { how: "the routers are down", answer: async () => new Response("{}", { status: 502 }) },
  { how: "a Wi-Fi page answers for the planner", answer: async () => new Response("<html>", { status: 200 }) },
  { how: "the connection stalls", answer: () => new Promise<Response>(() => {}) },
])
  test(`off the route while ${how}: the way back is found on the phone`, async () => {
    const r = await viaRide({ network: true });
    const before = globalThis.fetch;
    try {
      await r.rideEast(0, 1000);
      globalThis.fetch = (async (url: string, init?: RequestInit) => {
        if (String(url) !== "/api/route") return new Response("<html>");
        r.asked.push((JSON.parse(String(init?.body)) as { points: LonLat[] }).points);
        return answer();
      }) as typeof fetch;
      await r.goNorth(1000);
      for (let waited = 0; waited < 8000 && !r.screen.text().includes(REPLAN_OFFLINE); waited += 60) await r.settle();
      assert.ok(r.screen.text().includes(REPLAN_OFFLINE));
    } finally {
      globalThis.fetch = before;
      r.done();
    }
  });

test("Fallback mode shows for as long as the phone's own way back is ridden, and its end is said", async () => {
  const r = await viaRide({ network: true });
  const shown = () => r.screen.container.querySelector(".ride-fallback")?.textContent;
  try {
    await r.rideEast(0, 1000);
    assert.equal(shown(), undefined);
    await r.roughBack(1000);
    assert.equal(shown(), "Fallback mode");
    await r.signalBack();
    assert.equal(shown(), undefined);
    assert.match(r.screen.text(), /Fallback mode is off\. /);
  } finally {
    r.done();
  }
});

test("off the route with the planner busy for a moment: asked again, and its own route is taken", async () => {
  const r = await viaRide({ network: true });
  const planner = globalThis.fetch;
  let refused = 0;
  try {
    await r.rideEast(0, 1000);
    globalThis.fetch = (async (url: string, init?: RequestInit) =>
      String(url) === "/api/route" && !refused++ ? new Response("{}", { status: 503, headers: { "Retry-After": "1" } }) : planner(url, init)) as typeof fetch;
    await r.goNorth(1000);
    for (let waited = 0; waited < 5000 && !/New route found\./.test(r.screen.text()); waited += 60) await r.settle();
    assert.match(r.screen.text(), /New route found\./);
    assert.ok(refused >= 1 && !r.screen.text().includes(REPLAN_OFFLINE));
  } finally {
    globalThis.fetch = planner;
    r.done();
  }
});

test("off the route on a crowded network, with no way back on the phone: the planner's answer is used, however late", async () => {
  const r = await viaRide({ network: elsewhere });
  const planner = globalThis.fetch;
  try {
    await r.rideEast(0, 1000);
    globalThis.fetch = (async (url: string, init?: RequestInit) => {
      if (String(url) !== "/api/route") throw new TypeError("Failed to fetch");
      await new Promise((resolve) => setTimeout(resolve, 6500));
      return planner(url, init);
    }) as typeof fetch;
    await r.goNorth(1000);
    for (let waited = 0; waited < 9000 && !/New route found\./.test(r.screen.text()); waited += 60) await r.settle();
    assert.match(r.screen.text(), /New route found\./);
  } finally {
    globalThis.fetch = planner;
    r.done();
  }
});

/** A Street alone, with nothing beside it. */
const ONE_STREET = { ...STREETS, edges: Array.from({ length: 26 }, (_, c) => [c, c + 1, 200, 2, 0, 0]).flat() };
for (const { has, network } of [
  { has: "a map with no other street", network: ONE_STREET },
  { has: "no map", network: false },
]) {
  test(`Go round with no signal and ${has}: no way round is said, never the way to the line the rider is on, and it is asked again as the signal returns`, async () => {
    const r = await viaRide({ network });
    try {
      await r.rideEast(0, 1000);
      r.loseSignal();
      await click(r.screen.button(ROAD_CLOSED_NAME));
      await r.settle();
      assert.match(r.screen.text(), /No way round found\. No connection: the planned route is still shown\./);
      assert.doesNotMatch(r.screen.text(), /The planned route is [\d.]+ (feet|ft)/);
      assert.ok(await r.signalBack(), "asked again");
      assert.match(r.screen.text(), /New route found\./);
      // Found: nothing more is owed.
      assert.equal(await r.signalBack(), undefined);
    } finally {
      r.done();
    }
  });
}

test("Go round with no signal: the way round found on the phone keeps off the stretch marked closed", async () => {
  const r = await viaRide({ network: true });
  try {
    await r.rideEast(0, 1170);
    r.loseSignal();
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.settle();
    assert.ok(r.screen.text().includes(REPLAN_OFFLINE));
    await r.fix(along(1170), 270);
    assert.match(r.screen.text(), /0.1 mi.*Right onto Cross St/);
  } finally {
    r.done();
  }
});

// Closures on the route when the ride starts (lib/closureWatch.ts): those Start ride showed are known, any other is news.
const CLOSURE = { id: "c1", kind: "closed", road: null, title: "Closed", from_m: 1300, to_m: 1390, end: null, source: "dc", text: "" };

test("a closure Start ride did not show is asked about in the ride, by the street's name, and said once more just before it where not answered", async () => {
  const r = await viaRide({ closures: [CLOSURE], known: ["another"] });
  try {
    await r.settle();
    await r.rideEast(900, 1000);
    assert.match(r.screen.text(), /Road closed ahead · .*A StreetReroute around it/);
    await r.rideEast(1015, 1135);
    assert.doesNotMatch(r.screen.text(), /Reroute around it/);
    assert.doesNotMatch(r.screen.text(), /Road closed ahead/);
    await r.rideEast(1150, 1165);
    assert.match(r.screen.text(), /Road closed ahead, 4[\d]0 ft \(\d+ m\): A Street/);
  } finally {
    r.done();
    await r.screen.unmount();
  }
});

test("a closure Start ride showed is not asked about again", async () => {
  const r = await viaRide({ closures: [CLOSURE], known: ["c1"] });
  try {
    await r.settle();
    await r.rideEast(900, 1165);
    assert.doesNotMatch(r.screen.text(), /Road closed ahead/);
  } finally {
    r.done();
    await r.screen.unmount();
  }
});

test("Reroute around a closure ahead with no signal: the way found on the phone keeps off it, and joins the route past it", async () => {
  const r = await viaRide({ closures: [CLOSURE], known: [], network: true });
  try {
    await r.settle();
    await r.rideEast(1095, 1170);
    await r.settle();
    const ask = r.screen.all("button", "Reroute around it")[0];
    r.loseSignal();
    await click(ask);
    await r.settle();
    assert.ok(r.screen.text().includes(REPLAN_OFFLINE), r.screen.text());
    await r.fix(along(1170), 90);
    // Off A Street at the corner before it.
    assert.match(r.screen.text(), /In 98 ft \(30 m\)Left onto Cross St/);
  } finally {
    r.done();
    await r.screen.unmount();
  }
});

test("Go round with no signal, the closed stretch ridden past: nothing is asked as the signal returns", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1000);
    r.loseSignal();
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.settle();
    await r.rideEast(1015, 1210);
    assert.equal(await r.signalBack(), undefined);
  } finally {
    r.done();
  }
});

for (const back of [false, true]) {
  test(`Go round pressed off the line with no signal, ${back ? "then back on it: nothing is asked" : "still off it: asked again"} as the signal returns`, async () => {
    const r = await viaRide();
    try {
      await r.rideEast(0, 1000);
      r.loseSignal();
      for (let n = 15; n <= 150; n += 15) await r.fix(along(1000, n), 0);
      await r.settle();
      await click(r.screen.all("button", ROAD_CLOSED_NAME)[0]);
      await r.settle();
      if (back) {
        for (let n = 135; n >= 0; n -= 15) await r.fix(along(1000, n), 180);
        await r.rideEast(1015, 1300);
      }
      assert.equal(!!(await r.signalBack()), !back);
    } finally {
      r.done();
    }
  });
}

test("on a rough route as the signal returns, no route from the server: the ride goes on as it is, nothing said", async () => {
  const r = await viaRide({ offline: true, noRouteToEnd: true });
  try {
    await r.rideEast(0, 600);
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.settle();
    assert.equal(r.asked.length, 1, "asked once, no way back to the line the rider is on");
    assert.doesNotMatch(r.screen.text(), /route found|No signal/i);
  } finally {
    r.done();
  }
});

test("arrived on a rough route before the server answers: no new route after the end", async () => {
  let answer = () => {};
  const r = await viaRide({ offline: true, held: new Promise((resolve) => (answer = resolve)) });
  try {
    await r.rideEast(0, 3900);
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.rideEast(3915, 4000);
    assert.match(r.screen.text(), /Arrived/);
    answer();
    await r.settle();
    assert.match(r.screen.text(), /Arrived/);
  } finally {
    answer();
    r.done();
  }
});

// The owner, 2026-10-20: "give two reroutes and on the third time assume that the user wants to stay on that path".
test("two re-routes that turn round at a signal, ridden past: the third keeps ahead, and none says Make a U-turn", async () => {
  const r = await viaRide({ turnsAtM: 200 });
  try {
    await r.rideEast(0, 1000);
    // On north, off each new route (it sets off east) until the third re-route is asked for.
    for (let n = 15; n <= 3000 && r.bodies.length < 3; n += 15) {
      await r.fix(along(1000, n), 0);
      if (n % 150 === 0) await r.settle();
      assert.doesNotMatch(r.screen.text(), /Make a U-turn/);
    }
    assert.deepEqual(
      r.bodies.map((b) => b.ahead_only === true),
      [false, false, true],
    );
  } finally {
    r.done();
  }
});

test("within 400 m of the via point, a re-route takes it as reached and leaves it out", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1700);
    await r.goNorth(1700);
    assert.equal(r.asked.length, 1);
    assert.equal(r.asked[0].length, 2, "from here to the end, the via point left out");
  } finally {
    r.done();
  }
});

test("To the end is one short line: the rider's first unit alone, no metric twin (Stephen 2026-11-30: the top panel ran over too many lines)", async () => {
  const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() };
  const withFix = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const screen = await render(<RideMode {...ride().props} geoEnv={withFix as never} />);
  await new Promise((resolve) => setTimeout(resolve, 50));
  const togo = screen.container.querySelector<HTMLElement>(".ride-togo-end dd");
  assert.ok(togo, "To the end shows");
  const shown = togo.querySelector('[aria-hidden="true"]')?.textContent ?? "";
  assert.match(shown, /^\d+(\.\d)? (mi|ft)$/, "one unit on screen");
  // With no named end the row wraps whole; only a name is cut to keep the figures on its line (styles.css .ride-togo-named).
  assert.equal(screen.container.querySelector(".ride-togo-named"), null);
  // A screen reader still hears both.
  assert.match(togo.querySelector(".visually-hidden")?.textContent ?? "", /^\d+(\.\d)? (mi|ft) \(\d+(\.\d)? k?m\)$/);
});

test("far from the line on 30 m fixes for a while: the weak-GPS note and Reroute, never an automatic re-route", async () => {
  const r = await viaRide();
  try {
    await r.rideEast(0, 1000);
    // A phone in a bag: 150 m off the line, every fix 30 m rough (too rough to take as off route).
    await r.fix(along(1000, 150), 0, 30);
    assert.doesNotMatch(r.screen.text(), /GPS is weak/, "not at the first rough fix");
    for (let i = 0; i < 6; i += 1) await r.fix(along(1000, 150), 0, 30);
    await r.settle();
    assert.equal(r.asked.length, 0, "no automatic re-route on rough fixes");
    assert.match(r.screen.text(), /GPS is weak: turn cues paused\./);
    assert.ok(r.screen.button(/Reroute/), "Reroute offered");
    // Then poorer fixes still (80 m) for over half a minute: the note is not said a second time.
    for (let i = 0; i < 12; i += 1) await r.fix(along(1000, 150), 0, 80);
    assert.equal(rideCueLog.lines().filter((l) => l.what === "gps-weak").length, 0, "said once, by the rough-fix rule");
    // A sure fix back on the line: both go.
    await r.fix(along(1015), 90);
    await r.settle();
    assert.doesNotMatch(r.screen.text(), /GPS is weak/);
    assert.equal(r.screen.all("button", /Reroute/).length, 0);
  } finally {
    r.done();
  }
});

// The 2026-12-02 review, Ride R2: a re-plan that hangs and is then voided (Keep going) still lets the re-plan gate go
// at REPLAN_TIMEOUT_MS, so the rider's own Reroute is sent instead of "Still waiting for the last re-plan".
test("a hung re-plan voided by Keep going lets the gate go at its time limit: Reroute then asks again", async () => {
  const { REPLAN_TIMEOUT_MS } = await import("./RideMode.tsx");
  const r = await viaRide();
  const hung: Array<() => void> = [];
  globalThis.fetch = ((url: string, init?: RequestInit) => {
    if (String(url) !== "/api/route") return Promise.resolve(new Response("{}", { status: 404 }));
    r.asked.push((JSON.parse(String(init?.body)) as { points: LonLat[] }).points);
    return new Promise<Response>((resolve) => hung.push(() => resolve(new Response("{}", { status: 404 }))));
  }) as typeof fetch;
  // The no-signal timer, made short: the rest of the ride's clocks as they are.
  const realSet = window.setTimeout;
  window.setTimeout = ((fn: () => void, ms?: number, ...rest: unknown[]) =>
    realSet(fn, ms === REPLAN_TIMEOUT_MS ? 400 : ms, ...rest)) as typeof window.setTimeout;
  try {
    await r.rideEast(0, 1000);
    await r.goNorth(1000);
    assert.equal(r.asked.length, 1, "the automatic re-plan, which never answers");
    await click(r.screen.button(/^Keep going/));
    // Past the (shortened) no-signal time.
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 500))));
    await click(r.screen.button(/^Reroute/));
    await r.settle();
    assert.doesNotMatch(r.screen.text(), /Still waiting for the last re-plan/);
    assert.equal(r.asked.length, 2, "Reroute is sent");
  } finally {
    window.setTimeout = realSet;
    for (const answer of hung) answer();
    await r.settle();
    r.done();
  }
});

test("phone app: a new leg's Ride mode takes over the last leg's location watcher (no second service while locked)", async () => {
  const calls: string[] = [];
  const bridge = {
    isNativePlatform: () => true,
    getPlatform: () => "android",
    isPluginAvailable: (name: string) => name === "BackgroundGeolocation",
    nativePromise: (plugin: string, method: string) => {
      calls.push(`${plugin}.${method}`);
      return Promise.resolve(method === "requestPermissions" ? { location: "granted" } : undefined);
    },
    nativeCallback: (plugin: string, method: string) => {
      calls.push(`${plugin}.${method}`);
      return "cb1";
    },
  };
  // App's one env for the whole ride (App.tsx rideEnv).
  const env = rideGeoEnv(findShell({ Capacitor: bridge }));
  const element = ride();
  const screen = await render(<RideMode key={1} {...element.props} geoEnv={env} />);
  await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 10))));
  assert.deepEqual(calls, ["BackgroundGeolocation.requestPermissions", "BackgroundGeolocation.addWatcher"]);
  // Ride the rest off the train: App's beginRide says a leg follows, and the new leg is a new Ride mode.
  env.geolocation!.keepForNext!();
  await screen.rerender(<RideMode key={2} {...element.props} geoEnv={env} />);
  await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 10))));
  assert.deepEqual(calls, ["BackgroundGeolocation.requestPermissions", "BackgroundGeolocation.addWatcher"], "no removeWatcher, no new addWatcher");
  // End ride: removed.
  await screen.unmount();
  assert.deepEqual(calls.slice(2), ["BackgroundGeolocation.removeWatcher"]);
});

test("a group alert while riding goes to the ride's outputs once, and not again when Ride mode is built afresh", async () => {
  const base = ride();
  const element = { props: { ...base.props, prefs: { ...readRidePrefs(null), output: "screen-reader" as const } } };
  const screen = await render(<RideMode {...element.props} groupAlert={null} />);
  const crash = "Medical emergency or crash, 400 feet ahead, just now.";
  await screen.rerender(<RideMode {...element.props} groupAlert={{ text: crash, n: 1 }} />);
  const regions = () => [...screen.container.querySelectorAll("[aria-live]")].map((r) => r.textContent ?? "").join("|");
  assert.match(regions(), /Medical emergency or crash, 400 feet ahead/);
  await screen.unmount();
  // A new leg's Ride mode, App's last alert still passed down: not said again.
  const again = await render(<RideMode {...element.props} groupAlert={{ text: crash, n: 1 }} />);
  assert.doesNotMatch([...again.container.querySelectorAll("[aria-live]")].map((r) => r.textContent ?? "").join("|"), /Medical emergency/);
});

// The 2026-12-02 review, Ride R6: Ride the rest pressed again while its request hangs is answered, not swallowed.
test("Ride the rest pressed again while the planner has not answered says Still searching.", async () => {
  const { requestRoute } = await import("./lib/api.ts");
  const hung: Array<() => void> = [];
  const asked: string[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = ((url: string) => {
    if (String(url) !== "/api/route") return Promise.resolve(new Response("{}", { status: 404 }));
    asked.push(String(url));
    return new Promise<Response>((resolve) => hung.push(() => resolve(new Response("{}", { status: 404 }))));
  }) as typeof fetch;
  const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 0 }, timestamp: Date.now() };
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const rest = { text: "Ride 5 min to your destination.", alight: LINE[0], alightName: "Station", from: LINE[0], to: LINE[LINE.length - 1], preset: "default" as const, metres: 2150 };
  const trip = { approach: null, finish: null, departure: null, rest };
  const element = ride();
  try {
    const screen = await render(
      <RideMode
        {...element.props}
        prefs={{ ...readRidePrefs(null), output: "neither" }}
        geoEnv={geo as never}
        trip={trip as never}
        onRideRest={(here) => requestRoute([here ?? LINE[0], rest.to], "default").then((r) => (r.ok ? null : r.error.title))}
      />,
    );
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 50))));
    await click(screen.button("Ride the rest"));
    assert.deepEqual(asked, ["/api/route"]);
    assert.doesNotMatch(screen.text(), /Still searching\./);
    await click(screen.button("Ride the rest"));
    assert.match(screen.text(), /Still searching\./);
    assert.deepEqual(asked, ["/api/route"], "not asked twice");
  } finally {
    globalThis.fetch = realFetch;
    for (const answer of hung) answer();
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 20))));
  }
});

// ---- A Rebalance Ride's crowded dock (lib/rebalanceDock.ts), ridden through RideMode itself: the drop-off list asked
// there live, the one chosen ridden to, and a re-plan asked while choosing dropped (it held Reroute: "Still waiting").
test("a Rebalance Ride holds at the crowded dock, lists the drop-offs, and rides to the one chosen; a re-plan asked meanwhile is dropped", async () => {
  const planned = { ...easterly(along(0), 4000), preset: "rebalance" } as RouteResponse;
  const trip = {
    approach: { at: along(0), name: "Crowded Dock", metres: 0, extra: "", first: "", reached: "At Crowded Dock." },
    finish: null,
    departure: null,
    rest: null,
  };
  const roomy = along(400, 0);
  const stations = {
    action: "dropoff",
    availability: "live",
    credit: "",
    stations: [{ station_id: "r", name: "Roomy Dock", lon: roomy[0], lat: roomy[1], percent_full: 20, distance_m: 400, bikes: 2, ebikes: 0, docks: 9 }],
  };
  const asked: LonLat[][] = [];
  const hung: Array<() => void> = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    if (String(url) === "/api/bikeshare/stations") return json(stations);
    if (String(url) !== "/api/route") return new Response("{}", { status: 404 });
    const points = (JSON.parse(String(init?.body)) as { points: LonLat[] }).points;
    asked.push(points);
    // The first (the re-plan asked while choosing) hangs until the end; the ride to the chosen dock and later ones answer.
    if (asked.length > 1) return json({ ...easterly(points[0], 400), preset: "rebalance" });
    return new Promise<Response>((resolve) => hung.push(() => resolve(new Response("{}", { status: 404 }))));
  }) as typeof fetch;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const realNow = Date.now;
  let at = realNow();
  Date.now = () => at;
  const settle = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 60))));
  const ended: Array<{ name: string } | null> = [];
  const onEnd = (_after: unknown, _stats: unknown, docked?: { name: string } | null) => void ended.push(docked ?? null);
  // The no-signal timer, made short (as for the hung re-plan above): the rest of the ride's clocks as they are.
  const { REPLAN_TIMEOUT_MS } = await import("./RideMode.tsx");
  const realSet = window.setTimeout;
  window.setTimeout = ((fn: () => void, ms?: number, ...rest: unknown[]) => realSet(fn, ms === REPLAN_TIMEOUT_MS ? 400 : ms, ...rest)) as typeof window.setTimeout;
  const screen = await render(<RideMode {...ride().props} route={planned} points={[along(0), along(4000)]} preset="rebalance" trip={trip as never} geoEnv={geo as never} onEnd={onEnd as never} />);
  try {
    // At the crowded dock: the ride holds there and asks the drop-off list live.
    at += 3_000;
    await act(async () => void send?.({ coords: { longitude: along(0)[0], latitude: along(0)[1], accuracy: 5, heading: 90, speed: 0 }, timestamp: at }));
    await settle();
    assert.ok(screen.container.querySelector(".ride-dock-choice"), `the drop-off card shows: ${screen.text()}`);
    const choice = screen.button(/^Roomy Dock/);
    assert.match(screen.text(), /open docks/);
    // A re-plan asked while choosing, which never answers.
    await click(screen.button(ROAD_CLOSED_NAME));
    await settle();
    const before = asked.length;
    assert.ok(before >= 1, "the re-plan was asked");
    await click(choice);
    await settle();
    assert.equal(asked.length, before + 1, "the ride to the dock chosen is asked");
    assert.ok(same(asked[before][0], along(0)), "from the crowded dock");
    assert.equal(screen.container.querySelector(".ride-dock-choice"), null, "the card goes");
    assert.equal(document.activeElement?.id, "ride-heading", "the focus back to the ride's heading");
    // The dropped re-plan no longer holds the rider's next ask once the gate lets it go at its time limit (it kept
    // Less traffic and Reroute answering "Still waiting" until some later re-plan finished).
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 500))));
    await click(screen.get("button", RIDE_MORE_NAME));
    await click(screen.button(/^Less traffic/));
    await settle();
    assert.doesNotMatch(screen.text(), /Still waiting for the last re-plan/);
    assert.equal(asked.length, before + 2, "Less traffic asks again");
    // Ridden to the dock: the ride ends there, the dock chosen in its summary.
    for (let m = 15; m <= 400 && !ended.length; m += 15) {
      at += 3_000;
      await act(async () => void send?.({ coords: { longitude: along(m)[0], latitude: along(m)[1], accuracy: 5, heading: 90, speed: 5 }, timestamp: at }));
    }
    await settle();
    assert.equal(ended.length, 1, "the ride ends at the dock");
    assert.equal(ended[0]?.name, "Roomy Dock");
  } finally {
    for (const answer of hung) answer();
    await settle();
    window.setTimeout = realSet;
    globalThis.fetch = realFetch;
    Date.now = realNow;
  }
});

// The snow and ice report (lib/rideWinter.ts; the owner, 2026-12-06: "a snowflake icon in the upper left corner").
test("on a ride started with ice possible, the snowflake opens the levels and one press sends the rider's spot and level", async () => {
  const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() };
  const withFix = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const sent: unknown[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (String(url).includes("/api/winter-reports/near")) return { ok: true, json: async () => ({ level: null }) } as Response;
    if (String(url).endsWith("/api/winter-reports")) {
      sent.push(JSON.parse(String(init?.body)));
      return { ok: true, json: async () => ({ saved: true, cleared: 0 }) } as Response;
    }
    return { ok: false, json: async () => ({}) } as Response;
  }) as typeof fetch;
  try {
    const plain = await render(<RideMode {...ride().props} geoEnv={withFix as never} />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    assert.equal(plain.container.querySelector(".ride-winter-button"), null, "no snowflake on a ride with no ice possible");
    const screen = await render(<RideMode {...ride().props} geoEnv={withFix as never} winter />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    const button = screen.get("button", /Report snow or ice/);
    assert.equal(button.getAttribute("aria-expanded"), "false");
    await click(button);
    assert.equal(button.getAttribute("aria-expanded"), "true");
    await click(screen.get("button", /Snow or ice, needs care/));
    await new Promise((resolve) => setTimeout(resolve, 20));
    // The report carries the page's repeat mark (#1578), checked by its shape.
    assert.equal(sent.length, 1);
    const { token, ...rest } = sent[0] as { token: string; lon: number; lat: number; level: number };
    assert.deepEqual(rest, { lon: Number(LINE[0][0].toFixed(5)), lat: Number(LINE[0][1].toFixed(5)), level: 2 });
    assert.match(token, /^[0-9a-f]{32}$/);
    assert.match(screen.text(), /Reported: Snow or ice, needs care\./);
    assert.equal(button.getAttribute("aria-expanded"), "false");
  } finally {
    globalThis.fetch = realFetch;
  }
});

// A level, surface, bike facility or trail difficulty faded from a map key in Go or Plan (stressStyle.js
// mapLevelFilter) does not carry into the ride, where no key shows it: the ride starts with everything on the map.
test("starting a ride brings back every level, surface, bike facility and trail difficulty faded from a map key", async () => {
  setLevelShown(4, false);
  setShown("surfaces", "gravel", false);
  setFacilityShown("lane", false);
  setMtbLevelShown(3, false);
  assert.deepEqual(mapLevelFilter(), { levels: [4], surfaces: ["gravel"], facilities: ["lane"], mtb: [3] });
  const screen = await render(ride());
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [] });
  await screen.unmount();
});

// End MTB in the top row (Stephen, 2026-12-25: on a row of its own "it takes up too much room").
test("End MTB sits in the top row after Go round while a mountain-bike trail is ahead, and is not there without one", async () => {
  const onTrail = { ...ROUTE, trail_levels: [{ from_m: 0, to_m: 2000, level: 2 }] } as unknown as RouteResponse;
  const base = ride();
  const screen = await render(<RideMode {...base.props} route={onTrail} />);
  const button = screen.button("End MTB: route off mountain-bike trails");
  assert.equal(button.textContent, "End MTB");
  assert.equal(button.previousElementSibling?.getAttribute("aria-label"), ROAD_CLOSED_NAME);
  await screen.unmount();
  const plain = await render(base);
  assert.equal(plain.all("button", /^End MTB/).length, 0);
});

test("End MTB re-plans off the trails and goes; a double tap that lands on Go round closes nothing", async () => {
  const r = await viaRide({ trails: true });
  try {
    await click(r.screen.button(/^End MTB/));
    assert.equal(r.screen.all("button", /^End MTB/).length, 1, "no fix yet: it stays, to press again");
    assert.equal(r.asked.length, 0);
    await r.rideEast(0, 1000);
    r.screen.button(/^End MTB/).focus();
    await click(r.screen.button(/^End MTB/));
    assert.equal(r.screen.all("button", /^End MTB/).length, 0);
    assert.ok(document.activeElement === r.screen.button("Where am I?"), "the focus goes to Where am I?");
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.settle();
    assert.doesNotMatch(r.screen.text(), /Road closed\. Finding/);
    const first = r.bodies.length;
    assert.ok(first > 0);
    assert.ok(r.bodies.every((b) => b.mtb_done === true));
    await r.fix(along(1015), 90);
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.settle();
    assert.ok(r.bodies.length > first, "later, Go round works");
    assert.ok(r.bodies.every((b) => b.mtb_done === true), "and keeps off the trails");
  } finally {
    r.done();
  }
});

test("no End MTB on a fixed route", async () => {
  const r = await viaRide({ trails: true, fixed: true });
  try {
    await r.rideEast(0, 100);
    assert.equal(r.screen.all("button", /^End MTB/).length, 0);
  } finally {
    r.done();
  }
});
