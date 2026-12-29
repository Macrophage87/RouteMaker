// Ride the rest after a bus, through the whole page: planned once while the rider may still be on it and begun as they
// ride off, or, a closure on its line, said and ridden only on a second press (App.tsx rideRest).
import { after, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { startDials } from "./lib/dials.ts";
import { haversineM, type LonLat } from "./lib/geo.ts";
import type { OnwardState } from "./lib/onward.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { keepLeftRide, RIDE_RESUME_KEY } from "./lib/rideResume.ts";
import { openApp } from "./testSupport/openApp.ts";
import { click, onComputer } from "./testSupport/render.ts";
import { GOAL, HOME, spot, straight, trainRoute } from "./testSupport/trainRide.tsx";

const real = { now: Date.now, geo: Object.getOwnPropertyDescriptor(navigator, "geolocation") };
after(() => {
  Date.now = real.now;
  if (real.geo) Object.defineProperty(navigator, "geolocation", real.geo);
});

/** On the bus to Penn, resumed in the page between its last two stops. `closed`: the road closed on the ride after it. */
async function onTheBus(closed: string | null = null, plan: ((points: LonLat[]) => unknown) | null = null) {
  onComputer(false);
  let at = real.now();
  Date.now = () => at;
  let send: ((position: unknown) => void) | null = null;
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: typeof send) => ((send = ok), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  const past = { index: 0, since: at - 420_000, walk: null, board: { since: at - 420_000, boardedAt: at - 360_000, at: 1, left: 1, atSince: at - 60_000, fixAt: at - 1000, saidNext: false, saidOff: false, done: false } } as OnwardState;
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
  keepLeftRide({ route: trainRoute("bus"), points: [HOME, GOAL], loop: false, preset: "bike-transit", dials: startDials("bike-transit"), fixed: false, wholeTrip: true, past }, VIA_MARKS, at, store);
  const page = await openApp({
    stored: { [RIDE_RESUME_KEY]: kept.get(RIDE_RESUME_KEY)! },
    answer: (path, body) => {
      if (path === "/api/closures/check") return { closures: closed ? [{ id: "c1", road: closed }] : [], unchecked: null, notices: [] };
      const points = (body as { points?: LonLat[] } | null)?.points;
      return path === "/api/route" && points ? (plan ?? straight)(points) : null;
    },
  });
  const fix = async (point: LonLat, speed: number) => {
    at += 1000;
    await act(async () => {
      send!({ coords: { longitude: point[0], latitude: point[1], accuracy: 6, heading: null, speed }, timestamp: at });
      await new Promise((resolve) => setTimeout(resolve, 2));
    });
  };
  const go = async (from: LonLat, to: LonLat, speed: number) => {
    const n = Math.max(1, Math.round(haversineM(from, to) / speed));
    for (let i = 1; i <= n; i += 1) await fix([from[0] + ((to[0] - from[0]) * i) / n, from[1] + ((to[1] - from[1]) * i) / n], speed);
  };
  await click(await page.until(() => page.all("button", "Resume ride")[0]));
  await page.until(() => page.container.querySelector(".cue-card") && send);
  const card = () => page.container.querySelector(".cue-card")?.textContent ?? "";
  return { page, fix, go, card, planned: () => page.asked.filter((a) => a.path === "/api/route").length };
}

test("the ride after the bus is planned once at the stop, under Get off here, and begun as the rider rides off", async () => {
  const r = await onTheBus();
  try {
    await r.go(spot(-1500), spot(0), 11);
    for (let i = 0; i < 40; i += 1) await r.fix(spot(0), 0);
    await r.page.until(() => r.planned() === 1);
    assert.match(r.card(), /Get off here: Penn/);
    await r.page.until(() => r.page.all("button", "Ride the rest").length > 0);
    await r.go(spot(0), spot(0, 130), 4);
    await r.page.until(() => !/Get off here/.test(r.card()));
    assert.equal(r.planned(), 1, "the one planned at the stop");
    assert.equal(r.page.all("button", "Ride the rest").length, 0);
  } finally {
    await r.page.unmount();
  }
});

test("a closure on the ride after the bus: said, and ridden only when Ride the rest is pressed again", async () => {
  const r = await onTheBus("K Street");
  try {
    await r.go(spot(-1500), spot(0), 11);
    for (let i = 0; i < 40; i += 1) await r.fix(spot(0), 0);
    await click(await r.page.until(() => r.page.all("button", "Ride the rest")[0]));
    await r.page.until(() => /Closed on the way: K Street\. Press Ride the rest again to ride anyway\./.test(r.page.text()));
    const before = r.planned();
    await click(r.page.button("Ride the rest"));
    await r.page.until(() => r.page.all("button", "Ride the rest").length === 0);
    assert.equal(r.planned(), before, "the one held");
    assert.doesNotMatch(r.card(), /Get off here/);
  } finally {
    await r.page.unmount();
  }
});

for (const how of ["rides off", "presses Ride the rest"])
  for (const early of ["in late", "refused"])
    test(`the ride after the bus still being planned as the rider ${how}, its answer ${early}: waited for, one plan at a time as the server has it`, async () => {
      let running = 0;
      let overlapped = 0;
      let release: (() => void) | null = null;
      const refused = (status: number) => new Response(JSON.stringify({ error: "Try again shortly." }), { status, headers: { "Content-Type": "application/json" } });
      const r = await onTheBus(null, async (points) => {
        if (running > 0) return (overlapped += 1), refused(429);
        running += 1;
        const first = !release;
        if (first) await new Promise<void>((ok) => (release = ok));
        running -= 1;
        return first && early === "refused" ? refused(503) : straight(points);
      });
      try {
        await r.go(spot(-1500), spot(0), 11);
        for (let i = 0; i < 40; i += 1) await r.fix(spot(0), 0);
        const pressed = how !== "rides off";
        if (pressed) await click(await r.page.until(() => r.page.all("button", "Ride the rest")[0]));
        else await r.go(spot(0), spot(0, 60), 4);
        await r.page.wait(50);
        assert.equal(r.planned(), 1);
        release!();
        await r.page.until(() => r.page.all("button", "Ride the rest").length === 0);
        await r.go(spot(0, pressed ? 0 : 60), spot(0, 260), 4);
        assert.doesNotMatch(r.card(), /Get off here/);
        // Nothing was asked for while the first was being planned; planned afresh only where that failed (lib/api.ts tries a 503 once more itself).
        assert.equal(overlapped, 0);
        if (early === "in late") assert.equal(r.planned(), 1);
      } finally {
        await r.page.unmount();
      }
    });
