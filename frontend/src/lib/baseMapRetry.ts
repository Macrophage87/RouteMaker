/**
 * The base map asked for again after it failed (the 0.49.1 try-out: opened with no signal, the ground stayed blank
 * once the signal was back, until a reload). MapLibre asks for a source's file once, as the map opens, and keeps a
 * failed tile failed. Asked again at once when the phone is back online or the page back in view (`wake`), and by a
 * timer for a signal lost without the phone noticing: 5 s after a failure, then twice as long each time, to a minute.
 * Only what failed is asked for, so a map with nothing missing asks for nothing.
 */
import { failedTiles, type RetryMap, type TileErrorEvent } from "./stressProtocol.ts";

/** These three waits are our defaults, unmeasured. */
export const BASE_RETRY_MS = 5_000;
export const BASE_RETRY_MAX_MS = 60_000;
/** Between two askings, however often the signal comes and goes. */
export const BASE_RETRY_GAP_MS = 2_000;

export interface RetryTimers {
  now(): number;
  set(run: () => void, ms: number): unknown;
  clear(timer: unknown): void;
}

const browserTimers: RetryTimers = { now: () => Date.now(), set: (run, ms) => setTimeout(run, ms), clear: (timer) => clearTimeout(timer as number) };

/** `sourceId`: the base map's source, a vector source with its file's `url`. */
export function baseMapRetry(map: RetryMap, sourceId: string, timers: RetryTimers = browserTimers) {
  const tiles = failedTiles(map, [sourceId]);
  let failed = false;
  /** The file itself was not read (its header): the source has no tiles to ask for yet. */
  let fileFailed = false;
  let waitMs = BASE_RETRY_MS;
  let askedAt = -Infinity;
  let timer: unknown = null;

  const stop = () => {
    if (timer !== null) timers.clear(timer);
    timer = null;
  };
  const ask = () => {
    timer = null;
    // Out of view (a phone put away): wake asks once it is back.
    if (globalThis.document?.visibilityState === "hidden") return;
    askedAt = timers.now();
    waitMs = Math.min(waitMs * 2, BASE_RETRY_MAX_MS);
    failed = false;
    if (fileFailed) {
      fileFailed = false;
      const source = map.getSource(sourceId) as { url?: string; setUrl?(url: string): void } | undefined;
      if (source?.url) source.setUrl?.(source.url);
    }
    tiles.retry();
  };
  return {
    /** A map "error": noted, and asked for again later, where it is the base map's. */
    add(event: TileErrorEvent): void {
      if (!tiles.add(event)) return;
      failed = true;
      if (!event.tile) fileFailed = true;
      // A failure long after the last asking is a new one: the short wait again.
      if (timers.now() - askedAt > 2 * BASE_RETRY_MAX_MS) waitMs = BASE_RETRY_MS;
      timer ??= timers.set(ask, waitMs);
    },
    /** Back online or in view. */
    wake(): void {
      if (!failed) return;
      stop();
      waitMs = BASE_RETRY_MS;
      timer = timers.set(ask, Math.max(0, askedAt + BASE_RETRY_GAP_MS - timers.now()));
    },
    stop,
  };
}
