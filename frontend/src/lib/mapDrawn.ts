/**
 * On a first visit the background downloads (the service worker's install, app/later.tsx's parts) wait for the map's
 * first complete drawing, so they do not take the connection from its tiles.
 */

/** They start by this long after the page asks, map or no map (no WebGL, no signal, a background tab). Our default. */
export const MAP_WAIT_MS = 20_000;

let drawn = false;
const waiting = new Set<() => void>();

/** The map has drawn all it asked for (MapView, the map's first "idle"), or the rider keeps a route or starts a ride (App). */
export function mapDrawn(): void {
  drawn = true;
  [...waiting].forEach((go) => go());
}

/**
 * Runs `start` once, when the map has drawn or MAP_WAIT_MS is up; at once where a service worker already has the page
 * (its files are on the phone, and its update check is not held up). No cancel: a map that cannot be made takes the
 * page down to the crash screen, and the app is still kept for offline.
 */
export function afterMapDrawn(start: () => void): void {
  if (drawn || navigator.serviceWorker?.controller) return start();
  const go = () => {
    clearTimeout(timer);
    waiting.delete(go);
    start();
  };
  const timer = setTimeout(go, MAP_WAIT_MS);
  waiting.add(go);
}
