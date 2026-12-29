// A train with no fix underground, ridden through RideMode: the live trains its boarding card reads say which one the rider
// is on, and those at the stop to get off when it gets in; with no answer, the timetable (lib/liveRide.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { RideMode, rideVoice } from "./RideMode.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { rideLegOf } from "./lib/rideTrip.ts";
import { clearStationTimes } from "./lib/stationTimes.ts";
import { render } from "./testSupport/render.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
const at = (east: number): LonLat => [-77.05 + east / KX, 38.9];
const line = (a: number, b: number, n: number) => Array.from({ length: n + 1 }, (_, i) => at(a + ((b - a) * i) / n));
const step = (over: object) => ({ seconds: 60, wait_s: 0, to: null, lines: [], system: null, with_bike: true, route_line: false, coordinates: [], turns: [], ...over });
const routeOf = (lastStopS: number) => ({
  preset: "bike-transit", variant: "standard", geometry: { type: "LineString", coordinates: line(0, 400, 10) }, distance_m: 400, duration_s: 100, climb_m: 0, descent_m: 0,
  stress_m: {}, attribution: [], leg_ends: [10], steps: [], stress_spans: [{ from_m: 0, to_m: 400, tier: 1, facility: null }],
  description: [{ kind: "stretch", from_m: 0, to_m: 400, from_mi: 0, to_mi: 0.25, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" }],
  transit: {
    mode: "bike-transit", key: "k", options: [], departure: null, credits: [], notes: [], direct: false,
    steps: [
      step({ mode: "ride", text: "Ride 2 min to Eastern Market.", route_line: true }),
      step({ mode: "metro", system: "Metro", lines: ["Orange Line"], toward: "Vienna", to: "Metro Center", text: "Board the Orange Line toward Vienna.", seconds: 480, wait_s: 180, every_min: 6, coordinates: line(400, 6400, 2), stops: line(400, 6400, 2).map((point, i) => ({ name: ["Eastern Market", "Capitol South", "Metro Center"][i], point, after_s: [0, 240, lastStopS][i] })) }),
    ],
  },
}) as unknown as RouteResponse;

interface Ridden {
  /** So many seconds, with no fix or one a second at this place and speed. */
  pass: (count: number, fix?: LonLat | null, speed?: number) => Promise<void>;
  card: () => string;
  /** Seconds since getting to the station. */
  now: () => number;
  asked: { t: number; stop: string }[];
}

/** Rides to the station, then `ridden`, or no fix for `seconds`, the page `hidden` from and to these; `dueS`: when the trains are due at each stop, by the second after getting there. */
async function noFix(seconds: number, dueS: ((atS: number, stop: "board" | "off") => number[]) | null, hidden: [number, number] | null = null, ridden?: (ride: Ridden) => Promise<void>, lastStopS = 480) {
  const route = routeOf(lastStopS);
  const real = { fetch: globalThis.fetch, now: Date.now, every: window.setInterval, clear: window.clearInterval, speak: rideVoice.speak };
  let clock = Date.parse("2026-12-28T17:00:00Z");
  let there = clock;
  clearStationTimes();
  Date.now = () => clock;
  const said: { t: number; text: string }[] = [];
  const asked: { t: number; stop: string }[] = [];
  const now = () => Math.round((clock - there) / 1000);
  rideVoice.speak = ((text: string) => void said.push({ t: now(), text })) as typeof rideVoice.speak;
  globalThis.fetch = (async (url: string) => {
    if (!String(url).includes("station-times")) return new Response("{}", { status: 503 });
    const stop = String(url).includes(at(400)[0].toFixed(5)) ? "board" : "off";
    asked.push({ t: now(), stop });
    if (!dueS) throw new TypeError("no signal");
    const minutes = dueS(now(), stop).map((s) => Math.round((s - now()) / 60)).filter((m) => m >= 0);
    return new Response(JSON.stringify({ service_day: "", source: "scheduled", lines: [], arrivals: [], live: { station: "", trains: [{ line: "Orange Line", toward: "Vienna", minutes, when: "" }], elevators: [], alerts: [], credit: "", as_of: new Date(clock).toISOString() } }), { status: 200 });
  }) as typeof fetch;
  const timers = new Map<number, { run: () => void; every: number; due: number }>();
  let ids = 1_000_000;
  window.setInterval = ((run: () => void, every: number) => (timers.set((ids += 1), { run, every, due: clock + every }), ids)) as never;
  window.clearInterval = ((id: number) => void (timers.delete(id) || real.clear(id))) as never;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const cards: { t: number; text: string }[] = [];
  const pass = async (count: number, fix: LonLat | null = null, speed = 3) => {
    for (let i = 0; i < count; i += 1) {
      clock += 1000;
      await act(async () => {
        if (fix) send?.({ coords: { longitude: fix[0], latitude: fix[1], accuracy: 8, heading: null, speed }, timestamp: clock });
        for (const timer of [...timers.values()]) if (timer.due <= clock) (timer.due = clock + timer.every), timer.run();
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
      cards.push({ t: now(), text: screen.container.querySelector(".cue-card")?.textContent ?? "" });
    }
  };
  const leg = rideLegOf(route, [at(0), at(6400)], false);
  const nothing = () => {};
  const screen = await render(
    <RideMode route={route} points={leg.points} loop={false} preset={leg.preset} dials={startDials("default")} trip={leg.trip} prefs={{ ...readRidePrefs(null), output: "voice" }}
      onPrefs={nothing} follow onFollow={nothing} headingUp={false} onHeadingUp={nothing} textSize="normal" onTextSize={nothing} onView={nothing} onEnd={nothing} geoEnv={geo as never} />,
  );
  try {
    for (let m = 0; m <= 400; m += 5) await pass(1, at(m));
    there = clock;
    if (ridden) await ridden({ pass, card: () => cards[cards.length - 1].text, now, asked });
    else if (hidden) {
      await pass(hidden[0]);
      Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
      await pass(hidden[1] - hidden[0]);
      Reflect.deleteProperty(document, "visibilityState");
      await pass(seconds - hidden[1]);
    } else await pass(seconds);
    return { said: said.filter(({ t, text }) => t > 0 && /should be|^If still on board/.test(text)), cards, asked: asked.slice(1) };
  } finally {
    Reflect.deleteProperty(document, "visibilityState");
    await screen.unmount();
    globalThis.fetch = real.fetch;
    Date.now = real.now;
    window.setInterval = real.every;
    window.clearInterval = real.clear;
    rideVoice.speak = real.speak;
  }
}
const near = (t: number, want: number) => assert.ok(Math.abs(t - want) <= 45, `${t}, not about ${want}`);

test("no fix from the station on: told by the train itself, 7 min later than the plan had it and held on the way", async () => {
  // One just gone, the next at 7 min (the plan: 3 min), its run 1.5 min longer than the timetable's.
  const { said, asked } = await noFix(1080, (_, stop) => (stop === "board" ? [-20, 420, 840] : [420 + 570, 840 + 570]));
  assert.equal(said.at(-1)?.text.startsWith("Metro Center should be about now. Get off there."), true, JSON.stringify(said));
  near(said.at(-1)!.t, 990);
  // Never the same stop twice in half a minute, and once a minute on board.
  for (const stop of ["board", "off"]) {
    const ts = asked.filter((a) => a.stop === stop).map((a) => a.t);
    assert.ok(ts.length > 3 && ts.slice(1).every((t, i) => t - ts[i] >= (stop === "off" ? 59 : 30)), `${stop}: ${ts}`);
  }
});

test("no fix and no signal: by the timetable, and it says so", async () => {
  const { said } = await noFix(900, null);
  assert.equal(said.at(-1)?.text.startsWith("Metro Center should be about now, by the timetable."), true, JSON.stringify(said));
  near(said.at(-1)!.t, 180 + 480);
});

test("no fix, and slow on the way in: the stop stays first on the card and is said once more as the train after gets in", async () => {
  // Trains at 1.5 and 6.5 min: on the platform between 1 and 2.5 min, either may be theirs.
  const { said, cards } = await noFix(1000, (_, stop) => (stop === "board" ? [90, 390] : []));
  const [first, again, ...more] = said.filter(({ text }) => /^(Metro Center should be about now|If still on board, get off at Metro Center\.)/.test(text));
  assert.ok(first && again && more.length === 0, JSON.stringify(said));
  near(first.t, 90 + 480);
  near(again.t, 390 + 480);
  const between = cards.filter(({ t }) => t > first.t + 1 && t < again.t);
  assert.ok(between.length > 250);
  assert.deepEqual(between.filter(({ text }) => !text.includes("Get off at Metro Center")), []);
});

test("the page hidden: the live trains are not asked for till it is in front again", async () => {
  const { asked } = await noFix(420, (_, stop) => (stop === "board" ? [90, 390] : [570, 870]), [40, 240]);
  const ts = asked.map((a) => a.t);
  assert.equal(ts.filter((t) => t > 41 && t <= 240).length, 0, `${ts}`);
  assert.ok(ts.some((t) => t <= 41) && ts.some((t) => t > 240 && t <= 275), `${ts}`);
});

/** On the train to Capitol South, then off its line at a train's speed: told so on the card. */
async function wrongTrain({ pass, card }: Ridden) {
  for (let m = 400; m <= 3400; m += 25) await pass(1, at(m), 25);
  for (let m = 25; m <= 2000; m += 25) await pass(1, north(m), 25);
  assert.match(card(), /You may have passed Capitol South/);
}
const north = (m: number): LonLat => [at(3400)[0], 38.9 + m / 111_195];
const due = (t: number, stop: "board" | "off") => (stop === "board" ? [t + 60, t + 360] : [570, 870]);

test("on the wrong train: the live trains are not asked for while the card says so, nor once the ride pauses", async () => {
  await noFix(0, due, null, async (ride) => {
    await wrongTrain(ride);
    const told = ride.now();
    await ride.pass(2000, north(2000), 0);
    assert.ok(document.querySelector('[data-resume="ride"]'), "paused to save battery");
    assert.match(ride.card(), /You may have passed Capitol South/);
    assert.deepEqual(ride.asked.filter(({ t }) => t > told), []);
  });
});

test("back at the stop from the wrong train, and no fix after it: the live trains are asked for again", async () => {
  await noFix(0, due, null, async (ride) => {
    await wrongTrain(ride);
    for (let m = 2000; m >= 0; m -= 25) await ride.pass(1, north(m), 25);
    assert.doesNotMatch(ride.card(), /You may have passed/);
    const back = ride.now();
    await ride.pass(180);
    const since = ride.asked.filter(({ t }) => t > back);
    assert.ok(since.length >= 1 && since.every(({ stop }) => stop === "off"), JSON.stringify(since));
  }, 900);
});
