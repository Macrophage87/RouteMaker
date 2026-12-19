/**
 * Ride mode's position watch (WEB-NAV-plan.md section 2): the one `watchPosition` in the app. Started
 * by the rider's Start ride press, cleared at End ride, after a long page hide and on unmount
 * (RideMode.tsx). Outside Ride mode the app still asks for the location once per press and never
 * watches (lib/geolocation.ts, OWNER-DECISIONS 395).
 *
 * The browser sits behind `RideGeoEnv`, as geolocation.ts keeps it behind `GeoEnv`, so tests stub it.
 * Nothing here stores, logs or sends a fix: each goes to the caller's handler and is forgotten.
 */
import { LOCATE_MESSAGES, cleanAccuracy, failureFor, type LocateFailure } from "./geolocation.ts";
import type { RideFix } from "./navigate.ts";
import { t } from "./i18n.ts";
import { noteFix } from "./seenFixes.ts";

/** High accuracy, a fix at most 2 s old, and 15 s before the browser reports a timeout (plan section 2). */
export const WATCH_OPTIONS = { enableHighAccuracy: true, maximumAge: 2_000, timeout: 15_000 } as const;
/**
 * A paused ride's one reading every 30 s (lib/ridePause.ts): high accuracy still, a reading up to 25 s old taken, and
 * 20 s to answer (the owner, 2026-11-01: battery audit).
 */
export const READING_OPTIONS = { enableHighAccuracy: true, maximumAge: 25_000, timeout: 20_000 } as const;

/**
 * On a train or bus leg (lib/onBoard.ts): the stops follow any fix up to ROUGH_FIX_M (a Wi-Fi fix underground) or
 * the timetable, and there are no turn cues, so the GNSS radio need not search all the ride: no high accuracy, a
 * reading up to 10 s old (each stamped with its own time, so an old one is never taken as new), 30 s to answer
 * (2026-11-05 review, performance). WATCH_OPTIONS again for the walk or ride
 * after.
 */
export const ON_BOARD_WATCH_OPTIONS = { enableHighAccuracy: false, maximumAge: 10_000, timeout: 30_000 } as const;

/** The ride's watch options: ON_BOARD_WATCH_OPTIONS on a train or bus, WATCH_OPTIONS otherwise. */
export function rideWatchOptions(onBoard: boolean): WatchOptions {
  return onBoard ? ON_BOARD_WATCH_OPTIONS : WATCH_OPTIONS;
}

/** How long fixes must have stopped before a watch's failure shows in the ride (our default, unmeasured: about five missed fixes). */
export const FAILURE_SHOWN_AFTER_MS = 5_000;

/**
 * Whether a watch's failure shows in the ride: at once where the watch has stopped for good or no fix has come yet,
 * else only once no fix has come for FAILURE_SHOWN_AFTER_MS. A lone failure between good fixes is common, and showing
 * it made the note blink in and out with the next fix.
 */
export function failureShown(reason: LocateFailure, hadFix: boolean, msSinceFix: number): boolean {
  if (reason === "denied" || reason === "insecure" || reason === "unsupported") return true;
  return !hadFix || msSinceFix >= FAILURE_SHOWN_AFTER_MS;
}

/**
 * Swap a running watch for a new one: the new watch starts first and only then is the old one stopped, so no fix is
 * lost at the hand-off (for a moment both deliver). Answers the new watch's stop function.
 */
export function handOver(stopOld: (() => void) | null, startNew: () => () => void): () => void {
  const stopNew = startNew();
  stopOld?.();
  return stopNew;
}

export interface WatchOptions {
  enableHighAccuracy: boolean;
  maximumAge: number;
  timeout: number;
}

export interface WatchPosition {
  coords: { latitude: number; longitude: number; accuracy: number; speed?: number | null; heading?: number | null };
  timestamp?: number;
}

export interface WatchApi {
  watchPosition(ok: (position: WatchPosition) => void, fail: (error: { code: number }) => void, options?: WatchOptions): number;
  clearWatch(id: number): void;
  /**
   * The phone app's only (lib/nativeShell.ts nativeWatchApi): the next clear, a moment from now, is a new leg of the
   * same ride, so its watcher is kept for the next watch to take over rather than removed and added again.
   */
  keepForNext?(): void;
}

export interface RideGeoEnv {
  isSecureContext: boolean;
  geolocation: WatchApi | undefined;
}

export function browserRideEnv(): RideGeoEnv {
  const secure = typeof window !== "undefined" && window.isSecureContext === true;
  const geolocation = typeof navigator !== "undefined" && "geolocation" in navigator ? (navigator.geolocation as unknown as WatchApi) : undefined;
  return { isSecureContext: secure, geolocation };
}

/** Why a ride cannot watch here, or null where it can: the same sentences as "Use my location". */
export function watchUnavailable(env: RideGeoEnv): string | null {
  if (!env.isSecureContext) return LOCATE_MESSAGES.insecure;
  if (!env.geolocation) return LOCATE_MESSAGES.unsupported;
  return null;
}

/** Shown while the browser has no fix (a timeout keeps the watch going: GPS may come back). */
export const WAITING_FOR_GPS = t("Waiting for a GPS fix.");

function finite(value: number | null | undefined): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** How far back a position's own time is believed; outside it (a clock in another epoch, a time ahead), the time now. */
export const FIX_TIME_BACK_MS = 120_000;

/** A fix's time: the position's own when plausible (a cached reading is as old as it is), else `nowMs`. */
export function fixTime(timestamp: number | null | undefined, nowMs: number): number {
  const at = finite(timestamp);
  return at !== null && at <= nowMs && nowMs - at <= FIX_TIME_BACK_MS ? at : nowMs;
}

/**
 * Watch the position: each usable fix to `onFix`; a failure to `onFail` (a timeout is not the end of
 * the watch, a refusal is, and the caller stops it). Answers the stop function.
 */
export function watchRide(
  env: RideGeoEnv,
  onFix: (fix: RideFix) => void,
  onFail: (reason: LocateFailure) => void,
  now: () => number = () => Date.now(),
  options: WatchOptions = WATCH_OPTIONS,
): () => void {
  const api = env.geolocation;
  if (!api || !env.isSecureContext) {
    onFail(env.isSecureContext ? "unsupported" : "insecure");
    return () => undefined;
  }
  let live = true;
  const id = api.watchPosition(
    (position) => {
      if (!live) return;
      const { latitude, longitude } = position.coords;
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return;
      noteFix([longitude, latitude]);
      const speed = finite(position.coords.speed);
      const heading = finite(position.coords.heading);
      onFix({
        point: [longitude, latitude],
        accuracyM: cleanAccuracy(position.coords.accuracy),
        speedMs: speed !== null && speed >= 0 ? speed : null,
        headingDeg: heading !== null && speed !== null && speed > 0.5 ? heading : null,
        at: fixTime(position.timestamp, now()),
      });
    },
    (error) => {
      if (live) onFail(failureFor(error.code));
    },
    options,
  );
  return () => {
    if (!live) return;
    live = false;
    api.clearWatch(id);
  };
}

/**
 * One reading (a paused ride's check in a browser, lib/ridePause.ts): a watch with READING_OPTIONS, stopped at its
 * first fix, its first failure, or after `giveUpMs`. Never in the app: there each watch starts the location service,
 * which Android 14+ refuses in the background, so a paused ride keeps its watch instead (ridePause.ts PausedFixes).
 * `onFix` is called at most once; answers the function that stops it early.
 */
export function readOnce(
  env: RideGeoEnv,
  onFix: (fix: RideFix) => void,
  giveUpMs: number = READING_OPTIONS.timeout + 5_000,
  now: () => number = () => Date.now(),
): () => void {
  let done = false;
  let stop: (() => void) | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const finish = () => {
    if (done) return;
    done = true;
    if (timer !== null) clearTimeout(timer);
    stop?.();
  };
  stop = watchRide(
    env,
    (fix) => {
      if (done) return;
      finish();
      onFix(fix);
    },
    () => finish(),
    now,
    READING_OPTIONS,
  );
  // A watch that failed at once (no GPS here) has finished already, before `stop` was set.
  if (done) stop();
  else timer = setTimeout(finish, giveUpMs);
  return finish;
}
