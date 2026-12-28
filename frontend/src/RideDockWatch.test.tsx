// A share bike's planned docks watched with live counts (lib/dockWatch.ts; Stephen, 2026-12-12), ridden through Ride
// mode itself: its position watch fed fixes, its requests answered by a fake server, its minute made short.
import { test } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { RideMode } from "./RideMode.tsx";
import type { BikesharePlan, RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import { DOCK_WATCH_MS, type WatchedDock } from "./lib/dockWatch.ts";
import type { LonLat } from "./lib/geo.ts";
import { FALLBACK_MODE } from "./lib/navigate.ts";
import { SLOW_MS } from "./lib/plannerOut.ts";
import { indexedDbStore } from "./lib/regionPack.ts";
import { readRidePrefs, type CueOutput } from "./lib/rideOutput.ts";
import { ROAD_CLOSED_NAME } from "./lib/roadClosed.ts";
import { rideTripOf } from "./lib/rideTrip.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` metres along the line (due east from -77.05, 38.9) and `north` metres off it. */
const along = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
const stretch = (to: number) => ({ kind: "stretch", from_m: 0, to_m: to, from_mi: 0, to_mi: to / 1609.344, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" });

/** A straight line between two points, a vertex every 50 m or so. */
function lineRoute(from: LonLat, to: LonLat, preset: string, extra: Partial<RouteResponse> = {}): RouteResponse {
  const dx = (to[0] - from[0]) * KX;
  const dy = (to[1] - from[1]) * 111_195;
  const metres = Math.max(1, Math.hypot(dx, dy));
  const n = Math.max(1, Math.round(metres / 50));
  return {
    preset,
    variant: "standard",
    geometry: { type: "LineString", coordinates: Array.from({ length: n + 1 }, (_, i) => [from[0] + ((to[0] - from[0]) * i) / n, from[1] + ((to[1] - from[1]) * i) / n]) },
    distance_m: metres,
    duration_s: metres / 5,
    climb_m: 0,
    descent_m: 0,
    stress_m: {},
    attribution: [],
    leg_ends: [n],
    description: [stretch(metres)],
    stress_spans: [{ from_m: 0, to_m: metres, tier: 1, facility: null }],
    steps: [],
    ...extra,
  } as unknown as RouteResponse;
}

const PICKUP: WatchedDock = { at: along(0), name: "4th & E St NW" };
const DROPOFF: WatchedDock = { at: along(2000), name: "Union Station" };
const ROOM: WatchedDock = { at: along(1300, 100), name: "3rd & H St NE" };
/** Room too, right by the rider as the drop-off is found full, and far from it. */
const BY_RIDER: WatchedDock = { at: along(850, 40), name: "5th & E St NW" };
const FINISH = along(2000, -300);
const dockStop = (d: WatchedDock, docks: number) => ({ kind: "dock", name: d.name, lon: d.at[0], lat: d.at[1], availability: "known", bikes_available: 5, docks_available: docks });

/** A Bikeshare plan along the line: with `walkIn`, a walk to the pick-up dock first; always a walk on from the drop-off. */
function shareRoute(walkIn: boolean): RouteResponse {
  const plan = {
    bike: "classic",
    ending: "dock",
    start: dockStop(PICKUP, 3),
    end: dockStop(DROPOFF, 4),
    walk_start: walkIn ? { geometry: { type: "LineString", coordinates: [along(0, -300), along(0)] }, distance_m: 300, duration_s: 240, to: PICKUP.name } : null,
    walk_end: { geometry: { type: "LineString", coordinates: [along(2000), FINISH] }, distance_m: 300, duration_s: 240, to: "the finish" },
  } as unknown as BikesharePlan;
  return lineRoute(along(0), along(2000), "bikeshare", { bikeshare: plan });
}

/** The docks feed's answer: each dock with its counts. */
const docksAnswer = (docks: Array<{ dock: WatchedDock; classic: number; docks: number }>) => ({
  availability: "live",
  as_of: null,
  docks: docks.map(({ dock, classic, docks: free }) => ({ id: dock.name, name: dock.name, lon: dock.at[0], lat: dock.at[1], classic, ebikes: 0, docks: free, closed: false })),
  free_bikes: [],
  operators: [],
  credit: [],
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Ride mode on `route`, its dock watch every 40 ms, the server `serve`; fixes sent by hand. */
async function shareRide(
  route: RouteResponse,
  serve: (url: string, body: { points?: LonLat[]; preset?: string } | null) => Response,
  onNewPickup?: (here: LonLat, was: WatchedDock) => Promise<boolean>,
  output: CueOutput = readRidePrefs(null).output,
  water: LonLat | null = null,
  watchMs = 40,
  party = 1,
) {
  const asked: Array<{ points: LonLat[]; preset: string }> = [];
  const looked: string[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const body = init?.body ? (JSON.parse(String(init.body)) as { points: LonLat[]; preset: string }) : null;
    if (String(url) === "/api/route" && body) asked.push({ points: body.points, preset: body.preset });
    if (String(url).startsWith("/api/bikeshare/docks")) looked.push(String(url));
    return serve(String(url), body);
  }) as typeof fetch;
  const realInterval = window.setInterval;
  window.setInterval = ((fn: () => void, ms?: number, ...rest: unknown[]) => realInterval(fn, ms === DOCK_WATCH_MS ? watchMs : ms, ...rest)) as typeof window.setInterval;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const realNow = Date.now;
  let at = realNow();
  Date.now = () => at;
  const points = [along(0), FINISH];
  const screen = await render(
    <RideMode
      route={route}
      points={[along(0), along(2000)]}
      loop={false}
      preset="default"
      dials={{ ...startDials("bikeshare"), party }}
      trip={rideTripOf(route, points)}
      prefs={{ ...readRidePrefs(null), output }}
      onPrefs={() => {}}
      follow
      onFollow={() => {}}
      headingUp={false}
      onHeadingUp={() => {}}
      textSize="normal"
      onTextSize={() => {}}
      onView={() => {}}
      onEnd={() => {}}
      geoEnv={geo as never}
      onNewPickup={onNewPickup}
      water={water ? async () => [{ id: "n1", lon: water[0], lat: water[1], water: "p" as const, name: "Fountain" }] : undefined}
    />,
  );
  const fix = async (point: LonLat, heading: number, speed = 5) => {
    at += 3_000;
    await act(async () => {
      send?.({ coords: { longitude: point[0], latitude: point[1], accuracy: 5, heading, speed }, timestamp: at });
      await new Promise((resolve) => setTimeout(resolve, 5));
    });
  };
  /** Real time passes (the watch's short minute), the page's clock with it. */
  const wait = (ms: number) =>
    act(async () => {
      at += ms;
      await new Promise((resolve) => setTimeout(resolve, ms));
    });
  /** Waits a watch tick at a time until `holds`, for at most 100 ticks: a loaded machine runs the watch late. */
  const until = async (holds: () => boolean) => {
    for (let tick = 0; tick < 100 && !holds(); tick += 1) await wait(40);
  };
  const done = () => {
    globalThis.fetch = realFetch;
    window.setInterval = realInterval;
    Date.now = realNow;
  };
  return { screen, asked, looked, fix, wait, until, done };
}

test("riding to a drop-off dock that fills: said and shown once, and the bike leg ends at the dock with room nearest that one, not the rider, the walk on from there", async () => {
  // The dock fills once the rider is under way: a watch tick before the first fix would find no position.
  let full = false;
  const r = await shareRide(shareRoute(false), (url, body) => {
    if (url.startsWith("/api/bikeshare/docks")) return json(docksAnswer([{ dock: DROPOFF, classic: 9, docks: full ? 0 : 5 }, { dock: ROOM, classic: 2, docks: 6 }, { dock: BY_RIDER, classic: 2, docks: 9 }]));
    if (url === "/api/route" && body?.points) {
      const [from, to] = body.points;
      if (body.preset === "walk") return json(lineRoute(from, to, "walk", { transit: { mode: "walk", key: "w", options: [], steps: [{ mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] }], departure: null, credits: [], notes: [] } as never }));
      return json(lineRoute(from, to, "default"));
    }
    return json({}, 404);
  }, undefined, "neither");
  try {
    for (let m = 0; m <= 900; m += 30) await r.fix(along(m), 90);
    full = true;
    await r.until(() => /Riding to 3rd & H St NE/.test(r.screen.text()) && r.asked.some((a) => a.preset === "walk"));
    const text = r.screen.text();
    // On screen, short mid-ride: the full dock, the new one and how far; said whole (the polite region, "neither" chosen).
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^No free slots at Union Station now\. Riding to 3rd & H St NE, [\d.]+ mi \([\d.]+ km\)\.$/);
    assert.ok(
      r.screen.all("status").some((s) => /^No free slots at Union Station now\. Riding to 3rd & H St NE, [\d.]+ mi \([\d.]+ km\) in a straight line\. 6 open docks\.$/.test(s.textContent ?? "")),
      "the whole news is still said",
    );
    assert.match(text, /No free slots at Union Station now\./);
    assert.match(text, /Riding to 3rd & H St NE/);
    const ride = r.asked.find((a) => a.preset !== "walk");
    assert.ok(ride, "the ride to the new dock is asked for");
    assert.equal(ride.points.length, 2, "from here to the new dock: no stop on to the full one");
    assert.deepEqual(ride.points[1], ROOM.at);
    const walk = r.asked.find((a) => a.preset === "walk");
    assert.ok(walk, "the walk on is planned again");
    assert.deepEqual(walk.points, [ROOM.at, FINISH]);
    assert.equal(r.asked.filter((a) => a.points.some((p) => p[0] === DROPOFF.at[0] && p[1] === DROPOFF.at[1])).length, 0, "nothing rides to the full dock");
    // Ridden to the new dock: the finish is docking there, with the walk on.
    const end = ROOM.at;
    const from = along(900);
    for (let i = 1; i <= 12; i += 1) await r.fix([from[0] + ((end[0] - from[0]) * i) / 12, from[1] + ((end[1] - from[1]) * i) / 12], 70);
    await r.until(() => /Dock at 3rd & H St NE\./.test(r.screen.text()));
    assert.match(r.screen.text(), /Dock at 3rd & H St NE\./);
    assert.doesNotMatch(r.screen.text(), /Dock at Union Station/);
    const toast = r.screen.container.querySelector(".ride-toast")?.textContent ?? "";
    const said = r.screen.all("status").map((s) => s.textContent).join(" ");
    for (const where of [toast, said]) assert.equal((where.match(/No free slots at Union Station now\./g) ?? []).length <= 1, true, "told once");
  } finally {
    r.done();
  }
});

/** Streets 100 m apart round the line, kept as one square of a fallback map; gives what forgets it. */
function keepPhoneMap(): () => void {
  const [cols, rows] = [26, 8];
  const nodes: number[] = [];
  const edges: number[] = [];
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    nodes.push(...along(x * 100 - 200, y * 100 - 400).map((v) => Math.round(v * 1e6)));
    if (x + 1 < cols) edges.push(y * cols + x, y * cols + x + 1, 100, 2, 0, 0);
    if (y + 1 < rows) edges.push(y * cols + x, (y + 1) * cols + x, 100, 2, 0, 1);
  }
  const map = new Uint8Array(gzipSync(JSON.stringify({ v: 1, nodes, edges, shapes: Array(edges.length / 6).fill(0), names: ["A Street", "1st Street"], border: 0, places: [], place_kinds: [] }))).buffer as ArrayBuffer;
  const get = indexedDbStore.get;
  indexedDbStore.get = async () => map;
  const prices = [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14];
  const squares = Object.fromEntries(["-309_155", "-309_156"].map((id) => [id, [map.byteLength, "s"]]));
  localStorage.setItem("routemaker.regionPacks", JSON.stringify([{ id: "made", name: "Made up", buildId: "b", bytes: 1, sha256: "s", levelFactor: prices, levelFactors: { default: prices }, key: "made", squares }]));
  return () => {
    indexedDbStore.get = get;
    localStorage.removeItem("routemaker.regionPacks");
  };
}

test("the drop-off dock fills on a slow connection with no fallback map: the late answers are waited for, and nothing rides on to the full dock", async () => {
  let full = false;
  const later = (answer: Response) => new Promise<Response>((resolve) => setTimeout(() => resolve(answer), 400)) as unknown as Response;
  const r = await shareRide(shareRoute(false), (url, body) => {
    if (url.startsWith("/api/bikeshare/docks")) return json(docksAnswer([{ dock: DROPOFF, classic: 9, docks: full ? 0 : 5 }, { dock: ROOM, classic: 2, docks: 6 }]));
    if (url === "/api/route" && body?.points) {
      const [from, to] = body.points;
      const answer = body.preset === "walk" ? { transit: { mode: "walk", key: "w", options: [], steps: [{ mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] }], departure: null, credits: [], notes: [] } as never } : {};
      return later(json(lineRoute(from, to, body.preset ?? "default", answer)));
    }
    // The small check fails too.
    return json({}, 503);
  });
  // The wait before a slow request is checked, made short.
  const realTimeout = globalThis.setTimeout;
  globalThis.setTimeout = ((fn: () => void, ms?: number, ...rest: unknown[]) => realTimeout(fn, ms === SLOW_MS ? 20 : ms, ...rest)) as typeof setTimeout;
  try {
    for (let m = 0; m <= 900; m += 30) await r.fix(along(m), 90);
    full = true;
    await r.until(() => /Riding to 3rd & H St NE/.test(r.screen.text()) && r.asked.some((a) => a.preset === "walk"));
    await r.wait(500);
    assert.equal(r.asked.filter((a) => a.points.some((p) => p[0] === DROPOFF.at[0] && p[1] === DROPOFF.at[1])).length, 0, "nothing rides to the full dock");
    const from = along(900);
    for (let i = 1; i <= 12; i += 1) await r.fix([from[0] + ((ROOM.at[0] - from[0]) * i) / 12, from[1] + ((ROOM.at[1] - from[1]) * i) / 12], 70);
    await r.until(() => /Dock at 3rd & H St NE\./.test(r.screen.text()));
    assert.match(r.screen.text(), /Dock at 3rd & H St NE\./);
    assert.doesNotMatch(r.screen.text(), /Dock at Union Station/);
  } finally {
    globalThis.setTimeout = realTimeout;
    r.done();
  }
});

test("the drop-off dock fills with the routers down: the ride to the next dock and the walk on are found on the phone", async () => {
  const forget = keepPhoneMap();
  let full = false;
  const r = await shareRide(shareRoute(false), (url) => {
    if (url.startsWith("/api/bikeshare/docks")) return json(docksAnswer([{ dock: DROPOFF, classic: 9, docks: full ? 0 : 5 }, { dock: ROOM, classic: 2, docks: 6 }]));
    return json({}, 502);
  });
  try {
    for (let m = 0; m <= 900; m += 30) await r.fix(along(m), 90);
    full = true;
    await r.until(() => /Riding to 3rd & H St NE/.test(r.screen.text()));
    // The phone's own route: labelled, and asked again as the signal returns.
    assert.equal(r.screen.container.querySelector(".ride-fallback")?.textContent, FALLBACK_MODE);
    const before = r.asked.length;
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.wait(20);
    assert.equal(r.asked.length, before + 1);
    for (let m = 930; m <= 1290; m += 30) await r.fix(along(m), 90);
    await r.until(() => /Dock at 3rd & H St NE\./.test(r.screen.text()));
    assert.match(r.screen.text(), /Dock at 3rd & H St NE\./);
    assert.doesNotMatch(r.screen.text(), /Dock at Union Station/);
    for (let north = 0; north <= 100; north += 20) await r.fix(along(1300, north), 0);
    assert.doesNotMatch(r.screen.text(), /Dock at/, "walking on");
  } finally {
    r.done();
    forget();
  }
});

test("the drop-off dock fills with the routers down, past a road just marked closed: the phone's way along it is not taken", async () => {
  const forget = keepPhoneMap();
  let full = false;
  const r = await shareRide(shareRoute(false), (url) => {
    if (url.startsWith("/api/bikeshare/docks")) return json(docksAnswer([{ dock: DROPOFF, classic: 9, docks: full ? 0 : 5 }, { dock: ROOM, classic: 2, docks: 6 }]));
    return json({}, 502);
  });
  try {
    for (let m = 0; m <= 900; m += 30) await r.fix(along(m), 90);
    await click(r.screen.button(ROAD_CLOSED_NAME));
    await r.wait(100);
    full = true;
    await r.until(() => /No new route found/.test(r.screen.text()));
    assert.match(r.screen.text(), /No new route found/);
    assert.doesNotMatch(r.screen.text(), /Riding to 3rd & H St NE/);
  } finally {
    r.done();
    forget();
  }
});

test("a trip planned on the phone, the signal back on the walk to the pick-up dock: nothing is asked until the bike is out", async () => {
  const r = await shareRide({ ...shareRoute(true), offline: true } as RouteResponse, (url) => (url.startsWith("/api/bikeshare/docks") ? json(docksAnswer([{ dock: PICKUP, classic: 4, docks: 9 }])) : json({}, 404)));
  const online = async () => {
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.wait(20);
  };
  try {
    for (let north = -300; north <= -200; north += 20) await r.fix(along(0, north), 0, 1.3);
    await online();
    assert.equal(r.asked.length, 0, "a ride line from here would leave the dock out");
    for (let north = -180; north <= 0; north += 20) await r.fix(along(0, north), 0, 1.3);
    await click(r.screen.button("Got the bike"));
    for (let m = 0; m <= 60; m += 15) await r.fix(along(m), 90);
    await online();
    assert.equal(r.asked.length, 1, "asked again once riding");
  } finally {
    r.done();
  }
});

test("walking to a pick-up dock that runs out of classic bikes: the trip is asked again from where the rider is; with no other start, said and shown once", async () => {
  const askedFrom: Array<{ here: LonLat; was: WatchedDock }> = [];
  // The bikes run out once the rider is under way: a watch tick before the first fix would find no position.
  let out = false;
  const r = await shareRide(
    shareRoute(true),
    (url) => (url.startsWith("/api/bikeshare/docks") ? json(docksAnswer([{ dock: PICKUP, classic: out ? 0 : 4, docks: 9 }])) : json({}, 404)),
    async (here, was) => {
      askedFrom.push({ here, was });
      return false;
    },
  );
  try {
    await r.fix(along(0, -300), 0);
    await r.fix(along(0, -280), 0);
    out = true;
    await r.until(() => askedFrom.length > 0 && /No classic bikes at 4th & E St NW now\./.test(r.screen.text()));
    assert.equal(askedFrom.length, 1, "asked once");
    assert.equal(askedFrom[0].was.name, PICKUP.name);
    assert.match(r.screen.text(), /No classic bikes at 4th & E St NW now\./);
    // Looked at again, so the card's count stays true, and told of no more.
    const looks = r.looked.length;
    await r.until(() => r.looked.length > looks + 1);
    assert.equal(askedFrom.length, 1, "asked once");
    assert.match(card(r), /0 classic bikes available\./);
    assert.doesNotMatch(card(r), /3 classic|5 classic/);
  } finally {
    r.done();
  }
});

const card = (r: { screen: { container: HTMLElement } }) => r.screen.container.querySelector(".cue-card")?.textContent ?? "";

for (const { is, dock } of [{ is: "empty", dock: { classic: 0 } }, { is: "closed, its bikes locked in", dock: { classic: 5, closed: true } }])
test(`a pick-up dock already ${is}: looked at with the first fix, before the minute's watch, and at the dock not told to take a bike`, async () => {
  const answer = docksAnswer([{ dock: PICKUP, classic: 0, docks: 9 }]);
  const r = await shareRide(shareRoute(true), (url) => (url.startsWith("/api/bikeshare/docks") ? json({ ...answer, docks: answer.docks.map((d) => ({ ...d, ...dock })) }) : json({}, 404)), async () => false, "neither", null, 1_000_000);
  try {
    assert.match(card(r), /5 classic bikes available\./);
    assert.equal(r.looked.length, 0);
    await r.fix(along(0, -300), 0, 1.4);
    await r.wait(20);
    assert.equal(r.looked.length, 1);
    assert.match(card(r), /0 classic bikes available\./);
    // And again near it.
    for (const m of [-200, -90]) await r.fix(along(0, m), 0, 1.4);
    await r.wait(20);
    assert.equal(r.looked.length, 2);
    const heard: string[] = [];
    for (const m of [-40, -20, 0]) {
      await r.fix(along(0, m), 0, 1.4);
      heard.push(...r.screen.all("status").map((s) => s.textContent ?? ""));
    }
    assert.ok(heard.some((s) => /^No classic bikes at 4th & E St NW now\.$/.test(s)), heard.join("|"));
    assert.doesNotMatch(heard.join(" "), /Take a bike/);
  } finally {
    r.done();
  }
});

for (const { who, party, had, left } of [
  { who: "a party of 3", party: 3, had: 3, left: 1 },
  { who: "one rider taking the last bike", party: 1, had: 1, left: 0 },
]) {
  test(`${who} at the dock: their own bikes leaving is not the dock running out`, async () => {
    let classic = had;
    let asked = 0;
    const r = await shareRide(
      shareRoute(true),
      (url) => (url.startsWith("/api/bikeshare/docks") ? json(docksAnswer([{ dock: PICKUP, classic, docks: 9 }])) : json({}, 404)),
      async () => ((asked += 1), false),
      "neither",
      null,
      40,
      party,
    );
    try {
      const heard: string[] = [];
      const hear = () => heard.push(...r.screen.all("status").map((s) => s.textContent ?? ""));
      for (const m of [-300, -200, -90, -40, -20, 0]) {
        await r.fix(along(0, m), 0, 1.4);
        hear();
      }
      await r.wait(20);
      assert.ok(heard.some((s) => /Take a classic bike/.test(s)), heard.join("|"));
      classic = left;
      for (let i = 0; i < 8; i += 1) {
        await r.wait(60);
        await r.fix(along(i % 2), 0, 0);
        hear();
      }
      assert.equal(asked, 0, "no other dock looked for");
      assert.doesNotMatch(heard.join("|"), /Only \d|No classic bikes/);
      assert.match(card(r), /Take a bike\s*4th & E St NW/);
      assert.doesNotMatch(card(r), /Only \d|No classic bikes|0 classic/);
    } finally {
      r.done();
    }
  });
}

test("a pick-up dock with bikes, or a docks feed that fails: nothing said, the trip not asked again", async () => {
  for (const serve of [
    () => json(docksAnswer([{ dock: PICKUP, classic: 4, docks: 5 }])),
    () => json({}, 503),
    () => json({ ...docksAnswer([{ dock: PICKUP, classic: 0, docks: 9 }]), availability: "stale" }),
  ]) {
    let asked = 0;
    const r = await shareRide(shareRoute(true), serve, async () => {
      asked += 1;
      return true;
    });
    try {
      await r.fix(along(0, -300), 0);
      await r.until(() => r.looked.length > 0);
      await r.wait(200);
      assert.ok(r.looked.length > 0, "looked at");
      assert.equal(asked, 0);
      assert.doesNotMatch(r.screen.text(), /No classic bikes/);
    } finally {
      r.done();
    }
  }
});

test("a hidden browser tab looks at no docks; seen again, it looks at once", async () => {
  const r = await shareRide(shareRoute(true), () => json(docksAnswer([{ dock: PICKUP, classic: 4, docks: 5 }])));
  let state = "visible";
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  const show = (to: string) => act(async () => ((state = to), void document.dispatchEvent(new Event("visibilitychange"))));
  try {
    await r.fix(along(0, -300), 0);
    await r.until(() => r.looked.length > 1);
    await show("hidden");
    await r.wait(60);
    const before = r.looked.length;
    await r.wait(300);
    assert.equal(r.looked.length, before, "nothing asked while hidden");
    await show("visible");
    assert.ok(r.looked.length > before, "asked on return");
  } finally {
    delete (document as { visibilityState?: unknown }).visibilityState;
    r.done();
  }
});

test("still walking to the pick-up dock: Dock and Detour answer with the walk, and plan no ride that skips the dock", async () => {
  const r = await shareRide(
    shareRoute(true),
    (url, body) => {
      if (url.startsWith("/api/bikeshare/docks")) return json(docksAnswer([{ dock: PICKUP, classic: 4, docks: 9 }, { dock: ROOM, classic: 2, docks: 6 }]));
      if (url === "/api/nearest") return json({ by: "straight_line", places: (body?.points ?? []).slice(1).map(() => ({ distance_m: 400, time_s: 80 })) });
      if (url === "/api/route" && body?.points) return json(lineRoute(body.points[0], body.points[body.points.length - 1], "default"));
      return json({}, 404);
    },
    undefined,
    undefined,
    along(700),
  );
  try {
    await r.fix(along(0, -300), 0);
    await click(r.screen.button(/^Ride to the nearest dock/));
    await click(r.screen.button(/^Closest dock/));
    await r.wait(80);
    assert.deepEqual(r.asked, [], "no ride from the walk");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Walk to the dock at 4th & E St NW/);
    await click(r.screen.button(/^Detour:/));
    await click(r.screen.button("Water"));
    await r.wait(80);
    await click(r.screen.button(/^Detour here: /));
    await r.wait(80);
    assert.deepEqual(r.asked, []);
    assert.match(r.screen.container.querySelector(".nearest-status")?.textContent ?? "", /^Walk to the dock at 4th & E St NW/);
  } finally {
    r.done();
  }
});

// The dock's own buttons (RideDockActions.tsx; Stephen, 2026-12-25), in the ride's top card.
const LINK = "https://dc.lft.to/lastmile_qr_scan";
const linked = (docks: Parameters<typeof docksAnswer>[0], operator = "cabi") => {
  const answer = docksAnswer(docks);
  return { ...answer, docks: answer.docks.map((d) => ({ ...d, operator })) };
};
const actions = (r: { screen: { container: HTMLElement } }) => [...r.screen.container.querySelectorAll(".cue-card .ride-dock-action")].map((b) => b.textContent);
const toPickup = async (r: Awaited<ReturnType<typeof shareRide>>, metres = [-300, -200, -90, -40, -20, 0]) => {
  for (const m of metres) await r.fix(along(0, m), 0, 1.4);
  await r.wait(20);
};

test("near the pick-up dock: the app's link, not working and got the bike; none of them further off, or once off with the bike", async () => {
  const r = await shareRide(shareRoute(true), (url) => (url.startsWith("/api/bikeshare/docks") ? json(linked([{ dock: PICKUP, classic: 4, docks: 9 }])) : json({}, 404)), async () => false);
  try {
    await toPickup(r, [-300, -200]);
    assert.deepEqual(actions(r), []);
    await toPickup(r, [-90]);
    assert.deepEqual(actions(r), ["Capital Bikeshare App", "Dock not working"], "too far off for the turns to start");
    await toPickup(r, [-40, -20, 0]);
    assert.deepEqual(actions(r), ["Capital Bikeshare App", "Dock not working", "Got the bike"]);
    const link = r.screen.container.querySelector<HTMLAnchorElement>("a.ride-dock-action")!;
    assert.equal(link.getAttribute("href"), LINK, "nothing of the rider's added");
    assert.equal(link.rel, "noopener noreferrer");
    // Not pressed: riding off starts the turns by itself, and a focus left on a button stays in the ride screen.
    link.focus();
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    assert.deepEqual(actions(r), []);
    assert.doesNotMatch(card(r), /Take a bike/);
    assert.notEqual(document.activeElement, document.body);
  } finally {
    r.done();
  }
});

for (const { where, metres } of [
  { where: "at the dock", metres: undefined },
  { where: "still walking up to it", metres: [-300, -200, -90, -45] },
]) {
  test(`Got the bike ${where}: the turns and the undocked time start at once, with no need to ride off first`, async () => {
    const r = await shareRide(shareRoute(true), (url) => (url.startsWith("/api/bikeshare/docks") ? json(linked([{ dock: PICKUP, classic: 4, docks: 9 }])) : json({}, 404)), async () => false);
    try {
      await toPickup(r, metres);
      await click(r.screen.button("Got the bike"));
      assert.deepEqual(actions(r), []);
      assert.doesNotMatch(card(r), /Take a bike|Walk to/);
      assert.ok(r.screen.button(/^Ride to the nearest dock\. Undocked about 0 minutes\.$/));
      // Still where it was pressed: the turns are there already.
      await r.fix(along(metres?.at(-1) ?? 0), 0, 0);
      assert.doesNotMatch(card(r), /Finding your place/);
      assert.deepEqual(actions(r), []);
      assert.match(card(r), /Dock at Union Station/);
    } finally {
      r.done();
    }
  });
}

test("Dock not working at the pick-up: the trip planned again from here without that dock, by its id; with none found, said", async () => {
  const asked: unknown[][] = [];
  const r = await shareRide(shareRoute(true), (url) => (url.startsWith("/api/bikeshare/docks") ? json(linked([{ dock: PICKUP, classic: 4, docks: 9 }])) : json({}, 404)), (async (...args: unknown[]) => (asked.push(args), false)) as never);
  try {
    await toPickup(r);
    assert.equal(asked.length, 0);
    await click(r.screen.button("Dock not working"));
    await r.wait(20);
    assert.equal(asked.length, 1);
    assert.equal((asked[0][1] as WatchedDock).name, PICKUP.name);
    assert.equal(asked[0][5], PICKUP.name, "the feed's id for it");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^No other dock found\.$/);
    assert.equal(actions(r).length, 3, "still at the dock");
  } finally {
    r.done();
  }
});

test("Dock not working at the drop-off: on to the closest dock with room, and from that one never back to the first", async () => {
  const all = [{ dock: DROPOFF, classic: 9, docks: 5 }, { dock: ROOM, classic: 2, docks: 6 }, { dock: BY_RIDER, classic: 2, docks: 9 }];
  const r = await shareRide(shareRoute(false), (url, body) => {
    if (url.startsWith("/api/bikeshare/docks")) return json(linked(all));
    if (url === "/api/route" && body?.points) {
      const [from, to] = body.points;
      if (body.preset === "walk") return json(lineRoute(from, to, "walk", { transit: { mode: "walk", key: "w", options: [], steps: [{ mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] }], departure: null, credits: [], notes: [] } as never }));
      return json(lineRoute(from, to, "default"));
    }
    return json({}, 404);
  });
  try {
    for (let m = 0; m <= 2000; m += 40) await r.fix(along(m), 90);
    await r.wait(20);
    assert.deepEqual(actions(r), ["Capital Bikeshare App", "Dock not working"]);
    await click(r.screen.button("Dock not working"));
    await r.until(() => r.asked.some((a) => a.preset !== "walk"));
    await r.wait(40);
    assert.deepEqual(r.asked.filter((a) => a.preset !== "walk").at(-1)!.points[1], ROOM.at);
    assert.deepEqual(actions(r), [], "riding again");
    for (let i = 1; i <= 24; i += 1) await r.fix([along(2000)[0] + ((ROOM.at[0] - along(2000)[0]) * i) / 24, 38.9 + ((ROOM.at[1] - 38.9) * i) / 24], 280);
    await r.wait(20);
    await click(r.screen.button("Dock not working"));
    await r.until(() => r.asked.filter((a) => a.preset !== "walk").length > 1);
    assert.deepEqual(r.asked.filter((a) => a.preset !== "walk").at(-1)!.points[1], BY_RIDER.at);
  } finally {
    r.done();
  }
});

test("the app is the dock's own system's; with the dock not looked up, the one the plan names", async () => {
  for (const [operator, answered, expected] of [["indego", true, "Indego App"], ["cabi", false, "Capital Bikeshare App"]] as const) {
    const route = shareRoute(true);
    const r = await shareRide({ ...route, bikeshare: { ...route.bikeshare!, operator } } as RouteResponse, (url) => (answered && url.startsWith("/api/bikeshare/docks") ? json(linked([{ dock: PICKUP, classic: 4, docks: 9 }], operator)) : json({}, 404)), async () => false);
    try {
      await toPickup(r);
      assert.deepEqual(actions(r), [expected, "Dock not working", "Got the bike"]);
    } finally {
      r.done();
    }
  }
});

// Richmond's docks (v0.53.0): places with no counts, no app link.
const uncounted = (docks: WatchedDock[]) => {
  const answer = docksAnswer(docks.map((dock) => ({ dock, classic: 0, docks: 0 })));
  return { ...answer, availability: "unknown", docks: answer.docks.map((d) => ({ ...d, operator: "rva", classic: null, ebikes: null, docks: null })) };
};
const richmondRoute = (walking: boolean, operator = "rva") => {
  const route = shareRoute(walking);
  return { ...route, bikeshare: { ...route.bikeshare!, availability: "unknown", counts_published: false, operator } } as RouteResponse;
};

test("docks with no live counts are never watched; Dock not working at the pick-up asks for the next by its id, with the system's app", async () => {
  const asked: unknown[][] = [];
  const r = await shareRide(richmondRoute(true), (url) => (url.startsWith("/api/bikeshare/docks") ? json(uncounted([PICKUP, ROOM])) : json({}, 404)), (async (...args: unknown[]) => (asked.push(args), true)) as never);
  try {
    await toPickup(r);
    await r.wait(120);
    assert.equal(r.looked.length, 0);
    assert.deepEqual(actions(r), ["RVA Bike Share App", "Dock not working", "Got the bike"]);
    const app = r.screen.get("link", "RVA Bike Share App");
    assert.deepEqual([app.getAttribute("href"), app.getAttribute("target"), app.getAttribute("rel")], ["https://rvabikes.com/map", "_blank", "noopener noreferrer"], "a computer has no app");
    await click(r.screen.button("Dock not working"));
    await r.wait(20);
    assert.equal(asked[0][5], PICKUP.name);
  } finally {
    r.done();
  }
});

test("a system on a shared app: the button has that app's name, as the rider's phone does", async () => {
  const r = await shareRide(richmondRoute(true, "hershey"), () => json({}, 404), async () => false);
  try {
    await toPickup(r);
    assert.deepEqual(actions(r), ["Movatic App", "Dock not working", "Got the bike"]);
  } finally {
    r.done();
  }
});

test("Dock not working at a drop-off with no live counts: on to the closest other dock", async () => {
  const r = await shareRide(richmondRoute(false), (url, body) => {
    if (url.startsWith("/api/bikeshare/docks")) return json(uncounted([DROPOFF, ROOM, BY_RIDER]));
    if (url === "/api/route" && body?.points) return json(lineRoute(body.points[0], body.points[1], "default"));
    return json({}, 404);
  });
  try {
    for (let m = 0; m <= 2000; m += 40) await r.fix(along(m), 90);
    await r.wait(20);
    await click(r.screen.button("Dock not working"));
    await r.until(() => r.asked.some((a) => a.preset !== "walk"));
    assert.deepEqual(r.asked.filter((a) => a.preset !== "walk").at(-1)!.points[1], ROOM.at);
  } finally {
    r.done();
  }
});
