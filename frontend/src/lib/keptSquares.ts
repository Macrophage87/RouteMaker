/**
 * The map's squares (lib/cellStore.ts) for what the rider kept for no signal before the app had squares: the update's
 * service worker deletes the whole files that used. Once that worker has the page, the squares are fetched for it
 * to keep, one at a time (lib/regionPack.ts watchPackUpdates). Done once: the note that it is lies in the squares' own
 * cache, so it goes when they do.
 */

/** The squares' cache (sw/swCore.mjs CELL_CACHE; a test holds the two equal): there only once a worker that keeps them runs. */
export const CELL_CACHE = "routemaker-app-cells";
const DONE = "/kept-squares-done";

let running = false;

/** `parts`: each fetches the squares of one kind of thing kept, and says whether all are in; asked again until all do. */
export async function keepSquaresOnce(parts: ReadonlyArray<() => Promise<boolean>>): Promise<void> {
  if (running || typeof caches === "undefined" || !navigator.serviceWorker?.controller) return;
  running = true;
  try {
    if (!(await caches.has(CELL_CACHE))) return;
    const cache = await caches.open(CELL_CACHE);
    if (await cache.match(DONE)) return;
    let whole = true;
    for (const part of parts) whole = (await part()) && whole;
    if (whole) await cache.put(DONE, new Response("1"));
  } finally {
    running = false;
  }
}
