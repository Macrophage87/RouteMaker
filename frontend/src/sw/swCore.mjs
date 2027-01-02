/**
 * The installable app's service worker (WEB-NAV-plan.md section 8, phase P2), hand-written, no
 * Workbox. This file is both the worker's code and a module the tests import: swPlugin.mjs writes
 * dist/sw.js from it at build time (the `export` words dropped, the build's id and precache list
 * appended), so there is one copy of every rule.
 *
 * Scope "/". What it touches, and nothing else (`ruleFor`; an allowlist, so a path added to the site
 * later is passed through untouched until it is listed here):
 *
 * | Request                                   | Rule                                                  |
 * |-------------------------------------------|-------------------------------------------------------|
 * | navigation to / or /index.html            | network first, SHELL_TIMEOUT_MS or a 5xx: kept shell  |
 * | any other navigation                      | not intercepted (sign-in, the admin, /static, presets)|
 * | /assets/{federal-land,campsites,wilderness,ghost-bikes,ferries}-*.json, lang-*.js | cache first; else fetched and kept on first use       |
 * | /assets/cell-*.json, cells-*.json (map cells) | the same, in a cache updates keep; one copy of each square |
 * | /assets/*                                 | precached at install; cache first                     |
 * | /favicon.*, /icons/*, /licenses.txt       | stale-while-revalidate                                |
 * | /basemap/fonts/*, /basemap/sprites/*      | the kept routes' bucket first, else the network       |
 * | /basemap/region.pmtiles, /tiles/*         | not intercepted (the page keeps them: corridor.ts)    |
 * | /api/*, /auth/*, /healthz, any non-GET    | not intercepted, never cached                         |
 * | another origin                            | not intercepted                                       |
 *
 * Nothing private is cached: no API answer, no sign-in page, no position. The kept routes (the
 * rider's own, OWNER-DECISIONS 465a) are written by the page (lib/offlineRouteStore.ts), never by
 * this worker; it only reads their glyphs and sprite back.
 *
 * Updates: a new worker installs only when the edge's index.html is the same build as itself
 * (`buildOf`), so a deploy caught half published (sw.js copied, index.html not yet renamed) fails the
 * install and the browser tries again on the next load. Installed, it waits; the page offers "A new
 * version of RouteMaker is ready" with Reload (lib/appWorker.ts), and only that press sends
 * SKIP_WAITING. On activate, the caches of older builds are deleted. The kill switch is swKill.mjs.
 */

/** Every cache this worker makes starts with this; the kill switch deletes exactly these. */
export const APP_CACHE_PREFIX = "routemaker-app-";
/** The small files kept by stale-while-revalidate, across builds. */
export const STATIC_CACHE = "routemaker-app-static";
/**
 * The map cells looked at, along a kept route or with a downloaded area (lib/cellStore.ts), across builds. One copy of
 * each square and no other limit, so none is dropped for another: today's whole map is 1,355, 189 MB unpacked.
 */
export const CELL_CACHE = "routemaker-app-cells";
/** The kept routes' bucket (lib/offlineRouteStore.ts OFFLINE_BUCKET; a test holds the two equal). */
export const OFFLINE_BUCKET = "routemaker-offline-v1";
/** The shell's key in the build's cache. */
export const SHELL_KEY = "/index.html";
/** A shared route's link, `/s/<32 hex>` (its preview's path, core.share_preview). */
const SHARED_LINK = /^\/s\/[0-9a-f]{32}$/;
/** How long a navigation waits for the network before the kept shell answers. */
export const SHELL_TIMEOUT_MS = 3000;
/** index.html's <meta name=...> carrying the build's id (swPlugin.mjs writes it). */
export const BUILD_META = "routemaker-build";
/** The one message the page sends: the rider pressed Reload. */
export const SKIP_WAITING = "SKIP_WAITING";

/**
 * Assets left out of the precache, so an install does not download them: the federal land (about 87 KB compressed;
 * lib/federalLand.ts), which only Mass Ride uses (review fe-perf-6), the Campsites layer's file (about 55 KB
 * compressed; lib/campsites.ts), loaded when the layer is turned on or a ride or Roam starts, the Wilderness
 * areas (about 340 KB compressed; app/wildernessNear.ts), loaded when the map first reaches one, the ghost
 * bikes (app/GhostBikesOverlay.ts), loaded when it is first close in, the ferries (app/FerriesOverlay.ts),
 * loaded after the page has started, and the languages'
 * catalogs (LANG_ASSET).
 * Fetched the first time the page asks, kept then in the build's cache (so it works offline after one use), and carried
 * into the next build's cache at its install while the file is unchanged.
 */
/**
 * A language's catalog (vite.config.ts chunkFileNames), its code in group 1. Spanish's is precached all the same: it was
 * in the app's script until it became a file of its own (lib/i18n.ts), so an installed app keeps it offline as before,
 * downloaded at the install and not before the page starts.
 */
export const LANG_ASSET = /^\/assets\/lang-([a-z]+)-[^/]*\.js$/;
export const LAZY_ASSET = /^\/assets\/(?:(?:campsites|federal-land|wilderness|ghost-bikes|ferries)-[^/]*\.json|lang-(?!es-)[^/]*\.js)$/;

/**
 * A map cell or the cells' manifest (lib/mapCellsPlugin.mjs); group 1 is which square of which layer, without the hash of
 * its content: a new build's copy has the same. Neither is ever in the precache list.
 */
export const CELL_ASSET = /^\/assets\/(cells|cell-[^/]*)-[^/-]*\.json$/;

/** The build's own cache: its assets and its shell. */
export function buildCache(buildId) {
  return `${APP_CACHE_PREFIX}${buildId}`;
}

/**
 * What the worker does with a request: "shell", "precache", "lazy", "cell", "static", "kept", or "pass" (no
 * respondWith at all, so the browser handles it exactly as with no worker).
 * `request` needs `method`, `url` and `mode`; `origin` is the worker's own.
 */
export function ruleFor(request, origin) {
  if (request.method !== "GET") return "pass";
  let url;
  try {
    url = new URL(request.url);
  } catch {
    return "pass";
  }
  if (url.origin !== origin) return "pass";
  const path = url.pathname;
  // A shared link (`/s/<id>`) is the page too: it reads the id from its path (lib/sharedRoutes.ts sharedIdFrom).
  if (request.mode === "navigate") return path === "/" || path === "/index.html" || SHARED_LINK.test(path) ? "shell" : "pass";
  if (LAZY_ASSET.test(path)) return "lazy";
  if (CELL_ASSET.test(path)) return "cell";
  if (path.startsWith("/assets/")) return "precache";
  if (path === "/favicon.svg" || path === "/favicon.ico" || path === "/licenses.txt" || path.startsWith("/icons/")) return "static";
  if (path.startsWith("/basemap/fonts/") || path.startsWith("/basemap/sprites/")) return "kept";
  return "pass";
}

/** The build id in an index.html, or null. */
export function buildOf(html) {
  const tag = /<meta\s+name="routemaker-build"\s+content="([^"]*)"/.exec(html);
  return tag ? tag[1] : null;
}

/** The caches to delete on activate: the worker's own, of any other build. Never the kept routes'. */
export function staleCaches(names, buildId) {
  return names.filter((name) => name.startsWith(APP_CACHE_PREFIX) && name !== buildCache(buildId) && name !== STATIC_CACHE && name !== CELL_CACHE);
}

/** The caches the kill switch deletes: every one of the worker's own, and only those. */
export function workerCaches(names) {
  return names.filter((name) => name.startsWith(APP_CACHE_PREFIX));
}

/**
 * Precache: the shell (only if it is this build's) and every asset of the build; and each of the
 * build's lazy assets that an older build's cache already holds (same hashed name, same file), so a
 * rider who has used it keeps it across an update without downloading it again.
 */
export async function precache(scope, buildId, assets, lazy = []) {
  const shell = await scope.fetch(SHELL_KEY, { cache: "no-store" });
  if (!shell.ok) throw new Error(`index.html answered ${shell.status}`);
  const found = buildOf(await shell.clone().text());
  if (found !== buildId) throw new Error(`index.html is build ${found}, this worker is ${buildId}: not yet published`);
  const cache = await scope.caches.open(buildCache(buildId));
  await cache.addAll(assets);
  if (lazy.length) {
    const older = (await scope.caches.keys()).filter((name) => name.startsWith(APP_CACHE_PREFIX) && name !== buildCache(buildId) && name !== STATIC_CACHE);
    for (const path of lazy) {
      for (const name of older) {
        const kept = await (await scope.caches.open(name)).match(path, ANY_VARY);
        if (kept) {
          await cache.put(path, kept);
          break;
        }
      }
    }
    // A language catalog whose file changed (a new hash): fetched again when an older build kept that language's
    // catalog, so a rider reading it keeps it offline across the update. Best effort: a failure leaves it lazy.
    for (const path of lazy) {
      const code = LANG_ASSET.exec(path)?.[1];
      if (!code || (await cache.match(path, ANY_VARY))) continue;
      const prefix = `/assets/lang-${code}-`;
      let used = false;
      for (const name of older) {
        const keys = await (await scope.caches.open(name)).keys();
        if (keys.some((request) => new URL(request.url).pathname.startsWith(prefix))) {
          used = true;
          break;
        }
      }
      if (used) await cache.add(path).catch(() => undefined);
    }
  }
  await cache.put(SHELL_KEY, shell);
}

/**
 * Activate: the older builds' caches go, and the open pages are taken (a first install works offline at once). The map
 * cells' cache is made here, so its being there tells the page that its worker keeps them (lib/keptSquares.ts).
 */
export async function activate(scope, buildId) {
  const names = await scope.caches.keys();
  await Promise.all(staleCaches(names, buildId).map((name) => scope.caches.delete(name)));
  await scope.caches.open(CELL_CACHE);
  await scope.clients.claim();
}

async function shell(scope, request, buildId, timeoutMs) {
  const network = scope.fetch(request);
  network.catch(() => undefined);
  let refused = null;
  const late = new Promise((resolve) => scope.setTimeout(() => resolve(null), timeoutMs));
  try {
    const answer = await Promise.race([network, late]);
    // A server error is no app: the kept shell opens the kept routes. A sign-in or a 404 passes through.
    if (answer && !(answer.status >= 500)) return answer;
    refused = answer;
  } catch {
    // No network: the kept shell.
  }
  const cache = await scope.caches.open(buildCache(buildId));
  const kept = await cache.match(SHELL_KEY, ANY_VARY);
  return kept ?? refused ?? network;
}

/**
 * Kept files answer whatever their Vary says: a module script's request carries Origin and the
 * precache's did not, so an edge that varies on Origin would otherwise miss every one. Safe here,
 * since each is one file under one name (hashed, or kept as it was fetched).
 */
const ANY_VARY = { ignoreVary: true };

async function fromCache(scope, name, request) {
  const cache = await scope.caches.open(name);
  return (await cache.match(request, ANY_VARY)) ?? scope.fetch(request);
}

/** A lazy asset: the build's kept copy, else the network's, kept for next time (hashed, so never stale). */
async function lazyAsset(scope, buildId, request, waitUntil) {
  const cache = await scope.caches.open(buildCache(buildId));
  const kept = await cache.match(request, ANY_VARY);
  if (kept) return kept;
  const response = await scope.fetch(request);
  if (response.ok) waitUntil(cache.put(request, response.clone()).catch(() => undefined));
  return response;
}

/**
 * A map cell or the manifest: the kept copy, else the network's, kept in place of another build's copy of it. Where a new
 * build's cannot be had, the copy kept before answers, so an update downloads nothing by itself and takes nothing away
 * with no signal; the squares of two builds join (lib/mapCells.mjs).
 */
async function cellAsset(scope, request, waitUntil) {
  const cache = await scope.caches.open(CELL_CACHE);
  const kept = await cache.match(request, ANY_VARY);
  if (kept) return kept;
  const pathOf = ({ url }) => new URL(url).pathname;
  const squareOf = (one) => CELL_ASSET.exec(pathOf(one))?.[1];
  const others = async () => (await cache.keys()).filter((key) => squareOf(key) === squareOf(request) && pathOf(key) !== pathOf(request));
  const network = scope.fetch(request);
  const response = await network.catch(() => null);
  if (!response?.ok) {
    const [older] = await others();
    return (older && (await cache.match(older, ANY_VARY))) ?? network;
  }
  const copy = response.clone();
  const keep = async () => {
    await cache.put(request, copy);
    await Promise.all((await others()).map((key) => cache.delete(key, ANY_VARY)));
  };
  waitUntil(keep().catch(() => undefined));
  return response;
}

/** The kept routes' glyphs and sprite; with no route kept the bucket is not there, and opening it would create it. */
async function fromKept(scope, request) {
  if (!(await scope.caches.has(OFFLINE_BUCKET))) return scope.fetch(request);
  return fromCache(scope, OFFLINE_BUCKET, request);
}

function staleWhileRevalidate(scope, request, waitUntil) {
  const answer = scope.caches.open(STATIC_CACHE).then(async (cache) => {
    const kept = await cache.match(request, ANY_VARY);
    const fresh = scope.fetch(request).then((response) => {
      if (response.ok) return cache.put(request, response.clone()).then(() => response);
      return response;
    });
    waitUntil(fresh.catch(() => undefined));
    return kept ?? fresh;
  });
  return answer;
}

/** The answer for a request whose rule is not "pass". */
export function respond(scope, rule, request, buildId, waitUntil = () => undefined, timeoutMs = SHELL_TIMEOUT_MS) {
  if (rule === "shell") return shell(scope, request, buildId, timeoutMs);
  if (rule === "precache") return fromCache(scope, buildCache(buildId), request);
  if (rule === "lazy") return lazyAsset(scope, buildId, request, waitUntil);
  if (rule === "cell") return cellAsset(scope, request, waitUntil);
  if (rule === "static") return staleWhileRevalidate(scope, request, waitUntil);
  if (rule === "kept") return fromKept(scope, request);
  return scope.fetch(request);
}

/** The worker's listeners, on `scope` (the worker's `self`, or a stand-in in the tests). */
export function installWorker(scope, { buildId, assets, lazy = [] }) {
  scope.addEventListener("install", (event) => event.waitUntil(precache(scope, buildId, assets, lazy)));
  scope.addEventListener("activate", (event) => event.waitUntil(activate(scope, buildId)));
  scope.addEventListener("message", (event) => {
    if (event.data && event.data.type === SKIP_WAITING) scope.skipWaiting();
  });
  scope.addEventListener("fetch", (event) => {
    const rule = ruleFor(event.request, scope.location.origin);
    if (rule === "pass") return;
    event.respondWith(respond(scope, rule, event.request, buildId, (p) => event.waitUntil(p)));
  });
}
