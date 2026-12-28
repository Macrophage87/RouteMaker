// Waiting to board in the phone app with the screen locked (the owner, 2026-12-24: "Can the lock screen card also show
// time till next train or bus", "when waiting"): the page is hidden, the live times are still read, and the lock
// screen's card is given the minutes. The app's bridge is there before anything loads, as Capacitor puts it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import type { RouteResponse, TransitStep } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";

const cards: { title: string; body: string; arrow: string }[] = [];
let locate: ((data: unknown) => void) | null = null;
(globalThis as { Capacitor?: unknown }).Capacitor = {
  isNativePlatform: () => true,
  getPlatform: () => "android",
  isPluginAvailable: (name: string) => ["BackgroundGeolocation", "TextToSpeech", "LocalNotifications", "RouteMakerRideCue"].includes(name),
  nativePromise: async (plugin: string, method: string, options: never) => {
    if (plugin === "RouteMakerRideCue" && method === "show") cards.push(options);
    return method === "requestPermissions" ? { location: "granted", display: "granted" } : undefined;
  },
  nativeCallback: (_plugin: string, _method: string, _options: unknown, callback: (data: unknown) => void) => {
    locate = callback;
    return "watch";
  },
};
const { render } = await import("./testSupport/render.ts");
const { RideMode } = await import("./RideMode.tsx");
const { startDials } = await import("./lib/dials.ts");
const { readRidePrefs } = await import("./lib/rideOutput.ts");
const { rideLegOf } = await import("./lib/rideTrip.ts");
const { TIMES_TTL_MS } = await import("./lib/stationTimes.ts");

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
const at = (east: number): LonLat => [-77.05 + east / KX, 38.9];
const line = (a: number, b: number, n: number) => Array.from({ length: n + 1 }, (_, i) => at(a + ((b - a) * i) / n));
const transit = (mode: string, system: string, name: string, toward: string, names: string[], from: number, to: number): TransitStep =>
  ({
    mode, system, lines: [name], toward, to: names[names.length - 1], text: `Board the ${name} toward ${toward}.`, seconds: 240, wait_s: 120, every_min: 6,
    with_bike: true, route_line: false, turns: [], coordinates: line(from, to, 2), stops: line(from, to, 2).map((point, i) => ({ name: names[i], point, after_s: i * 120 })),
  }) as unknown as TransitStep;
/** A ride to a station, the Orange Line, and a change to bus B10. */
const ROUTE = {
  preset: "bike-transit", variant: "standard", geometry: { type: "LineString", coordinates: line(0, 400, 10) }, distance_m: 400, duration_s: 100, climb_m: 0, descent_m: 0,
  stress_m: {}, attribution: [], leg_ends: [10], steps: [], stress_spans: [{ from_m: 0, to_m: 400, tier: 1, facility: null }],
  description: [{ kind: "stretch", from_m: 0, to_m: 400, from_mi: 0, to_mi: 0.25, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" }],
  transit: {
    mode: "bike-transit", key: "k", options: [], departure: null, credits: [], notes: [], direct: false,
    steps: [
      { mode: "ride", text: "Ride 2 min to Eastern Market.", seconds: 60, wait_s: 0, to: null, lines: [], system: null, with_bike: true, route_line: true, coordinates: [], turns: [] },
      transit("metro", "Metro", "Orange Line", "Vienna", ["Eastern Market", "Capitol South", "Metro Center"], 400, 4400),
      transit("bus", "Metrobus", "B10", "Union Station", ["Metro Center", "7th St", "K St"], 4400, 8400),
    ],
  },
} as unknown as RouteResponse;

test("the phone locked at the stop: the train's live minutes go on, then the bus's after the change, and no more reads once on board", async () => {
  const real = { fetch: globalThis.fetch, now: Date.now, every: window.setInterval };
  let clock = Date.parse("2026-12-24T17:15:00Z");
  Date.now = () => clock;
  let trainMin = 9;
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    if (!String(url).includes("station-times")) return new Response("{}", { status: 503 });
    asked.push(String(url));
    const bus = String(url).includes("bus=1");
    const live = { station: "Eastern Market", trains: [{ line: "Orange Line", toward: "Vienna", minutes: [trainMin, 15], when: "" }], elevators: [], alerts: [], credit: "Data: WMATA", as_of: new Date(clock).toISOString() };
    // The other way's bus and another line's are sooner: never the rider's.
    const bus10 = (toward: string, name: string, minutes: number[]) => ({ system: "Metrobus", mode: "bus", line: name, toward, minutes, times: [], credit: "Data: WMATA" });
    const arrivals = [bus10("Anacostia", "B10", [1]), bus10("Union Station", "B20", [2]), bus10("Union Station", "B10", [5, 17])];
    return new Response(JSON.stringify({ service_day: "2026-12-24", source: "scheduled", lines: [], live: bus ? null : live, arrivals: bus ? arrivals : [] }), { status: 200 });
  }) as typeof fetch;
  // The page's own timers, run by hand as the clock goes.
  const timers = new Map<number, { run: () => void; every: number; due: number }>();
  let ids = 1_000_000;
  const clear = window.clearInterval;
  window.setInterval = ((run: () => void, every: number) => (timers.set((ids += 1), { run, every, due: clock + every }), ids)) as never;
  window.clearInterval = ((id: number) => void (timers.delete(id) || clear(id))) as never;
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  /** `seconds` go by, a second at a time. */
  const pass = async (seconds: number) => {
    for (let i = 0; i < seconds; i += 1) {
      clock += 1000;
      await act(async () => {
        for (const timer of [...timers.values()]) {
          if (timer.due > clock) continue;
          timer.due = clock + timer.every;
          timer.run();
        }
        await settle();
      });
    }
  };
  const fix = async (east: number, seconds = 10) => {
    await pass(seconds);
    await act(async () => {
      locate?.({ longitude: at(east)[0], latitude: at(east)[1], accuracy: 8, speed: 3, bearing: null, time: clock });
      await settle();
    });
  };
  try {
    const leg = rideLegOf(ROUTE, [at(0), at(8400)], false);
    const nothing = () => {};
    await render(
      <RideMode route={ROUTE} points={leg.points} loop={false} preset={leg.preset} dials={startDials("default")} trip={leg.trip} prefs={{ ...readRidePrefs(null), output: "neither" }}
        onPrefs={nothing} follow onFollow={nothing} headingUp={false} onHeadingUp={nothing} textSize="normal" onTextSize={nothing} onView={nothing} onEnd={nothing} />,
    );
    await act(settle);
    for (const m of [0, 100, 200, 300, 400]) await fix(m);
    assert.equal(asked.length, 1);
    assert.equal(cards.at(-1)?.title, "9 min · Orange Line");
    // Over the three minutes a reading lasts, still at the stop: read again, no more often than an answer is kept.
    trainMin = 4;
    const from = asked.length;
    await pass(195);
    assert.equal(cards.at(-1)?.title, "4 min · Orange Line");
    assert.ok(asked.length - from >= 6 && asked.length - from <= 195_000 / TIMES_TTL_MS, `${asked.length - from} reads in 195 s`);
    // On the train: no reads.
    await fix(1200, 40);
    await fix(1600, 20);
    assert.match(cards.at(-1)!.title, /^Get off in /);
    const boarded = asked.length;
    for (const m of [2400, 3400, 4350]) await fix(m, 60);
    assert.equal(asked.slice(boarded).filter((url) => !url.includes("bus=1")).length, 0);
    // Changed to the bus: its live minutes, the way it goes.
    assert.equal(cards.at(-1)?.title, "Get off here: Metro Center.");
    for (let i = 0; i < 3; i += 1) await fix(4400, 25);
    assert.equal(cards.at(-1)?.title, "5 min · B10");
    assert.equal(cards.at(-1)?.body, "B10 toward Union Station\nGet off at K St");
    assert.equal(cards.at(-1)?.arrow, "bus");
  } finally {
    globalThis.fetch = real.fetch;
    Date.now = real.now;
    window.setInterval = real.every;
    window.clearInterval = clear;
  }
});
