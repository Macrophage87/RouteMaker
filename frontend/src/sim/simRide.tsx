/**
 * The simulated ride (lib/simWindow.ts): a made-up rider on the planned trip, on the line at 12 mph, on foot, waiting,
 * on the train (simTrip.ts), whose fixes are given to the real Ride mode in place of the location, on a clock of its own
 * (simClock.ts). Nothing of it is kept: while it is on, the page's storage is a copy in memory and its network lets
 * through only reads and route planning.
 */
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import "./simRide.css";
import { clockOf } from "../lib/departure.ts";
import { typesText } from "../lib/editHistory.ts";
import type { LonLat } from "../lib/geo.ts";
import { t } from "../lib/i18n.ts";
import { moved, straightOn } from "../lib/lineTrack.ts";
import { snap, type RideModel } from "../lib/navigate.ts";
import { dialogShown, readPlanKeys } from "../lib/planKeys.ts";
import { VIA_MARKS } from "../lib/pointKinds.ts";
import { isTransit, type PresetId } from "../lib/presets.ts";
import { BIG_TEXT_KEY } from "../lib/rideOutput.ts";
import { RIDE_RESUME_KEY, leftRide } from "../lib/rideResume.ts";
import type { WatchPosition } from "../lib/rideWatch.ts";
import type { RouteNote } from "../lib/routeNotes.ts";
import { setSim, type RideHooks, type SimJourney, type SimRide } from "../lib/simWindow.ts";
import { wallClock } from "../lib/startTime.ts";
import { CORRIDOR_KEY } from "../lib/corridorStore.ts";
import { SimClock } from "./simClock.ts";
import { legsOf, startsAt, type Leg, type LegPlan, type Mishaps, type Spot } from "./simTrip.ts";

/** A fix a second, as a phone's GPS gives (our default, unmeasured). */
const FIX_MS = 1000;
/** The most of a gap between two fixes that is ridden: a computer busy for longer never leaps on (our default, unmeasured). */
const LONGEST_GAP_MS = 5000;
/** The accuracy its fixes report, in metres: a good one (our default, unmeasured). */
const ACCURACY_M = 5;
/** Under ground: Wi-Fi's, about 300 ft out at worst, every 10 s, with no speed (our defaults, unmeasured). */
const WIFI_M = 90;
const WIFI_OUT_M = 45;
const WIFI_MS = 10_000;
/** A skip rides the way there in steps this long, longer over a long one: SKIP_STEPS at most (our defaults, unmeasured). */
const SKIP_S = 2;
const SKIP_STEPS = 1500;
/** How far on along a new line the rider may be when it comes: they rode on while it was planned (our default). */
const NEW_LINE_M = 200;
const NEW_LINE_OFF_M = 30;

type Watcher = (position: WatchPosition) => void;

/** The made-up rider: where they are on their trip, and the fixes that say so. */
export class SimRider {
  paused = false;
  /** The ride screen's own part in a skip (RideMode). */
  hooks: RideHooks | null = null;
  readonly clock: SimClock;
  private journey: SimJourney | null = null;
  private legs: LegPlan[] = [];
  private index = 0;
  private leg: Leg | null = null;
  /** Seconds into the leg. */
  private s = 0;
  /** Straight on past a turn missed: where it was, and how far past it. */
  private missed: { atM: number; pastM: number } | null = null;
  private missAtM: number | null = null;
  private readonly mishaps: Mishaps = { missTrain: false, ridePast: false };
  private noWifi = false;
  /** Something on the ride screen waits for the rider's choice: they stand where they are. */
  held = false;
  private readonly start: LonLat;
  private readonly watchers = new Map<number, Watcher>();
  private readonly listeners = new Set<() => void>();
  private ids = 0;
  private timer: ReturnType<typeof setInterval> | null = null;
  /** When the ride was last moved on (performance.now), and the last Wi-Fi fix (its own clock). */
  private movedAt = 0;
  private wifiAt = -Infinity;
  private wifiFixes = 0;
  private couldStep = false;

  constructor(start: LonLat, clock = new SimClock()) {
    this.start = start;
    this.clock = clock;
  }

  /** Ride mode's trip, as it starts and as a re-route changes it. A new one goes on from where the rider is. */
  follow(journey: SimJourney): void {
    const was = this.journey;
    if (was && was.of === journey.of && was.model === journey.model && was.trip === journey.trip) return;
    const here = was ? this.place().point : null;
    const legs = legsOf(journey, here, this.start, this.mishaps);
    this.journey = journey;
    if (was?.of !== journey.of) {
      this.legs = legs;
      this.enter(0);
      // Planned from where they are, or a little behind.
      if (here && this.legs[0].section === "line") this.snapTo(journey.model, here);
    } else {
      // The same ride: only the part that changed, the rider on it where they were.
      const line = legs.findIndex((leg) => leg.section === "line");
      const past = this.legs[this.index]?.section === "after";
      const before = this.legs.filter((leg) => leg.section === "before");
      const after = was.trip?.onward === journey.trip?.onward ? this.legs.filter((leg) => leg.section === "after") : legs.slice(line + 1);
      this.legs = [...before, legs[line], ...after];
      const onLine = this.index === before.length;
      if (was.model !== journey.model && (onLine || past)) {
        this.enter(before.length);
        if (here) this.snapTo(journey.model, here);
      } else if (past) this.index = Math.min(this.index, this.legs.length - 1);
    }
    this.changed();
  }

  private snapTo(model: RideModel, here: LonLat): void {
    const near = snap(model, here, 0, NEW_LINE_M);
    const m = (near && near.offM <= NEW_LINE_OFF_M ? near : snap(model, here))?.alongM ?? 0;
    if (this.leg?.way) this.s = m / this.leg.way.ms;
  }

  private enter(index: number): void {
    this.index = index;
    this.leg = this.legs[index].begin(this.clock.now());
    this.s = 0;
    this.missed = null;
    this.missAtM = null;
  }

  setPaused(paused: boolean): void {
    if (this.paused === paused) return;
    this.paused = paused;
    // Nothing goes on: neither the rider nor the clock, so no fix comes and nothing is counted down.
    if (paused) this.clock.stop();
    else this.clock.go();
    this.movedAt = performance.now();
    this.listeners.forEach((tell) => tell());
    this.send();
  }

  hold(held: boolean): void {
    this.held = held;
    this.changed();
    this.listeners.forEach((tell) => tell());
  }

  /** Whether there is a moment left to skip to. */
  get canStep(): boolean {
    if (this.held || !this.leg) return false;
    return this.leg.next(this.s) !== null || this.legs.slice(this.index + 1).some((leg) => leg.worth);
  }

  /**
   * On to the next moment worth seeing. The way there is ridden through at once, with its fixes and its time, so the ride
   * screen finds each handoff by itself; only what it would have said meanwhile is left out.
   */
  nextStep(): void {
    if (!this.canStep || !this.leg) return;
    const began = this.clock.now();
    this.hooks?.skip();
    this.missed = null;
    this.missAtM = null;
    for (;;) {
      const leg: Leg = this.leg;
      const next = leg.next(this.s);
      const to = next ?? leg.seconds;
      const stepS = Math.max(SKIP_S, (to - this.s) / SKIP_STEPS);
      while (this.s < to) {
        const step = Math.min(to - this.s, stepS);
        this.s += step;
        this.clock.shift(step * 1000);
        if (this.s >= to) break;
        this.send();
        this.hooks?.tick(this.clock.now());
      }
      const last = this.index === this.legs.length - 1;
      if (this.s >= leg.seconds && !last) this.enter(this.index + 1);
      if (next !== null || last) break;
      this.send();
    }
    this.movedAt = performance.now();
    const { point, headingDeg, speedMs } = this.place();
    const model = this.legs[this.index].section === "line" ? this.leg.way?.model : undefined;
    this.hooks?.land(model ? this.s * this.leg.way!.ms : null, { point, headingDeg, accuracyM: ACCURACY_M, speedMs, at: this.clock.now() });
    this.send(true);
    this.clock.catchUp(this.clock.now() - began);
    this.changed();
  }

  /** For tests: rides straight on at the next turn, until a new line comes. */
  missNextTurn(): void {
    const way = this.leg?.way;
    this.missAtM = way?.model.cues.find((cue) => cue.kind === "turn" && cue.movement !== null && cue.atM > this.s * way.ms)?.atM ?? null;
  }

  /** For tests: no fix at all in a station or on its train, so the timetable alone moves the ride on. */
  loseWifi(lost = true): void {
    this.noWifi = lost;
  }

  /** For tests: the next train or bus leaves without the rider, who takes the one after it. */
  missNextTrain(): void {
    this.mishaps.missTrain = true;
  }

  /** For tests: carried on past the next stop to get off, about a mile, and back; before boarding or on the way. */
  ridePastStop(): void {
    this.mishaps.ridePast = true;
  }

  readonly geolocation = {
    watchPosition: (ok: Watcher): number => {
      this.watchers.set(++this.ids, ok);
      setTimeout(() => this.send(true), 0);
      if (this.timer === null) {
        this.movedAt = performance.now();
        this.timer = setInterval(() => this.tick(), FIX_MS);
      }
      return this.ids;
    },
    clearWatch: (id: number): void => {
      this.watchers.delete(id);
      if (this.watchers.size === 0) this.stop();
    },
    getCurrentPosition: (ok: Watcher): void => void setTimeout(() => ok(this.position()), 0),
  };

  readonly subscribe = (tell: () => void): (() => void) => {
    this.listeners.add(tell);
    return () => void this.listeners.delete(tell);
  };

  stop(): void {
    if (this.timer !== null) clearInterval(this.timer);
    this.timer = null;
  }

  private changed(): void {
    if (this.canStep === this.couldStep) return;
    this.couldStep = !this.couldStep;
    this.listeners.forEach((tell) => tell());
  }

  private tick(): void {
    if (this.paused) return;
    // By the clock, not by the fix: a busy page's come late, and the ride still goes at its pace.
    const at = performance.now();
    const goneMs = at - this.movedAt;
    this.movedAt = at;
    const ms = Math.min(goneMs, LONGEST_GAP_MS);
    // What is not ridden did not pass: the train is no nearer either.
    if (ms < goneMs) this.clock.shift(ms - goneMs);
    if (!this.held) this.move(ms / 1000);
    this.send();
    this.changed();
  }

  /** On by `seconds`, into the next legs where this one ends meanwhile. */
  private move(seconds: number): void {
    const way = this.leg?.way;
    if (!this.leg) return;
    if (this.missed) {
      this.missed.pastM += seconds * way!.ms;
      return;
    }
    if (way && this.missAtM !== null && (this.s + seconds) * way.ms >= this.missAtM) {
      this.missed = { atM: this.missAtM, pastM: (this.s + seconds) * way.ms - this.missAtM };
      this.s = this.missAtM / way.ms;
      return;
    }
    this.s += seconds;
    while (this.s >= this.leg.seconds && this.index < this.legs.length - 1) {
      const over = this.s - this.leg.seconds;
      this.enter(this.index + 1);
      this.s = over;
    }
    this.s = Math.min(this.s, this.leg.seconds);
  }

  private place(): Spot {
    if (!this.leg) return { point: this.start, headingDeg: 0, speedMs: 0 };
    const way = this.leg.way;
    return this.missed && way ? { ...straightOn(way.model, this.missed.atM, this.missed.pastM), speedMs: way.ms } : this.leg.at(this.s);
  }

  private position(exact = false): WatchPosition {
    const { point, headingDeg, speedMs } = this.place();
    const timestamp = this.clock.now();
    if (this.leg?.under) {
      const [longitude, latitude] = exact ? point : moved(point, 137 * this.wifiFixes, WIFI_OUT_M);
      return { coords: { longitude, latitude, accuracy: WIFI_M, speed: null, heading: null }, timestamp };
    }
    const speed = this.paused ? 0 : speedMs;
    return { coords: { longitude: point[0], latitude: point[1], accuracy: ACCURACY_M, speed, heading: speed ? headingDeg : null }, timestamp };
  }

  /** A fix, where the phone would have one now; `exact`: at once, and where the rider is. */
  private send(exact = false): void {
    if (this.leg?.under) {
      const now = this.clock.now();
      if (this.noWifi || (!exact && now - this.wifiAt < WIFI_MS)) return;
      this.wifiAt = now;
      this.wifiFixes += 1;
    } else this.wifiAt = -Infinity;
    const position = this.position(exact);
    for (const ok of [...this.watchers.values()]) ok(position);
  }
}

/** The posts that only ask: a route and what its planning needs, closures, weather and places near. */
const ASKS = /^\/api\/(route|route\/(cancel|neighbours|loop-shapes)|closures\/check|weather\/(check|hours)|offline\/network|bikeshare\/stations|nearest|stop-order)$/;

/** What the server says of trains and buses this minute: no answer once the simulated clock has left the real one. */
const LIVE = /^\/api\/transit\/(next-vehicle|station-times)$/;

export function letsThrough(method: string, url: string): boolean {
  return /^(GET|HEAD)$/i.test(method) || ASKS.test(new URL(url, location.href).pathname);
}

/** Puts `value` in place of a page's own global; answers the function that puts the page's back. */
function stand(target: object, name: string, value: unknown): () => void {
  const was = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { configurable: true, writable: true, value });
  return () => void (was ? Object.defineProperty(target, name, was) : Reflect.deleteProperty(target, name));
}

/** A copy of `store` in memory: read as it was, written and thrown away. */
function copyOf(store: Storage): Storage {
  const kept = new Map<string, string>();
  for (let i = 0; i < store.length; i++) {
    const key = store.key(i);
    if (key !== null) kept.set(key, store.getItem(key) ?? "");
  }
  return {
    get length() {
      return kept.size;
    },
    key: (i) => [...kept.keys()][i] ?? null,
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, String(value)),
    removeItem: (key) => void kept.delete(key),
    clear: () => kept.clear(),
  };
}

/** A trip planned mid-ride, leaving when it is on the simulated clock (lib/startTime.ts): its trains are those the rider can take. */
function leavingThen(path: string, init: RequestInit | undefined, clock: SimClock): RequestInit | undefined {
  if (path !== "/api/route" || typeof init?.body !== "string") return init;
  const asked = JSON.parse(init.body) as { preset: PresetId; depart_at?: string };
  return isTransit(asked.preset) && !asked.depart_at ? { ...init, body: JSON.stringify({ ...asked, depart_at: wallClock(clock.now()) }) } : init;
}

/** The page cut off from the location, from the time, from what is kept on the device, and from every request that is not a read. */
function shutIn({ geolocation, clock }: SimRider): () => void {
  const undo = [stand(navigator, "geolocation", geolocation), stand(navigator, "sendBeacon", () => true)];
  const fetched = globalThis.fetch;
  const gated: typeof fetch = async (input, init) => {
    const asked = input instanceof Request ? input : null;
    const url = asked?.url ?? String(input);
    const path = new URL(url, location.href).pathname;
    if (!letsThrough(init?.method ?? asked?.method ?? "GET", url) || (clock.moved && LIVE.test(path))) return new Response("{}", { status: 503 });
    return fetched.call(globalThis, input, clock.moved ? leavingThen(path, init, clock) : init);
  };
  const globals = new Set<typeof globalThis>([globalThis, window]);
  for (const target of globals) {
    const { every, clear } = clock.intervals(target.setInterval.bind(target) as typeof setInterval, target.clearInterval.bind(target));
    undo.push(stand(target, "fetch", gated), stand(target, "Date", clock.Date), stand(target, "setInterval", every), stand(target, "clearInterval", clear));
  }
  for (const name of ["localStorage", "sessionStorage"] as const) {
    try {
      const copy = copyOf(window[name]);
      // Another ride left going is not asked about, and the map kept for it not swept (corridorStore.ts sweepCorridor).
      if (name === "localStorage") for (const key of [RIDE_RESUME_KEY, CORRIDOR_KEY]) copy.removeItem(key);
      for (const target of globals) undo.push(stand(target, name, copy));
    } catch {
      // Blocked site data: nothing is kept anyway.
    }
  }
  return () => undo.reverse().forEach((back) => back());
}

/** The ride as handed over (App's simulate): the kept ride's own text, the route's notes and its places' names. */
export interface Handed {
  ride: string;
  notes: readonly RouteNote[];
  names?: SimRide["names"];
}

/** Starts the simulated ride handed over: `inWindow`, in a window of its own, which End ride closes. */
export function startSim(handed: string, inWindow: boolean): SimRide {
  const { ride: text, notes, names = [] } = JSON.parse(handed) as Handed;
  const ride = leftRide(VIA_MARKS, Date.now(), { getItem: () => text, setItem: () => undefined, removeItem: () => undefined });
  if (!ride) throw new Error("no simulated ride was handed over");
  // Handed over a moment ago, so the ride above was read by the page's own clock.
  const clock = new SimClock();
  clock.set(startsAt(ride.route.transit?.departure, clock.now()));
  const rider = new SimRider(ride.points[0] ?? (ride.route.geometry.coordinates[0] as LonLat), clock);
  const giveBack = shutIn(rider);
  // A small window seen across a room: Large text, in this window's copy alone.
  if (inWindow) localStorage.setItem(BIG_TEXT_KEY, "large");
  const hook = window as { routemakerSim?: SimRider };
  // For tests of the running app: routemakerSim.missNextTurn().
  hook.routemakerSim = rider;
  const sim: SimRide = {
    ride,
    notes,
    names,
    env: { isSecureContext: true, geolocation: rider.geolocation },
    bar: (over, press) => <SimBar rider={rider} over={over} press={press} />,
    follow: (journey) => rider.follow(journey),
    hold: (held) => rider.hold(held),
    get hooks() {
      return rider.hooks;
    },
    set hooks(hooks: RideHooks | null) {
      rider.hooks = hooks;
    },
    end: () => {
      rider.stop();
      if (inWindow) return window.close();
      delete hook.routemakerSim;
      setSim(null);
      giveBack();
    },
  };
  setSim(sim);
  return sim;
}

const PAUSE = '<path d="M7 5h3v14H7zM14 5h3v14h-3z" fill="currentColor"/>';
const PLAY = '<path d="M7 4.5 19.5 12 7 19.5z" fill="currentColor"/>';
const NEXT = '<path d="M5 5l9 7-9 7zM16 5h3v14h-3z" fill="currentColor"/>';

function Sign({ path }: { path: string }) {
  return <svg className="icon" width={22} height={22} viewBox="0 0 24 24" aria-hidden="true" focusable="false" dangerouslySetInnerHTML={{ __html: path }} />;
}

/**
 * The label, always there, with Pause and Next step till the trip is over; P and N anywhere in the window. `press`: the
 * ride screen's own button the trip goes on with; the rider presses it, and Next step says so rather than skip it.
 */
export function SimBar({ rider, over, press }: { rider: SimRider; over: boolean; press: string | null }) {
  const paused = useSyncExternalStore(rider.subscribe, () => rider.paused);
  const canStep = useSyncExternalStore(rider.subscribe, () => rider.canStep);
  // Held till the rider picks where to dock, on the card: Next step says so when pressed.
  const held = useSyncExternalStore(rider.subscribe, () => rider.held);
  const [told, setTold] = useState(false);
  // The simulated clock, so a wait skipped over is seen to have passed; a skip runs the timer at once (SimClock.catchUp).
  const [, setTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);
  // The one off switch for single keys (lib/planKeys.ts).
  const keys = readPlanKeys();
  const label = useRef<HTMLElement>(null);
  const next = () => {
    if (rider.canStep) rider.nextStep();
    else setTold(press !== null || rider.held);
  };
  const nextNow = useRef(next);
  nextNow.current = next;
  useEffect(() => setTold(false), [press, canStep, held]);
  // The focus on a button that goes with the arrival stays in the row.
  useEffect(() => {
    if (over && document.activeElement === document.body) label.current?.focus({ preventScroll: true });
  }, [over]);
  useEffect(() => {
    if (over) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.repeat || event.defaultPrevented || typesText(event.target as HTMLElement | null)) return;
      const key = event.key.toLowerCase();
      if ((key !== "p" && key !== "n") || !readPlanKeys() || dialogShown()) return;
      event.preventDefault();
      if (key === "p") rider.setPaused(!rider.paused);
      else nextNow.current();
    };
    // A window out of sight rides nowhere: Play goes on from there.
    const onHide = () => document.visibilityState === "hidden" && rider.setPaused(true);
    window.addEventListener("keydown", onKey);
    document.addEventListener("visibilitychange", onHide);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [rider, over]);
  return (
    <div className="sim-bar">
      <p role="status" className="sim-press">{!told ? "" : held ? t("Where to dock?") : press ? t("Press {button} when you are ready.", { button: press }) : ""}</p>
      <strong ref={label} tabIndex={-1}>
        {t("Simulated")} {!over && <span className="sim-clock">{clockOf(new Date(rider.clock.now()).toISOString())}</span>}
      </strong>
      {!over && (
        <>
          <button type="button" className="secondary" aria-keyshortcuts={keys ? "P" : undefined} onClick={() => rider.setPaused(!paused)}>
            <Sign path={paused ? PLAY : PAUSE} />
            {paused ? t("Play") : t("Pause")}
          </button>
          <button type="button" className="secondary" aria-keyshortcuts={keys ? "N" : undefined} aria-disabled={(!canStep && !press && !held) || undefined} onClick={next}>
            <Sign path={NEXT} />
            {t("Next step")}
          </button>
        </>
      )}
    </div>
  );
}
