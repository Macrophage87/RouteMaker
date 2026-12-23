// A ride with stops, as the rider sees it (trip chaining: an alleycat's checkpoints ridden in the rider's own order).
// RideMode rendered, its fixes from its position watch and its requests to a fake planner that routes straight through
// the points it is sent, each intermediate point a stop of the answer.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { RideMode, rideVoice } from "./RideMode.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { haversineM } from "./lib/geo.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import type { WaterPoint } from "./lib/waterRestrooms.ts";
import type { RideView } from "./rideStart.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` metres due east of -77.05, 38.9, and `north` metres north of that. */
const along = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];

/** The sides the fake planner gives (none unless a test sets them): the end's, and each leg's end's. */
let sides: { end?: "left" | "right"; legs?: ("left" | "right" | null)[] } = {};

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
    ...(sides.end ? { arrival_side: sides.end } : {}),
    ...(sides.legs ? { leg_arrival_sides: sides.legs } : {}),
  } as unknown as RouteResponse;
}

/** While set, the planner holds its answers until it settles (a slow signal): what the rider sees meanwhile. */
let routeHeld: Promise<void> | null = null;

const NAMES = new Map<string, string>();
const key = (p: LonLat) => `${p[0].toFixed(7)},${p[1].toFixed(7)}`;
const name = (p: LonLat) => NAMES.get(key(p));

/** A ride through `points`, with what it asked the planner and what it drew. */
async function rideThrough(points: LonLat[], names: Record<number, string> = {}, order?: (stops: LonLat[]) => number[] | Promise<number[]>, fixed = false, prefs = readRidePrefs(null), startFirst = false, water?: () => Promise<WaterPoint[]>) {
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
    if (String(url) === "/api/nearest" && water) return new Response(JSON.stringify({ by: "riding", places: body.points.slice(1).map(() => ({ distance_m: 400, time_s: 80 })) }), { status: 200 });
    if (String(url) !== "/api/route") return new Response("{}", { status: 404 });
    routes.push(body.points);
    if (routeHeld) await routeHeld;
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
      prefs={prefs}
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
      startFirst={startFirst}
      water={water}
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
const nextOf = (screen: { container: Element }) => screen.container.querySelector(".ride-togo-next .ride-togo-name")?.textContent ?? null;

test("on a route with stops, the next stop is named with its distance, and the map draws its leg over the rest", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000), along(3000)], { 1: "Sculpture Garden", 2: "Botanic Garden" });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    const row = r.screen.container.querySelector(".ride-togo-next");
    assert.ok(row, "one row, in the distances under the cue");
    assert.match(row.textContent ?? "", /Next: Sculpture Garden.*\d+(\.\d+)? (mi|ft)/);
    assert.ok(r.screen.button(/^Next stop: Sculpture Garden, 0\.4 mi\. Open stop$/), "one button, named with the stop and its distance");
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
    assert.match(togo, /Next: Union Market0\.2 mi, about 1 min · , arriving about \d+:\d\d [AP]M/);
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

// The stop card (Stephen 2026-12-13: "have the stop have a border, like a button, that would pop up when pressed. It would
// show the spot on a local map, focusing on the stop, with either a dot or an arrow with distance for the rider. From
// there you can close, skip, or mark done. That way a stray press won't mess with routing.").

/** The Next line's button, by the stop it names. */
const nextButton = (r: Awaited<ReturnType<typeof rideThrough>>, stop: string) => r.screen.button(new RegExp(`^Next stop: ${stop}, [\\d.]+ (mi|ft)\\. Open stop$`));
/** Opens a later stop's card from its pin on the map. */
async function openPin(r: Awaited<ReturnType<typeof rideThrough>>, stopName: string) {
  const view = r.views[r.views.length - 1];
  const stop = view.stops?.find((s) => s.name === stopName);
  assert.ok(stop && view.onStop, "the map's pins can be pressed");
  const pin = document.createElement("button");
  document.body.append(pin);
  pin.focus();
  await act(async () => view.onStop?.(stop, pin));
  return pin;
}

test("the Next line is one button that opens the stop's card; Close changes nothing and asks no route", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.deepEqual(r.screen.all("button", /^Mark .* done$/), [], "no Done on the line: a stray press marks nothing");
    const next = nextButton(r, "Sculpture Garden");
    assert.equal(r.screen.all("dialog").length, 0);
    const before = r.routes.length;
    await click(next);
    const card = r.screen.dialog("Sculpture Garden");
    assert.equal(document.activeElement, r.screen.get("heading", "Sculpture Garden"), "the focus on its heading");
    assert.match(card.textContent ?? "", /Stop 1 · next/);
    assert.ok(r.screen.get("img", "Map around the stop"), "its map");
    assert.deepEqual(
      [...card.querySelectorAll(".ride-stop-card-actions button")].map((b) => b.textContent),
      ["Close", "Skip", "Mark done"],
    );
    await click(r.screen.button("Close"));
    assert.equal(r.screen.all("dialog").length, 0, "closed");
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden", "nothing changed");
    assert.equal(document.activeElement, nextButton(r, "Sculpture Garden"), "the focus back on the Next button");
    assert.equal(r.routes.length, before, "no route asked");
    assert.equal(r.orders.length, 0);
    // Escape and a tap on the dim map around it close it the same way.
    await click(nextButton(r, "Sculpture Garden"));
    await act(async () => void r.screen.dialog("Sculpture Garden").dispatchEvent(new window.Event("cancel", { cancelable: true }) as unknown as Event));
    assert.equal(r.screen.all("dialog").length, 0, "Escape closes it");
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.dialog("Sculpture Garden"));
    assert.equal(r.screen.all("dialog").length, 0, "a tap outside closes it");
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.equal(r.routes.length, before);
  } finally {
    r.done();
  }
});

test("the card shows the rider as a dot near the stop, and as an arrow with the distance and its words far from it", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 900; m += 50) await r.fix(along(m), 90);
    await click(nextButton(r, "Sculpture Garden"));
    let card = r.screen.dialog("Sculpture Garden");
    assert.ok(card.querySelector(".ride-stop-card-dot"), "100 m away: a dot");
    assert.equal(card.querySelector(".ride-stop-card-arrow"), null);
    assert.match(card.textContent ?? "", /You are 330 ft \(100 m\) west/, "said, for a screen reader");
    await click(r.screen.button("Close"));
    // A later stop, 2.1 km east: an arrow at the map's west edge, pointing west, with the distance by it.
    await openPin(r, "Union Market");
    card = r.screen.dialog("Union Market");
    assert.equal(card.querySelector(".ride-stop-card-dot"), null);
    const arrow = card.querySelector<HTMLElement>(".ride-stop-card-arrow");
    assert.ok(arrow, "an arrow");
    assert.match(arrow.style.transform, /rotate\(270(\.\d+)?deg\)/, "pointing west, the rider's way");
    assert.equal(card.querySelector(".ride-stop-card-away")?.textContent, "0.7 mi");
    assert.match(card.textContent ?? "", /Stop 2(?! ·)/, "a later stop, not the next");
    assert.ok(r.screen.all("button", "Mark done").length === 1);
    assert.match(r.screen.text(), /You are 0\.7 mi \(1\.1 km\) west/);
  } finally {
    r.done();
  }
});

test("Mark done on the card moves Next on at once along the line ridden, with no route asked", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    // 150 m short of Sculpture Garden, in a big place whose pin is further in.
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    const before = r.routes.length;
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.button("Mark done"));
    // Before any fix or answer: Next, the leg in focus and the pins are the following stop's.
    assert.equal(r.screen.all("dialog").length, 0, "the card closes");
    assert.equal(nextOf(r.screen), "Next: Union Market");
    assert.equal(document.activeElement, nextButton(r, "Union Market"), "the focus on the Next button, now Union Market's");
    const view = r.views[r.views.length - 1];
    assert.ok(view.legFocus && Math.abs(view.legFocus.toM - 2000) < 5, "the leg in focus runs on to Union Market");
    assert.ok(!view.stops?.some((s) => s.name === "Sculpture Garden"), "its pin is gone");
    assert.match(r.screen.text(), /In [\d.]+ mi[^S]*Stop 2/, "the cue card on to Union Market's arrival");
    assert.doesNotMatch(r.screen.text(), /Stop 1\b/, "not the arrival at the stop marked done");
    assert.match(r.screen.text(), /Marked Sculpture Garden done\./);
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

test("after Mark done, off the line the ride's own re-route leaves the stop out", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.button("Mark done"));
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

test("Skip on a next stop the line rides through moves Next on at once, as Mark done does, with no route asked", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const before = r.routes.length;
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.button("Skip"));
    assert.equal(r.screen.all("dialog").length, 0, "the card closes");
    assert.equal(nextOf(r.screen), "Next: Union Market", "at once");
    assert.ok(!r.views[r.views.length - 1].stops?.some((s) => s.name === "Sculpture Garden"), "its pin is gone");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Skipped Sculpture Garden\..*Undo$/);
    // Riding on along the same line through where it was: no route asked, Next stays Union Market.
    for (let m = 315; m <= 1400; m += 50) await r.fix(along(m), 90);
    await r.settle();
    assert.equal(r.routes.length, before, "no re-route: the line already goes on to Union Market");
    assert.equal(r.orders.length, 0);
    assert.equal(nextOf(r.screen), "Next: Union Market");
  } finally {
    r.done();
  }
});

/** A next stop out on a spur: the line goes up to it and comes back down, so skipping it is worth a re-route. */
const SPUR = [along(0), along(500, 1000), along(1000), along(2000)];
const SPUR_NAMES = { 1: "Overlook", 2: "Union Market" };
const upSpur = (m: number) => along(m * 0.447, m * 0.894);

test("Skip on a next stop the line detours to reach drops it: Next moves on at once, and the route without it comes in behind", async () => {
  let answer: () => void = () => {};
  const r = await rideThrough(SPUR, SPUR_NAMES);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(upSpur(m), 27);
    const before = r.routes.length;
    // The planner's answer held, to see what shows meanwhile.
    const realFetch = globalThis.fetch;
    const held = new Promise<void>((resolve) => (answer = resolve));
    globalThis.fetch = (async (url: string, init?: RequestInit) => {
      await held;
      return realFetch(url, init);
    }) as typeof fetch;
    await click(nextButton(r, "Overlook"));
    await click(r.screen.button("Skip"));
    assert.equal(r.screen.all("dialog").length, 0, "the card closes");
    assert.equal(nextOf(r.screen), "Next: Union Market", "at once");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Skipped Overlook\..*Undo$/);
    await r.fix(upSpur(315), 27);
    assert.equal(nextOf(r.screen), "Next: Union Market", "riding the line meanwhile");
    globalThis.fetch = realFetch;
    answer();
    await r.settle();
    assert.equal(r.routes.length, before + 1, "one route asked");
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [SPUR[2], SPUR[3]], "without it, the rest in the plan's order, the end last");
    assert.equal(r.orders.length, 0, "no new order asked: no stop jumped");
  } finally {
    answer();
    r.done();
  }
});

test("a later stop's pin opens its card: Skip drops it and keeps the order of the rest", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const pin = await openPin(r, "Union Market");
    assert.ok(r.screen.dialog("Union Market"));
    // Close: back to the pin, nothing changed.
    await click(r.screen.button("Close"));
    assert.equal(document.activeElement, pin, "the focus back on the pin");
    assert.ok(r.views[r.views.length - 1].stops?.some((s) => s.name === "Union Market"), "still ahead");
    await openPin(r, "Union Market");
    await click(r.screen.button("Skip"));
    await r.settle();
    assert.notEqual(document.activeElement, document.body, "the focus never left on the page");
    const last = r.routes[r.routes.length - 1];
    assert.deepEqual(last.slice(1), [JUMP[1], JUMP[3], JUMP[4]], "Union Market dropped, the rest in the plan's order");
    await r.fix(last[0], 90);
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden", "the next stop unchanged");
    assert.equal(r.orders.length, 0, "no order asked");
  } finally {
    r.done();
  }
});

test("a later stop's pin, then Mark done on its card: marked at once, the quickest order taken when it comes", async () => {
  let answer: () => void = () => {};
  const held = new Promise<void>((resolve) => (answer = resolve));
  const r = await rideThrough(JUMP, JUMP_NAMES, async (stops) => {
    await held;
    return twoFirst(stops);
  });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await openPin(r, "Botanic Garden");
    assert.ok(r.screen.dialog("Botanic Garden"));
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden", "the Next line stays as it is under the card");
    const before = r.routes.length;
    await click(r.screen.button("Mark done"));
    await r.settle();
    // At once, the order still unanswered: the card gone, Next the plan's next stop, the pin gone, no new route yet.
    assert.equal(r.screen.all("dialog").length, 0, "the card closes");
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
    assert.notEqual(document.activeElement, document.body, "the focus never left on the page");
  } finally {
    r.done();
  }
});

test("Skip this stop is not in More; the stop card holds Skip", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await click(r.screen.button(/^More/));
    assert.deepEqual(r.screen.all("button", /Skip/), []);
  } finally {
    r.done();
  }
});

test("on a fixed route Mark done and Skip move Next on without re-planning the line", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000), along(3000), along(4000)], { 1: "Sculpture Garden", 2: "Botanic Garden", 3: "Union Market" }, undefined, true);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.button("Mark done"));
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
    await click(nextButton(r, "Botanic Garden"));
    await click(r.screen.button("Skip"));
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Union Market");
    assert.equal(r.routes.length, 0, "a fixed route is not re-planned");
    const view = r.views[r.views.length - 1];
    assert.ok(view.legFocus && Math.abs(view.legFocus.toM - 3000) < 5, "the leg in focus is to the following stop");
  } finally {
    r.done();
  }
});

test("Mark done on the last stop gives the focus to Where am I?, never the page", async () => {
  const r = await rideThrough([along(0), along(1000), along(2000)], { 1: "Sculpture Garden" });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.button("Mark done"));
    assert.equal(r.screen.all("button", /^Next stop/).length, 0, "no stop left");
    assert.equal(document.activeElement, r.screen.button("Where am I?"));
  } finally {
    r.done();
  }
});

test("Mark done marks the stop the Next line names, even before the stops list catches up", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 850; m += 50) await r.fix(along(m), 90);
    // Just past Sculpture Garden on the line, within one 10 m step of the list: the Next line names Union Market.
    await r.fix(along(1003), 90);
    assert.equal(nextOf(r.screen), "Next: Union Market");
    await click(nextButton(r, "Union Market"));
    assert.ok(r.screen.dialog("Union Market"));
    await click(r.screen.button("Mark done"));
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
    await click(nextButton(r, "Sculpture Garden"));
    await click(r.screen.button("Mark done"));
    assert.equal(nextOf(r.screen), "Next: Union Market");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Marked Sculpture Garden done\.Undo$/);
    await click(r.screen.button("Undo"));
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.equal(r.screen.all("button", "Undo").length, 0, "the note goes");
    assert.equal(document.activeElement, nextButton(r, "Sculpture Garden"), "the focus on the Next button");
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

test("Undo after Skip plans again with the stop back, in the plan's order", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await openPin(r, "Union Market");
    await click(r.screen.button("Skip"));
    await r.settle();
    assert.deepEqual(r.routes[r.routes.length - 1].slice(1), [JUMP[1], JUMP[3], JUMP[4]], "the re-route without it");
    const before = r.routes.length;
    await click(r.screen.button("Undo"));
    await r.settle();
    assert.equal(r.routes.length, before + 1, "planned again");
    assert.deepEqual(r.routes[r.routes.length - 1].slice(1), [JUMP[1], JUMP[2], JUMP[3], JUMP[4]], "Union Market back where it was");
    assert.ok(r.views[r.views.length - 1].stops?.some((s) => s.name === "Union Market"), "its pin back");
  } finally {
    r.done();
  }
});

test("Undo after the re-route left the stop out plans again with it back, in the plan's order", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await openPin(r, "Botanic Garden");
    await click(r.screen.button("Mark done"));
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

// Make next (Stephen 2026-12-13: "Long pressing on the stop within the map should allow you to see that and if not
// next, set it to next.").
test("a later stop's card offers Make next, the next stop's does not", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await click(nextButton(r, "Sculpture Garden"));
    assert.equal(r.screen.all("button", "Make next").length, 0, "the next stop's card: Close, Skip, Mark done only");
    await click(r.screen.button("Close"));
    await openPin(r, "Botanic Garden");
    assert.deepEqual(
      r.screen.all("button").filter((b) => b.closest(".ride-stop-card-actions")).map((b) => b.textContent),
      ["Close", "Skip", "Mark done", "Make next"],
    );
  } finally {
    r.done();
  }
});

test("Make next names the stop on the Next line at once, and the re-route sent has it first and the rest in the plan's order", async () => {
  let answer: () => void = () => {};
  routeHeld = new Promise<void>((resolve) => (answer = resolve));
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    answer();
    await r.settle();
    routeHeld = new Promise<void>((resolve) => (answer = resolve));
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    const before = r.routes.length;
    await openPin(r, "Botanic Garden");
    await click(r.screen.button("Make next"));
    // At once, the new route not yet come: the card gone, Next the stop chosen, the line ridden kept.
    assert.equal(r.screen.all("dialog").length, 0, "the card closes");
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
    assert.equal(r.views[r.views.length - 1].stops?.[0]?.name, "Botanic Garden", "its pin the next one");
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^Botanic Garden is next\..*Undo$/);
    assert.notEqual(document.activeElement, document.body, "the focus never left on the page");
    assert.equal(r.routes.length, before + 1, "one re-route asked in the background");
    assert.deepEqual(r.routes[r.routes.length - 1].slice(1), [JUMP[3], JUMP[1], JUMP[2], JUMP[4]], "Botanic Garden first, the rest in the plan's order");
    assert.equal(r.orders.length, 0, "no Best order: the rider's own pick");
    // The route comes: ridden, Botanic Garden still next.
    answer();
    routeHeld = null;
    await r.settle();
    await r.fix(r.routes[r.routes.length - 1][0], 90);
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
  } finally {
    routeHeld = null;
    r.done();
  }
});

test("Undo after Make next puts the Next line back, and once the new route is taken plans again in the plan's order", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await openPin(r, "Union Market");
    await click(r.screen.button("Make next"));
    await r.settle();
    assert.deepEqual(r.routes[r.routes.length - 1].slice(1), [JUMP[2], JUMP[1], JUMP[3], JUMP[4]], "Union Market first");
    await r.fix(r.routes[r.routes.length - 1][0], 90);
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Union Market", "the new route taken");
    const before = r.routes.length;
    let answer: () => void = () => {};
    routeHeld = new Promise<void>((resolve) => (answer = resolve));
    await click(r.screen.button("Undo"));
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden", "at once, along the line ridden");
    assert.equal(r.screen.container.querySelector(".ride-toast")?.textContent, "Sculpture Garden is next.", "said again");
    assert.equal(r.screen.all("button", "Undo").length, 0, "the note goes");
    answer();
    routeHeld = null;
    await r.settle();
    assert.equal(r.routes.length, before + 1, "planned again");
    assert.deepEqual(r.routes[r.routes.length - 1].slice(1), [JUMP[1], JUMP[2], JUMP[3], JUMP[4]], "the plan's order back");
    await r.fix(r.routes[r.routes.length - 1][0], 90);
    await r.settle();
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.equal(r.orders.length, 0);
  } finally {
    routeHeld = null;
    r.done();
  }
});

test("Undo before Make next's route comes drops it: the line and Next as they were", async () => {
  let answer: () => void = () => {};
  const r = await rideThrough(JUMP, JUMP_NAMES, twoFirst);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    routeHeld = new Promise<void>((resolve) => (answer = resolve));
    const before = r.routes.length;
    await openPin(r, "Botanic Garden");
    await click(r.screen.button("Make next"));
    assert.equal(nextOf(r.screen), "Next: Botanic Garden");
    await click(r.screen.button("Undo"));
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden");
    assert.equal(r.screen.container.querySelector(".ride-toast")?.textContent, "Sculpture Garden is next.", "said again");
    answer();
    routeHeld = null;
    await r.settle();
    await r.fix(along(330), 90);
    await r.settle();
    assert.equal(r.routes.length, before + 1, "nothing more asked");
    assert.equal(nextOf(r.screen), "Next: Sculpture Garden", "the late route not taken");
  } finally {
    routeHeld = null;
    r.done();
  }
});

test("on a fixed route a later stop's card has no Make next", async () => {
  const r = await rideThrough(JUMP, JUMP_NAMES, undefined, true);
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    await openPin(r, "Botanic Garden");
    assert.equal(r.screen.all("button", "Make next").length, 0);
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

test("a stop with details: a small mark on the Next button, its name says so, and the card shows the list as text", async () => {
  const points = [along(0), along(1000), along(2000)];
  VIA_MARKS.setDetails(points[1], "Milk\nEggs\n<b>Bread</b> https://example.com");
  const r = await rideThrough(points, { 1: "Grocery" });
  try {
    for (let m = 0; m <= 300; m += 15) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), "Next: Grocery", "the words on the line unchanged");
    const next = r.screen.button(/^Next stop: Grocery, .*\. Open stop to see its details$/);
    assert.ok(next.querySelector("svg.ride-togo-details"), "a small note mark");
    await click(next);
    const card = r.screen.dialog("Grocery");
    const details = r.screen.get("region", "Stop details");
    assert.ok(card.contains(details));
    assert.equal(details.textContent, "Milk\nEggs\n<b>Bread</b> https://example.com", "line breaks kept, the text as typed");
    assert.equal(details.querySelector("b, a, script"), null, "never HTML, never a link");
  } finally {
    r.done();
  }
});

test("coming up on a stop with details, its whole text opens under the Next line, read politely, and closes once it is reached", async () => {
  const points = [along(0), along(1000), along(2000)];
  const list = "Intervals: 4 x 3 min at threshold, 2 min easy between.\nThen milk, eggs and bread at the market on the corner.";
  VIA_MARKS.setDetails(points[1], list);
  const r = await rideThrough(points, { 1: "Grocery" });
  const ahead = () => r.screen.all("region", "Stop details");
  try {
    for (let m = 0; m <= 800; m += 50) await r.fix(along(m), 90);
    assert.equal(ahead().length, 0, "200 m out: only the Next line");
    await r.fix(along(870), 90);
    const [shown] = ahead();
    assert.ok(shown, "within about 500 ft the details show");
    assert.equal(shown.textContent, list, "the whole text, line breaks kept, not cut short");
    assert.equal(shown.closest("[aria-live]"), null, "not a live region: said once as it opens (below), never read again");
    assert.equal(shown.getAttribute("tabindex"), "0", "a region the rider can move to and read");
    assert.equal(r.screen.all("dialog").length, 0, "no pop-up over the map");
    assert.equal(nextOf(r.screen), "Next: Grocery");
    for (let m = 900; m <= 1150; m += 25) await r.fix(along(m), 90);
    assert.equal(nextOf(r.screen), null, "reached: Next moves on to the end");
    assert.equal(ahead().length, 0, "and the details close");
  } finally {
    r.done();
  }
});

test("the details close when the stop is marked done, and stay closed for a next stop without any", async () => {
  const points = [along(0), along(1000), along(2000), along(3000)];
  VIA_MARKS.setDetails(points[1], "Fill both bottles");
  const r = await rideThrough(points, { 1: "Fountain", 2: "Bike shop" });
  try {
    for (let m = 0; m <= 900; m += 50) await r.fix(along(m), 90);
    assert.equal(r.screen.get("region", "Stop details").textContent, "Fill both bottles");
    await click(r.screen.button(/^Next stop: Fountain/));
    await click(r.screen.button("Mark done"));
    assert.equal(nextOf(r.screen), "Next: Bike shop");
    assert.equal(r.screen.all("region", "Stop details").length, 0);
  } finally {
    r.done();
  }
});

test("coming up on a stop with details, the voice says the stop and the first line only; a screen reader hears it all once", async () => {
  const points = [along(0), along(1000), along(2000)];
  const list = "Intervals: 4 x 3 min at threshold.\nThen milk, eggs and bread at the market on the corner.";
  VIA_MARKS.setDetails(points[1], list);
  const speak = rideVoice.speak;
  const said: string[] = [];
  rideVoice.speak = (text: string) => void said.push(text);
  const voice = await rideThrough(points, { 1: "Grocery" });
  try {
    for (let m = 0; m <= 900; m += 50) await voice.fix(along(m), 90);
    assert.deepEqual(said.filter((text) => text.includes("Intervals")), ["Next: Grocery. Intervals: 4 x 3 min at threshold."]);
    assert.ok(!said.some((text) => text.includes("milk")), "the rest stays on the screen");
    assert.ok(!voice.screen.all("status").some((s) => s.textContent?.includes("Intervals")), "the voice only: not the screen reader too");
  } finally {
    rideVoice.speak = speak;
    voice.done();
  }
  said.length = 0;
  rideVoice.speak = (text: string) => void said.push(text);
  const reader = await rideThrough(points, { 1: "Grocery" }, undefined, false, { output: "screen-reader", verbosity: "full", chosen: true });
  try {
    for (let m = 0; m <= 900; m += 50) await reader.fix(along(m), 90);
    const heard = reader.screen.all("status").filter((s) => s.textContent?.includes("Intervals"));
    assert.equal(heard.length, 1, "one polite region says it");
    assert.equal(heard[0].textContent?.trim(), `Next: Grocery. ${list}`);
    assert.ok(!said.some((text) => text.includes("Intervals")), "no voice with the screen reader chosen");
  } finally {
    rideVoice.speak = speak;
    reader.done();
  }
});

test("once open, a stop's details stay open while the fix jitters back out past 500 ft, and are said once", async () => {
  const points = [along(0), along(1000), along(2000)];
  VIA_MARKS.setDetails(points[1], "Ring the bell at the gate");
  const speak = rideVoice.speak;
  const said: string[] = [];
  rideVoice.speak = (text: string) => void said.push(text);
  const r = await rideThrough(points, { 1: "Farm stand" });
  const ahead = () => r.screen.all("region", "Stop details");
  try {
    for (let m = 0; m <= 800; m += 50) await r.fix(along(m), 90);
    await r.fix(along(870), 90);
    assert.equal(ahead().length, 1, "open within about 500 ft");
    for (const m of [835, 860, 830, 845]) {
      await r.fix(along(m), 90);
      assert.equal(ahead().length, 1, `still open at ${1000 - m} m`);
    }
    await r.fix(along(880), 90);
    assert.equal(said.filter((text) => text.includes("Ring the bell at the gate")).length, 1, "said once");
    for (let m = 900; m <= 1150; m += 25) await r.fix(along(m), 90);
    assert.equal(ahead().length, 0, "reached: closed");
  } finally {
    rideVoice.speak = speak;
    r.done();
  }
});

/** The cue card's big line and its small print, as shown (aria-hidden: the screen reader has the whole sentence). */
const cardOf = (screen: { container: Element }) => {
  const big = screen.container.querySelector(".cue-next .cue-text [aria-hidden]");
  const small = screen.container.querySelector(".cue-next .cue-more");
  return {
    big: big?.textContent ?? null,
    small: small?.textContent ?? null,
    bigArrow: big?.querySelector("svg.cue-side-arrow")?.getAttribute("class") ?? null,
    smallArrow: small?.querySelector("svg.cue-side-arrow")?.getAttribute("class") ?? null,
  };
};

test("the end's card says only its side, with an arrow that way, never cut; a screen reader hears the whole sentence (Stephen, 2026-12-16)", async () => {
  sides = { end: "right" };
  const r = await rideThrough([along(0), along(1000)]);
  try {
    for (let m = 0; m <= 900; m += 15) await r.fix(along(m), 90);
    const card = cardOf(r.screen);
    assert.equal(card.big, "On your right");
    assert.match(card.bigArrow ?? "", /cue-side-arrow-right/, "an arrow pointing right beside the words");
    // The arrow keeps its side in a right-to-left language; the words keep their own direction.
    const sideBox = r.screen.container.querySelector(".cue-next .cue-side");
    assert.equal(sideBox?.getAttribute("dir"), "ltr");
    assert.equal(sideBox?.querySelector("span")?.getAttribute("dir"), "auto");
    assert.equal(card.smallArrow, null);
    assert.doesNotMatch(card.big ?? "", /end of the route|…/);
    assert.ok(r.screen.container.querySelector(".cue-next .cue-text-side"), "out of the two-line clamp");
    assert.match(r.screen.text(), /The end of the route\. Destination on your right\./);
  } finally {
    r.done();
    sides = {};
  }
});

test("the end with no side known says so as before, with no arrow; its small print there, empty, so the card keeps its height", async () => {
  const r = await rideThrough([along(0), along(1000)]);
  try {
    for (let m = 0; m <= 900; m += 15) await r.fix(along(m), 90);
    const card = cardOf(r.screen);
    // The full stop goes from the shown words only; a screen reader has the whole sentence.
    assert.equal(card.big, "The end of the route");
    assert.match(r.screen.text(), /The end of the route\./);
    assert.equal(card.bigArrow, null);
    assert.equal(card.small, "", "the small print's line is there, empty");
  } finally {
    r.done();
  }
});

test("a stop's side: a named stop's small print 'Stop 1 · on your left' with a left arrow; an unnamed one's side large", async () => {
  sides = { legs: ["left", null] };
  const points = [along(0), VIA_MARKS.named(along(1000), "Joe's Coffee"), along(2000)];
  const named = await rideThrough(points, { 1: "Joe's Coffee" });
  try {
    for (let m = 0; m <= 900; m += 15) await named.fix(along(m), 90);
    const card = cardOf(named.screen);
    assert.equal(card.big, "Joe's Coffee");
    assert.equal(card.small, "Stop 1 · on your left");
    assert.match(card.smallArrow ?? "", /cue-side-arrow-left/);
    assert.ok(named.screen.container.querySelector(".cue-next .cue-more-side"), "out of the one-line clamp");
  } finally {
    named.done();
  }
  const unnamed = await rideThrough([along(0), along(1000), along(2000)]);
  try {
    for (let m = 0; m <= 900; m += 15) await unnamed.fix(along(m), 90);
    const card = cardOf(unnamed.screen);
    assert.equal(card.big, "On your left");
    assert.match(card.bigArrow ?? "", /cue-side-arrow-left/);
    assert.equal(card.small, "Stop 1", "no full stop, as the named stop's 'Stop 1 · on your left' has none");
  } finally {
    unnamed.done();
    sides = {};
  }
});

// Started away from the start, the way there first: the planned route is put back near the start, but not over what the
// rider changed on the way.
const START_SAID = /You are at the start of the ride/;
async function toTheStart(change?: (r: Awaited<ReturnType<typeof rideThrough>>) => Promise<void>) {
  const r = await rideThrough([along(0), along(1000, 500), along(2000), along(3000)], { 1: "Garden", 2: "Market" }, undefined, false, readRidePrefs(null), true);
  await r.fix(along(0, -900), 0);
  await click(r.screen.button("Go to the start"));
  await r.settle();
  for (let n = -885; n <= -600; n += 15) await r.fix(along(0, n), 0);
  const asked = r.routes.length;
  if (change) {
    await change(r);
    await r.settle();
    assert.ok(r.routes.length > asked, "the change is planned");
  }
  // Within 200 m of the start, before the ride is off the route put back there.
  for (let n = -585; n <= -180; n += 15) await r.fix(along(0, n), 0);
  await r.settle();
  return r;
}
/** The route on the map, whether it passes a point. */
const passes = (r: { views: RideView[] }, p: LonLat) => r.views[r.views.length - 1].route.geometry.coordinates.some((c) => haversineM(c as LonLat, p) < 5);

test("reaching the start with nothing changed, the planned route is back", async () => {
  const r = await toTheStart();
  try {
    assert.match(r.screen.text(), START_SAID);
    assert.ok(haversineM(r.views[r.views.length - 1].route.geometry.coordinates[0] as LonLat, along(0)) < 5, "from its own start");
    assert.ok(passes(r, along(1000, 500)));
  } finally {
    r.done();
  }
});

test("a stop skipped on the way to the start stays skipped once there, the start still the next stop", async () => {
  const r = await toTheStart(async (ride) => {
    const view = ride.views[ride.views.length - 1];
    const garden = view.stops?.find((s) => s.name === "Garden");
    assert.ok(garden && view.onStop);
    await act(async () => view.onStop?.(garden));
    await click(ride.screen.button(/^Skip/));
  });
  try {
    assert.ok(!passes(r, along(1000, 500)), "not ridden to again");
    assert.ok(passes(r, along(2000)), "the other stop is kept");
    assert.equal(nextOf(r.screen), "Next: Stop 1 of 3", "the start");
    assert.doesNotMatch(r.screen.text(), START_SAID);
  } finally {
    r.done();
  }
});

for (const [press, inMore] of [[/^Less traffic/, true], [/^Go round/, false]] as const) {
  test(`${press.source.slice(1)} pressed on the way to the start: its route stays once there`, async () => {
    const r = await toTheStart(async (ride) => {
      if (inMore) await click(ride.screen.button(/^More: /));
      await click(ride.screen.all("button", press)[0]);
    });
    try {
      assert.doesNotMatch(r.screen.text(), START_SAID);
      assert.ok(haversineM(r.views[r.views.length - 1].route.geometry.coordinates[0] as LonLat, along(0, -600)) < 20, "the route planned from the press");
      assert.equal(nextOf(r.screen), "Next: Stop 1 of 3", "the start");
    } finally {
      r.done();
    }
  });
}

test("Less traffic still being planned as the rider reaches the start: its route is taken, not dropped", async () => {
  let answer = () => {};
  const r = await rideThrough([along(0), along(3000)], {}, undefined, false, readRidePrefs(null), true);
  try {
    await r.fix(along(0, -900), 0);
    await click(r.screen.button("Go to the start"));
    await r.settle();
    for (let n = -885; n <= -225; n += 15) await r.fix(along(0, n), 0);
    routeHeld = new Promise((resolve) => (answer = resolve));
    await click(r.screen.button(/^More: /));
    await click(r.screen.button(/^Less traffic/));
    for (let n = -210; n <= -150; n += 15) await r.fix(along(0, n), 0);
    answer();
    await r.settle();
    await r.fix(along(0, -135), 0);
    assert.doesNotMatch(r.screen.text(), START_SAID);
    assert.ok(haversineM(r.views[r.views.length - 1].route.geometry.coordinates[0] as LonLat, along(0, -225)) < 20);
  } finally {
    routeHeld = null;
    answer();
    r.done();
  }
});

test("a water stop still being planned as the rider reaches the start: it is taken, not dropped", async () => {
  let answer = () => {};
  const tap = along(300, -200);
  const r = await rideThrough([along(0), along(3000)], {}, undefined, false, readRidePrefs(null), true, async () => [{ id: "n1", lon: tap[0], lat: tap[1], water: "p" }]);
  try {
    await r.fix(along(0, -900), 0);
    await click(r.screen.button("Go to the start"));
    await r.settle();
    for (let n = -885; n <= -225; n += 15) await r.fix(along(0, n), 0);
    await click(r.screen.button(/^Detour:/));
    await click(r.screen.button("Water"));
    await r.settle();
    routeHeld = new Promise((resolve) => (answer = resolve));
    await click(r.screen.all("button", /^Detour here: /)[0]);
    for (let n = -210; n <= -150; n += 15) await r.fix(along(0, n), 0);
    answer();
    await r.settle();
    await r.fix(along(0, -135), 0);
    assert.doesNotMatch(r.screen.text(), START_SAID);
    assert.ok(passes(r, tap), "by way of the water");
  } finally {
    routeHeld = null;
    answer();
    r.done();
  }
});
