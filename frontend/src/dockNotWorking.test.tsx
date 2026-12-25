// "Dock not working" at the pick-up dock (Stephen, 2026-12-25), through the whole page: what it asks for, and the new walk.
import { after, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp } from "./testSupport/openApp.ts";
import { click, onComputer } from "./testSupport/render.ts";
import { at, bikeshareRoute, LINE_M } from "./testSupport/shareRide.ts";
import { startDials } from "./lib/dials.ts";
import { keepLeftRide, RIDE_RESUME_KEY } from "./lib/rideResume.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { TRIP_CHECK_MS } from "./lib/tripCheck.ts";
import type { RouteResponse, TransitStep } from "./lib/api.ts";

const real = Object.getOwnPropertyDescriptor(navigator, "geolocation");
after(() => real && Object.defineProperty(navigator, "geolocation", real));

test("Dock not working: planned again from here without that dock, then without both; the change is shown", async () => {
  onComputer(false);
  let send: ((position: unknown) => void) | null = null;
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: typeof send) => ((send = ok), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  const first = bikeshareRoute();
  const points = [at(-40, 260), at(LINE_M, -300)];
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
  keepLeftRide({ route: first, points, loop: false, preset: "bikeshare", dials: startDials("bikeshare"), fixed: false, wholeTrip: true }, VIA_MARKS, Date.now(), store);
  const start = first.bikeshare!.start;
  const docks = [
    { id: "d1", name: start.name, lon: start.lon, lat: start.lat },
    { id: "d2", name: "Second Dock", lon: at(0, 120)[0], lat: at(0, 120)[1] },
    { id: "d3", name: "Third Dock", lon: at(0, 240)[0], lat: at(0, 240)[1] },
  ];
  const page = await openApp({
    stored: { [RIDE_RESUME_KEY]: kept.get(RIDE_RESUME_KEY)! },
    answer: (path, body) => {
      if (path.startsWith("/api/bikeshare/docks")) return { availability: "live", as_of: null, docks: docks.map((d) => ({ ...d, operator: "cabi", classic: 5, ebikes: 1, docks: 5, closed: false, app_links: {} })), free_bikes: [], operators: [], credit: [] };
      const gone = (body as { avoid_stations?: string[] } | null)?.avoid_stations;
      if (path !== "/api/route" || !gone) return null;
      const to = docks.find((d) => !gone.includes(d.id))!;
      const from = (body as { points: number[][] }).points[0];
      return { ...first, bikeshare: { ...first.bikeshare!, start: { ...start, name: to.name, lon: to.lon, lat: to.lat }, walk_start: { ...first.bikeshare!.walk_start!, to: to.name, geometry: { type: "LineString", coordinates: [from, [to.lon, to.lat]] } } }, geometry: { ...first.geometry, coordinates: [[to.lon, to.lat], ...first.geometry.coordinates.slice(1)] } };
    },
  });
  const fix = (p: number[]) =>
    act(async () => {
      send!({ coords: { longitude: p[0], latitude: p[1], accuracy: 6, heading: 90, speed: 1.4 }, timestamp: Date.now() });
      await new Promise((resolve) => setTimeout(resolve, 5));
    });
  await click(await page.until(() => page.all("button", "Resume ride")[0]));
  await page.until(() => page.container.querySelector(".cue-card") && send);
  const avoided = () => page.asked.filter((a) => a.path === "/api/route" && a.body?.avoid_stations).map((a) => a.body.avoid_stations);
  for (const [next, all] of [["Second Dock", ["d1"]], ["Third Dock", ["d1", "d2"]]] as const) {
    const here = docks[all.length - 1];
    await fix([here.lon, here.lat]);
    await click(await page.until(() => page.all("button", "Dock not working")[0]));
    await page.until(() => new RegExp(`Changed to ${next}\\.`).test(page.container.textContent ?? ""));
    assert.deepEqual(avoided().at(-1), all);
    assert.match(page.container.querySelector(".cue-card")?.textContent ?? "", new RegExp(next));
  }
  await page.unmount();
});

test("a bikeshare + transit ride's later checks of its trip leave the broken dock out too", async () => {
  onComputer(false);
  let send: ((position: unknown) => void) | null = null;
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: typeof send) => ((send = ok), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  // The two-minute check, run by hand.
  const checks: (() => void)[] = [];
  const every = globalThis.setInterval;
  const held = ((run: () => void, ms?: number, ...rest: unknown[]) => (ms === TRIP_CHECK_MS ? (checks.push(run), 0) : every(run, ms, ...rest))) as never;
  globalThis.setInterval = held;
  window.setInterval = held;
  const step = (s: Partial<TransitStep>) => ({ text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [], ...s }) as TransitStep;
  const trip = (dock: string, where: number[]) => {
    const steps = [
      step({ mode: "take", to: dock, bike: "classic", coordinates: [at(-40, 260), where] as never }),
      step({ mode: "bikeshare", to: "Eastern Market", route_line: true }),
      step({ mode: "metro", system: "Metro", to: "Federal Triangle", lines: ["Orange Line"], seconds: 600, stops: [{ name: "Eastern Market", point: at(LINE_M), at_s: 0 }, { name: "Federal Triangle", point: at(5000, 4000), at_s: 600 }] as never, coordinates: [at(LINE_M), at(5000, 4000)] as never }),
      step({ mode: "walk", text: "Walk 1 min.", coordinates: [at(5000, 4000), at(5100, 4000)] as never }),
    ];
    const line = bikeshareRoute();
    return { ...line, preset: "bikeshare-transit", bikeshare: undefined, geometry: { ...line.geometry, coordinates: [where, ...line.geometry.coordinates.slice(1)] }, transit: { mode: "bikeshare-transit", key: "k", options: [], steps, departure: null, credits: [], notes: [], live: null } } as unknown as RouteResponse;
  };
  const docks = [{ id: "d1", name: "First Dock", at: at(0) }, { id: "d2", name: "Second Dock", at: at(0, 120) }];
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
  keepLeftRide({ route: trip("First Dock", docks[0].at), points: [at(-40, 260), at(5100, 4000)], loop: false, preset: "bikeshare-transit", dials: startDials("bikeshare-transit"), fixed: false, wholeTrip: true }, VIA_MARKS, Date.now(), store);
  const page = await openApp({
    stored: { [RIDE_RESUME_KEY]: kept.get(RIDE_RESUME_KEY)! },
    answer: (path, body) => {
      if (path.startsWith("/api/bikeshare/docks")) return { availability: "live", as_of: null, docks: docks.map((d) => ({ id: d.id, name: d.name, lon: d.at[0], lat: d.at[1], operator: "cabi", classic: 5, ebikes: 1, docks: 5, closed: false, app_links: {} })), free_bikes: [], operators: [], credit: [] };
      return path === "/api/route" && (body as { points?: unknown }).points ? trip("Second Dock", docks[1].at) : null;
    },
  });
  try {
    const fix = (p: number[]) => act(async () => {
      send!({ coords: { longitude: p[0], latitude: p[1], accuracy: 6, heading: 90, speed: 1.4 }, timestamp: Date.now() });
      await new Promise((resolve) => setTimeout(resolve, 5));
    });
    await click(await page.until(() => page.all("button", "Resume ride")[0]));
    await page.until(() => page.container.querySelector(".cue-card") && send);
    await fix(docks[0].at);
    await click(await page.until(() => page.all("button", "Dock not working")[0]));
    await page.until(() => /Changed to Second Dock\./.test(page.container.textContent ?? ""));
    await fix(at(0, 60));
    const before = page.asked.length;
    await act(async () => checks.at(-1)!());
    await page.until(() => page.asked.slice(before).some((a) => a.path === "/api/route"));
    assert.deepEqual(page.asked.slice(before).find((a) => a.path === "/api/route")!.body.avoid_stations, ["d1"]);
  } finally {
    globalThis.setInterval = every;
    window.setInterval = every as never;
    await page.unmount();
  }
});
