/**
 * A Bikeshare trip ridden through Ride mode in tests: a walk to a dock, a line due east to a second dock and a walk on,
 * its fixes sent by hand a second apart, its docks' counts served from `docks`.
 */
import { act, createElement } from "react";
import { RideMode } from "../RideMode.tsx";
import type { BikesharePlan, RouteResponse } from "../lib/api.ts";
import { startDials } from "../lib/dials.ts";
import { METRES_PER_MILE } from "../lib/format.ts";
import type { LonLat } from "../lib/geo.ts";
import { readRidePrefs } from "../lib/rideOutput.ts";
import { rideLegOf } from "../lib/rideTrip.ts";
import { render } from "./render.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` metres along the line and `north` metres off it. */
export const at = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
export const LINE_M = 2000;
export const PICKUP = "4th & E St NW";
export const DROPOFF = "Union Station";

const between = (a: LonLat, b: LonLat, n: number): LonLat[] => Array.from({ length: n + 1 }, (_, i) => [a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]);

export function lineRoute(from: LonLat, to: LonLat, preset: string, extra: Partial<RouteResponse> = {}): RouteResponse {
  const metres = Math.max(1, Math.hypot((to[0] - from[0]) * KX, (to[1] - from[1]) * 111_195));
  const n = Math.max(1, Math.round(metres / 50));
  const text = "A Street";
  return {
    preset,
    variant: "standard",
    geometry: { type: "LineString", coordinates: between(from, to, n) },
    distance_m: metres,
    duration_s: metres / 4,
    climb_m: 0,
    descent_m: 0,
    stress_m: {},
    attribution: [],
    leg_ends: [n],
    description: [{ kind: "stretch", from_m: 0, to_m: metres, from_mi: 0, to_mi: metres / METRES_PER_MILE, street: text, tier: 1, facility: null, turn: null, text }],
    stress_spans: [{ from_m: 0, to_m: metres, tier: 1, facility: null }],
    steps: [],
    ...extra,
  } as unknown as RouteResponse;
}

const dock = (name: string, p: LonLat, n = 5) => ({ kind: "dock", name, lon: p[0], lat: p[1], availability: "known", bikes_available: n, docks_available: n });

/** The walk comes from the north, round a corner 40 m from the dock. */
export function bikeshareRoute(bike: "classic" | "ebike" = "classic", walkEnd: LonLat = at(LINE_M, -300)): RouteResponse {
  const plan = {
    bike,
    ending: "dock",
    start: dock(PICKUP, at(0), 24),
    end: dock(DROPOFF, at(LINE_M)),
    walk_start: { geometry: { type: "LineString", coordinates: [at(-40, 260), at(-40), at(0)] }, distance_m: 300, duration_s: 240, to: PICKUP },
    walk_end: { geometry: { type: "LineString", coordinates: [at(LINE_M), walkEnd] }, distance_m: 300, duration_s: 240, to: "the finish" },
  } as unknown as BikesharePlan;
  return lineRoute(at(0), at(LINE_M), "bikeshare", { bikeshare: plan });
}

export interface Counts {
  name: string;
  at: LonLat;
  classic?: number;
  ebikes?: number;
  docks?: number;
}

export async function shareRide(route: RouteResponse, options: { docks?: () => Counts[]; more?: Record<string, unknown>; points?: LonLat[]; now?: number } = {}) {
  const real = { fetch: globalThis.fetch, now: Date.now };
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const looks: number[] = [];
  const routed: Array<{ points: LonLat[]; preset: string }> = [];
  const bodies: { url: string; body: any }[] = [];
  const start = options.now ?? Date.parse("2026-12-24T17:15:00Z");
  let clock = start;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    bodies.push({ url: String(url), body });
    if (String(url).startsWith("/api/bikeshare/docks") && options.docks) {
      looks.push(clock);
      const docks = options.docks().map((d) => ({ id: d.name, name: d.name, lon: d.at[0], lat: d.at[1], classic: d.classic ?? 5, ebikes: d.ebikes ?? 5, docks: d.docks ?? 5, closed: false }));
      return json({ availability: "live", as_of: null, docks, free_bikes: [], operators: [], credit: [] });
    }
    if (url === "/api/nearest") return json({ by: "straight_line", places: (body?.points ?? []).slice(1).map(() => ({ distance_m: 400, time_s: 80 })) });
    if (url === "/api/route" && options.docks) {
      routed.push({ points: body.points, preset: body.preset });
      const [from, to] = [body.points[0], body.points[body.points.length - 1]];
      const steps = [{ mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] }];
      return json(lineRoute(from, to, body.preset, body.preset === "walk" ? ({ transit: { mode: "walk", key: "w", options: [], steps, departure: null, credits: [], notes: [] } } as never) : {}));
    }
    return json({}, 503);
  }) as typeof fetch;
  Date.now = () => clock;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const leg = rideLegOf(route, options.points ?? [at(-40, 260), at(LINE_M, -300)], false);
  const nothing = () => {};
  const props = {
    route,
    points: leg.points,
    loop: false,
    preset: leg.preset,
    dials: startDials("bikeshare"),
    trip: leg.trip,
    prefs: { ...readRidePrefs(null), output: "neither" },
    onPrefs: nothing,
    follow: true,
    onFollow: nothing,
    headingUp: false,
    onHeadingUp: nothing,
    textSize: "normal",
    onTextSize: nothing,
    onView: nothing,
    onEnd: nothing,
    geoEnv: geo,
    ...options.more,
  };
  const screen = await render(createElement(RideMode as never, props));
  const said: string[] = [];
  const hear = () => {
    const text = [...screen.all("status"), ...screen.all("alert")].map((s) => s.textContent?.trim()).filter(Boolean).join(" ");
    if (text && text !== said[said.length - 1]) said.push(text);
  };
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  /** A fix `seconds` after the last, at `speed` m/s (null: the phone gives none). */
  const fix = async (point: LonLat, speed: number | null = 0, seconds = 1, accuracy = 8) => {
    clock += seconds * 1000;
    await act(async () => {
      send?.({ coords: { longitude: point[0], latitude: point[1], accuracy, heading: null, speed }, timestamp: clock });
      for (let i = 0; i < 4; i += 1) await settle();
    });
    hear();
  };
  /** Along a path at a steady speed, a fix a second. */
  const go = async (path: LonLat[], speed: number, accuracy = 8) => {
    for (let i = 1; i < path.length; i += 1) {
      const [a, b] = [path[i - 1], path[i]];
      const n = Math.max(1, Math.round(Math.hypot((b[0] - a[0]) * KX, (b[1] - a[1]) * 111_195) / speed));
      for (const p of between(a, b, n).slice(1)) await fix(p, speed, 1, accuracy);
    }
  };
  const card = () => screen.container.querySelector(".cue-card")?.textContent ?? "";
  const dockButton = () => screen.container.querySelector(".ride-dock-button")?.getAttribute("aria-label") ?? null;
  const done = () => {
    globalThis.fetch = real.fetch;
    Date.now = real.now;
  };
  return { screen, fix, go, card, said, heard: () => said.join("\n"), looks, routed, bodies, dockButton, done, start, now: () => clock };
}

/** What this ride left on the device, as a reload would find it; `bike` its share bike, if on one. */
export const leftOnDevice = (): Record<string, any> | null => JSON.parse(localStorage.getItem("routemaker.ride-left") ?? "null");
