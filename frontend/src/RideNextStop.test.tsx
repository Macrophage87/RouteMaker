// A ride with stops, as the rider sees it (trip chaining: an alleycat's checkpoints ridden in the rider's own order).
// RideMode rendered, its fixes from its position watch and its requests to a fake planner that routes straight through
// the points it is sent, each intermediate point a stop of the answer.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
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
async function rideThrough(points: LonLat[], names: Record<number, string> = {}, order?: (stops: LonLat[]) => number[] | Promise<number[]>, fixed = false) {
  NAMES.clear();
  for (const [i, n] of Object.entries(names)) NAMES.set(key(points[Number(i)]), n);
  const routes: LonLat[][] = [];
  const orders: LonLat[][] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as { points: LonLat[] };
    if (String(url) === "/api/stop-order" && order) {
      orders.push(body.points);
      const o = await order(body.points);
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
      fixed={fixed}
    />,
  );
  const realNow = Date.now;
  let at = realNow();
  Date.now = () => at;
  const fix = async (point: LonLat, heading: number | null, speed = 5, everyMs = 3_000) => {
    at += everyMs;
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

test("the stop lingered at is reached at once: the rider is re-routed from it, the jumped stops in the quickest order, and Next follows the new line", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    // To stop 3 the long way round, past stops 1 and 2, and stopped there over half a minute.
    for (let m = 0; m <= 150; m += 15) await r.fix(along(m), 90);
    for (let n = 30; n <= 600; n += 30) await r.fix(along(150, n), 0);
    for (let m = 300; m <= 3000; m += 150) await r.fix(along(m, 600), 90);
    for (let n = 540; n >= 60; n -= 60) await r.fix(along(3000, n), 180);
    for (let i = 0; i < 14; i += 1) await r.fix(along(3000, 10), null, 0);
    await r.settle();
    // Re-routed without moving off: Best order asked once, the stop reached left out, the jumped ones kept, the end last.
    assert.equal(r.orders.length, 1, "Best order asked once");
    const last = r.routes[r.routes.length - 1];
    assert.ok(haversineM(last[0], along(3000, 10)) < 20, "from where the rider stands");
    assert.deepEqual(last.slice(1), [JUMP[2], JUMP[1], JUMP[4]], "stops 2 and 1 in the quickest order, then the end");
    assert.ok(!last.some((p) => p === JUMP[3]), "stop 3, reached, is no longer in the route");
    const asked = r.routes.length;
    // Following the new line west to Union Market: no further re-route, and Next is the reordered stop, not the jumped one.
    for (let m = 2985; m >= 2400; m -= 15) await r.fix(along(m), 270);
    await r.settle();
    assert.equal(r.routes.length, asked, "the new line is followed, not re-routed again");
    assert.equal(r.orders.length, 1, "and the order not asked again");
    assert.equal(nextOf(r.screen), "Next: Union Market");
    assert.ok(!r.screen.text().includes("Botanic Garden"), "the stop reached is not shown ahead");
    // The to-go row is to that stop and to the end along the new line (lib/arrival.ts), each with its arrival clock:
    // 400 m back to Union Market, then 1 km to Sculpture Garden and 3 km to the end, Botanic Garden's leg gone.
    const togo = r.screen.container.querySelector(".ride-togo")?.textContent ?? "";
    assert.match(togo, /Next: Union Market0\.2 mi0\.2 mi \(0\.4 km\), about 1 min · , arriving about \d+:\d\d [AP]M/);
    assert.match(togo, /To the end2\.7 mi2\.7 mi \(4\.4 km\), about 15 min · , arriving about \d+:\d\d [AP]M/);
  } finally {
    r.done();
  }
});

test("an order answered unchanged is not asked again by a later re-route", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, (stops) => stops.map((_, i) => i));
  try {
    await jumpToStop3(r, true);
    assert.equal(r.orders.length, 1, "asked once");
    // Off the line again further on: re-routed in the plan's order, without asking for an order or waiting for one.
    const before = r.routes.length;
    for (let i = 0; i < 30 && r.routes.length === before; i += 1) {
      await r.fix(along(3000 + i * 30, 300), 90);
      await r.settle();
    }
    assert.ok(r.routes.length > before, "a later re-route");
    assert.equal(r.orders.length, 1, "no second order asked");
  } finally {
    r.done();
  }
});

test("the times to go are at the rider's own pace: riding at half the plan's, the time to the end grows", async () => {
  const minutes = async (everyMs: number) => {
    const r = await rideThrough([along(0), along(6000)]);
    try {
      for (let m = 0; m <= 5400; m += 30) await r.fix(along(m), 90, 30_000 / everyMs, everyMs);
      const row = r.screen.container.querySelector(".ride-togo")?.textContent ?? "";
      return Number(/To the end[^,]*, about (\d+) min/.exec(row)?.[1]);
    } finally {
      r.done();
    }
  };
  // 600 m left at the plan's 5 m/s is 2 min; at 2.5 m/s over 5 km (the whole correction, lib/arrival.ts FULL_M), 4.
  assert.equal(await minutes(6_000), 2);
  assert.equal(await minutes(12_000), 4);
});

test("off a fixed route with stops, the map is sent the way back to the line along with the leg in focus", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000)], { 1: "Sculpture Garden" }, undefined, true);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    assert.ok(r.views.every((view) => !view.wayBackTo), "on the line: no way back drawn");
    // Off it, 200 m north: the way back is drawn to the line, and the next stop's leg is still in focus.
    for (let n = 30; n <= 200; n += 30) await r.fix(along(300, n), 0);
    const view = r.views[r.views.length - 1];
    assert.ok(view.wayBackTo, "the way back drawn");
    assert.ok(haversineM(view.wayBackTo, along(300)) < 100, "to the line near where the rider left it");
    assert.ok(view.legFocus && Math.abs(view.legFocus.toM - 1000) < 5, "the leg to Sculpture Garden still in focus");
    assert.equal(r.routes.length, 0, "a fixed route is not re-planned");
  } finally {
    r.done();
  }
});

// Done (Stephen 2026-12-13, after a 14-stop alleycat: "sometimes the actual location might differ a little from the point
// such as large areas and you'll be off that point. We should be able to mark it complete.").
test("Done on the Next line moves Next on at once along the line ridden, with no route asked", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    // 150 m short of Sculpture Garden, in a big place whose pin is further in.
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    const done = r.screen.button("Mark Sculpture Garden done");
    assert.equal(done.textContent, "", "a check, no word (Stephen: not crowding the room)");
    const before = r.routes.length;
    await click(done);
    // Before any fix or answer: Next, the leg in focus and the pins are the following stop's.
    assert.equal(nextOf(r.screen), "Next: Union Market");
    assert.ok(r.screen.button("Mark Union Market done"));
    const view = r.views[r.views.length - 1];
    assert.ok(view.legFocus && Math.abs(view.legFocus.toM - 2000) < 5, "the leg in focus runs on to Union Market");
    assert.ok(!view.stops?.some((s) => s.name === "Sculpture Garden"), "its pin is gone");
    assert.match(r.screen.text(), /In [\d.]+ mi[^S]*Stop 2/, "the cue card on to Union Market's arrival");
    assert.doesNotMatch(r.screen.text(), /Stop 1\b/, "not the arrival at the stop marked done");
    // Riding on along the same line through where it was: no route asked, Next stays Union Market.
    for (let m = 900; m <= 1400; m += 50) await r.fix(along(m), 90);
    await r.settle();
    assert.equal(r.routes.length, before, "no re-route on the line");
    assert.equal(r.orders.length, 0);
    assert.equal(nextOf(r.screen), "Next: Union Market");
  } finally {
    r.done();
  }
});

test("after Done, off the line the ride's own re-route leaves the stop out", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    await click(r.screen.button("Mark Sculpture Garden done"));
    const before = r.routes.length;
    let n = 0;
    for (; n < 60 && r.routes.length === before; n += 1) {
      await r.fix(along(850 + Math.max(0, n - 10) * 60, Math.min(n, 10) * 40), n < 10 ? 0 : 90);
      await r.settle();
    }
    assert.ok(r.routes.length > before, "off the line: re-routed as any ride is");
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [JUMP[2], JUMP[3], JUMP[4]], "never back to the stop marked done; the stops left kept");
  } finally {
    r.done();
  }
});

test("Skip this stop gave way to Done: More holds no Skip", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await click(r.screen.button(/^More/));
    assert.deepEqual(r.screen.all("button", /Skip/), []);
    assert.equal(r.screen.all("button", /^Mark .* done$/).length, 1, "one Done, on the Next line");
  } finally {
    r.done();
  }
});

test("a later stop's pin offers Mark done in the Next line's place: marked at once, the quickest order taken when it comes", async () => {
  let answer: () => void = () => {};
  const held = new Promise<void>((resolve) => (answer = resolve));
  const r = await rideThrough(JUMP, JUMP_NAMES, async (stops) => {
    await held;
    return twoFirst(stops);
  });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const view = r.views[r.views.length - 1];
    const botanic = view.stops?.find((s) => s.name === "Botanic Garden");
    assert.ok(botanic && view.onStop, "the map's pins can be pressed");
    await act(async () => view.onStop?.(botanic));
    // One row where Next was: the stop's name, Mark done and Close.
    const row = r.screen.container.querySelector(".ride-togo-next");
    assert.match(row?.textContent ?? "", /^Botanic Garden.*Mark done/);
    assert.equal(nextOf(r.screen), "Botanic Garden");
    const before = r.routes.length;
    await click(r.screen.button("Mark Botanic Garden done"));
    await r.settle();
    // At once, the order still unanswered: the offer gone, Next the plan's next stop, the pin faded out, no new route yet.
    assert.equal(r.screen.all("button", "Close").length, 0, "the offer closes");
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.ok(!r.views[r.views.length - 1].stops?.some((s) => s.name === "Botanic Garden"), "its pin is gone");
    assert.equal(r.orders.length, 1, "Best order asked once, as after lingering");
    assert.deepEqual(r.orders[0].slice(1), [JUMP[1], JUMP[2], JUMP[4]], "the jumped stops stay");
    assert.equal(r.routes.length, before, "riding the line meanwhile");
    await r.fix(along(330), 90);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    // The answer comes: the route in the quickest order is taken.
    answer();
    await r.settle();
    assert.ok(r.routes.length > before);
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [JUMP[2], JUMP[1], JUMP[4]], "quickest order, the end last, Botanic Garden gone");
    await r.fix(last[0], 90);
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Union Market");
  } finally {
    r.done();
  }
});

test("a pin's offer closes with Close and marks nothing", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const view = r.views[r.views.length - 1];
    const union = view.stops?.find((s) => s.name === "Union Market");
    assert.ok(union);
    await act(async () => view.onStop?.(union));
    assert.ok(r.screen.button("Mark Union Market done"));
    const before = r.routes.length;
    await click(r.screen.button("Close"));
    assert.equal(r.screen.all("button", "Mark Union Market done").length, 0);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden", "the Next line back");
    assert.equal(r.routes.length, before, "no re-route");
    assert.ok(r.views[r.views.length - 1].stops?.some((s) => s.name === "Union Market"), "still ahead");
  } finally {
    r.done();
  }
});

test("on a fixed route Done moves Next on without re-planning the line", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000), along(3000)], { 1: "Sculpture Garden", 2: "Botanic Garden" }, undefined, true);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    await click(r.screen.button("Mark Sculpture Garden done"));
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
    assert.equal(r.routes.length, 0, "a fixed route is not re-planned");
    const view = r.views[r.views.length - 1];
    assert.ok(view.legFocus && Math.abs(view.legFocus.toM - 2000) < 5, "the leg in focus is to the following stop");
  } finally {
    r.done();
  }
});

// The 2026-12-13 review of Done: the focus with the pin's offer, Undo on the note, and Done marking the stop shown.
test("a pin's offer takes the focus to Mark done and says so; Close and Mark done give it back to the Next line's Done", async () => {
  let answer: () => void = () => {};
  const held = new Promise<void>((resolve) => (answer = resolve));
  const r = await rideThrough(JUMP, JUMP_NAMES, async (stops) => {
    await held;
    return twoFirst(stops);
  });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const open = async (stopName: string) => {
      const view = r.views[r.views.length - 1];
      const stop = view.stops?.find((s) => s.name === stopName);
      assert.ok(stop);
      await act(async () => view.onStop?.(stop));
    };
    await open("Union Market");
    assert.equal(document.activeElement, r.screen.button("Mark Union Market done"), "the focus on Mark done");
    const status = [...r.screen.container.querySelectorAll('[role="status"]')].map((el) => el.textContent?.trim());
    assert.ok(status.includes("Mark Union Market done"), "said politely, briefly");
    await click(r.screen.button("Close"));
    assert.equal(document.activeElement, r.screen.button("Mark Sculpture Garden done"), "Close: back to the Next line's Done");
    await open("Botanic Garden");
    await click(r.screen.button("Mark Botanic Garden done"));
    assert.equal(document.activeElement, r.screen.button("Mark Sculpture Garden done"), "Mark done: back to the Next line's Done");
    // The new route taken, its Next line gone until a fix places the rider on it: the focus to Where am I?, not the page.
    answer();
    await r.settle();
    assert.notEqual(document.activeElement, document.body);
  } finally {
    r.done();
  }
});

test("Mark done on the last stop gives the focus to Where am I?, never the page", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000)], { 1: "Sculpture Garden" });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const view = r.views[r.views.length - 1];
    await act(async () => view.onStop?.(view.stops![0]));
    await click(r.screen.button("Mark Sculpture Garden done"));
    assert.equal(r.screen.all("button", /^Mark .* done$/).length, 0, "no stop left to mark");
    assert.equal(document.activeElement, r.screen.button("Where am I?"));
  } finally {
    r.done();
  }
});

test("Done marks the stop the Next line names, even before the stops list catches up", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    // Just past Sculpture Garden on the line, within one 10 m step of the list: the Next line names Union Market.
    await r.fix(along(1003), 90);
    assert.equal(nextOf(r.screen), "Next: Union Market");
    await click(r.screen.button("Mark Union Market done"));
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
    assert.match(r.screen.text(), /Marked Union Market done\./);
  } finally {
    r.done();
  }
});

test("Undo on the note puts the stop back ahead, unreached, with no route asked", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    const before = r.routes.length;
    await click(r.screen.button("Mark Sculpture Garden done"));
    assert.equal(nextOf(r.screen), "Next: Union Market");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Marked Sculpture Garden done\.Undo$/);
    await click(r.screen.button("Undo"));
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.equal(r.screen.all("button", "Undo").length, 0, "the note goes");
    assert.equal(document.activeElement, r.screen.button("Mark Sculpture Garden done"), "the focus on the Next line's Done");
    assert.ok(r.views[r.views.length - 1].stops?.some((s) => s.name === "Sculpture Garden"), "its pin back");
    // Ridden on to it: reached as any stop is, and still no route asked.
    for (let m = 900; m <= 1100; m += 50) await r.fix(along(m), 90);
    await r.settle();
    assert.equal(r.routes.length, before);
    assert.equal(nextOf(r.screen), "Next: Union Market");
  } finally {
    r.done();
  }
});

test("Undo after the re-route left the stop out plans again with it back, in the plan's order", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const view = r.views[r.views.length - 1];
    await act(async () => view.onStop?.(view.stops!.find((s) => s.name === "Botanic Garden")!));
    await click(r.screen.button("Mark Botanic Garden done"));
    await r.settle();
    const reordered = r.routes[r.routes.length - 1];
    assert.deepEqual(reordered.slice(1), [JUMP[2], JUMP[1], JUMP[4]], "the re-route without it");
    // The note still there, the outcome after it, and its Undo.
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Marked Botanic Garden done\. .*Undo$/);
    const before = r.routes.length;
    await click(r.screen.button("Undo"));
    await r.settle();
    assert.equal(r.routes.length, before + 1, "planned again");
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [JUMP[2], JUMP[1], JUMP[3], JUMP[4]], "Botanic Garden back, after the stops before it, before the end");
    assert.equal(r.orders.length, 1, "no new order asked");
    assert.ok(r.views[r.views.length - 1].stops?.some((s) => s.name === "Botanic Garden"), "its pin back");
  } finally {
    r.done();
  }
});

// More (Stephen 2026-10-26: "just expanded as more bubble buttons, not in settings"), from goRiding.test.ts's source
// checks: what the rider can press, and where the focus goes.
test("More's bubbles show only while it is open, the settings hold none of them, and a route change closes them with the focus on More", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const more = r.screen.button(/^More: /);
    assert.equal(more.getAttribute("aria-expanded"), "false");
    assert.equal(r.screen.all("button", /^Less traffic/).length, 0, "hidden until More is pressed");
    const settings = r.screen.container.querySelector(".ride-settings-dialog");
    assert.ok(settings, "the ride's settings popup");
    assert.deepEqual([...settings.querySelectorAll("button")].filter((b) => /Less traffic|Fewer hills|Skip/.test(b.getAttribute("aria-label") ?? b.textContent ?? "")), [], "the settings hold the settings alone");
    await click(more);
    assert.equal(more.getAttribute("aria-expanded"), "true");
    assert.ok(r.screen.get("group", /^More: /));
    await click(r.screen.button("Less traffic: plan again from here"));
    await r.settle();
    assert.equal(more.getAttribute("aria-expanded"), "false", "the bubbles close");
    assert.equal(r.screen.all("button", /^Less traffic/).length, 0);
    assert.equal(document.activeElement, more, "the focus on More");
  } finally {
    r.done();
  }
});
