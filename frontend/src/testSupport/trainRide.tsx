/**
 * A made-up trip home, train, destination, ridden through RideMode itself from on board the train: its fixes from its
 * position watch, its clock moved by them, its words as the voice is given them, its planner a fake one that routes
 * straight to the destination. For the tests of what happens as the rider gets off (RideAfterTrain.test.tsx).
 */
import { act, useState, type ComponentProps } from "react";
import { HIDDEN_STOP_MS, RideMode, rideVoice } from "../RideMode.tsx";
import type { RouteResponse, TransitStep } from "../lib/api.ts";
import { startDials } from "../lib/dials.ts";
import { haversineM, type LonLat } from "../lib/geo.ts";
import type { OnwardState } from "../lib/onward.ts";
import { readRidePrefs } from "../lib/rideOutput.ts";
import { VIA_MARKS } from "../lib/pointKinds.ts";
import { forgetLeftRide, keepLeftRide } from "../lib/rideResume.ts";
import { rideLegOf, type RestAnswer } from "../lib/rideTrip.ts";
import type { FromStation } from "../lib/stationQuiet.ts";
import { render } from "./render.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` and `north` metres from the station where the rider gets off. */
export const spot = (east: number, north = 0): LonLat => [-77.0 + east / KX, 38.9 + north / 111_195];
/** Penn, the stop to get off: the train comes from the west; the destination is 3 km north. */
export const PENN = spot(0);
export const GOAL = spot(0, 3000);
export const HOME = spot(-9500);

export function straight(points: readonly LonLat[]): RouteResponse {
  const coordinates: LonLat[] = [points[0]];
  let m = 0;
  for (let i = 1; i < points.length; i += 1) {
    const [a, b] = [points[i - 1], points[i]];
    const steps = Math.max(1, Math.ceil(haversineM(a, b) / 50));
    for (let k = 1; k <= steps; k += 1) coordinates.push([a[0] + ((b[0] - a[0]) * k) / steps, a[1] + ((b[1] - a[1]) * k) / steps]);
    m += haversineM(a, b);
  }
  return {
    preset: "default", variant: "standard", geometry: { type: "LineString", coordinates }, distance_m: m, duration_s: m / 5, climb_m: 0, descent_m: 0,
    stress_m: {}, attribution: [], leg_ends: [coordinates.length - 1], steps: [], stress_spans: [{ from_m: 0, to_m: m, tier: 1, facility: null }],
    description: [{ kind: "stretch", from_m: 0, to_m: m, from_mi: 0, to_mi: m / 1609, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" }],
  } as unknown as RouteResponse;
}

/** A left turn onto `street` this far along a straight route. */
function withTurn(route: RouteResponse, atM: number, street: string): RouteResponse {
  const [first] = route.description!;
  const turn = { movement: "left", onto: street, control: "none", severity: null };
  return { ...route, description: [{ ...first, to_m: atM, to_mi: atM / 1609 }, { ...first, from_m: atM, from_mi: atM / 1609, street, text: street, turn }] } as unknown as RouteResponse;
}

const step = (over: Partial<TransitStep>): TransitStep => ({ mode: "ride", text: "Ride 5 min.", seconds: 300, wait_s: 0, to: null, lines: [], system: null, with_bike: true, route_line: false, coordinates: [], ...over }) as TransitStep;
const STOPS = [{ name: "Union Station", point: spot(-9000), after_s: 0 }, { name: "West Baltimore", point: spot(-3000), after_s: 300 }, { name: "Penn", point: PENN, after_s: 500 }];

/** The whole trip as planned: a ride to Union Station, the train to Penn, a ride to the destination. `mode`: "bus" or "ferry" for one; `track`: with its track; `via`: a place the first ride goes through; `goal`: the destination. */
export function trainRoute(mode: "rail" | "bus" | "ferry" = "rail", track = false, via: LonLat | null = null, goal: LonLat = GOAL): RouteResponse {
  const line = straight(via ? [HOME, via, STOPS[0].point] : [HOME, STOPS[0].point]);
  const steps = [
    step({ route_line: true, coordinates: [HOME, STOPS[0].point], to: "Union Station" }),
    step({ mode, text: "Board the Penn Line.", seconds: 500, wait_s: 60, to: "Penn", lines: ["Penn Line"], coordinates: track ? straight(STOPS.map((s) => s.point)).geometry.coordinates as LonLat[] : STOPS.map((s) => s.point), stops: STOPS, toward: "Perryville" }),
    step({ text: "Ride 10 min to your destination.", seconds: 600, coordinates: [PENN, goal] }),
  ];
  return { ...line, preset: "bike-transit", transit: { mode: "bike-transit", steps, options: [], direct: false, minutes: 30, departure: null } } as unknown as RouteResponse;
}

export interface TrainRideOptions {
  mode?: "rail" | "bus" | "ferry";
  /** The train's step has its track. */
  track?: boolean;
  /** Kept to resume, as App keeps it at Start ride (the ride after the train). */
  kept?: boolean;
  /** Ride the rest's answers, in order; once out, each is planned and ridden, as App does. */
  rest?: RestAnswer[];
  /** Where the trip ends, for the ride after the train: elsewhere than GOAL. */
  goal?: LonLat;
  /** Not on board: Start ride just pressed. */
  fresh?: boolean;
  /** Not on board: the trip opened again and resumed, no train taken yet as far as it knows. */
  resumed?: boolean;
  /** A place the first ride goes through. */
  via?: LonLat;
  /** The ride after the train, begun (or resumed) at Penn, `left` the station's circle already; `goal`: elsewhere than GOAL. */
  output?: "voice" | "neither";
  after?: { left?: boolean; goal?: LonLat };
  /** The planner finds no way, or there is no signal to ask it. */
  planner?: "no way" | "no signal";
  /** RideMode's own, over the rest. */
  over?: Partial<ComponentProps<typeof RideMode>>;
}

/** `rests`: where the ride after it was started from; `readied`: where it was only planned from, for a rider maybe still on the bus. On board between West Baltimore and Penn (or just started, `fresh`), a fix a second from there. */
export async function trainRide(options: TrainRideOptions = {}) {
  const real = { fetch: globalThis.fetch, now: Date.now, speak: rideVoice.speak };
  let at = real.now();
  Date.now = () => at;
  const said: string[] = [];
  rideVoice.speak = ((text: string) => void said.push(text)) as typeof rideVoice.speak;
  const buzzed: (readonly number[])[] = [];
  Object.defineProperty(navigator, "vibrate", { configurable: true, value: (pattern: number[]) => (buzzed.push(pattern), true) });
  const asked: LonLat[][] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (String(url) !== "/api/route") return new Response("ok", { status: String(url).includes("health") ? 200 : 404 });
    const { points } = JSON.parse(String(init?.body)) as { points: LonLat[] };
    asked.push(points);
    if (options.planner === "no signal") throw new TypeError("Failed to fetch");
    if (options.planner) return new Response(JSON.stringify({ detail: "no route" }), { status: 404, headers: { "Content-Type": "application/json" } });
    return new Response(JSON.stringify(straight(points)), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const route = trainRoute(options.mode, options.track, options.via, options.goal);
  const leg = rideLegOf(route, [HOME, options.goal ?? GOAL], false);
  const onBoard: OnwardState = { index: 0, since: at - 420_000, walk: null, board: { since: at - 420_000, boardedAt: at - 360_000, at: 1, left: 1, atSince: at - 60_000, fixAt: at - 1000, saidNext: false, saidOff: false, done: false } };
  const rests: (LonLat | null)[] = [];
  const readied: (LonLat | null)[] = [];
  const answers = [...(options.rest ?? [])];
  const rail = leg.trip?.rest?.rail === true;
  const afterTrain = options.after ? { route: straight([PENN, options.after.goal ?? GOAL]), points: [PENN, options.after.goal ?? GOAL], preset: "default" as const, trip: null, past: null, station: rail ? { point: PENN, at, left: options.after.left } : null } : {};
  if (options.kept) keepLeftRide({ route: straight([PENN, GOAL]), points: [PENN, options.after?.goal ?? GOAL], loop: false, preset: "default", dials: startDials("default"), fixed: false, station: { point: PENN, at } }, VIA_MARKS, at);
  const Host = () => {
    const [ride, setRide] = useState({ n: 1, route, points: leg.points, preset: leg.preset, trip: leg.trip, past: options.fresh || options.resumed ? null : (onBoard as OnwardState | null), fresh: !!options.fresh, station: null as FromStation | null, ...afterTrain });
    return (
      <RideMode
        key={ride.n}
        {...ride}
        loop={false}
        keepLeft={!!options.kept}
        dials={startDials("default")}
        prefs={{ ...readRidePrefs(null), output: options.output ?? "voice" }}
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
        resumedPast={ride.past}
        startFirst={ride.fresh}
        fromStation={ride.station}
        onRestReady={async (here) => {
          readied.push(here);
          return { route: withTurn(straight([here ?? PENN, spot(0, 400), GOAL]), 400, "Second Street") };
        }}
        onRideRest={async (here, offAt) => {
          rests.push(here);
          const answer = answers.shift();
          if (answer) return answer;
          const points = [here ?? PENN, options.goal ?? GOAL];
          setRide({ n: ride.n + 1, route: straight(points), points, preset: "default", trip: null, past: null, fresh: false, station: rail ? { point: PENN, at } : (offAt ?? null) });
          return null;
        }}
        {...options.over}
      />
    );
  };
  const screen = await render(<Host />);
  /** One second on, with a fix there (`accuracy` metres; `speed` m/s) or none. */
  const fix = async (point: LonLat | null, speed: number | null = null, accuracy = 8, afterS = 1) => {
    at += afterS * 1000;
    await act(async () => {
      if (point) send?.({ coords: { longitude: point[0], latitude: point[1], accuracy, heading: null, speed }, timestamp: at });
      await new Promise((resolve) => setTimeout(resolve, 2));
    });
  };
  /** From one place to another at `speed`, a fix a second. */
  const go = async (from: LonLat, to: LonLat, speed: number, accuracy = 8) => {
    const seconds = Math.max(1, Math.round(haversineM(from, to) / speed));
    for (let i = 1; i <= seconds; i += 1) await fix([from[0] + ((to[0] - from[0]) * i) / seconds, from[1] + ((to[1] - from[1]) * i) / seconds], speed, accuracy);
  };
  /** The page put away for `minutes` (its long-hide pause runs, no fix comes), then in front again. */
  const hideFor = async (minutes: number) => {
    const { setTimeout: timeout } = window;
    const late: (() => void)[] = [];
    let state = "hidden";
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    window.setTimeout = ((run: () => void, ms?: number) => (ms === HIDDEN_STOP_MS ? late.push(run) : timeout(run, ms))) as typeof window.setTimeout;
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    window.setTimeout = timeout;
    at += minutes * 60_000;
    await act(async () => void (minutes * 60_000 >= HIDDEN_STOP_MS && late.forEach((run) => run())));
    state = "visible";
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    Reflect.deleteProperty(document, "visibilityState");
  };
  const settle = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 60))));
  const done = async () => {
    await screen.unmount();
    globalThis.fetch = real.fetch;
    Date.now = real.now;
    rideVoice.speak = real.speak;
    Reflect.deleteProperty(navigator, "vibrate");
    forgetLeftRide();
  };
  return { screen, said, buzzed, asked, rests, readied, fix, go, settle, done, wait: (s: number) => void (at += s * 1000), hideFor };
}
