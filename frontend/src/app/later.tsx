/**
 * The parts of the app a first open does not need (Ride mode, Roam, the review tools, Share live's QR code, the share
 * card, a ride's riders), loaded on first use instead of with App (backlog 2026-11-12, performance 3), and in the
 * background once the map has drawn (lib/mapDrawn.ts) and the page is idle, so the first use seldom waits. Each is
 * still in the service worker's precache (/assets/*, sw/swCore.mjs), so the installed app and offline riding are unchanged.
 *
 * A part whose code does not arrive (offline with no service worker, or a release replaced the files) shows nothing
 * and is asked for again when the connection comes back, the page is shown again, or after half a minute: never an error that would take
 * the page, or a ride, down with it.
 */
import { createElement, useEffect, useRef, useState, type ComponentType, type ReactNode } from "react";
import { afterMapDrawn } from "../lib/mapDrawn.ts";

type Loader = () => Promise<unknown>;
/** A part that did not arrive is asked for again after this long, at most (our default, unmeasured). */
const RETRY_MS = 30_000;
const loaders: Loader[] = [];
/** Fetched after the parts (preloadToo). */
const extras: Loader[] = [];

/** A later part, with its code's state: `loaded()` once it is in, `load()` to ask for it (a press that must not show an
 *  empty screen waits for it: App's Start and Resume). */
export type LaterPart<P extends object> = ComponentType<P> & { loaded: () => boolean; load: () => Promise<unknown> };

/**
 * A component from a module loaded on first render, remembered for the idle preload. `missing`: what shows in its place
 * until then, `failed` once its code did not arrive, with `again` to ask for it at once and what to do when it shows.
 */
export function later<P extends object>(load: () => Promise<ComponentType<P>>, missing?: (props: P, failed: boolean, again: (shown?: () => void) => void) => ReactNode): LaterPart<P> {
  let loaded: ComponentType<P> | null = null;
  let pending: Promise<ComponentType<P>> | null = null;
  const once = () =>
    (pending ??= load().then(
      (component) => (loaded = component),
      (error: unknown) => {
        pending = null; // the next attempt asks again
        throw error;
      },
    ));
  loaders.push(once);
  function LaterPart(props: P) {
    const [attempt, setAttempt] = useState(0);
    const [failed, setFailed] = useState(false);
    const whenShown = useRef<(() => void) | undefined>(undefined);
    const shown = loaded !== null;
    useEffect(() => {
      // Rendered empty: wait for the code (or, if it came between this render and now, show it at once).
      if (shown) {
        whenShown.current?.();
        return;
      }
      let live = true;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const again = () => {
        if (live) setAttempt((n) => n + 1);
      };
      once().then(again, () => {
        if (!live) return;
        setFailed(true);
        // Not there (offline, or a release replaced the files): ask again when back online, when the page is
        // shown again, or after RETRY_MS (our default), whichever is first.
        window.addEventListener("online", again, { once: true });
        document.addEventListener("visibilitychange", again, { once: true });
        timer = setTimeout(again, RETRY_MS);
      });
      return () => {
        live = false;
        clearTimeout(timer);
        window.removeEventListener("online", again);
        document.removeEventListener("visibilitychange", again);
      };
    }, [shown, attempt]);
    if (loaded) return createElement(loaded, props);
    return missing?.(props, failed, (then) => {
      whenShown.current = then;
      setFailed(false);
      setAttempt((n) => n + 1);
    });
  }
  return Object.assign(LaterPart, { loaded: () => loaded !== null, load: once });
}

/** Code that is not a component, fetched with the later parts; what uses it loads it itself and answers a failure. */
export function preloadToo(load: Loader): void {
  extras.push(load);
}

/** Loads every later part, one after another, when the browser is idle; at most once. */
let preloaded = false;
export function preloadLater(idle: (run: () => void) => void = whenIdle): void {
  if (preloaded) return;
  preloaded = true;
  idle(() => {
    void [...loaders, ...extras].reduce<Promise<unknown>>((done, load) => done.then(() => load().catch(() => undefined)), Promise.resolve());
  });
}

function whenIdle(run: () => void): void {
  const w = globalThis as { requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => void };
  if (typeof w.requestIdleCallback === "function") w.requestIdleCallback(run, { timeout: 5_000 });
  else setTimeout(run, 2_000);
}

/** App's hook: the later parts load once the map has drawn (lib/mapDrawn.ts). */
export function usePreloadLater(): void {
  useEffect(() => afterMapDrawn(preloadLater), []);
}

/**
 * Renders `children` (a later part) once `when` has been true, and from then on, so a dialog that closes stays
 * mounted as it did before it was split out.
 */
export function Once({ when, children }: { when: boolean; children: ReactNode }) {
  const [seen, setSeen] = useState(when);
  if (when && !seen) setSeen(true);
  return seen || when ? children : null;
}
