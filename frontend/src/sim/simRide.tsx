/**
 * The simulated ride (lib/simWindow.ts): a made-up rider on the planned line at 12 mph, a fix a second, given to the
 * real Ride mode in place of the location. Nothing of it is kept: while it is on, the page's storage is a copy in memory
 * and its network lets through only reads and route planning.
 */
import { useEffect, useRef, useSyncExternalStore } from "react";
import "./simRide.css";
import { typesText } from "../lib/editHistory.ts";
import type { LonLat } from "../lib/geo.ts";
import { t } from "../lib/i18n.ts";
import { onLine, straightOn, type Placed } from "../lib/lineTrack.ts";
import { ARRIVE_M, snap, type Cue, type RideModel } from "../lib/navigate.ts";
import { readPlanKeys } from "../lib/planKeys.ts";
import { VIA_MARKS } from "../lib/pointKinds.ts";
import { BIG_TEXT_KEY } from "../lib/rideOutput.ts";
import { RIDE_RESUME_KEY, leftRide } from "../lib/rideResume.ts";
import type { WatchPosition } from "../lib/rideWatch.ts";
import type { RouteNote } from "../lib/routeNotes.ts";
import { setSim, type SimRide } from "../lib/simWindow.ts";
import { CORRIDOR_KEY } from "../lib/corridorStore.ts";

/** 12 mph, an everyday rider, and a fix a second, as a phone's GPS gives (our defaults, unmeasured). */
const SPEED_MS = 12 * 0.44704;
const FIX_MS = 1000;
/** The most of a gap between two fixes that is ridden: a computer busy for longer never leaps on (our default, unmeasured). */
const LONGEST_GAP_MS = 5000;
/** The accuracy its fixes report, in metres: a good one (our default, unmeasured). */
const ACCURACY_M = 5;
/** Next turn lands this far before a turn, a stop or the end: 300 ft (our default, unmeasured). */
export const NEXT_TURN_M = 91.44;
/** Where turns are closer together than that: just past the one before, once its cue has gone (navigate.ts PASSED_M). */
const PAST_TURN_M = 12;
/** The last press lands this near the end, to arrive at the next fix or two. */
const NEAR_END_M = 8;
/** How far on along a new line the rider may be when it comes: they rode on while it was planned (our default). */
const NEW_LINE_M = 200;
const NEW_LINE_OFF_M = 30;

const isTurn = (cue: Cue) => cue.kind === "turn" && cue.movement !== null;

/** Where Next turn lands from `m`: before the next turn or stop, then before the end, then at it; null once there. */
export function nextTurnM(model: Pick<RideModel, "cues" | "lengthM">, m: number): number | null {
  if (m >= model.lengthM - ARRIVE_M) return null;
  const last = Math.max(0, model.lengthM - NEAR_END_M);
  let past = 0;
  const lands = (atM: number) => Math.min(last, Math.max(atM - NEXT_TURN_M, past));
  const at: number[] = [];
  for (const cue of model.cues) {
    if (!isTurn(cue) && cue.kind !== "stop") continue;
    // A jog's later turns are said with its first; one closer still to the turn or stop before was seen with it.
    if (!cue.joined && cue.atM > past) at.push(lands(cue.atM));
    past = cue.atM + PAST_TURN_M;
  }
  at.push(lands(model.lengthM), last);
  return at.find((to) => to > m + 1) ?? null;
}

type Watcher = (position: WatchPosition) => void;

/** The made-up rider: where they are, and the fixes that say so. */
export class SimRider {
  paused = false;
  onJump: SimRide["onJump"] = null;
  private model: RideModel | null = null;
  private m = 0;
  /** Straight on past a turn missed: where it was, and how far past it. */
  private missed: { atM: number; pastM: number } | null = null;
  private missAtM: number | null = null;
  private readonly start: LonLat;
  private readonly watchers = new Map<number, Watcher>();
  private readonly listeners = new Set<() => void>();
  private ids = 0;
  private timer: ReturnType<typeof setInterval> | null = null;
  /** When the ride was last moved on (performance.now). */
  private movedAt = 0;

  constructor(start: LonLat) {
    this.start = start;
  }

  follow(model: RideModel): void {
    if (model === this.model) return;
    const here = this.model ? this.place().point : null;
    this.model = model;
    this.missed = null;
    this.missAtM = null;
    if (!here) return;
    const near = snap(model, here, 0, NEW_LINE_M);
    this.m = (near && near.offM <= NEW_LINE_OFF_M ? near : snap(model, here))?.alongM ?? 0;
  }

  setPaused(paused: boolean): void {
    if (this.paused === paused) return;
    this.paused = paused;
    this.listeners.forEach((tell) => tell());
    this.send();
  }

  nextTurn(): void {
    const to = this.model && nextTurnM(this.model, this.m);
    if (to === null) return;
    this.m = to;
    this.movedAt = performance.now();
    this.missed = null;
    this.missAtM = null;
    const { point, headingDeg } = this.place();
    this.onJump?.(to, { point, headingDeg, accuracyM: ACCURACY_M, speedMs: this.speed(), at: Date.now() });
    this.send();
  }

  /** For tests: rides straight on at the next turn, until a new line comes. */
  missNextTurn(): void {
    this.missAtM = this.model?.cues.find((cue) => isTurn(cue) && cue.atM > this.m)?.atM ?? null;
  }

  readonly geolocation = {
    watchPosition: (ok: Watcher): number => {
      this.watchers.set(++this.ids, ok);
      setTimeout(() => this.send(), 0);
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

  private tick(): void {
    // By the clock, not by the fix: a busy page's come late, and the ride still goes at 12 mph.
    const at = performance.now();
    const goneMs = Math.min(at - this.movedAt, LONGEST_GAP_MS);
    this.movedAt = at;
    if (this.model && !this.paused) {
      const step = (SPEED_MS * goneMs) / 1000;
      if (this.missed) this.missed.pastM += step;
      else if (this.missAtM !== null && this.m + step >= this.missAtM) {
        this.missed = { atM: this.missAtM, pastM: this.m + step - this.missAtM };
        this.m = this.missAtM;
      } else this.m = Math.min(this.model.lengthM, this.m + step);
    }
    this.send();
  }

  private place(): Placed {
    if (!this.model) return { point: this.start, headingDeg: 0 };
    return this.missed ? straightOn(this.model, this.missed.atM, this.missed.pastM) : onLine(this.model, this.m);
  }

  private speed(): number {
    return this.paused || (this.model !== null && !this.missed && this.m >= this.model.lengthM) ? 0 : SPEED_MS;
  }

  private position(): WatchPosition {
    const { point, headingDeg } = this.place();
    const speed = this.speed();
    return { coords: { longitude: point[0], latitude: point[1], accuracy: ACCURACY_M, speed, heading: speed ? headingDeg : null }, timestamp: Date.now() };
  }

  private send(): void {
    const position = this.position();
    for (const ok of [...this.watchers.values()]) ok(position);
  }
}

/** The posts that only ask: a route and what its planning needs, closures, weather and places near. */
const ASKS = /^\/api\/(route|route\/(cancel|neighbours|loop-shapes)|closures\/check|weather\/(check|hours)|offline\/network|bikeshare\/stations|nearest|stop-order)$/;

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

/** The page cut off from the location, from what is kept on the device, and from every request that is not a read. */
function shutIn(geolocation: SimRider["geolocation"]): () => void {
  const undo = [stand(navigator, "geolocation", geolocation), stand(navigator, "sendBeacon", () => true)];
  const fetched = globalThis.fetch;
  const gated: typeof fetch = async (input, init) => {
    const asked = input instanceof Request ? input : null;
    return letsThrough(init?.method ?? asked?.method ?? "GET", asked?.url ?? String(input)) ? fetched.call(globalThis, input, init) : new Response("{}", { status: 503 });
  };
  const globals = new Set<object>([globalThis, window]);
  for (const target of globals) undo.push(stand(target, "fetch", gated));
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
  const rider = new SimRider(ride.route.geometry.coordinates[0] as LonLat);
  const giveBack = shutIn(rider.geolocation);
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
    bar: (arrived) => <SimBar rider={rider} arrived={arrived} />,
    follow: (model) => rider.follow(model),
    get onJump() {
      return rider.onJump;
    },
    set onJump(jump) {
      rider.onJump = jump;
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

/** The label, always there, with Pause and Next turn till the ride has arrived; P and N anywhere in the window. */
export function SimBar({ rider, arrived }: { rider: SimRider; arrived: boolean }) {
  const paused = useSyncExternalStore(rider.subscribe, () => rider.paused);
  // The one off switch for single keys (lib/planKeys.ts).
  const keys = readPlanKeys();
  const label = useRef<HTMLElement>(null);
  // The focus on a button that goes with the arrival stays in the row.
  useEffect(() => {
    if (arrived && document.activeElement === document.body) label.current?.focus({ preventScroll: true });
  }, [arrived]);
  useEffect(() => {
    if (arrived) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.repeat || event.defaultPrevented || typesText(event.target as HTMLElement | null)) return;
      const key = event.key.toLowerCase();
      if ((key !== "p" && key !== "n") || !readPlanKeys()) return;
      event.preventDefault();
      if (key === "p") rider.setPaused(!rider.paused);
      else rider.nextTurn();
    };
    // A window out of sight rides nowhere: Play goes on from there.
    const onHide = () => document.visibilityState === "hidden" && rider.setPaused(true);
    window.addEventListener("keydown", onKey);
    document.addEventListener("visibilitychange", onHide);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [rider, arrived]);
  return (
    <div className="sim-bar">
      <strong ref={label} tabIndex={-1}>{t("Simulated")}</strong>
      {!arrived && (
        <>
          <button type="button" className="secondary" aria-keyshortcuts={keys ? "P" : undefined} onClick={() => rider.setPaused(!paused)}>
            <Sign path={paused ? PLAY : PAUSE} />
            {paused ? t("Play") : t("Pause")}
          </button>
          <button type="button" className="secondary" aria-keyshortcuts={keys ? "N" : undefined} onClick={() => rider.nextTurn()}>
            <Sign path={NEXT} />
            {t("Next turn")}
          </button>
        </>
      )}
    </div>
  );
}
