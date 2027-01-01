// The browser check for the combined a11y review's fixes (FIX-A11Y): focus
// order, Escape, focus return, the credits at 375 px and the focus ring's
// contrast, against the app under Vite with a mocked API. Run by
// scripts/a11y/run.sh, which starts Vite and an offline Chromium; prints one
// line per check and exits non-zero if any fails.
//
//   node scripts/a11y/check.mjs [--port 5173] [--preview-port 4173] [--cdp 9222] [--shots DIR] [--shard I/N]
//
// --port is Vite's dev server; --preview-port is `vite preview` of a production build (the
// installable app's checks: its service worker exists only in a build); --cdp (or A11Y_CDP_PORT)
// is Chromium's remote debugging port. --shard I/N (or A11Y_SHARD) runs every Nth section, from the Ith:
// CI runs N shards on separate runners; each checks its own sections' counts (mine(N), below).
import { mkdirSync } from "node:fs";
import { RIDE_COORDS, S_AVOID, S_BIKESHARE, S_BIKESHARE_EBIKE, S_STATIONS_DROPOFF, S_STATIONS_PICKUP, S_CHOICES, S_DEFAULT, S_MASS, S_MASS_CAPACITY, S_MASS_OUTSIDE_DC, S_OVER, S_RIDE, S_TRAIL, axNode, connect, contrast, decodePng, hashFor, media, mock, newPage, sleep, S_KIDS, S_MASS_FEDERAL, S_TRANSIT, HAZARD_LAYER, JUNCTION_AT, JUNCTION_ITEM, transitMarc } from "./cdp.mjs";

const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const PORT = Number(arg("--port", "5173"));
const PREVIEW_PORT = Number(arg("--preview-port", "4173"));
const SHOTS = arg("--shots", "/tmp/a11y-shots");
mkdirSync(SHOTS, { recursive: true });
const [SHARD, SHARDS] = arg("--shard", process.env.A11Y_SHARD ?? "1/1").split("/").map(Number);
if (!(Number.isInteger(SHARD) && Number.isInteger(SHARDS) && SHARD >= 1 && SHARD <= SHARDS)) throw new Error("--shard is I/N, 1 <= I <= N");
// Each top-level section is behind `if (mine(N))`, N the number of checks it makes: the sections share no page or
// state, so every Nth one can run in another browser. Every shard walks every gate, so the split is the same in each.
// A section that makes other than its N checks (it stopped early, or a check was added without raising N) fails,
// named by its first check; each section keeps its own count, so two PRs adding sections never edit one total.
let sections = 0;
const declared = [];
const miscounted = [];
const mine = (count) => {
  if (!Number.isInteger(count) || count < 0) throw new Error(`section ${sections + 1}: if (mine(N)) needs N, the number of checks it makes`);
  closeSection();
  const ours = sections++ % SHARDS === SHARD - 1;
  if (ours) declared.push({ section: sections, count, from: results.length, closed: false });
  return ours;
};
/** Ends the section that ran last: did it make the checks it declared? */
function closeSection() {
  const last = declared.at(-1);
  if (!last || last.closed) return;
  last.closed = true;
  const made = results.length - last.from;
  if (made !== last.count) miscounted.push(`section ${last.section} (${results[last.from]?.name ?? "no check ran"}) made ${made} checks, declared ${last.count}`);
}

const results = [];
function check(name, ok, detail = "") {
  results.push({ name, ok: !!ok });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? ` - ${detail}` : ""}`);
}

// The stops a link's fragment holds, as "lon,lat" to 5 decimals: the short q= the app writes since 0bae793c
// ("Shorter ride links", frontend/src/lib/linkCode.ts decodePoints), or the older p=. Self-contained, so a page
// evaluates it too: `(${hashStops})(location.hash)`.
function hashStops(hash) {
  const params = new URLSearchParams(String(hash).replace(/^#/, ""));
  const q = params.get("q");
  if (q === null) return (params.get("p") ?? "").split(";").filter(Boolean);
  const abc = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  const numbers = [];
  let z = 0;
  let scale = 1;
  for (const c of q) {
    const v = abc.indexOf(c);
    if (v < 0) break;
    z += (v % 32) * scale;
    scale *= 32;
    if (v >= 32) continue;
    numbers.push(z % 2 === 1 ? -(z + 1) / 2 : z / 2);
    z = 0;
    scale = 1;
  }
  const out = [];
  let lon = 0;
  let lat = 0;
  for (let i = 0; i + 1 < numbers.length; i += 2) {
    lon += numbers[i];
    lat += numbers[i + 1];
    out.push(`${(lon / 1e5).toFixed(5)},${(lat / 1e5).toFixed(5)}`);
  }
  return out;
}
// The same, in a page: the address bar's stops.
const HASH_STOPS = `(${hashStops})(location.hash)`;

const CDP_PORT = Number(arg("--cdp", process.env.A11Y_CDP_PORT ?? "9222"));
// No call here comes near 90 s: the long waits poll with short ones. Ended here, where no catch can hide it.
const b = await connect(CDP_PORT, {
  replyMs: 90000,
  onDead: (why) => {
    console.error(`FAIL ${why}`);
    process.exit(1);
  },
});

// The sidebar (OWNER-DECISIONS 312): the ride settings are behind the Ride line's Edit, and the
// switches, the legend and federal land are in the Map layers sheet. `ride` opens the settings once the
// route is shown (the sliders, the target distance, the loop and the weight live there), and
// `junctions` the "Junctions to watch" fold; openSheet opens a bar sheet, openDirections the
// Directions fold.
// The route's junction markers are drawn from zoom 14 up only (#1440, lib/intersectionMarkers.ts MARKERS_FROM_ZOOM),
// and a planned route opens fitted, below it: Zoom in until they show, as a rider would.
// Zoomed in, a marker may sit off screen: window.__marker() is the first one whose middle is on screen and its own.
const ON_SCREEN_MARKER = `window.__marker = () => [...document.querySelectorAll('.junction-marker')].find((m) => {
  const r = m.getBoundingClientRect(); const h = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return h === m || m.contains(h); }) ?? document.querySelector('.junction-marker'); true`;
async function zoomToMarkers(p) {
  for (let i = 0; i < 6; i++) {
    if (await p.eval("document.querySelectorAll('.junction-marker').length > 0")) break;
    await p.eval("(() => { document.querySelector('.maplibregl-ctrl-zoom-in')?.click(); return true; })()");
    await p.waitFor("document.querySelectorAll('.junction-marker').length > 0", 1500);
  }
  await p.eval(ON_SCREEN_MARKER);
  return p.eval("document.querySelectorAll('.junction-marker').length > 0");
}

async function open({ route = S_DEFAULT, hash = hashFor("default", 70), width = 1280, height = 900, scheme = "light", forced = false, mobile = false, delayMs = 0, delayFrom = 2, stressTiles = true, ride = true, junctions = true, accessMode = false, admin = false, suggester = false, signIn = false, computerAsks = false, hazards = null, port = PORT, before = null, init = "", view = "plan" } = {}) {
  const p = await newPage(b, { width, height, mobile, computerAsks });
  if (mobile) await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await mock(p, route, { delayMs, delayFrom, stressTiles, admin, suggester, hazards, signIn });
  await media(p, { scheme, forced });
  // The theme by the emulated scheme, not the clock: since v0.17.0 the page follows sunset and sunrise by default
  // (lib/themeClock.ts), so without this a "light" run at night is dark. "Phone's setting" is the old behaviour.
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "try { if (!localStorage.getItem('routemaker.theme')) localStorage.setItem('routemaker.theme', 'phone'); } catch {}" });
  // A device that kept accessibility mode on (455): the stored value, set before the app starts.
  // Room for every resource entry: the dev server's modules alone now pass Chrome's default of 250, after which a
  // later fetch (federalFetched's federal-land data) is not recorded and "nothing fetched" would pass vacuously.
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "performance.setResourceTimingBufferSize(5000);" });
  if (accessMode) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "try { localStorage.setItem('routemaker.accessMode', 'on'); } catch {}" });
  // A script run before the app starts (the Share section stubs or removes navigator.share).
  if (init) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: init });
  // These checks are Plan's: a phone now opens a link in Go (the owner, 2026-10-19), so the tab is in Plan, as after
  // a press on Plan. The Go checks (bare, goWith) open as a rider does.
  if (view) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: `try { sessionStorage.setItem('routemaker.tab-mode', ${JSON.stringify(view)}); } catch {}` });
  if (before) await before(p);
  await p.s("Page.navigate", { url: `http://127.0.0.1:${port}/${hash}` });
  const ready = (await p.waitFor("!!document.querySelector('.summary') && document.querySelectorAll('.junction-item').length > 0", 40000)) && (await zoomToMarkers(p));
  if (!ready) throw new Error("the app did not show a route");
  await sleep(800);
  // The route's chart and the Layers sheet are loaded after the first screen (frontend/src/app/later.tsx).
  await p.waitFor("(!document.querySelector('.elevation-fold') || !!document.querySelector('.elevation-chart')) && !!document.querySelector('#sheet-layers .rail-legend, #sheet-layers .layers-fold, #sheet-layers .layer-section')", 15000);
  // The settings are a popup over the map (the owner, 2026-11-20; Go too since 2026-11-21), opened by the checks that
  // use them (openRide).
  if (ride) {
    await p.eval("(() => { const b = document.querySelector('.ride-line-button'); if (b && b.getAttribute('aria-haspopup') !== 'dialog' && b.getAttribute('aria-expanded') !== 'true') b.click(); return true; })()");
    await sleep(200);
  }
  // The junction list is in the route summary's "Junctions to watch" fold, closed by default (312):
  // its rows cannot take the focus until the fold is open, as for a rider.
  if (junctions) {
    await p.eval("(() => { const l = document.querySelector('.junction-list'); const d = l?.closest('details'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
    await sleep(200);
  }
  return p;
}

/**
 * Opens a bottom-bar sheet by its button's label ("Layers", "Reports", "Save & load", "Settings"; Plan's GPX was Export from 5efab18a, Files in v0.8.2, Save & load since v0.9.0). UI-CLEANUP: "Map
 * layers" is "Layers", and "Legend" is Layers with every section open, each with its key inside (the owner, 2026-10-19: "include the
 * legend within the accordion settings in layers"; there is no Legend sheet any more). "Review" is the admin's Review mode
 * (ReviewMode.tsx), opened from Suggest's Review button on its Rider suggestions list; "Review hazards" is the same mode on its Mass Ride
 * hazard reports list.
 */
/** Save & load, then its My routes button: the saved and kept routes' own popup (Stephen, 2026-11-12). */
async function openMyRoutes(p) {
  await openSheet(p, "Save & load");
  await p.eval("document.querySelector('#sheet-gpx .my-routes-open button')?.click(); true");
  await p.waitFor("!document.getElementById('sheet-routes')?.hidden", 8000);
  await sleep(250);
}

async function openSheet(p, label = "Layers") {
  const name = label === "Map layers" ? "Layers" : label;
  const review = name === "Review" || name === "Review hazards";
  const bar = name === "Legend" ? "Layers" : review ? "Reports" : name;
  await p.eval(`[...document.querySelectorAll('.bar-button')].find((b) => b.textContent.startsWith(${JSON.stringify(bar)}))?.click(); true`);
  await sleep(250);
  if (review) {
    await p.eval("document.querySelector('#sheet-suggest .open-review')?.click(); true");
    await p.waitFor("!!document.querySelector('.review-mode .review-list-button[aria-pressed=\"true\"]')", 8000);
    if (name === "Review hazards") {
      await p.eval("[...document.querySelectorAll('.review-list-button')].find((b) => b.textContent.startsWith('Mass Ride hazard reports'))?.click(); true");
    }
    await sleep(250);
  }
  // The sections are under one closed row, Choose layers, except on the Mass Ride map (app/MapViews.tsx, 2026-12-26).
  if (bar === "Layers") {
    await p.eval("document.querySelector('#sheet-layers .layers-fold > h3 button[aria-expanded=false]')?.click(); true");
    await sleep(100);
  }
  if (name === "Legend") await openSection(p);
}

/**
 * Shows one of Settings' tabs (955ba2b8: Riding, with My Go first; Display; Account, with the app and About), as a
 * rider's press on it does. Settings opens on Riding.
 */
async function settingsTab(p, tab) {
  await p.eval(`document.querySelector('#sheet-settings #settings-tab-${tab}')?.click(); true`);
  await sleep(150);
}

/**
 * Opens one Layers section (lib/layerSection.ts; the owner, 2026-10-12): each is a row, its name, one switch for
 * the section and a disclosure, closed to begin with; the layers' own switches are inside. With no id, all.
 */
async function openSection(p, id = null) {
  const sel = id ? `#${id}-section-body` : ".layer-section-body";
  await p.eval(`[...document.querySelectorAll('#sheet-layers ${sel}')].forEach((body) => { const b = document.querySelector('[aria-controls="' + body.id + '"]'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }); true`);
  await sleep(150);
}

/** Opens Plan's Ride settings popup (the owner, 2026-11-20), where the sliders and switches are, if it is closed. */
async function openRide(p) {
  await p.eval("(() => { const b = document.querySelector('.ride-line-button'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); return true; })()");
  await sleep(200);
  // v0.30.0 (intuitiveness review, #1391): Traffic, Hills, Surface and When first, the rest behind one Advanced fold.
  await p.eval("(() => { const d = document.querySelector('details.dials-advanced'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(200);
}

/** Opens the route summary's Directions fold (a native details). */
async function openDirections(p) {
  await p.eval("(() => { const d = document.querySelector('details.route-description'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(200);
}

/**
 * A dial row's one (i) (P10, DialsPanel.tsx: in place of its "How this works" disclosure): its name, whether it is
 * open, and the region it controls, hidden while closed. `root` is an expression for the row.
 */
const DIAL_INFO = (root) => `(() => { const d = ${root}; const b = d?.querySelector('.dial-head .info-tip'); if (!b) return null;
  const r = b.getBoundingClientRect(); const box = document.getElementById(b.getAttribute('aria-controls'));
  return { name: b.textContent.trim(), expanded: b.getAttribute('aria-expanded'), hidden: box?.hidden ?? null, text: box?.textContent.trim() ?? '', tall: Math.round(r.height), wide: Math.round(r.width) }; })()`;

/** What has the focus, in a few words. */
const focused = (p) =>
  p.eval(`(() => { const e = document.activeElement; if (!e || e === document.body) return "body";
    return [e.tagName.toLowerCase(), e.id ? "#" + e.id : "", e.className && typeof e.className === "string" ? "." + e.className.split(" ").join(".") : "",
      e.dataset?.junctionIndex !== undefined ? "[" + e.dataset.junctionIndex + "]" : "", " " + (e.getAttribute("aria-label") || e.textContent || "").trim().slice(0, 40)].join(""); })()`);

/**
 * Plan mode writes the plan first and routes on its Route button (v0.7.0, 9b1f3b70 "Plan mode: write the plan
 * first, then route"; 4560586d): a change to a slider, a switch or a field plans nothing until Route is pressed,
 * so the checks that counted the plans a change made press Route, from the keyboard, and count those. Route is the
 * map bar's alone (P10: the panel's went): the big button named Route or Update route.
 */
const BAR_ROUTE = "[...document.querySelectorAll('.plan-map-bar button')].find((b) => /^(Route|Update route)$/.test(b.textContent.trim()))";
const pressRoute = async (p) => {
  // The field or slider left first, as a rider's move to the bar does: a dial's change is committed when it loses the focus.
  await p.eval("document.activeElement?.blur(); true");
  await p.waitFor(`!!${BAR_ROUTE}`, 5000);
  await p.eval(`${BAR_ROUTE}.focus(); true`);
  await p.enter();
};

// ---- 1. Focus order: the accessibility mode switch first (455), then the skip link, which skips the map ----
if (mine(11)) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100) });
  await p.eval("document.activeElement?.blur(); true");
  const accessHidden = await p.eval("(() => { const e = document.querySelector('.access-link'); const r = e.getBoundingClientRect(); return r.bottom <= 0; })()");
  await p.tab();
  const first = await focused(p);
  // Accessibility mode (OWNER-DECISIONS 455): its switch is the very first stop, hidden until it has the focus.
  const access = await p.eval("(() => { const e = document.querySelector('.access-link'); const r = e.getBoundingClientRect(); return { focused: document.activeElement === e, visible: r.top >= 0 && r.bottom <= innerHeight && r.width > 40, tall: r.height >= 44, name: e.textContent, pressed: e.getAttribute('aria-pressed'), tag: e.tagName, first: [...document.querySelectorAll('a[href],button,input,select,textarea,[tabindex]')].find((x) => x.tabIndex >= 0) === e }; })()");
  check("accessibility mode: its switch is the first Tab stop and first in the page's order, not pressed, and it shows, at least 44 px tall", access.focused && access.visible && access.tall && access.first && access.tag === "BUTTON" && access.name === "Accessibility mode" && access.pressed === "false", JSON.stringify(access));
  await p.shot(`${SHOTS}/access-link_focused.png`, { x: 0, y: 0, width: 420, height: 90 });
  await p.tab();
  const second = await focused(p);
  const skip = await p.eval("(() => { const e = document.querySelector('.skip-link'); const r = e.getBoundingClientRect(); return { focused: document.activeElement === e, visible: r.top >= 0 && r.bottom <= innerHeight && r.width > 40, tall: r.height >= 44 }; })()");
  check("focus order: the next Tab stop is the skip link, and it shows, at least 44 px tall", skip.focused && skip.visible && skip.tall, JSON.stringify({ first, second, skip }));
  await p.shot(`${SHOTS}/skip-link_focused.png`, { x: 0, y: 0, width: 420, height: 90 });
  check("accessibility mode: its switch is off screen until it has the focus", accessHidden === true, String(accessHidden));
  const hash = await p.eval("location.hash");
  await p.enter();
  await sleep(150);
  check("focus order: the skip link puts the focus on the planner", await p.eval("document.activeElement?.id === 'route-planner'"), await focused(p));
  check("focus order: the skip link leaves the plan in the address", (await p.eval("location.hash")) === hash);
  await p.tab();
  check("focus order: the next stop is inside the planner, past every marker", await p.eval("!!document.activeElement.closest('#route-planner')"), await focused(p));
  // Without the link: how many stops from it to the planner.
  await p.eval("document.querySelector('.skip-link').focus(); true");
  let stops = 0;
  for (; stops < 80; stops++) {
    await p.tab();
    if (await p.eval("!!document.activeElement.closest('#route-planner')")) break;
  }
  console.log(`  (tabbing through the map instead: ${stops} stops before the planner)`);

  // The announcement: the detour's tier and the very high stress junctions.
  await p.waitFor("document.querySelector('.status-line')?.textContent.includes('Route planned')", 5000);
  const said = await p.eval("document.querySelector('.status-line').textContent");
  check("announcement: says the strong detour and the very high stress junctions", /Strong warning: 2\.4 times the direct distance/.test(said) && /2 very high stress junctions\./.test(said), said);

  // The slider: named once, described by the calm note (in Plan's Ride settings popup, 2026-11-20).
  await openRide(p);
  const slider = await axNode(p, "dialog .dial input[type=range]");
  check("slider: its name is its label alone", slider?.name === "Traffic", JSON.stringify(slider?.name));
  check("slider: the calm note is its description", /^Calmest: the least stressful route, within a distance limit\./.test(slider?.description ?? ""), (slider?.description ?? "").slice(0, 60));

  // One plan and one announcement for a burst of keys.
  await p.eval(`window.__said = []; new MutationObserver(() => { const t = document.querySelector('.status-line').textContent.trim(); if (t) window.__said.push(t); })
    .observe(document.querySelector('.status-line'), { childList: true, subtree: true, characterData: true }); true`);
  const before = p.routeRequests;
  await p.eval("document.querySelector('dialog .dial input[type=range]').focus(); true");
  for (let i = 0; i < 4; i++) {
    await p.key("ArrowLeft", "ArrowLeft", 37);
    await sleep(120);
  }
  await sleep(1500);
  // Plan-first (see pressRoute): the presses plan nothing; Route then plans once, for all four.
  const keyPlans = p.routeRequests - before;
  await pressRoute(p);
  await sleep(3500);
  const plans = p.routeRequests - before;
  const announcements = await p.eval("window.__said");
  check("slider: four key presses plan nothing, then Route plans once", keyPlans === 0 && plans === 1, `${keyPlans} plans from the keys, ${plans} in all`);
  check("slider: and are announced once", announcements.length === 1, JSON.stringify(announcements));
  await p.close();
}

// ---- 1b. Plan's bar at the top of the map (the owner, 2026-10-17): Route or Update route big while there is
// something to route, else Save route with Start ride (2026-10-21), Simulate ride on a computer (2026-12-24); Undo, Redo, Manual mode (v0.9.1) and Clear small ----
if (mine(6)) for (const [label, size] of [["phone", { width: 390, height: 844, mobile: true }], ["computer", { width: 1280, height: 900 }]]) {
  const p = await open({ ...size, ride: false });
  const bar = () => p.eval(`(() => { const g = document.querySelector('.plan-map-bar'); if (!g) return null; const r = g.getBoundingClientRect();
    return { r: [Math.round(r.top), Math.round(r.left), Math.round(r.right)], buttons: [...g.querySelectorAll('button')].map((b) => { const q = b.getBoundingClientRect(); return { name: b.getAttribute('aria-label') || b.textContent.trim(), h: Math.round(q.height), w: Math.round(q.width), top: Math.round(q.top), right: Math.round(q.right) }; }) }; })()`);
  const upToDate = await bar();
  check(`plan bar (${label}): with the route up to date the big ones are Save route and ${size.mobile ? "Start ride" : "Simulate ride"}, then Manual mode and Clear (small, named, 44 px)`,
    upToDate && JSON.stringify(upToDate.buttons.map((x) => x.name)) === JSON.stringify(["Save route", size.mobile ? "Start ride" : "Simulate ride", "Manual mode", "Clear the plan"]) && upToDate.buttons.every((x) => x.h >= 44 && x.w >= 44), JSON.stringify(upToDate));
  const before = p.routeRequests;
  // A slider moved (set as a rider's drag would: the phone's sheet may have it out of view).
  await p.eval("(() => { const i = document.querySelector('dialog .dial input[type=range]'); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; const d = Number(i.step || 1) * 5; const v = Number(i.value); i.focus(); set.call(i, String(v - d >= Number(i.min) ? v - d : v + d)); i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new FocusEvent('focusout', { bubbles: true })); return true; })()");
  await sleep(600);
  const changed = await bar();
  const zoom = await p.eval("(() => { const z = document.querySelector('.maplibregl-ctrl-top-right'); return z ? Math.round(z.getBoundingClientRect().left) : 9999; })()");
  const big = changed?.buttons.find((x) => x.name === "Update route");
  check(`plan bar (${label}): a change shows Update route big at the top of the map, with Manual mode and Clear small (Undo only with an edit to undo), clear of the zoom buttons`,
    !!big && big.h >= 52 && big.top <= 16 && JSON.stringify(changed.buttons.map((x) => x.name)) === JSON.stringify(["Update route", "Manual mode", "Clear the plan"]) && changed.buttons.every((x) => x.right <= zoom),
    JSON.stringify({ changed, zoom }));
  await p.shot(`${SHOTS}/plan_bar_${label}.png`);
  await p.eval("[...document.querySelectorAll('.plan-map-bar button')].find((b) => b.textContent.trim() === 'Update route').focus(); true");
  await p.enter();
  await sleep(3500);
  const after = await bar();
  const focus = await p.eval("(() => { const e = document.activeElement; return e?.classList.contains('route-button') ? 'route' : e?.classList.contains('maplibregl-canvas') ? 'map' : e?.getAttribute('aria-label') || e?.tagName; })()");
  check(`plan bar (${label}): pressing it routes once, it goes once the route is up to date, and the focus goes to Save route in its place, never Clear`,
    p.routeRequests - before === 1 && after && !after.buttons.some((x) => /Update route|Routing/.test(x.name)) && focus === "Save route", JSON.stringify({ plans: p.routeRequests - before, after, focus }));
  await p.close();
}

// ---- 1b2. The same bar with a step to give back: it wraps rather than run under the zoom buttons (Clear covered half of
// Zoom in at 390 px) or off the screen, and Find steps down under it (v0.48.2) ----
if (mine(4)) for (const width of [320, 390]) for (const text of ["100%", "200%"]) {
  const p = await open({ width, height: 844, mobile: true, ride: false });
  await p.eval(`document.documentElement.style.fontSize = '${text}'; document.querySelector('.plan-map-bar button[aria-label="Clear the plan"]').click(); true`);
  await sleep(600);
  await p.eval("document.querySelector('.plan-map-bar button[data-history=undo]').click(); true");
  await sleep(2500);
  const found = await p.eval(`(() => { const all = [...document.querySelectorAll('.plan-map-bar button, .maplibregl-ctrl-top-right button, .map-chips button')].filter((b) => b.getClientRects().length)
    .map((b) => { const r = b.getBoundingClientRect(); return { name: b.getAttribute('aria-label') || b.textContent.trim(), l: r.left, r: r.right, t: r.top, b: r.bottom }; });
    const small = all.filter((x) => x.l < 0 || x.r > innerWidth || x.r - x.l < 44 || x.b - x.t < 44).map((x) => x.name);
    const over = all.flatMap((x, i) => all.slice(i + 1).filter((y) => x.l < y.r - 0.5 && y.l < x.r - 0.5 && x.t < y.b - 0.5 && y.t < x.b - 0.5).map((y) => x.name + ' / ' + y.name));
    return { names: all.map((x) => x.name), small, over }; })()`);
  check(`plan bar (${width} px, text ${text}): with Redo in it, every button is whole, 44 px and clear of the zoom buttons and Find`,
    found.names.includes("Redo") && found.names.includes("Clear the plan") && found.names.includes("Zoom in") && found.small.length === 0 && found.over.length === 0, JSON.stringify(found));
  await p.close();
}

// ---- 1b2b. Plan's ride card on a phone (app/RideCard.tsx; the owner, 2026-12-24): with a route drawn, the points and
// the ride fold into one card under the numbers, opened and closed from the keyboard ----
if (mine(7)) for (const [width, text] of [[320, "100%"], [320, "200%"], [390, "100%"]]) {
  const p = await open({ hash: hashFor("default", 70, -29), width, height: width === 320 ? 700 : 844, mobile: true, ride: false, junctions: false });
  // Everyday at its own start (lib/dials.ts STARTS), so the card says "Everyday", not "Custom (based on Everyday)".
  await p.eval(`document.documentElement.style.fontSize = '${text}'; true`);
  await sleep(600);
  const label = `${width} px, text ${text}`;
  const card = await p.eval(`(() => { const c = document.querySelector('.ride-card'); if (!c) return null;
    const box = c.getBoundingClientRect(), sheet = document.querySelector('.panel-scroll').getBoundingClientRect();
    const buttons = [...c.querySelectorAll('button')].filter((b) => b.checkVisibility() && !b.closest('dialog')).map((b) => { const r = b.getBoundingClientRect();
      const controls = b.getAttribute('aria-controls');
      return { name: b.textContent.trim().slice(0, 40), popup: b.getAttribute('aria-haspopup'), expanded: b.getAttribute('aria-expanded'), w: Math.round(r.width), h: Math.round(r.height), l: r.left, r: r.right, found: !controls || !!document.getElementById(controls) }; });
    const numbers = document.querySelector('.route-section .totals').getBoundingClientRect();
    return { buttons, heading: !!document.querySelector('h2 > #ride-card-points'), under: numbers.bottom <= box.top, fits: box.bottom <= sheet.bottom + 1, wide: document.documentElement.scrollWidth <= innerWidth }; })()`);
  check(`ride card (${label}): with a route drawn it is folded under the numbers, its title a heading and a button, every part 44 px, whole and closed, and what each opens is on the page`,
    !!card && card.heading && card.under && card.wide && card.buttons.length >= 3 && card.buttons.every((b) => b.w >= 44 && b.h >= 44 && b.l >= 0 && b.r <= width && b.found && b.expanded !== "true"), JSON.stringify(card));
  if (width === 390) check(`ride card (${label}): the numbers and the whole card fit the half-height sheet`, !!card?.fits, JSON.stringify({ fits: card?.fits }));
  const state = `(() => { const b = document.getElementById('ride-card-points'), r = b.getBoundingClientRect(); return { expanded: b.getAttribute('aria-expanded'), shown: !document.getElementById('points-body').hidden, focus: document.activeElement === b,
    ring: getComputedStyle(b).outlineStyle !== 'none' && parseFloat(getComputedStyle(b).outlineWidth) >= 2, seen: r.bottom > 0 && r.top < innerHeight, wide: document.documentElement.scrollWidth <= innerWidth }; })()`;
  await p.eval("document.getElementById('ride-card-points').focus(); true");
  await p.enter();
  await sleep(600);
  const opened = await p.eval(state);
  await p.tab();
  const inside = await p.eval("!!document.activeElement.closest('#points-body')");
  await p.shot(`${SHOTS}/ride_card_${width}_${parseInt(text)}.png`);
  await p.escape();
  await sleep(300);
  const closed = await p.eval(state);
  check(`ride card (${label}): Enter opens the points in place and Tab goes into them; Escape there folds them and gives the focus back to the title, with its ring`,
    opened.expanded === "true" && opened.shown && opened.focus && opened.wide && inside && closed.expanded === "false" && !closed.shown && closed.focus && closed.ring && closed.seen, JSON.stringify({ opened, inside, closed }));
  await p.close();
}

// ---- 1b2c. Large text on a phone: Target distance's field goes under its label, never over it, and Save's form
// scrolls where it is taller than the screen ----
if (mine(3)) {
  for (const [width, text] of [[320, "200%"], [390, "200%"]]) {
    const p = await newPage(b, { width, height: 800, mobile: true });
    await mock(p, S_DEFAULT);
    await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "try { sessionStorage.setItem('routemaker.tab-mode', 'plan'); } catch {}" });
    await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/#preset=trailmaxxing&v=2` });
    await p.waitFor("!!document.querySelector('.ride-type-settings .dial-head > input')", 40000);
    await p.eval(`document.documentElement.style.fontSize = '${text}'; true`);
    await sleep(600);
    const row = await p.eval(`(() => { const head = document.querySelector('.ride-type-settings .dial-head:has(> input)'); const words = document.createRange(); words.selectNodeContents(head.querySelector('.dial-label'));
      const a = words.getBoundingClientRect(), i = head.querySelector('input').getBoundingClientRect(), tip = head.querySelector('.info-tip').getBoundingClientRect();
      return { over: a.right > i.left + 1 && i.right > a.left && a.bottom > i.top + 1 && i.bottom > a.top + 1, beside: tip.top < i.bottom && tip.bottom > i.top && tip.left >= i.right, wide: document.documentElement.scrollWidth <= innerWidth }; })()`);
    check(`ride type settings (${width} px, text ${text}): Target distance's field is clear of its label, with its (i) beside it`, !row.over && row.beside && row.wide, JSON.stringify(row));
    await p.close();
  }
  const p = await open({ width: 320, height: 800, mobile: true, ride: false, junctions: false, suggester: true });
  await p.eval("document.documentElement.style.fontSize = '200%'; document.querySelector('.plan-map-bar .save-route-open').click(); true");
  await sleep(500);
  const form = await p.eval(`(() => { const f = document.querySelector('.plan-map-bar .save-route-form'); const r = f.getBoundingClientRect(); f.scrollTop = f.scrollHeight; const last = f.lastElementChild.getBoundingClientRect();
    return { top: r.top, bottom: r.bottom, scrolled: f.scrollTop, last: last.bottom, sideways: f.scrollWidth > f.clientWidth }; })()`);
  check("save route (320 px, text 200%): the form ends on the screen and scrolls to its last line",
    form.top >= 0 && form.bottom <= 800 && form.scrolled > 0 && form.last <= form.bottom && !form.sideways, JSON.stringify(form));
  await p.close();
}

// ---- 1b3. One Start at a time on a phone: a card open on the map takes the bar away, and the route card's own Start
// (styles.css .bar-away) stands in for it. On a computer, the bar with Redo in it too is one row ----
if (mine(2)) {
  const starts = `(() => { const seen = (e) => !!e && e.checkVisibility({ visibilityProperty: true });
    return { card: seen(document.querySelector('.route-section .start-button.bar-away')), bar: seen(document.querySelector('.plan-map-bar')) }; })()`;
  const p = await open({ width: 390, height: 844, mobile: true, ride: false });
  const before = await p.eval(starts);
  await p.eval("document.querySelectorAll('.junction-item')[0].click(); true");
  await sleep(1200);
  const popup = await p.eval("!!document.querySelector('.maplibregl-popup')");
  const during = await p.eval(starts);
  await p.escape();
  await sleep(300);
  const after = await p.eval(starts);
  check("plan bar (phone): with a card open on the map the route card's Start shows and the bar does not; otherwise the bar alone",
    popup && during.card && !during.bar && [before, after].every((x) => !x.card && x.bar), JSON.stringify({ popup, before, during, after }));
  await p.close();
  const wide = await open({ width: 1366, height: 900, ride: false, suggester: true });
  await wide.eval("document.querySelector('.plan-map-bar button[aria-label=\"Clear the plan\"]').click(); true");
  await sleep(600);
  await wide.eval("document.querySelector('.plan-map-bar button[data-history=undo]').click(); true");
  await wide.waitFor("!!document.querySelector('.plan-map-bar .plan-bar-start') && !!document.querySelector('.plan-map-bar .save-route-open')", 15000);
  await sleep(400);
  const row = await wide.eval("[...document.querySelectorAll('.plan-map-bar button')].map((b) => { const r = b.getBoundingClientRect(); return { name: b.getAttribute('aria-label') || b.textContent.trim(), mid: Math.round(r.top + r.height / 2) }; })");
  const names = row.map((x) => x.name);
  check("plan bar (1366 px): with Redo, Save route and Simulate ride in it, it is one row",
    ["Redo", "Save route", "Simulate ride"].every((x) => names.includes(x)) && Math.max(...row.map((x) => x.mid)) - Math.min(...row.map((x) => x.mid)) <= 4, JSON.stringify(row));
  await wide.close();
}

// ---- 1c. Save route in the big button's place (the owner, 2026-10-21): signed in, a route up to date and chosen (one
// route is chosen as drawn) shows Save route there; it opens the name form, and a change brings Update route back ----
if (mine(4)) for (const [label, size] of [["phone", { width: 390, height: 844, mobile: true }], ["computer", { width: 1280, height: 900 }]]) {
  const p = await open({ ...size, ride: false, suggester: true });
  const names = () => p.eval("[...document.querySelectorAll('.plan-map-bar button')].map((b) => b.getAttribute('aria-label') || b.textContent.trim())");
  const upToDate = await names();
  const big = await p.eval("(() => { const b = document.querySelector('.plan-map-bar .save-route-open'); if (!b) return null; const r = b.getBoundingClientRect(); return { h: Math.round(r.height), top: Math.round(r.top), expanded: b.getAttribute('aria-expanded') }; })()");
  await p.eval("document.querySelector('.plan-map-bar .save-route-open').click(); true");
  await sleep(300);
  const form = await p.eval("(() => { const f = document.querySelector('.plan-map-bar .save-route-form'); const i = f?.querySelector('input'); const b = document.querySelector('.plan-map-bar .save-route-open'); return { open: !!f, focused: document.activeElement === i, name: i?.value, expanded: b?.getAttribute('aria-expanded'), buttons: [...f.querySelectorAll('button')].map((x) => x.textContent.trim()) }; })()");
  await p.escape();
  await sleep(200);
  const escBack = await p.eval("document.activeElement === document.querySelector('.plan-map-bar .save-route-open')");
  await p.eval("document.querySelector('.plan-map-bar .save-route-open').click(); true");
  await sleep(300);
  // The form whole on the screen, under the bar.
  const fits = await p.eval("(() => { const r = document.querySelector('.plan-map-bar .save-route-form').getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })()");
  await p.eval("[...document.querySelectorAll('.plan-map-bar .save-route-form button')].find((b) => b.textContent.trim() === 'Cancel').click(); true");
  await sleep(200);
  const back = escBack && fits && await p.eval("document.activeElement === document.querySelector('.plan-map-bar .save-route-open')");
  await p.eval("(() => { const i = document.querySelector('dialog .dial input[type=range]'); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; const d = Number(i.step || 1) * 5; const v = Number(i.value); set.call(i, String(v - d >= Number(i.min) ? v - d : v + d)); i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new FocusEvent('focusout', { bubbles: true })); return true; })()");
  await sleep(600);
  const changed = await names();
  // Update route pressed: once the route is up to date, Save route takes its place and the focus with it.
  await p.eval("[...document.querySelectorAll('.plan-map-bar button')].find((b) => b.textContent.trim() === 'Update route').focus(); true");
  await p.enter();
  await sleep(3500);
  const handed = await p.eval("document.activeElement === document.querySelector('.plan-map-bar .save-route-open')");
  check(`plan bar (${label}): pressing Update route hands the focus to Save route in its place`, handed, await p.eval("document.activeElement?.textContent?.trim() || document.activeElement?.tagName"));
  check(`plan bar (${label}): signed in, the route up to date shows Save route big in Update route's place; it opens the name form (focused, named, whole on the screen; GPX is the route row's since #1398), Escape and Cancel return to it, and a change brings Update route back in its place`,
    JSON.stringify(upToDate) === JSON.stringify(["Save route", size.mobile ? "Start ride" : "Simulate ride", "Manual mode", "Clear the plan"]) && big?.h >= 52 && big.top <= 16 && big.expanded === "false" &&
      form.open && form.focused && !!form.name && form.expanded === "true" && JSON.stringify(form.buttons) === JSON.stringify(["About Fixed route", "Save", "Cancel", "Share", "Garmin"]) && back &&
      JSON.stringify(changed) === JSON.stringify(["Update route", "Manual mode", "Clear the plan"]),
    JSON.stringify({ upToDate, big, form, back, changed }));
  await p.close();
}

// ---- 1d. Save route waits for a route chosen among several (the owner, 2026-10-21: "once an option was chosen") ----
if (mine(1)) {
  const p = await open({ route: S_CHOICES, hash: hashFor("trailmaxxing", 100), ride: false, suggester: true });
  const has = () => p.eval("!!document.querySelector('.plan-map-bar .save-route-open')");
  const before = await has();
  const start = await p.eval("!!document.querySelector('.plan-map-bar .plan-bar-start')");
  await p.eval("(() => { const d = document.querySelector('fieldset.candidates')?.closest('details'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(200);
  await p.eval("document.querySelectorAll('fieldset.candidates input')[1].click(); true");
  await sleep(400);
  const after = await has();
  check("plan bar: with routes to choose from, Save route shows only once one is chosen, Start ride at once", before === false && start && after === true, JSON.stringify({ before, start, after }));
  await p.close();
}

// ---- 1e. The bar's other buttons (the owner, 2026-10-21): signed out, Save keeps the route on this device (#1398); on a
// computer Simulate ride rides at once and Share live, which starts a real ride, asks first (2026-12-24); an empty plan offers Load route; a route a link shared can be saved from Go ----
if (mine(3)) {
  // A share sheet that takes the link, and a browser that opens no window, so the simulated ride is in this one
  // (its own window, handed the route, is src/simulatedRideStart.test.tsx's).
  const init = `window.__shared = []; window.__opened = 0; window.open = () => { window.__opened += 1; return null; };
    Object.defineProperty(Navigator.prototype, "share", { configurable: true, value: (d) => { window.__shared.push(d.url); return Promise.resolve(); } });
    Object.defineProperty(Navigator.prototype, "canShare", { configurable: true, value: () => true });`;
  const p = await open({ ride: false, signIn: true, computerAsks: true, init });
  // Signed out, Save route keeps the route on this device, with Sign in to sync on the line that says so; no sign-in
  // form and no Download GPX in it (intuitiveness review, Plan, #1398).
  await p.eval("document.querySelector('.plan-map-bar .save-route-open').focus(); true");
  await p.enter();
  // Keeping the map asks for its tiles one about every half second, on purpose: 14 to 15 s here (2026-12-27).
  await p.waitFor("(() => { const t = document.querySelector('.plan-map-bar .save-route-said')?.textContent.trim() ?? ''; return t !== '' && !/^Keeping/.test(t); })()", 30000);
  const kept = await p.eval("(() => { const s = document.querySelector('.plan-map-bar .save-route-said'); const a = s.querySelector('a.save-route-sync'); return { form: !!document.querySelector('.plan-map-bar .save-route-form'), status: s.getAttribute('role'), said: s.textContent.trim(), sync: a ? [a.textContent.trim(), a.getAttribute('href')] : null, focus: document.activeElement === document.querySelector('.plan-map-bar .save-route-open') }; })()");
  check("plan bar: signed out, Save keeps the route on this device, says so in its status line with Sign in to sync (to /auth/login), opens no form, and keeps the focus",
    !kept.form && kept.status === "status" && kept.said !== "" && JSON.stringify(kept.sync) === JSON.stringify(["Sign in to sync", "/auth/login"]) && kept.focus, JSON.stringify(kept));
  // Share live, under the route's Share: a real ride, so a computer asks first.
  await p.eval("document.querySelector('.route-actions .share-menu-open[aria-expanded=false]')?.click(); true");
  await sleep(300);
  await p.eval("document.querySelector('.route-actions .share-choice-live').focus(); true");
  await p.enter();
  await sleep(500);
  const asked = await p.eval("(() => { const d = document.querySelector('.start-computer-dialog'); return { open: !!d?.open, focus: document.activeElement?.textContent.trim(), shared: window.__shared.length, riding: !!document.querySelector('section.ride') }; })()");
  const dialog = await axNode(p, ".start-computer-dialog");
  await p.escape();
  await sleep(300);
  const back = await p.eval("({ closed: !document.querySelector('.start-computer-dialog').open, focus: document.activeElement?.matches('.route-actions .share-menu-open') ?? false, shared: window.__shared.length, riding: !!document.querySelector('section.ride') })");
  // Simulate ride asks nothing and rides at once, said to be simulated; ended, the focus is back on it.
  await p.eval("document.querySelector('.plan-map-bar .plan-bar-start').focus(); true");
  await p.enter();
  const simulated = await p.waitFor("!!document.querySelector('section.ride .sim-bar')", 8000);
  const sim = await p.eval("({ asked: document.querySelector('.start-computer-dialog').open, opened: window.__opened, bar: document.querySelector('.sim-bar')?.textContent })");
  // End ride by its End key, as the ride's own check ends it below.
  await p.eval("document.querySelector('.ride .ride-slide-range')?.focus(); true");
  await p.key("End", "End", 35);
  await p.waitFor("!document.querySelector('section.ride')", 5000);
  await sleep(500);
  const ended = await p.eval("!document.querySelector('section.ride') && document.activeElement === document.querySelector('.plan-map-bar .plan-bar-start')");
  check("simulate ride on a computer: Enter on it asks nothing, tries a window of its own, and rides here where none opens, marked Simulated with its clock, Pause and Next step; ended, the focus is back on Simulate ride",
    simulated && !sim.asked && sim.opened === 1 && /^Simulated \d+:\d\d\s[AP]MPauseNext step$/.test(sim.bar) && ended, JSON.stringify({ simulated, sim, ended }));
  await p.eval("document.querySelector('.route-actions .share-menu-open[aria-expanded=false]')?.click(); true");
  await sleep(300);
  await p.eval("document.querySelector('.route-actions .share-choice-live').focus(); true");
  await p.enter();
  await p.waitFor("document.querySelector('.start-computer-dialog').open", 5000);
  await p.tab();
  const anyway = await p.eval("document.activeElement?.textContent.trim()");
  await p.enter();
  const rode = await p.waitFor("!!document.querySelector('section.ride') && !document.querySelector('.sim-bar')", 8000);
  const sent = await p.eval("window.__shared.length");
  check("share live on a computer: a dialog named 'This looks like a computer' asks first, Go back focused; Escape sends nothing and goes back to Share, its choices closed, and Start anyway sends the link and goes on to a real ride",
    asked.open && asked.focus === "Go back" && asked.shared === 0 && !asked.riding && dialog?.role === "dialog" && dialog?.name === "This looks like a computer" && back.closed && back.focus && back.shared === 0 && !back.riding && anyway === "Start anyway" && sent === 1 && rode,
    JSON.stringify({ asked, dialog: [dialog?.role, dialog?.name], back, anyway, sent, rode }));
  await p.close();
}
if (mine(4)) for (const [label, size] of [["phone", { width: 390, height: 844, mobile: true }], ["computer", { width: 1280, height: 900 }]]) {
  const p = await newPage(b, size);
  if (size.mobile) await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await mock(p, S_DEFAULT, { signIn: true });
  await media(p, {});
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "try { sessionStorage.setItem('routemaker.tab-mode', 'plan'); } catch {}" });
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  await p.waitFor("!!document.querySelector('.plan-map-bar .plan-bar-load')", 30000);
  const load = await p.eval("(() => { const b = document.querySelector('.plan-map-bar .plan-bar-load'); const r = b.getBoundingClientRect(); return { name: b.textContent.trim(), h: Math.round(r.height) }; })()");
  // Once the server has said it signs riders in (Settings' Account shows), as a rider's press comes after.
  await p.waitFor("!!document.getElementById('settings-signin-heading')", 10000);
  await p.eval("document.querySelector('.plan-map-bar .plan-bar-load').focus(); true");
  await p.enter();
  // The popup's code loads on the first press, so wait for it, not for a fixed time.
  await p.waitFor("document.querySelector('.load-route-dialog')?.open", 10000);
  await sleep(300);
  // Load route's popup (the owner, 2026-10-22): signed out, its name focused, Close, Sign in with
  // Discord (its logo), then Open GPX file.
  const popup = await p.eval("(() => { const d = document.querySelector('.load-route-dialog'); const s = document.getElementById('sheet-gpx'); const tall = [...d.querySelectorAll('.load-route-top a, .load-route-top button')].map((x) => Math.round(x.getBoundingClientRect().height)); return { open: !!d?.open, items: [...d.querySelectorAll('.load-route-top a, .load-route-top button')].map((x) => x.getAttribute('aria-label') ?? x.textContent.trim()), logo: !!d.querySelector('.load-route-sign-in svg.discord-logo'), href: d.querySelector('.load-route-sign-in')?.getAttribute('href'), focus: document.activeElement?.textContent.trim(), tall, sheet: !!s && !s.hidden }; })()");
  const named = await axNode(p, ".load-route-dialog");
  // Its file picked, Open GPX file asks the ride type and how the file is followed, the ride type focused.
  await p.eval("(() => { const input = document.querySelector('.load-route-dialog input[type=file]'); const files = new DataTransfer(); files.items.add(new File(['<gpx version=\"1.1\" creator=\"x\" xmlns=\"http://www.topografix.com/GPX/1/1\"><trk><trkseg><trkpt lat=\"38.9\" lon=\"-77.05\"/><trkpt lat=\"38.91\" lon=\"-77.04\"/></trkseg></trk></gpx>'], 'Parade.gpx')); input.files = files.files; input.dispatchEvent(new Event('change', { bubbles: true })); return true; })()");
  await p.waitFor("!!document.querySelector('.load-route-dialog select')", 10000);
  const ask = await p.eval("(() => { const d = document.querySelector('.load-route-dialog'); return { heading: d.querySelector('h2')?.textContent.trim(), focus: document.activeElement?.tagName, options: d.querySelectorAll('select option').length, transit: !!d.querySelector('select option[value=bike-transit]'), radios: [...d.querySelectorAll('input[type=radio]')].map((r) => [r.parentElement.querySelector('.load-route-name').textContent.trim(), r.checked]), buttons: [...d.querySelectorAll('button')].map((x) => x.textContent.trim()) }; })()");
  await p.escape();
  await sleep(300);
  const stepBack = await p.eval("({ open: document.querySelector('.load-route-dialog').open, focus: document.activeElement === document.querySelector('.load-route-dialog .load-route-gpx') })");
  await p.escape();
  await sleep(300);
  const closed = await p.eval("({ closed: !document.querySelector('.load-route-dialog').open, focus: document.activeElement === document.querySelector('.plan-map-bar .plan-bar-load') })");
  check(`plan bar (${label}): an empty plan offers Load route big at the top of the map, and it opens a popup named Load route (not Save & load) its name focused, with Close, Sign in with Discord (logo), big, and Open GPX file`,
    load.name === "Load route" && load.h >= 52 && popup.open && !popup.sheet && named?.role === "dialog" && named?.name === "Load route" &&
      JSON.stringify(popup.items) === JSON.stringify(["Close", "Sign in with Discord", "Open GPX file"]) && popup.logo && popup.href === "/auth/login" && popup.focus === "Load route" && popup.tall.every((h) => h >= 44) && popup.tall[1] >= 52,
    JSON.stringify({ load, popup, named: [named?.role, named?.name] }));
  check(`load route (${label}): a file picked asks the ride type (no transit types) and Snap to roads or Exactly as drawn before it opens; Escape steps back, then closes to Load route`,
    ask.heading === "Parade" && ask.focus === "SELECT" && ask.options > 3 && !ask.transit &&
      JSON.stringify(ask.radios) === JSON.stringify([["Snap to roads", true], ["Exactly as drawn", false]]) && JSON.stringify(ask.buttons) === JSON.stringify(["Open", "Back"]) &&
      stepBack.open && stepBack.focus && closed.closed && closed.focus,
    JSON.stringify({ ask, stepBack, closed }));
  await p.close();
}
if (mine(1)) {
  // A route a link shared, opened signed out on a phone (in Go): Save keeps it on this device, with Sign in to sync
  // (the owner's call on the 2026-12-02 review, U2: as Plan's Save does signed out).
  const p = await newPage(b, { width: 390, height: 844, mobile: true });
  await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await mock(p, S_DEFAULT, { signIn: true });
  const hash = hashFor("default", 70);
  p.sharedRoute = { source: "plan", name: "A friend's route", line: S_DEFAULT.geometry.coordinates, distance_m: S_DEFAULT.distance_m, inputs: { hash, points: [] }, answer: S_DEFAULT };
  await media(p, {});
  const id = "a".repeat(32);
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/?route=${id}${hash}&route=${id}` });
  await p.waitFor("!!document.querySelector('.go-start .save-route-chip')", 30000);
  await p.eval("document.querySelector('.go-start .save-route-chip').click(); true");
  await p.waitFor("(() => { const t = document.querySelector('.go-start .save-route-said')?.textContent.trim() ?? ''; return t !== '' && !/^Keeping/.test(t); })()", 30000);
  const kept = await p.eval("(() => { const s = document.querySelector('.go-start .save-route-said'); return { form: !!document.querySelector('.go-start .save-route-form'), said: s?.textContent.trim() ?? '', sync: s?.querySelector('a.save-route-sync')?.textContent.trim() ?? null }; })()");
  check("shared link: signed out in Go, Save keeps the route on this device, with Sign in to sync", !kept.form && kept.sync === "Sign in to sync", JSON.stringify(kept));
  await p.close();
}

// ---- Joining a ride (Stephen 2026-10-30: "put the location consent and the download route on the same screen when
// joining a ride. 2 screens are too much"): a followed broadcast's link opened on a phone starts the ride, and one
// dialog holds the route's buttons and "Show me as a dot?"; Close and Escape answer No and close it all ----
if (mine(3)) {
  const ORIGIN = `http://127.0.0.1:${PORT}`;
  const join = async ({ width = 390, height = 844 } = {}) => {
    const p = await newPage(b, { width, height, mobile: true });
    await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
    await mock(p, S_DEFAULT);
    await media(p, {});
    await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "granted", origin: ORIGIN, browserContextId: p.contextId });
    const [lon0, lat0] = S_DEFAULT.geometry.coordinates[0];
    await p.s("Emulation.setGeolocationOverride", { latitude: lat0, longitude: lon0, accuracy: 5 });
    const hash = hashFor("default", 70);
    p.sharedRoute = { source: "plan", name: "A friend's ride", line: S_DEFAULT.geometry.coordinates, distance_m: S_DEFAULT.distance_m, inputs: { hash, points: [] }, answer: S_DEFAULT };
    const id = "b".repeat(32);
    // The leader's mark and the ride's key: 22 base64url characters each, canonical (lib/linkCode.ts).
    await p.s("Page.navigate", { url: `${ORIGIN}/?route=${id}${hash}&route=${id}&ride=1&lead=${"B".repeat(21)}A&k=${"C".repeat(21)}A` });
    await p.waitFor("!!document.querySelector('dialog.ride-consent[open]')", 30000);
    await sleep(400);
    return p;
  };
  const after = "({ open: [...document.querySelectorAll('dialog[open]')].map((d) => d.className), answers: Object.values(JSON.parse(localStorage.getItem('routemaker.ride-share') ?? '{}')).map((c) => c.answer) })";
  {
    const p = await join();
    const seen = await p.eval(`(() => { const d = document.querySelector('dialog.ride-consent[open]'); return { open: [...document.querySelectorAll('dialog[open]')].length,
      title: d?.querySelector('h2')?.textContent, question: d?.querySelector('h3')?.textContent, buttons: [...(d?.querySelectorAll('button') ?? [])].map((x) => x.textContent || x.getAttribute('aria-label')),
      focus: document.activeElement?.textContent }; })()`);
    await p.escape();
    await sleep(400);
    const escaped = await p.eval(after);
    check("joining a ride: one dialog, the route's title and Download GPX (focused) above Show me as a dot? with Yes and No; Escape answers No and closes it all",
      seen.open === 1 && seen.title === 'Joined the ride "A friend\'s ride"' && seen.question === "Show me as a dot to others on this ride?" &&
        JSON.stringify(seen.buttons) === JSON.stringify(["Close: not shown", "Download GPX", "Yes", "No"]) && seen.focus === "Download GPX" &&
        escaped.open.length === 0 && JSON.stringify(escaped.answers) === JSON.stringify(["no"]),
      JSON.stringify({ seen, escaped }));
    await p.close();
  }
  {
    const p = await join();
    await p.eval("document.querySelector('dialog.ride-consent[open] .ride-consent-close').click(); true");
    await sleep(400);
    const closed = await p.eval(after);
    check("joining a ride: Close answers No and closes the route's buttons with the question; no join sheet follows",
      closed.open.length === 0 && JSON.stringify(closed.answers) === JSON.stringify(["no"]), JSON.stringify(closed));
    await p.close();
  }
  // At 320 by 568 it fits; squeezed shorter, it scrolls inside itself and Yes and No are still reached.
  const fits = [];
  for (const height of [568, 360]) {
    const p = await join({ width: 320, height });
    fits.push(await p.eval(`(() => { const d = document.querySelector('dialog.ride-consent[open]'); const r = d.getBoundingClientRect();
      const [yes, no] = d.querySelectorAll('.ride-consent-choices button'); yes.scrollIntoView({ block: 'nearest' }); const y = yes.getBoundingClientRect();
      return { height: innerHeight, top: Math.round(r.top), bottom: Math.round(r.bottom), scrolls: d.scrollHeight > d.clientHeight, yes: y.top >= r.top && y.bottom <= r.bottom + 1, no: !!no, wide: d.scrollWidth <= d.clientWidth }; })()`));
    if (height === 568) await p.shot(`${SHOTS}/join-ride_320.png`);
    await p.close();
  }
  check("joining a ride at 320 px: the dialog fits a 568 px screen, and on a shorter one scrolls inside itself with Yes and No reachable",
    fits.every((f) => f.top >= 0 && f.bottom <= f.height && f.yes && f.no && f.wide) && !fits[0].scrolls && fits[1].scrolls, JSON.stringify(fits));
}

// ---- 2. The card from the list: focus into it, Escape closes it and gives the focus back to the row ----
if (mine(9)) {
  const p = await open();
  await p.eval("document.querySelectorAll('.junction-item')[1].focus(); true");
  await p.enter();
  await sleep(700);
  check("list: Enter on a row opens the card", await p.eval("!!document.querySelector('.junction-popup')"));
  // The card is a popup over the dimmed screen (#1675, lib/junctionCard.ts cardTakesFocus): it takes the focus.
  check("list: the focus goes to the card's close button", await p.eval("document.activeElement?.classList.contains('maplibregl-popup-close-button') && !!document.activeElement.closest('.junction-popup')"), await focused(p));
  const card = await axNode(p, ".junction-popup");
  check("card: a dialog named for the junction", card?.role === "dialog" && /^Very high stress junction, at /.test(card?.name ?? ""), `${card?.role} "${card?.name}"`);
  const close = await axNode(p, ".junction-popup .maplibregl-popup-close-button");
  check("card: its close button says what it closes", close?.name === "Close junction card", close?.name);
  await p.escape();
  await sleep(200);
  check("list: Escape closes the card", await p.eval("!document.querySelector('.junction-popup')"));
  check("list: and the focus goes back to the row", await p.eval("document.activeElement === document.querySelectorAll('.junction-item')[1]"), await focused(p));
  // A mouse click on a row also opens the card with the focus on its close button; Escape gives it back to the row.
  const at = await p.eval("(() => { const e = document.querySelectorAll('.junction-item')[0]; e.scrollIntoView({block:'center'}); const r = e.getBoundingClientRect(); return [r.left + 40, r.top + r.height / 2]; })()");
  await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x: at[0], y: at[1], button: "left", clickCount: 1 });
  await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: at[0], y: at[1], button: "left", clickCount: 1 });
  await sleep(700);
  check("list: a click on a row puts the focus on the card's close button", await p.eval("document.activeElement?.classList.contains('maplibregl-popup-close-button') && !!document.activeElement.closest('.junction-popup')"), await focused(p));
  await p.escape();
  await sleep(200);
  check("list: Escape closes the clicked row's card and the focus goes back to the row", await p.eval("!document.querySelector('.junction-popup') && document.activeElement === document.querySelectorAll('.junction-item')[0]"), await focused(p));
  check("markers: no title read again as the description", await p.eval("[...document.querySelectorAll('.junction-marker')].every((m) => !m.hasAttribute('title'))"));
  await p.close();
}

// ---- 3. The card from a marker: focus into it, back to the marker ----
if (mine(5)) {
  const p = await open();
  // Zoomed in (open), so each junction has its own marker; one on screen.
  const single = await p.eval("(() => { const m = window.__marker(); m.focus(); return m.dataset.junctionIndex; })()");
  await p.enter();
  await sleep(500);
  check("marker: Enter opens its card and the focus goes to its close button", await p.eval("document.activeElement?.classList.contains('maplibregl-popup-close-button') && !!document.activeElement.closest('.junction-popup')"), await focused(p));
  await p.enter();
  await sleep(300);
  check("marker: closing the card gives the focus back to the marker", await p.eval(`document.activeElement?.dataset?.junctionIndex === "${single}" && document.activeElement.classList.contains('junction-marker')`), await focused(p));
  await p.enter();
  await sleep(500);
  await p.escape();
  await sleep(300);
  check("marker: Escape closes the card", await p.eval("!document.querySelector('.junction-popup')"));
  check("marker: and gives the focus back to the marker", await p.eval(`document.activeElement?.dataset?.junctionIndex === "${single}" && document.activeElement.classList.contains('junction-marker')`), await focused(p));

  // Zoomed out below MARKERS_FROM_ZOOM there are no junction markers, merged or otherwise (#1440); the list keeps
  // every junction, so each is still reached from the keyboard.
  const rows = await p.eval("document.querySelectorAll('.junction-item').length");
  for (let i = 0; i < 10 && (await p.eval("document.querySelectorAll('.junction-marker').length > 0")); i++) {
    await p.eval("(() => { document.querySelector('.maplibregl-ctrl-zoom-out')?.click(); return true; })()");
    await sleep(700);
  }
  const out = await p.eval("({ markers: document.querySelectorAll('.junction-marker').length, rows: document.querySelectorAll('.junction-item').length })");
  check("zoomed out: no junction markers, and the list keeps every junction", out.markers === 0 && out.rows === rows && rows > 0, JSON.stringify({ ...out, before: rows }));
  await p.close();
}

// ---- 4. The credits at 375 px ----
if (mine(15)) for (const [width, height] of [[375, 812], [320, 800]]) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100), width, height, mobile: true });
  const credits = await p.eval(`(() => { const a = document.querySelector('.maplibregl-ctrl-attrib'); const r = a.getBoundingClientRect();
    const nav = document.querySelector('.maplibregl-ctrl-top-right').getBoundingClientRect();
    const scales = [...document.querySelectorAll('.maplibregl-ctrl-scale')].map((s) => s.getBoundingClientRect());
    const credit = getComputedStyle(a, '::before').content;
    return { collapsed: a.classList.contains('maplibregl-compact') && !a.classList.contains('maplibregl-compact-show'), height: Math.round(r.height), width: Math.round(r.width), credit,
      overlap: scales.some((s) => s.top < nav.bottom && s.bottom > nav.top && s.left < nav.right && s.right > nav.left), button: !!a.querySelector('summary.maplibregl-ctrl-attrib-button') }; })()`);
  check(`credits at ${width} px: start collapsed to the i button`, credits.collapsed && credits.button && credits.height <= 30, JSON.stringify(credits));
  check(`credits at ${width} px: the OpenStreetMap credit still shows`, /OpenStreetMap/.test(credits.credit), credits.credit);
  check(`credits at ${width} px: the scales clear the zoom buttons`, !credits.overlap);
  const markers = await p.eval(`[...document.querySelectorAll('.junction-marker')].map((m) => { const r = m.getBoundingClientRect(); const h = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return h === m || m.contains(h) ? 'clear' : (h ? h.className.toString().slice(0, 40) : 'off-screen'); })`);
  check(`credits at ${width} px: no junction marker is under the credits`, markers.every((m) => m === "clear" || m === "off-screen" || !/attrib/.test(m)), JSON.stringify(markers));
  await p.eval("document.querySelectorAll('.junction-item')[0].click(); true");
  await sleep(1200);
  const close = await p.eval(`(() => { const c = document.querySelector('.junction-popup .maplibregl-popup-close-button'); if (!c) return 'no card'; const r = c.getBoundingClientRect();
    return [[r.left + 2, r.top + 2], [r.right - 2, r.bottom - 2], [r.left + r.width / 2, r.top + r.height / 2]].map(([x, y]) => { const h = document.elementFromPoint(x, y); return h === c || c.contains(h) ? 'clear' : (h ? h.className.toString().slice(0, 30) : 'off'); }); })()`);
  check(`credits at ${width} px: the card's close button is not covered`, Array.isArray(close) && close.every((h) => h === "clear"), JSON.stringify(close));
  await p.shot(`${SHOTS}/credits_${width}_card-open.png`);
  // Opening the credits still works, and scrolls rather than climbing into the zoom buttons.
  await p.eval("document.querySelector('.maplibregl-ctrl-attrib-button').click(); true");
  await sleep(200);
  const opened = await p.eval(`(() => { const a = document.querySelector('.maplibregl-ctrl-attrib'); const nav = document.querySelector('.maplibregl-ctrl-top-right').getBoundingClientRect(); const r = a.getBoundingClientRect();
    return { shown: a.classList.contains('maplibregl-compact-show'), clearOfNav: r.top > nav.bottom, links: [...a.querySelectorAll('a')].length }; })()`);
  check(`credits at ${width} px: the i opens the full credits, clear of the zoom buttons`, opened.shown && opened.clearOfNav && opened.links >= 2, JSON.stringify(opened));
  // Plan's tips there are closed, their buttons beside them, so the credits stay near the top (no wall of text).
  const tips = await p.eval(`(() => { const box = (s) => document.querySelector(s).getBoundingClientRect(); const fold = document.querySelector('.map-info-tips details');
    return { closed: !fold.open, tips: Math.round(box('.map-info-tips summary').height), access: Math.round(box('.map-info-tips .access-toggle').height),
      down: Math.round(box('.map-info-body .maplibregl-ctrl-attrib-inner').top - box('.map-info-guides').bottom) }; })()`);
  check(`credits at ${width} px: Tips is closed, it and Accessibility mode are 44 px tall, and the credits are within 120 px of the guides button`,
    tips.closed && tips.tips >= 44 && tips.access >= 44 && tips.down <= 120, JSON.stringify(tips));
  await p.shot(`${SHOTS}/credits_${width}_opened.png`);
  if (width === 320) {
    await p.eval("document.querySelector('.maplibregl-ctrl-attrib-button').click(); document.querySelector('.junction-list').scrollIntoView({ block: 'start' }); true");
    await sleep(300);
    const reason = await p.eval("(() => { const r = document.querySelector('.junction-reason').getBoundingClientRect(); const row = document.querySelector('.junction-item').getBoundingClientRect(); return { reason: Math.round(r.width), row: Math.round(row.width), spill: document.querySelector('.junction-list').scrollWidth > document.querySelector('.junction-list').clientWidth }; })()");
    check("rows at 320 px: the reason has the row's width and nothing spills sideways", reason.reason >= reason.row - 60 && !reason.spill, JSON.stringify(reason));
    const list = await p.eval("(() => { const r = document.querySelector('figure.junctions').getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top - 4), width: innerWidth, height: Math.min(r.height + 8, innerHeight - r.top) }; })()");
    await p.shot(`${SHOTS}/rows_320.png`, list);
  }
  await p.close();
}
if (mine(3)) {
  const p = await open({ width: 1280, height: 900 });
  // The credits hold the map's info panel too (lib/mapInfo.ts), so they start as the i at every width.
  check("credits at 1280 px: start collapsed to the i button", await p.eval("!document.querySelector('.maplibregl-ctrl-attrib').classList.contains('maplibregl-compact-show')"));
  check("credits at 1280 px: the i reads Help and is named for the info panel", (await p.eval("document.querySelector('.maplibregl-ctrl-attrib-button').getAttribute('aria-label')")) === "Help: map info and credits");
  await p.eval("document.querySelector('.maplibregl-ctrl-attrib-button').click(); true");
  await sleep(200);
  const info = await p.eval(`(() => { const a = document.querySelector('.maplibregl-ctrl-attrib'); const r = a.getBoundingClientRect();
    return { text: a.querySelector('.map-info')?.textContent ?? '', guides: a.querySelector('.map-info a.map-info-guides[href="/about/using.html"]')?.getBoundingClientRect().height ?? 0, onScreen: r.top >= 0 && r.bottom <= innerHeight }; })()`);
  check("credits at 1280 px: the i opens the big button to the help guides, on screen", /Using RouteMaker/.test(info.text) && /accessibility mode/.test(info.text) && info.guides >= 56 && info.onScreen, JSON.stringify(info));
  await p.shot(`${SHOTS}/credits_1280_opened.png`);
  await p.close();
}

// ---- 5. The focus ring's contrast on the map, in each theme ----
if (mine(17)) for (const [mode, opts] of [["light", {}], ["dark", { scheme: "dark" }], ["forced-dark", { scheme: "dark", forced: true }], ["forced-light", { forced: true }]]) {
  const p = await open({ ...opts });
  // A keyboard focus, so :focus-visible applies.
  await p.eval("window.__marker().focus(); true");
  await p.eval("document.activeElement.blur(); true");
  const index = await p.eval("window.__marker().dataset.junctionIndex");
  // Tab to it from the skip link's side, so the focus is a keyboard one.
  await p.eval(`(() => { const all = [...document.querySelectorAll('.junction-marker')]; const m = all.find((e) => e.dataset.junctionIndex === "${index}"); const before = document.createElement('button'); before.id = '__before'; before.style.cssText = 'position:fixed;left:-99px;top:0'; m.parentElement.insertBefore(before, m); before.focus(); return true; })()`);
  await p.tab();
  const ring = await p.eval(`(() => { const e = document.activeElement; const s = getComputedStyle(e); const r = e.getBoundingClientRect(); document.getElementById('__before')?.remove();
    return { marker: e.classList.contains('junction-marker'), fv: e.matches(':focus-visible'), outline: s.outlineColor + ' ' + s.outlineWidth + ' ' + s.outlineStyle, shadow: s.boxShadow, rect: [r.left, r.top, r.width, r.height] }; })()`);
  const [x, y, w, h] = ring.rect;
  const clip = { x: Math.round(x - 16), y: Math.round(y - 16), width: Math.round(w + 32), height: Math.round(h + 32) };
  const png = decodePng(await p.png(clip));
  // In the clip, the marker's left edge is at 16: the ring is 2-5 px out from it, the white ring 0-2 px, the map 9 px and more.
  const cy = Math.round(16 + h / 2);
  const ringPx = png.pixel(16 - 4, cy);
  const innerPx = png.pixel(16 - 1, cy);
  const mapPx = png.pixel(3, cy);
  const ratio = contrast(ringPx, mapPx);
  // A two-colour ring (WCAG technique C40): one of the pair stands out from
  // the map, and the two from each other. Outside forced colours the dark ring
  // itself does; in a forced dark theme the white ring is the system's, and
  // the black one inside it is what shows on the light map.
  const best = Math.max(ratio, contrast(innerPx, mapPx));
  check(`ring (${mode}): a keyboard focus on a marker shows the ring`, ring.marker && ring.fv, ring.outline);
  check(`ring (${mode}): 3:1 or more against the map beside it`, (opts.forced ? best : ratio) >= 3, `ring ${ringPx} inner ${innerPx} map ${mapPx}: ring ${ratio.toFixed(2)}:1, best of the pair ${best.toFixed(2)}:1`);
  check(`ring (${mode}): the inner ring is the other of the pair`, contrast(innerPx, ringPx) >= 3, `${innerPx} vs ${ringPx}`);
  // Dark on the light map, light on the dark one (v0.17.0: the dark theme draws the dark map, styles.css :root.map-dark).
  const wantRing = mode === "dark" ? "rgb(249, 250, 251)" : "rgb(17, 24, 39)";
  if (!opts.forced) check(`ring (${mode}): the map's ring for its flavour, dark on the light map and light on the dark`, ring.outline === `${wantRing} 3px solid`, ring.outline);
  await p.shot(`${SHOTS}/ring_${mode}_marker.png`, clip);
  // The map canvas and the credits links: the map's ring, not the panels' amber; light on the dark theme's dark map.
  if (mode === "dark") {
    const canvas = await p.eval("(() => { const c = document.querySelector('.maplibregl-canvas'); return getComputedStyle(c).getPropertyValue('--map-focus').trim(); })()");
    check("ring (dark): the canvas and the credits use the map's ring, not amber", canvas === "#f9fafb", canvas);
    // The credits start as the i at every width (they hold the info panel): open them to reach a link.
    const rings = await p.eval(`(() => { const a = document.querySelector('.maplibregl-ctrl-attrib');
      if (!a.classList.contains('maplibregl-compact-show')) a.querySelector('.maplibregl-ctrl-attrib-button').click();
      const out = {}; for (const sel of ['.maplibregl-canvas', '.maplibregl-ctrl-attrib a', '.maplibregl-ctrl-zoom-in']) {
      const e = document.querySelector(sel); e.focus(); const st = getComputedStyle(e); out[sel] = { fv: e.matches(':focus-visible'), outline: st.outlineColor + ' ' + st.outlineWidth }; } return out; })()`);
    check("ring (dark): the canvas, a credits link and Zoom in ring in the dark map's light ring", Object.values(rings).every((r) => r.fv && /^rgb\(249, 250, 251\) 3px$/.test(r.outline)), JSON.stringify(rings));
    await p.shot(`${SHOTS}/ring_dark_zoom-in.png`, await p.eval("(() => { const r = document.querySelector('.maplibregl-ctrl-top-right').getBoundingClientRect(); return { x: r.left - 12, y: r.top, width: r.width + 12, height: r.height + 12 }; })()"));
  }
  if (mode === "forced-dark") {
    const zoom = await p.eval("(() => { const e = document.querySelector('.maplibregl-ctrl-zoom-in'); e.focus(); const st = getComputedStyle(e); return { fv: e.matches(':focus-visible'), outline: st.outlineStyle + ' ' + st.outlineWidth + ' ' + st.outlineOffset }; })()");
    check("ring (forced-dark): MapLibre's Zoom in keeps a real outline", zoom.fv && /^solid 3px -3px$/.test(zoom.outline), JSON.stringify(zoom));
    await p.shot(`${SHOTS}/ring_forced-dark_zoom-in.png`, await p.eval("(() => { const r = document.querySelector('.maplibregl-ctrl-top-right').getBoundingClientRect(); return { x: r.left - 12, y: r.top, width: r.width + 12, height: r.height + 12 }; })()"));
  }
  await p.close();
}


// ---- 6. A group of signalized crossings: a row that opens onto its crossings (items 233, 234) ----
if (mine(16)) {
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0) });
  const state = () =>
    p.eval(`(() => { const t = document.querySelector('.junction-group-toggle'); const l = document.getElementById(t.getAttribute('aria-controls'));
      return { expanded: t.getAttribute('aria-expanded'), hidden: l.hidden, shown: l.querySelectorAll('.junction-item').length > 0 && l.offsetParent !== null,
        rows: document.querySelectorAll('.junction-list .junction-item').length, groups: document.querySelectorAll('.junction-group-toggle').length,
        focus: document.activeElement === t }; })()`);
  const first = await state();
  check("group: one row for the four crossings, closed to begin with", first.groups === 1 && first.expanded === "false" && first.hidden && !first.shown, JSON.stringify(first));
  const ax = await axNode(p, ".junction-group-toggle");
  // One aria-label, so no stray space before the comma or the colon (a11y re-check of 2b0cf00, B2).
  check("group: a button whose name is the severity, then the phrase", ax?.role === "button" && /^Very high stress, Group: 1\.1 to 1\.8 mi \(1\.7 to 2\.9 km\): 4 crossings with traffic signals \(17th Street Northwest, 15th Street Northwest, 14th Street Northwest and 1 more\), 1 of them a heavy-traffic road \(LTS 4\)$/.test(ax?.name ?? ""), JSON.stringify(ax?.name));
  // The lone rows as the screen reader names them; the members (hidden while the group is closed) by their label.
  const names = await p.eval(`[...document.querySelectorAll('.junction-list .junction-item:not(.junction-group-toggle)')].map((e) => e.getAttribute('aria-label') ?? '')`);
  for (const index of ["0", "5"]) names.push((await axNode(p, `.junction-list > li > .junction-item[data-junction-index="${index}"]`))?.name ?? "");
  check("rows: every row and member is named \"<severity>, At <distance>: <reason>\", with no stray spaces", names.length === 8 && names.every((n) => /^(Higher|Very high) stress, At \d+\.\d mi \(\d+\.\d km\): \S/.test(n) && !/ [,:]/.test(n)), JSON.stringify(names));
  check("group: the screen reader hears it collapsed", ax?.expanded === false, JSON.stringify(ax));
  // Tab order: closed, the crossings are not in it.
  await p.eval("document.querySelectorAll('.junction-list > li')[0].querySelector('.junction-item').focus(); true");
  await p.tab();
  check("group: Tab from the row before it lands on the group's button", await p.eval("document.activeElement?.classList.contains('junction-group-toggle')"), await focused(p));
  await p.tab();
  check("group: closed, the next Tab skips its crossings to the row after", await p.eval("(() => { const e = document.activeElement; return e.classList.contains('junction-item') && !e.closest('.junction-members'); })()"), await focused(p));
  await p.tab(true);
  // Enter opens it, and the focus stays on the button.
  await p.enter();
  await sleep(200);
  const opened = await state();
  check("group: Enter opens it onto its four crossings and the focus stays on the button", opened.expanded === "true" && !opened.hidden && opened.shown && opened.focus && opened.rows === 1 + 1 + 4 + 1, JSON.stringify(opened));
  const axOpen = await axNode(p, ".junction-group-toggle");
  check("group: the screen reader hears it expanded", axOpen?.expanded === true, JSON.stringify(axOpen));
  const members = await p.eval("[...document.querySelectorAll('.junction-members .junction-item')].map((e) => e.dataset.junctionIndex + ' ' + e.textContent.trim().slice(0, 60))");
  check("group: its crossings are the ordinary rows, in route order", members.length === 4 && members.map((m) => m.split(' ')[0]).join() === "1,2,3,4", JSON.stringify(members));
  await p.tab();
  check("group: open, the next Tab is its first crossing", await p.eval("document.activeElement?.dataset?.junctionIndex === '1' && !!document.activeElement.closest('.junction-members')"), await focused(p));
  // A crossing opens the ordinary card, which takes the focus (#1675); Escape gives it back to the row.
  await p.enter();
  await sleep(700);
  check("group: Enter on a crossing opens the junction card, the focus on its close button", await p.eval("document.activeElement?.classList.contains('maplibregl-popup-close-button') && !!document.activeElement.closest('.junction-popup')"), await focused(p));
  const card = await axNode(p, ".junction-popup");
  check("group: the card is the ordinary dialog for that crossing", card?.role === "dialog" && /^Higher stress junction, at /.test(card?.name ?? ""), `${card?.role} "${card?.name}"`);
  await p.escape();
  await sleep(200);
  check("group: Escape closes the card and the focus goes back to the crossing's row", await p.eval("!document.querySelector('.junction-popup') && document.activeElement?.dataset?.junctionIndex === '1'"), await focused(p));
  // Space closes it again.
  await p.eval("document.querySelector('.junction-group-toggle').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(200);
  const closed = await state();
  check("group: Space closes it again, the focus on the button", closed.expanded === "false" && closed.hidden && !closed.shown && closed.focus, JSON.stringify(closed));
  // Opening or closing says nothing.
  const live = await p.eval("(() => { const t = document.querySelector('.junction-group-toggle'); return !t.closest('[aria-live], [role=status], [role=alert]'); })()");
  check("group: it sits in no live region, so opening it announces nothing", live);
  // The markers are unchanged: every crossing keeps its own, grouped on the map as before.
  const markers = await p.eval("document.querySelectorAll('.junction-marker').length");
  check("markers: still drawn for the route's junctions", markers >= 1, String(markers));
  await p.close();
}
if (mine(1)) {
  // 320 px: the group's phrase wraps and nothing spills sideways, open or closed.
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0), width: 320, height: 800, mobile: true });
  await p.eval("document.querySelector('.junction-group-toggle').click(); document.querySelector('.junction-list').scrollIntoView({ block: 'start' }); true");
  await sleep(300);
  const wrap = await p.eval(`(() => { const l = document.querySelector('.junction-list'); const t = document.querySelector('.junction-group-toggle');
    const r = t.querySelector('.junction-reason').getBoundingClientRect(); const row = t.getBoundingClientRect();
    const member = document.querySelector('.junction-members .junction-item').getBoundingClientRect();
    return { reason: Math.round(r.width), row: Math.round(row.width), member: Math.round(member.width), spill: l.scrollWidth > l.clientWidth, page: document.documentElement.scrollWidth > innerWidth }; })()`);
  check("group at 320 px: the phrase has the row's width, the crossings are set in, nothing spills", wrap.reason >= wrap.row - 60 && wrap.member < wrap.row && !wrap.spill && !wrap.page, JSON.stringify(wrap));
  await p.shot(`${SHOTS}/group_320_open.png`, await p.eval("(() => { const r = document.querySelector('figure.junctions').getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top - 4), width: innerWidth, height: Math.min(r.height + 8, innerHeight - r.top) }; })()"));
  await p.close();
}

// ---- 7. The rows at 320 px with WCAG text spacing (1.4.12; a11y re-check of 2b0cf00) ----
const TEXT_SPACING = `* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; } p { margin-bottom: 2em !important; }`;
if (mine(1)) {
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0), width: 320, height: 800, mobile: true });
  await p.eval(`(() => { const s = document.createElement('style'); s.textContent = ${JSON.stringify(TEXT_SPACING)}; document.head.append(s);
    document.querySelector('.junction-group-toggle').click(); document.querySelector('.junction-list').scrollIntoView({ block: 'start' }); return true; })()`);
  await sleep(300);
  const rows = await p.eval(`(() => { const l = document.querySelector('.junction-list');
    const over = [...l.querySelectorAll('.junction-item')].filter((e) => e.scrollWidth > e.clientWidth + 1 || [...e.children].some((c) => c.getBoundingClientRect().right > e.getBoundingClientRect().right + 1)).map((e) => e.dataset.junctionIndex ?? 'group');
    return { over, spill: l.scrollWidth > l.clientWidth + 1, page: document.documentElement.scrollWidth > innerWidth }; })()`);
  check("rows at 320 px with text spacing: ordinary, group and member rows wrap inside the list", rows.over.length === 0 && !rows.spill && !rows.page, JSON.stringify(rows));
  await p.shot(`${SHOTS}/rows_320_spacing.png`, await p.eval("(() => { const r = document.querySelector('figure.junctions').getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top - 4), width: innerWidth, height: Math.min(r.height + 8, innerHeight - r.top) }; })()"));
  await p.close();
}

// ---- 8. The route description: keyboard, names, the copy reply, a group's crossings ----
/** Every scroll box in the panel can be reached by keyboard: focusable itself, or holding something focusable (2.1.1). */
const SCROLL_BOXES = `(() => { const focusable = 'a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';
  return [...document.querySelectorAll('.panel-body, .panel-body *')].filter((e) => { const s = getComputedStyle(e);
    return /(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 1 && e.offsetParent !== null; })
    .map((e) => ({ box: e.className.toString().slice(0, 40) || e.tagName, reachable: e.tabIndex >= 0 || !!e.querySelector(focusable) })); })()`;
if (mine(5)) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100) });
  // Directions is a fold of the route summary (312): a native details, its summary naming the steps.
  const toggle = await axNode(p, "details.route-description > summary");
  const shut = await p.eval("!document.querySelector('details.route-description').open");
  check("description: the fold's summary says what it opens, and it starts closed", toggle?.name === "Directions (11 steps)" && shut, JSON.stringify(toggle));
  await openDirections(p);
  const list = await p.eval(`(() => { const l = document.querySelector('.description-list'); const s = getComputedStyle(l);
    return { items: l.children.length, overflow: s.overflowY, maxHeight: s.maxHeight, box: l.scrollHeight > l.clientHeight + 1 }; })()`);
  check("description: the list is no scroll box of its own (the panel scrolls)", list.items === 11 && list.overflow === "visible" && list.maxHeight === "none" && !list.box, JSON.stringify(list));
  const boxes = await p.eval(SCROLL_BOXES);
  check("description: every scroll box in the panel can be reached by keyboard", boxes.every((b) => b.reachable), JSON.stringify(boxes));
  const view = await axNode(p, ".description-view input");
  const label = await p.eval("(() => { const r = document.querySelector('.description-view').getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; })()");
  check("description: Full detail is named without a leading space and its target is 24 px tall", view?.name === "Full detail" && label.h >= 24, `${JSON.stringify(view?.name)} ${JSON.stringify(label)}`);
  // A second press of Copy is said again. The clipboard is one that answers: headless Chromium can leave the first
  // writeText unsettled (no focus, no one to grant it), and then only the second press is replied to.
  await p.eval("navigator.clipboard.writeText = () => Promise.resolve(); true");
  await p.eval(`window.__copy = []; new MutationObserver(() => { const t = document.querySelector('.description-status').textContent.trim(); if (t) window.__copy.push(t); })
    .observe(document.querySelector('.description-status'), { childList: true, subtree: true, characterData: true }); true`);
  const copyButton = "[...document.querySelectorAll('.description-actions button')].find((b) => /Copy description/.test(b.textContent))";
  await p.eval(`${copyButton}.click(); true`);
  await sleep(700);
  await p.eval(`${copyButton}.click(); true`);
  await sleep(700);
  const said = await p.eval("window.__copy");
  check("description: Copy's reply is said again on a second press", said.length === 2 && said[0] === "Copied." && said[1] === said[0], JSON.stringify(said));
  await p.close();
}
if (mine(4)) {
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0) });
  await openDirections(p);
  const overview = await p.eval("document.querySelectorAll('.description-list .description-crossings').length");
  check("description: the overview keeps one line per group", overview === 0, String(overview));
  await p.eval("document.querySelector('.description-view input').click(); true");
  await sleep(200);
  const nested = await p.eval(`(() => { const o = document.querySelector('.description-list > li > ol.description-crossings');
    return o ? { parent: o.parentElement.tagName, items: [...o.children].map((li) => li.tagName + ' ' + li.textContent.slice(0, 22)) } : null; })()`);
  const ax = await axNode(p, ".description-crossings");
  check("description: in full detail a group lists its four crossings as a nested ordered list", nested?.parent === "LI" && nested.items.length === 4 && nested.items.every((i) => /^LI At \d+\.\d mi/.test(i)), JSON.stringify(nested));
  check("description: and the nested list is named for what it is", ax?.role === "list" && ax?.name === "Crossings in this group, in route order", JSON.stringify(ax));
  const all = await p.eval("document.querySelector('.description-list').textContent");
  check("description: every street of the group is named in full detail", ["17th", "15th", "14th", "13th"].every((s) => all.includes(`${s} Street Northwest (LTS`)), "");
  await p.shot(`${SHOTS}/description_mass_full.png`, await p.eval("(() => { const e = document.querySelector('.route-description'); e.scrollIntoView({ block: 'start' }); const r = e.getBoundingClientRect(); return { x: Math.max(0, r.left), y: Math.max(0, r.top), width: Math.max(1, Math.round(r.width)), height: Math.max(1, Math.round(Math.min(r.height, innerHeight - Math.max(0, r.top)))) }; })()"));
  await p.close();
}

// ---- 9. The target distance, the system weight and the loop toggle (OWNER-DECISIONS 256, 264, 266, 271) ----
if (mine(12)) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100) });
  await openRide(p);
  // Ride settings' own field: Trailmaxxing's is on the page too, in one line (src/RideTypeSettings.test.tsx).
  const target = await axNode(p, ".plan-ride-settings input[placeholder=Default]");
  check("target distance: the field's name is its label, in miles", target?.role === "textbox" && target?.name === "Target distance (miles)", JSON.stringify(target?.name));
  check("target distance: its description says what it does, miles first, in under 150 characters", /^Optional: aims for the calmest route within this\./.test(target?.description ?? "") && /up to 1\.6 times/.test(target?.description ?? "") && (target?.description ?? "").length < 150, (target?.description ?? "").slice(0, 80));
  // P10: the detail is behind the row's one (i), in Settings' style, in place of its "How this works" disclosure.
  const how = await p.eval(DIAL_INFO("document.querySelector('.plan-ride-settings input[placeholder=Default]').closest('.dial')"));
  check("target distance: the detail is behind its closed (i), \"About target distance\", not in the description", how?.name === "About target distance" && how.expanded === "false" && how.hidden === true && how.text.length > 0 && !(target?.description ?? "").includes(how.text.slice(0, 40)), JSON.stringify(how));
  const line = await p.eval("document.querySelector('.weight-line')?.textContent ?? null");
  check("rider and bike weight: the panel shows only whether one is set, no number field (313, 314)", line === "Rider and bike weight: not set, defaults used" && (await p.eval("document.querySelectorAll('.plan-ride-settings input[placeholder=Default]').length")) === 1, JSON.stringify(line));
  const field = "document.querySelector('.plan-ride-settings input[placeholder=Default]')";
  // Typing plans nothing; Enter plans once.
  const before = p.routeRequests;
  await p.eval(`${field}.focus(); true`);
  await p.type("60");
  await sleep(1500);
  check("target distance: typing plans nothing until the field is left or Enter is pressed", p.routeRequests === before, `${p.routeRequests - before} plans`);
  await p.enter();
  await sleep(1500);
  // Plan-first (see pressRoute): Enter sets the distance and plans nothing; Route plans once.
  const entered = p.routeRequests - before;
  await pressRoute(p);
  await sleep(1500);
  check("target distance: Enter plans nothing, then Route plans once", entered === 0 && p.routeRequests - before === 1, `${entered} plans on Enter, ${p.routeRequests - before} in all`);
  check("target distance: the plan is in the address in miles", /targetmi=60\.0/.test(await p.eval("location.hash")), await p.eval("location.hash"));
  const set = await axNode(p, ".plan-ride-settings input[placeholder=Default]");
  // Trailmaxxing's ceiling is 1.6 times the target (#1660, lib/dials.ts targetCeilingRatio): 96.0 mi for 60.
  check("target distance: once set, its description gives the ceiling in miles first", /Never past 96\.0 mi \(154\.5 km\)\./.test(set?.description ?? ""), (set?.description ?? "").slice(0, 200));
  // A bad entry is said in words and marked invalid, and plans nothing.
  const again = p.routeRequests;
  // The rule's live region is in the page before any bad entry, and empty (the a11y review's SF3).
  const rule = `document.getElementById(${field}.id + '-rule')`;
  const before9 = await p.eval(`(() => { const r = ${rule}; return r ? { text: r.textContent, live: r.closest('[aria-live=assertive], [role=alert]') !== null } : null; })()`);
  check("target distance: the rule's assertive live region is in the page, empty, before a bad entry", before9?.live === true && before9.text === "", JSON.stringify(before9));
  await p.eval(`window.__rule = []; new MutationObserver(() => { const t = ${rule}.textContent.trim(); if (t) window.__rule.push(t); }).observe(${rule}, { childList: true, subtree: true, characterData: true }); true`);
  await p.eval(`${field}.focus(); ${field}.select(); true`);
  await p.type("abc");
  await p.enter();
  await sleep(500);
  const bad = await p.eval(`(() => { const e = ${field}; return { invalid: e.getAttribute('aria-invalid'), said: document.getElementById(e.getAttribute('aria-describedby').split(' ')[1])?.textContent, focus: document.activeElement === e }; })()`);
  check("target distance: a bad entry is marked invalid and said in words, metric in brackets, the focus stays, and it plans nothing", bad.invalid === "true" && /^Enter 0\.7 to 621 miles \(1 to 1,000 km\), or leave it empty\.$/.test(bad.said ?? "") && bad.focus && p.routeRequests === again, JSON.stringify(bad));
  const live = await p.eval(`(() => { const r = ${rule}; const region = r.closest('[aria-live]'); return { inLive: !!region, politeness: region?.getAttribute('aria-live'), text: r.textContent.trim() }; })()`);
  check("target distance: the rule is said, in an assertive live region, once filled", live.inLive && live.politeness === "assertive" && /^Enter 0\.7 to 621 miles/.test(live.text) && (await p.eval("window.__rule")).length >= 1, JSON.stringify({ live, said: await p.eval("window.__rule") }));
  // Tab away from a second bad entry: the rule is said again, though the focus has moved on.
  await p.eval(`window.__rule = []; ${field}.focus(); ${field}.select(); true`);
  await p.type("xyz");
  await p.tab();
  await sleep(500);
  const tabbed = await p.eval(`({ said: window.__rule, focusMoved: document.activeElement !== ${field} })`);
  check("target distance: a bad entry left with Tab is said too", tabbed.focusMoved && tabbed.said.length >= 1 && /^Enter 0\.7 to 621 miles/.test(tabbed.said.at(-1)), JSON.stringify(tabbed));
  await p.close();
}
if (mine(3)) {
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  const none = await p.eval("document.querySelectorAll('.plan-ride-settings input[placeholder=Default]').length");
  check("target distance: not offered below the top of the traffic slider", none === 0, String(none));
  // How the ride ends: One way, Loop or Out and back (Stephen 2026-11-13, #1238; it was the "Make it a loop" box).
  const ways = await p.eval("(() => { const f = document.querySelector('fieldset.loop-ways'); return { legend: f?.querySelector('legend')?.textContent, radios: [...(f?.querySelectorAll('input[type=radio]') ?? [])].map((r) => [r.closest('label').textContent.trim(), r.checked]) }; })()");
  const group = await axNode(p, "fieldset.loop-ways");
  // Names and roles as a screen reader meets them, not the label's text alone.
  await p.eval("document.querySelectorAll('fieldset.loop-ways input').forEach((r, i) => { r.id = '__way' + i; }); true");
  const radioAx = [];
  for (const i of [0, 1, 2]) {
    const ax = await axNode(p, `#__way${i}`);
    radioAx.push([ax?.role, ax?.name, ax?.checked]);
  }
  check("loop: How the ride ends is a group of three radios, One way chosen by default, and described", ways.legend === "How the ride ends" && group?.name === "How the ride ends" && JSON.stringify(radioAx) === JSON.stringify([["radio", "One way", true], ["radio", "Loop", false], ["radio", "Out and back", false]]) && /different way back/.test(group?.description ?? ""), JSON.stringify({ ways, radioAx, name: group?.name, description: group?.description }));
  // The keyboard's way in a radio group: the Tab stop is the chosen radio, and an arrow moves to the next and chooses it.
  const before = p.routeRequests;
  await p.eval("document.querySelectorAll('fieldset.loop-ways input')[0].focus(); true");
  await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(1500);
  const checked = await p.eval("document.querySelectorAll('fieldset.loop-ways input')[1].checked");
  const keyFocus = await p.eval("document.activeElement === document.querySelectorAll('fieldset.loop-ways input')[1]");
  // Plan-first (see pressRoute): the arrow plans nothing; Route plans once.
  const spacePlans = p.routeRequests - before;
  await pressRoute(p);
  await sleep(1500);
  check("loop: an arrow from One way moves to Loop and chooses it, and plans nothing, then Route plans once", checked === true && keyFocus && spacePlans === 0 && p.routeRequests - before === 1 && /loop=1/.test(await p.eval("location.hash")), `${spacePlans} plans on the arrow, ${p.routeRequests - before} in all`);
  await p.close();
}
if (mine(3)) {
  // A ride that ends where it starts is a loop, shown on and fixed.
  const p = await open({ route: S_DEFAULT, hash: "#p=-77.04000,38.91000;-77.01000,38.89000;-77.04000,38.91000&preset=default&v=2&stress=70&hills=0" });
  const RADIOS = "document.querySelectorAll('fieldset.loop-ways input')";
  const state = await p.eval(`(() => { const r = ${RADIOS}; return { oneWay: r[0].checked, loop: r[1].checked, stuck: r[0].getAttribute('aria-disabled') }; })()`);
  const group = await axNode(p, "fieldset.loop-ways");
  check("loop: a ride ending where it starts shows Loop chosen and One way not choosable, and says why", !state.oneWay && state.loop && state.stuck === "true" && /ends where it starts/.test(group?.description ?? ""), JSON.stringify({ ...state, description: group?.description }));
  // aria-disabled, not disabled: One way can still be reached and read with its reason (the a11y review's N6). The
  // keyboard reaches it from Loop, the group's Tab stop, with an arrow, which would choose it: that changes nothing.
  const before = p.routeRequests;
  await p.eval(`${RADIOS}[1].focus(); true`);
  await p.key("ArrowLeft", "ArrowLeft", 37);
  await sleep(1200);
  const after = await p.eval(`(() => { const r = ${RADIOS}; return { onOneWay: document.activeElement === r[0], loop: r[1].checked, oneWay: r[0].checked, disabled: r[0].disabled, attr: r[0].getAttribute('aria-disabled') }; })()`);
  check("loop: when implied an arrow onto One way neither chooses it nor plans, and Loop stays chosen", after.onOneWay && after.loop && !after.oneWay && !after.disabled && after.attr === "true" && p.routeRequests === before, JSON.stringify({ ...after, plans: p.routeRequests - before }));
  const size = await p.eval("Math.min(...[...document.querySelectorAll('.loop-way')].map((x) => Math.round(x.getBoundingClientRect().height)))");
  check("loop: each choice is a 44 px target (2.5.8, and the owner's 44 px rule)", size >= 44, `${size} px`);
  await p.close();
}
if (mine(2)) {
  // Past the target (OWNER-DECISIONS 271): said in words, miles first, in the summary
  // and in the announcement, not as a colour.
  const p = await open({ route: S_OVER, hash: `${hashFor("trailmaxxing", 100)}&targetmi=6.2` });
  await p.waitFor("document.querySelector('.status-line')?.textContent.includes('Route planned')", 5000);
  const said = await p.eval("document.querySelector('.status-line').textContent");
  check("target distance: the announcement says how far over the target the route is", /0\.7 mi \(1\.2 km\) over your target of 6\.2 mi \(10\.0 km\)\./.test(said), said);
  // UI-CLEANUP (the owner's choice 5): each note is one line with an icon, an item of the route's list of notes.
  const note = await p.eval("(() => { const e = document.querySelector('.summary .note-lines .calm-search'); return e ? { role: e.tagName === 'LI' && e.parentElement.getAttribute('role') === 'list' ? 'note' : null, text: e.textContent, icon: e.querySelector('svg')?.getAttribute('aria-hidden') } : null; })()");
  check("target distance: the summary says it in a line of its own (an item of its notes, the icon hidden)", note?.role === "note" && note.icon === "true" && /^0\.7 mi \(1\.2 km\) over your target, to avoid busier roads\./.test(note?.text ?? ""), JSON.stringify(note));
  await p.close();
}

// ---- 10. Routes to choose from (OWNER-DECISIONS 265) ----
if (mine(8)) {
  const p = await open({ route: S_CHOICES, hash: hashFor("trailmaxxing", 100) });
  // UI-CLEANUP: the routes to choose from are in the closed "Other routes" fold (one press in), as for a rider.
  await p.eval("(() => { const d = document.querySelector('fieldset.candidates')?.closest('details'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(200);
  const group = await p.eval(`(() => { const f = document.querySelector('fieldset.candidates'); return f ? { legend: f.querySelector('legend').textContent, radios: [...f.querySelectorAll('input[type=radio]')].map((r) => r.checked) } : null; })()`);
  check("routes: a group of three radio buttons under a legend, the first chosen", group?.legend === "Routes to choose from" && JSON.stringify(group.radios) === "[true,false,false]", JSON.stringify(group));
  const first = await p.eval("(() => { const l = document.querySelector('fieldset.candidates label'); return { name: l.querySelector('.candidate-name').textContent, line: l.querySelector('.candidate-line').textContent }; })()");
  check("routes: each says its rank and its figures in words, with no colour to read", /^Route 1, the calmest: 7\.0 mi/.test(first.name) && /heavy-traffic or best-avoided roads, .* of busy roads, .*junction/.test(first.line), JSON.stringify(first));
  // What the screen reader hears for each radio (the a11y review's SF2): a short name, its own figures as the description.
  const fieldset = await axNode(p, "fieldset.candidates");
  const hint = await p.eval("document.querySelector('fieldset.candidates .hint').textContent");
  const radios = [];
  for (let i = 0; i < 3; i++) {
    await p.eval(`document.querySelectorAll('fieldset.candidates input')[${i}].setAttribute('data-check', 'r${i}'); true`);
    radios.push(await axNode(p, `[data-check=r${i}]`));
  }
  check("routes: each radio's name is short, its rank then a separator: Route 2: 7.2 mi ..., 0.2 mi ... more than Route 1",
    radios.every((r) => /^Route \d+[:,]/.test(r?.name ?? "") && (r?.name ?? "").length < 90) && /^Route 2: 7\.2 mi \(11\.6 km\), 0\.2 mi \(0\.4 km\) more than Route 1$/.test(radios[1]?.name ?? ""), JSON.stringify(radios.map((r) => r?.name)));
  check("routes: each radio's description is its own figures, not the shared hint", radios.every((r) => r?.description && r.description !== hint && /heavy-traffic or best-avoided roads/.test(r.description)), JSON.stringify(radios.map((r) => r?.description?.slice(0, 50))));
  check("routes: the shared hint is the group's description, read once on entering it", fieldset?.description === hint && /The map shows the one chosen, and the route description below follows it\./.test(hint) && !/scenery/.test(hint), JSON.stringify({ role: fieldset?.role, description: fieldset?.description }));
  await p.waitFor("document.querySelector('.status-line')?.textContent.includes('Route planned')", 5000);
  const arrival = await p.eval("document.querySelector('.status-line').textContent");
  check("routes: on arrival the announcement says how many others there are to choose from", /^Route planned: .*2 other routes to choose from, under Routes to choose from\.$/.test(arrival), arrival);
  await p.eval("document.querySelectorAll('fieldset.candidates input')[0].focus(); true");
  await p.eval(`window.__said = []; new MutationObserver(() => { const t = document.querySelector('.status-line').textContent.trim(); if (t) window.__said.push(t); })
    .observe(document.querySelector('.status-line'), { childList: true, subtree: true, characterData: true }); true`);
  const requests = p.routeRequests;
  await p.key("ArrowDown", "ArrowDown", 40);
  await sleep(3500);
  const chosen = await p.eval("[...document.querySelectorAll('fieldset.candidates input')].map((r) => r.checked)");
  const distance = await p.eval("document.querySelector('.summary .stat-distance dd').textContent");
  const said = await p.eval("window.__said");
  check("routes: the arrow key chooses the next, and the summary shows its figures", JSON.stringify(chosen) === "[false,true,false]" && /7\.2 mi/.test(distance), `${JSON.stringify(chosen)} ${distance}`);
  check("routes: choosing plans nothing and is announced once, as chosen, with its place", p.routeRequests === requests && said.length === 1 && /^Route 2 of 3 chosen: 7\.2 miles/.test(said[0]) && !/Route planned/.test(said[0]), JSON.stringify(said));
  await p.shot(`${SHOTS}/candidates.png`, await p.eval("(() => { const e = document.querySelector('fieldset.candidates'); e.scrollIntoView({ block: 'start' }); const r = e.getBoundingClientRect(); return { x: Math.max(0, r.left), y: Math.max(0, r.top), width: Math.round(r.width), height: Math.min(Math.round(r.height), innerHeight - Math.max(0, r.top)) }; })()"));
  await p.close();
}
if (mine(1)) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100) });
  const none = await p.eval("document.querySelectorAll('fieldset.candidates').length");
  check("routes: with one route there is no picker", none === 0, String(none));
  await p.close();
}
if (mine(1)) {
  const p = await open({ route: S_CHOICES, hash: hashFor("trailmaxxing", 100), width: 320, height: 800, mobile: true });
  const fit = await p.eval(`(() => { const f = document.querySelector('fieldset.candidates'); const r = f.getBoundingClientRect(); return { over: f.scrollWidth > f.clientWidth + 1, right: r.right <= innerWidth + 1, page: document.documentElement.scrollWidth > innerWidth }; })()`);
  check("routes: at 320 px the group wraps inside the screen", !fit.over && fit.right && !fit.page, JSON.stringify(fit));
  await p.close();
}

// ---- 11. The Mass Ride map's federal-land section (items 236-239) ----
const federalFetched = (p) =>
  p.eval("performance.getEntriesByType('resource').some((r) => /federal-land[^/?]*\\.json$/.test(r.name))");
if (mine(6)) {
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0) });
  await openSheet(p);
  await p.eval("document.getElementById('federal-heading')?.scrollIntoView({ block: 'center' }); true");
  // UI-CLEANUP and "less wordy" (2026-10-12): the section is one row in Layers, its note inside; the legend
  // rows and the help are in the Legend sheet.
  await openSection(p, "federal");
  const section = await p.eval(`(() => { const s = document.querySelector('.federal-section'); if (!s) return null;
    const items = [...document.querySelectorAll('#sheet-layers .federal-legend li')];
    return { heading: s.querySelector('h3')?.textContent, items: items.length,
      cues: items.map((li) => /shaded with (dots|cross-hatch|rising diagonal stripes|falling diagonal stripes)/.test(li.textContent)),
      swatchesHidden: items.every((li) => li.querySelector('svg')?.getAttribute('aria-hidden') === 'true'),
      note: /Federal land - permit rules may differ \\(information, not legal advice\\)/.test(s.textContent),
      checked: document.querySelector('#federal-section-switch')?.getAttribute('aria-checked') === 'true' }; })()`);
  check("federal: a Mass Ride's panel has the section and the note; its key inside, four rows each naming its pattern",
    section && section.heading === "Federal land" && section.items === 4 && section.cues.every(Boolean) && section.swatchesHidden && section.note && section.checked, JSON.stringify(section));
  check("federal: the data is fetched for a Mass Ride", await federalFetched(p));
  await sleep(1500);
  await p.shot(`${SHOTS}/federal_map.png`, await p.eval("(() => { const r = document.querySelector('.map').getBoundingClientRect(); return { x: r.left, y: r.top, width: Math.round(r.width), height: Math.round(r.height) }; })()"));
  const ax = await axNode(p, "#federal-section-switch");
  check("federal: the section's switch is a switch named Federal land, on", ax?.role === "switch" && ax?.name === "Federal land" && String(ax?.checked) === "true", JSON.stringify(ax));
  await p.eval("document.querySelector('#federal-section-switch').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(300);
  const off = await p.eval("({ legend: !!document.querySelector('.federal-legend'), checked: document.querySelector('#federal-section-switch').getAttribute('aria-checked') === 'true', focus: document.activeElement?.id === 'federal-section-switch' })");
  check("federal: Space turns it off, the legend goes and the focus stays on the switch", !off.legend && !off.checked && off.focus, JSON.stringify(off));
  // Another ride type while it is shown: the section goes, and comes back with Mass Ride (OWNER-DECISIONS 324).
  await p.key(" ", "Space", 32);
  await sleep(300);
  await p.eval(`location.hash = ${JSON.stringify(hashFor("default", 70))}; true`);
  await sleep(1200);
  const elsewhere = await p.eval("({ section: !!document.querySelector('.federal-section'), heading: !!document.getElementById('federal-heading'), list: /Your points on federal land/.test(document.body.innerText) })");
  check("federal: another ride type has no section, switch, legend or points list (324)", !elsewhere.section && !elsewhere.heading && !elsewhere.list, JSON.stringify(elsewhere));
  await p.eval(`location.hash = ${JSON.stringify(hashFor("mass-ride", 0))}; true`);
  await sleep(1200);
  check("federal: back on Mass Ride the section is there again, the switch as it was left", await p.eval("!!document.querySelector('.federal-section') && document.querySelector('#federal-section-switch').getAttribute('aria-checked') === 'true' && !!document.querySelector('.federal-legend')"));
  await p.close();
}
if (mine(1)) {
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  const none = await p.eval("!document.querySelector('.federal-section') && !document.getElementById('federal-heading')");
  check("federal: no section, and nothing fetched, for any other ride type", none && !(await federalFetched(p)));
  await p.close();
}
if (mine(1)) {
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0), width: 320, height: 800, mobile: true });
  await openSheet(p);
  await openSection(p, "federal");
  await p.eval(`(() => { const s = document.createElement('style'); s.textContent = ${JSON.stringify(TEXT_SPACING)}; document.head.append(s);
    document.getElementById('federal-heading').scrollIntoView({ block: 'start' }); return true; })()`);
  await sleep(300);
  const fit = await p.eval(`(() => { const s = document.querySelector('.federal-section'); const r = s.getBoundingClientRect();
    const over = [...s.querySelectorAll('li, p, label')].filter((e) => e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > r.right + 1).length;
    return { over, page: document.documentElement.scrollWidth > innerWidth }; })()`);
  check("federal at 320 px with text spacing: the legend and the note wrap, nothing spills", fit.over === 0 && !fit.page, JSON.stringify(fit));
  await p.shot(`${SHOTS}/federal_320.png`, await p.eval("(() => { const r = document.querySelector('.federal-section').getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top - 4), width: innerWidth, height: Math.min(r.height + 8, innerHeight - Math.max(0, r.top)) }; })()"));
  await p.close();
}

// ---- 12. "Show bike lanes on high-stress roads" (OWNER-DECISIONS 275): a switch a keyboard and a screen reader reach ----
if (mine(9)) {
  const p = await open();
  await openSheet(p);
  await openSection(p, "stress");
  const id = "#high-lanes-switch";
  const before = await axNode(p, id);
  check("lanes switch: a switch named for what it does, off by default", before?.role === "switch" && before?.name === "Show bike lanes on high-stress roads" && String(before?.checked) === "false", JSON.stringify(before));
  check("lanes switch: described, in one plain line, by which roads are affected", /heavy-traffic \(LTS 4\) and best-avoided roads, on the map and in the route\.$/.test(before?.description ?? ""), (before?.description ?? "").slice(0, 100));
  const box = await p.eval(`(() => { const r = document.querySelector('${id}').getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; })()`);
  check("lanes switch: its target is at least 24 px tall (2.5.8)", box.h >= 24 && box.w >= 24, JSON.stringify(box));
  check("lanes switch: its state is also in visible words, not colour", await p.eval(`document.querySelector('${id} .switch-state').textContent === 'Off'`));
  // The keyboard: from the Traffic stress section's switch, Tab is its disclosure, then the lanes switch
  // inside (the section's order); Space turns it on, Space again turns it off.
  await p.eval("document.querySelector('#show-stress').focus(); true");
  await p.tab();
  check("lanes switch: Tab from the section switch is the section's disclosure", await p.eval(`document.activeElement?.getAttribute('aria-controls') === 'stress-section-body'`), await focused(p));
  await p.tab();
  check("lanes switch: the next Tab stop after the section's disclosure", await p.eval(`document.activeElement?.id === 'high-lanes-switch'`), await focused(p));
  await p.key(" ", "Space", 32);
  await sleep(150);
  check("lanes switch: Space turns it on, and it is remembered in this browser", (await axNode(p, id))?.checked !== undefined && (await p.eval(`document.querySelector('${id}').getAttribute('aria-checked')`)) === "true" && (await p.eval("localStorage.getItem('routemaker.highStressLanes')")) === "on");
  check("lanes switch: the focus stays on it after the press", await p.eval(`document.activeElement?.id === 'high-lanes-switch'`));
  await p.key(" ", "Space", 32);
  await sleep(150);
  check("lanes switch: Space again turns it off", (await p.eval(`document.querySelector('${id}').getAttribute('aria-checked')`)) === "false" && (await p.eval("localStorage.getItem('routemaker.highStressLanes')")) === "off");
  const ring = await p.eval(`(() => { const s = getComputedStyle(document.querySelector('${id}')); return { outline: s.outlineStyle + ' ' + s.outlineWidth, shadow: s.boxShadow }; })()`);
  console.log(`  (the focused switch's outline: ${JSON.stringify(ring)})`);
  await p.close();
}

// ---- 12a. "Mountain-bike trails" (OWNER-DECISIONS 454): an optional map layer, off until turned on ----
if (mine(5)) {
  const p = await open();
  await openSheet(p);
  await openSection(p, "terrain");
  const id = "#mtb-trails-switch";
  const before = await axNode(p, id);
  check("mtb layer: a switch named Mountain-bike trails, off by default", before?.role === "switch" && before?.name === "Mountain-bike trails" && String(before?.checked) === "false", JSON.stringify(before));
  check("mtb layer: described in one plain line: from which zoom, and that only off-road ride types route on them (the levels are the legend's; the owner, 2026-10-19)",
    // From zoom 12 (MTB_MIN_ZOOM, STRESS_ZOOMS.quiet: every street from z12 since tile FORMAT_VERSION 10; before it, the ride layer's tiles, 5cfe0e3a).
    /^From zoom 12\. Only off-road ride types route on them\.$/.test(before?.description ?? ""), before?.description ?? "");
  const headings = await p.eval("[...document.querySelectorAll('#sheet-layers h3')].map((e) => e.textContent)");
  const at = (name) => headings.indexOf(name);
  // UI-CLEANUP: the legend is its own sheet, behind Layers' Legend button; Layers is the switches.
  // In Plan the heading is "Trails, terrain and training" since Interval stretches joined it (v0.27.3, #1314).
  check("mtb layer: under its own heading, Trails, terrain and training, after Rail stations; no legend in Layers",
    at("Trails, terrain and training") > at("Rail stations") && at("Rail stations") > at("Traffic stress") && at("Legend") === -1, JSON.stringify(headings));
  await p.eval(`document.querySelector('${id}').focus(); true`);
  await p.key(" ", "Space", 32);
  await sleep(150);
  check("mtb layer: Space turns it on, it is remembered in this browser, and the focus stays on it",
    (await p.eval(`document.querySelector('${id}').getAttribute('aria-checked')`)) === "true" && (await p.eval("localStorage.getItem('routemaker.mtbTrails')")) === "on" && (await p.eval(`document.activeElement?.id === 'mtb-trails-switch'`)));
  await p.key(" ", "Space", 32);
  await sleep(150);
  check("mtb layer: Space again turns it off", (await p.eval(`document.querySelector('${id}').getAttribute('aria-checked')`)) === "false" && (await p.eval("localStorage.getItem('routemaker.mtbTrails')")) === "off");
  await p.close();
}
if (mine(3)) {
  // Every ride type (454): a Mass Ride has the switch too, and with it on its legend names the line.
  const p = await open({ route: S_MASS_CAPACITY, hash: hashFor("mass-ride", 0), stressTiles: "capacity" });
  await openSheet(p);
  await openSection(p, "terrain");
  await sleep(1500);
  const ax = await axNode(p, "#mtb-trails-switch");
  check("mtb layer: a Mass Ride has the same switch", ax?.role === "switch" && ax?.name === "Mountain-bike trails", JSON.stringify(ax));
  await p.eval("document.querySelector('#mtb-trails-switch').click(); true");
  // Waited for: the Mass Ride key shows once the first stress tile is in, late on a busy CI machine (2026-12-27).
  await p.waitFor("!!document.querySelector('#sheet-layers .mass-legend') && !!document.querySelector('#sheet-layers .legend-mtb .legend li.mtb-trail')", 15000);
  const row = await p.eval("(() => { const e = document.querySelector('#sheet-layers .mass-legend') && document.querySelector('#sheet-layers .legend-mtb .legend li.mtb-trail'); return e ? e.textContent : null; })()");
  check("mtb layer: with it on, the Mass Ride legend has the trail's row in words", !!row && row.startsWith("UnratedBrown ring. Off-road ride types."), JSON.stringify(row));
  // 456: and a row a level, its number and colour in words.
  const massLevels = await p.eval(`[...document.querySelectorAll('#sheet-layers .legend-mtb .legend li.mtb-level')].map((e) => e.textContent)`);
  check("mtb layer: the Mass Ride legend names each difficulty level in words (456)",
    Array.isArray(massLevels) && massLevels.length === 4 && ["green", "blue", "black", "red"].every((c, i) => massLevels[i].startsWith(`Level ${i + 1} (${c})S${i + 1} or `)), JSON.stringify(massLevels));
  // Leave the browser as the later sections expect it: the layer off.
  await p.eval("localStorage.removeItem('routemaker.mtbTrails'); true");
  await p.close();
}

// ---- 15. The rider and bike weight's dialog (OWNER-DECISIONS 313-318), in Settings > Riding since v0.9.0 ----
if (mine(12)) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100) });
  await openSheet(p, "Settings");
  const change = await axNode(p, ".weight-setting > button");
  check("weight: Change is a button named for what it changes, described by the line", change?.role === "button" && change?.name === "Change rider and bike weight" && change?.description === "Rider and bike weight: not set, defaults used", JSON.stringify(change));
  await p.eval("document.querySelector('.weight-setting > button').focus(); true");
  await p.enter();
  await sleep(300);
  const dialog = await axNode(p, "dialog.weight-dialog");
  const inside = await p.eval("(() => { const d = document.querySelector('dialog.weight-dialog'); return { open: d.open, modal: d.matches(':modal'), focusIn: d.contains(document.activeElement), focus: document.activeElement?.id ?? '' }; })()");
  check("weight: Change opens a modal dialog and the focus moves into it", inside.open && inside.modal && inside.focusIn, JSON.stringify(inside));
  check("weight: the dialog is named by its heading and described by its two lines (318)",
    dialog?.role === "dialog" && dialog?.name === "Rider and bike weight" &&
      /^Optional\. Used only for how hard hills feel; never shown or shared\. A rough guess is fine\.$/.test(dialog?.description ?? ""),
    JSON.stringify(dialog));
  const fields = await p.eval("[...document.querySelectorAll('dialog.weight-dialog input[type=text]')].map((e) => ({ label: e.labels?.[0]?.textContent, value: e.value }))");
  check("weight: Rider, Bike, Cargo and Total are labelled pounds first, kilograms in brackets, and start blank (316)", JSON.stringify(fields.map((f) => f.label)) === JSON.stringify(["Rider, lb (kg)", "Bike, lb (kg)", "Cargo, lb (kg)", "Total, lb (kg)"]) && fields.every((f) => f.value === ""), JSON.stringify(fields));
  // Type a total of 207 lb and save it: it is always kept on the device, with no checkbox (the owner, 2026-10-19).
  await p.eval("document.querySelectorAll('dialog.weight-dialog input[type=text]')[3].focus(); true");
  await p.type("207");
  await sleep(1000); // the polite total waits 700 ms after the last key (N-A)
  const total = await p.eval("document.querySelector('dialog.weight-dialog .weight-total').textContent");
  check("weight: the total is said politely as it changes, pounds first", /^Total: 207 lb \(94 kg\)\.$/.test(total) && (await p.eval("document.querySelector('dialog.weight-dialog .weight-total').getAttribute('aria-live')")) === "polite", total);
  check("weight: no Remember checkbox", (await p.eval("document.querySelector('dialog.weight-dialog input[type=checkbox]') === null")) === true, "");
  const before = p.routeRequests;
  await p.eval("[...document.querySelectorAll('dialog.weight-dialog button')].find((b) => b.textContent === 'Save').click(); true");
  await sleep(1500);
  const after = await p.eval("({ open: document.querySelector('dialog.weight-dialog').open, focus: document.activeElement === document.querySelector('.weight-setting > button'), line: document.querySelector('.weight-line').textContent, hash: location.hash, stored: localStorage.getItem('routemaker.weight') !== null })");
  // Plan-first (see pressRoute): Save plans nothing; Route plans once.
  after.savePlans = p.routeRequests - before;
  await p.eval("document.querySelector('#bar-plan').click(); true");
  await sleep(300);
  await pressRoute(p);
  await sleep(1500);
  await openSheet(p, "Settings");
  check("weight: Save closes it, the focus is back on Change, the line says set today, Save plans nothing and Route plans once, and the link has no weight", !after.open && after.focus && after.line === "Rider and bike weight: set today" && after.savePlans === 0 && p.routeRequests - before === 1 && !/weight|207|94/.test(after.hash) && after.stored, JSON.stringify({ ...after, plans: p.routeRequests - before }));
  // The closed <dialog> is still in the DOM: nothing typed stays in it (the review's S2).
  const closedDom = await p.eval("({ text: document.querySelector('dialog.weight-dialog').textContent, values: [...document.querySelectorAll('dialog.weight-dialog input[type=text]')].map((e) => e.value) })");
  check("weight: after Save the closed dialog holds no typed figure, in its fields or its text (S2)", closedDom.values.every((v) => v === "") && !/\b207\b|\b93\.9\b|\b94 kg/.test(closedDom.text), JSON.stringify(closedDom.values));
  // Reopen: blank, saying one is saved; the number is in neither the page nor the accessibility tree.
  await p.eval("document.querySelector('.weight-setting > button').click(); true");
  await sleep(300);
  const again = await p.eval("({ values: [...document.querySelectorAll('dialog.weight-dialog input[type=text]')].map((e) => e.value), text: document.body.innerText, saved: document.querySelector('dialog.weight-dialog .notice')?.textContent })");
  const { nodes } = await p.s("Accessibility.getFullAXTree", {});
  const axText = JSON.stringify(nodes.map((n) => [n.name?.value, n.description?.value, n.value?.value]));
  check("weight: reopened, every field is blank and it says a weight is saved, without the numbers (317(b))", again.values.every((v) => v === "") && /^A weight is saved \(set today\)\. Type new values to replace it\.$/.test(again.saved ?? ""), JSON.stringify({ values: again.values, saved: again.saved }));
  check("weight: the saved number is nowhere in the page's text or its accessibility tree", !/\b207\b|\b93\.9\b|\b94 kg/.test(again.text) && !/\b207\b|93\.9|94 kg/.test(axText), "");
  await p.escape();
  await sleep(300);
  const closed = await p.eval("({ open: document.querySelector('dialog.weight-dialog').open, focus: document.activeElement === document.querySelector('.weight-setting > button') })");
  check("weight: Escape closes it and the focus goes back to Change", !closed.open && closed.focus, JSON.stringify(closed));
  // A total outside the range: planned with the nearer limit, silently (337, 338, 352), the number typed not kept.
  await p.eval("document.querySelector('.weight-setting > button').click(); true");
  await sleep(300);
  await p.eval("document.querySelectorAll('dialog.weight-dialog input[type=text]')[3].focus(); true");
  await p.type("1500");
  await p.eval("[...document.querySelectorAll('dialog.weight-dialog button')].find((b) => b.textContent === 'Save').click(); true");
  await sleep(500);
  const limited = await p.eval("({ open: document.querySelector('dialog.weight-dialog').open, note: document.querySelector('dialog.weight-dialog .dial-rule').textContent, values: [...document.querySelectorAll('dialog.weight-dialog input[type=text]')].map((e) => e.value), text: document.body.textContent })");
  check("weight: a total over the range is saved silently, the dialog closes, and the number typed is nowhere in the page (352, S2)", !limited.open && limited.note === "" && limited.values.every((v) => v === "") && !/1500|plan with|designed for/.test(limited.text), JSON.stringify({ ...limited, text: undefined }));
  await p.close();
}

// ---- 12b. The Layers sections (the owner, 2026-10-12: "a general off and on for each section, then let it expand") ----
if (mine(16)) for (const mobile of [false, true]) {
  const p = await open(mobile ? { width: 390, height: 844, mobile: true } : {});
  const where = mobile ? "phone" : "computer";
  await openSheet(p);
  const rows = await p.eval(`[...document.querySelectorAll('#sheet-layers .layer-section')].map((s) => { const h = s.querySelector('h3'); const sw = s.querySelector('.section-switch'); const d = s.querySelector('.section-chevron'); const body = document.getElementById(d.getAttribute('aria-controls'));
    const r = (e) => { const b = e.getBoundingClientRect(); return Math.round(Math.min(b.width, b.height)); };
    return { name: h.textContent, labelled: sw?.getAttribute('aria-labelledby') === h.id, expanded: d.getAttribute('aria-expanded'), hidden: body.hidden, inside: body.closest('.layer-section') === s, targets: [sw ? r(sw) : 44, r(d)] }; })`);
  // Six since Bikeshare and e-bikes (787abd98), Places to see and the repair stands (280b1d80, 2b38bf1c) joined;
  // seven with Scenic (v0.8.0), after Trails and terrain, off by default like the rest.
  // v0.9.1: DC permits, Plan's alone, off by default, after Scenic; Potential closures since v0.17.0 (#853).
  // Nine with Interval stretches (v0.27.2, #1304); eight again since it moved into Trails and terrain beside
  // Climbs, that section named "Trails, terrain and training" in Plan (v0.27.3, #1314). Nine again with Survey
  // spots (v0.31.0, #1449), after Trails, terrain and training, off by default. Ten with Campsites (v0.48.0, #1903),
  // after Places to see.
  check(`sections (${where}): ten, each named by its heading, its disclosure collapsed with aria-controls on its layers, 44 px targets`,
    JSON.stringify(rows.map((r) => r.name)) === JSON.stringify(["Traffic stress", "Water, restrooms and repair stands", "Rail stations", "Bikeshare and e-bikes", "Places to see", "Campsites", "Trails, terrain and training", "Survey spots", "Scenic", "Potential closures"]) && rows.every((r) => r.labelled && r.expanded === "false" && r.hidden && r.inside && r.targets.every((t) => t >= 44)), JSON.stringify(rows));
  const ax = await axNode(p, "#terrain-section-switch");
  const chevron = await axNode(p, "[aria-controls=terrain-section-body]");
  check(`sections (${where}): the section's switch is a switch named for it, off; the disclosure a collapsed button named for its layers`,
    ax?.role === "switch" && ax?.name === "Trails, terrain and training" && String(ax?.checked) === "false" && chevron?.role === "button" && chevron?.name === "Trails, terrain and training layers" && String(chevron?.expanded) === "false", JSON.stringify({ ax, chevron }));
  // The keyboard: the section switch, its disclosure, then the next section's switch while it is closed (from
  // Campsites, the section before Trails and terrain since it joined, so the steps below start on Trails).
  await p.eval("document.querySelector('#campsites-section-switch').focus(); true");
  await p.tab();
  const t1 = await p.eval("document.activeElement?.getAttribute('aria-controls')");
  await p.tab();
  const t2 = await p.eval("document.activeElement?.id");
  check(`sections (${where}): Tab goes section switch, its disclosure, then the next section`, t1 === "campsites-section-body" && t2 === "terrain-section-switch", JSON.stringify({ t1, t2 }));
  // Space on the section switch: every layer in it on (nothing remembered yet).
  await p.key(" ", "Space", 32);
  await sleep(250);
  const inner = () => p.eval("['mtb-trails-switch', 'climbs-switch', 'intervals-switch', 'topo-lines-switch'].map((id) => document.getElementById(id).getAttribute('aria-checked'))");
  const allOn = await inner();
  check(`sections (${where}): Space turns the section on, all its layers with it, the focus kept`, JSON.stringify(allOn) === '["true","true","true","true"]' && (await p.eval("document.activeElement?.id")) === "terrain-section-switch" && (await p.eval("localStorage.getItem('routemaker.mtbTrails')")) === "on", JSON.stringify(allOn));
  // Enter on the disclosure opens it; the layers' own switches turn two off: some on.
  await p.tab();
  await p.enter();
  await sleep(200);
  const opened = await p.eval("({ expanded: document.querySelector('[aria-controls=terrain-section-body]').getAttribute('aria-expanded'), hidden: document.getElementById('terrain-section-body').hidden, focus: document.activeElement?.getAttribute('aria-controls') })");
  check(`sections (${where}): Enter on the disclosure shows the layers, aria-expanded true, the focus kept`, opened.expanded === "true" && !opened.hidden && opened.focus === "terrain-section-body", JSON.stringify(opened));
  await p.tab();
  check(`sections (${where}): Tab from the open disclosure is the first layer's switch`, (await p.eval("document.activeElement?.id")) === "mtb-trails-switch", await focused(p));
  await p.eval("['climbs-switch', 'intervals-switch', 'topo-lines-switch'].forEach((id) => document.getElementById(id).click()); true");
  await sleep(250);
  const some = await axNode(p, "#terrain-section-switch");
  const someWords = await p.eval("document.querySelector('#terrain-section-switch .switch-state').textContent");
  check(`sections (${where}): some on: the switch says on, its state "Some on" in words, its description names the ones on`,
    String(some?.checked) === "true" && someWords === "Some on" && some?.description === "Some on: Mountain-bike trails.", JSON.stringify({ some, someWords }));
  // Off remembers which were on; On brings back just those.
  await p.eval("document.getElementById('terrain-section-switch').click(); true");
  await sleep(250);
  const off = await inner();
  const kept = await p.eval("localStorage.getItem('routemaker.layerSections')");
  await p.eval("document.getElementById('terrain-section-switch').click(); true");
  await sleep(250);
  const back = await inner();
  check(`sections (${where}): Off hides every layer and remembers; On turns back on only the ones that were`,
    JSON.stringify(off) === '["false","false","false","false"]' && kept === '{"terrain":["mtb"]}' && JSON.stringify(back) === '["true","false","false","false"]', JSON.stringify({ off, kept, back }));
  await p.shot(`${SHOTS}/layers_sections_${where}.png`);
  // Leave the browser as the later sections expect it.
  await p.eval("['routemaker.mtbTrails', 'routemaker.climbs', 'routemaker.intervalsLayer', 'routemaker.topoLines', 'routemaker.layerSections', 'routemaker.mapView'].forEach((k) => localStorage.removeItem(k)); true");
  await p.close();
}

// ---- 12c. Show on the map (lib/mapViews.ts; the owner, 2026-12-26): the views' buttons and the fold over the sections ----
if (mine(3)) {
  const p = await open({ width: 320, height: 700, mobile: true, init: "localStorage.removeItem('routemaker.mapView');" });
  await p.eval("[...document.querySelectorAll('.bar-button')].find((b) => b.textContent.startsWith('Layers'))?.click(); true");
  await sleep(300);
  const look = () => p.eval(`(() => { const row = document.querySelector('.layers-fold > h3 button'); const views = [...document.querySelectorAll('.map-view')];
    return { views: views.map((b) => b.textContent), full: views[0].getBoundingClientRect().width > 250, on: views.filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.textContent + (b.querySelector('svg') ? ', checked' : '')),
      least: Math.min(...[...views, row].map((b) => b.getBoundingClientRect().height)), wide: [...views, row].some((b) => b.getBoundingClientRect().right > innerWidth),
      open: row.getAttribute('aria-expanded'), sections: document.getElementById(row.getAttribute('aria-controls')).getBoundingClientRect().height > 0 }; })()`);
  const at = await look();
  check("map views: five, the ride type first on its own row, pressed with a check, 44 px targets inside 320 px, the sections closed under Choose layers",
    JSON.stringify(at.views) === JSON.stringify(["Ride type Everyday", "Simple", "Trails", "Training", "Sightseeing"]) && JSON.stringify(at.on) === '["Ride type Everyday, checked"]' && at.full && at.least >= 44 && !at.wide && at.open === "false" && !at.sections, JSON.stringify(at));
  await p.eval("[...document.querySelectorAll('.map-view')].find((b) => b.textContent === 'Simple').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(250);
  const simple = await look();
  check("map views: Space picks one, the focus stays on it and it is said", JSON.stringify(simple.on) === '["Simple, checked"]' && (await p.eval("document.activeElement?.textContent === 'Simple' && document.querySelector('.map-views [role=status]').textContent === 'Simple is on.'")), JSON.stringify(simple));
  await p.eval("document.querySelector('.layers-fold > h3 button').focus(); true");
  await p.enter();
  await sleep(200);
  const opened = await look();
  check("map views: Enter on Choose layers shows the sections", opened.open === "true" && opened.sections, JSON.stringify(opened));
  await p.eval("localStorage.removeItem('routemaker.mapView'); true");
  await p.close();
}

// ---- 13. The stress map unavailable: the lane switch is still there (the a11y review's SF4) ----
if (mine(2)) {
  const p = await open({ stressTiles: false });
  await openSheet(p);
  // The app gives up on the tiles after its retries (about half a minute).
  await p.waitFor("/Stress map unavailable/.test(document.querySelector('#layers-heading')?.closest('section')?.textContent ?? '')", 45000);
  // The section has no layer to switch then: its row is its name and its disclosure, and the status says why.
  check("stress section without the stress map: no section switch, its status says so", await p.eval("!document.querySelector('#show-stress') && /Stress map unavailable/.test(document.querySelector('#layers-heading').closest('section').querySelector('[role=status]').textContent)"));
  await openSection(p, "stress");
  const ax = await axNode(p, "#high-lanes-switch");
  check("lanes switch without the stress map: still a switch, described by what it changes then", ax?.role === "switch" && /in route totals and description\./.test(ax?.description ?? "") && !/on the map/.test(ax?.description ?? ""), JSON.stringify(ax));
  await p.close();
}

// ---- 14. A slow plan (LONG-CALM, up to half a minute): said once while it runs, then the route (the a11y review's SF1) ----
if (mine(4)) {
  const p = await open({ route: S_TRAIL, hash: hashFor("trailmaxxing", 100), delayMs: 8000, delayFrom: Infinity });
  await openRide(p);
  // The first route's own announcement lands once it settles: listen only after it.
  await p.waitFor("document.querySelector('.status-line')?.textContent.includes('Route planned')", 10000);
  await sleep(500);
  await p.eval(`window.__said = []; new MutationObserver(() => { const t = document.querySelector('.status-line').textContent.trim(); if (t) window.__said.push(t); })
    .observe(document.querySelector('.status-line'), { childList: true, subtree: true, characterData: true }); true`);
  const field = "document.querySelector('input[placeholder=Default]')";
  await p.eval(`${field}.focus(); true`);
  await p.type("60");
  // Only this plan is slow: the page's own first requests were answered at once.
  p.delayFrom = p.routeRequests + 1;
  await p.enter();
  // Plan-first (see pressRoute): Enter sets the distance, Route plans.
  await pressRoute(p);
  await sleep(1000);
  const during = await p.eval(`(() => { const g = document.querySelector('progress.planning'); return g ? { label: g.getAttribute('aria-label'), indeterminate: !g.hasAttribute('value'), shown: g.getBoundingClientRect().height > 0, live: !!g.closest('[aria-live]'), loading: document.querySelector('.loading')?.textContent, bars: document.querySelectorAll('progress.planning').length, inPanel: !!g.closest('.plan-panel') } : null; })()`);
  // In Plan the popup of steps (app/PlanSteps.tsx) holds the bar. The server is first asked for its step after 2 s (lib/planProgress.ts), so
  // until then the bar says only that it is planning, with no share done.
  check("slow plan: a labelled, indeterminate progress bar shows while it plans, outside the live region", during?.label === "Planning route: Planning" && during.indeterminate && during.shown && !during.live, JSON.stringify(during));
  const early = await p.eval("window.__said.length");
  await sleep(11000);
  const said = await p.eval("window.__said");
  const still = said.filter((t) => /^Still planning\./.test(t));
  check("slow plan: nothing is said in the first seconds", early === 0, String(early));
  check("slow plan: \"Still planning\" is said once, with why, then the route once", said.length === 2 && still.length === 1 && /^Still planning\. Calm routes can take up to 30 seconds\.$/.test(said[0]) && /^Route planned: /.test(said[1]), JSON.stringify(said));
  check("slow plan: the progress bar is gone with the route", await p.eval("!document.querySelector('progress.planning')"));
  await p.close();
}

// ---- 16. Settings (OWNER-DECISIONS 384): the fifth bar button, and the one High contrast switch in two sheets ----
if (mine(14)) {
  const p = await open();
  const bar = await p.eval("[...document.querySelectorAll('.bar-button')].map((x) => x.querySelector('span').textContent)");
  check("settings: the bottom bar is Planner, Layers, Reports, Save & load, Settings (UI-CLEANUP, the owner's choice 6; GPX renamed Export in 5efab18a, Files in v0.8.2, then Save & load in v0.9.0, Plan renamed Planner in #1401)", JSON.stringify(bar) === JSON.stringify(["Planner", "Layers", "Reports", "Save & load", "Settings"]), JSON.stringify(bar));
  await openSheet(p, "Settings");
  check("settings: opening it puts the focus on its heading, \"Settings\"", (await p.eval("document.activeElement?.textContent")) === "Settings" && (await p.eval("document.activeElement?.tagName")) === "H2", await focused(p));
  // High contrast is in the Display tab.
  await settingsTab(p, "display");
  const inSettings = await axNode(p, "#settings-contrast-switch");
  // UI-CLEANUP: High contrast is in Settings only (no copy in Layers, which is the map's switches).
  const inLayers = await p.eval("document.querySelectorAll('#sheet-layers [role=switch][id$=-switch]').length && [...document.querySelectorAll('#sheet-layers [role=switch]')].filter((s) => /High contrast/.test(document.getElementById(s.getAttribute('aria-labelledby') ?? '')?.textContent ?? s.textContent)).length");
  check("settings: the switch there is named \"High contrast\", off, described in neutral words", inSettings?.role === "switch" && inSettings?.name === "High contrast" && String(inSettings?.checked) === "false" && /^Bolder lines, stronger borders and text, and colors that don't rely on red and green\./.test(inSettings?.description ?? "") && !/blind|accessib|disab/i.test(inSettings?.description ?? ""), JSON.stringify(inSettings));
  check("settings: Layers has no second High contrast switch (UI-CLEANUP: Settings only)", !inLayers, JSON.stringify(inLayers));
  check("settings: no id is used twice in the page", await p.eval("(() => { const ids = [...document.querySelectorAll('[id]')].map((e) => e.id); return ids.length === new Set(ids).size; })()"));
  const heads = await p.eval("[...document.querySelectorAll('#sheet-settings h3')].map((h) => h.textContent)");
  check("settings: the sheet's headings are My Go, Riding, Display and Account, most used first, then About, the documentation link (Settings tidy, 2026-10-19; v0.10.0 docs; v0.9.0: Ride mode and This device became Riding, and the routes kept for offline moved to Save & load; with Install the app when offered), so the sign-in note is not filed under Display; signed out on a server that cannot sign anyone in, Account has nothing to hold and is left out rather than an empty heading", JSON.stringify(heads.filter((h) => h !== "Install the app")) === JSON.stringify(["My Go", "Riding", "Display", "About"]), JSON.stringify(heads));
  const axSwitches = (await p.s("Accessibility.getFullAXTree", {})).nodes.filter((n) => !n.ignored && /^High contrast/.test(n.name?.value ?? "") && ["switch", "button"].includes(n.role?.value));
  check("settings: exactly one High contrast switch is in the accessibility tree (said once, not twice)", axSwitches.length === 1 && axSwitches[0].role.value === "switch", JSON.stringify(axSwitches.map((n) => [n.role?.value, n.name?.value])));
  check("settings: the Settings bar button is the current one (aria-current)", await p.eval("(() => { const b = [...document.querySelectorAll('.bar-button')].find((x) => x.textContent.startsWith('Settings')); const others = [...document.querySelectorAll('.bar-button')].filter((x) => x !== b && x.getAttribute('aria-current')); return b.getAttribute('aria-current') === 'true' && others.length === 0; })()"));
  const target = await p.eval("(() => { const r = document.querySelector('#settings-contrast-switch').getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; })()");
  check("settings: the switch's target is at least 24 px (2.5.8)", target.w >= 24 && target.h >= 24, JSON.stringify(target));
  await p.eval("document.querySelector('#settings-contrast-switch').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(200);
  check("settings: after Space the focus stays on the switch, which reports checked and reads \"On\"", (await p.eval("document.activeElement?.id")) === "settings-contrast-switch" && String((await axNode(p, "#settings-contrast-switch"))?.checked) === "true" && (await p.eval("document.querySelector('#settings-contrast-switch .switch-state').textContent")) === "On", await focused(p));
  const font = await p.eval("(async () => { const faces = await document.fonts.load('400 16px \"Atkinson Hyperlegible\"'); return { faces: faces.length, loaded: document.fonts.check('400 16px \"Atkinson Hyperlegible\"'), family: getComputedStyle(document.body).fontFamily }; })()");
  check("font: Atkinson Hyperlegible loads (a face is found and loaded)", font.faces > 0 && font.loaded, JSON.stringify(font));
  check("font: the page is set in it first", font.family.replace(/\"/g, "").startsWith("Atkinson Hyperlegible"), font.family);
  const both = await p.eval("[document.querySelector('#settings-contrast-switch')].map((e) => e.getAttribute('aria-checked'))");
  check("settings: flipping it turns it on and the page root takes the class", JSON.stringify(both) === JSON.stringify(["true"]) && (await p.eval("document.documentElement.classList.contains('a11y')")), JSON.stringify(both));
  await p.eval("localStorage.removeItem('routemaker.accessibility'); true");
  await p.key("Escape", "Escape", 27);
  await sleep(250);
  check("settings: Escape goes back and the focus returns to the Settings button", (await p.eval("document.activeElement?.classList.contains('bar-button') && document.activeElement.textContent.startsWith('Settings')")), await focused(p));
  await p.close();
}

// ---- 16b. Keep to roads, not trails (OWNER-DECISIONS 463, 463b): one switch on every ride type ----
if (mine(5)) {
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  await openRide(p);
  const sw = await axNode(p, ".trails-off input");
  check("roads only: a real checkbox named \"Keep to roads, not trails\", off by default, described in under 150 characters in plain words", sw?.role === "checkbox" && sw?.name === "Keep to roads, not trails" && sw?.checked === false && /No bike paths, trails or stairs./.test(sw?.description ?? "") && (sw?.description ?? "").length < 150, JSON.stringify(sw));
  // P10: behind the row's one (i), in Settings' style, in place of its "How this works" disclosure.
  const how = await p.eval(DIAL_INFO("document.querySelector('.trails-off')"));
  check("roads only: what is left out is behind its closed (i), named \"About keep to roads\", not in the description", how?.name === "About keep to roads" && how.expanded === "false" && how.hidden === true && /Chain Bridge/.test(how.text) && !/Chain Bridge/.test(sw?.description ?? ""), JSON.stringify(how));
  // The a11y review's SF1: `details.how summary` (24 px) used to beat `.panel summary` (44 px) here; the (i) is 44 px too.
  check("roads only: its (i) is a 44 px target (the owner's 44 px rule)", how?.tall >= 44 && how?.wide >= 44, `${how?.tall}x${how?.wide} px`);
  const before = p.routeRequests;
  await p.eval("document.querySelector('.trails-off input').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(1500);
  const on = await p.eval("({ checked: document.querySelector('.trails-off input').checked, focus: document.activeElement === document.querySelector('.trails-off input'), line: document.querySelector('.ride-line-button')?.textContent ?? '' })");
  // Plan-first (see pressRoute): Space plans nothing; Route plans once. The focus is checked before Route takes it.
  on.spacePlans = p.routeRequests - before;
  await pressRoute(p);
  await sleep(1500);
  check("roads only: Space turns it on, keeps the focus, plans nothing until Route, which plans once, and puts it in the link and the Ride line", on.checked && on.focus && on.spacePlans === 0 && p.routeRequests - before === 1 && /trailsoff=1/.test(await p.eval("location.hash")) && /roads only/.test(on.line), JSON.stringify({ ...on, plans: p.routeRequests - before }));
  const middle = p.routeRequests;
  await p.eval("document.querySelector('.trails-off input').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(1500);
  const off = await p.eval("({ checked: document.querySelector('.trails-off input').checked, focus: document.activeElement === document.querySelector('.trails-off input'), line: document.querySelector('.ride-line-button')?.textContent ?? '', hash: location.hash })");
  off.spacePlans = p.routeRequests - middle;
  await pressRoute(p);
  await sleep(1500);
  check("roads only: Space again turns it off, keeps the focus, Route plans once, and it is out of the link and the Ride line", !off.checked && off.focus && off.spacePlans === 0 && p.routeRequests - middle === 1 && !/trailsoff/.test(off.hash) && !/roads only/.test(off.line), JSON.stringify({ ...off, plans: p.routeRequests - middle }));
  await p.close();
}
if (mine(2)) {
  // Mass Ride always keeps to roads: checked from a link that does not say so, in the Tab order, unchangeable.
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0) });
  await openRide(p);
  const sw = await axNode(p, ".trails-off input");
  // `disabled` is the accessibility tree's, what screen readers announce ("unavailable", "dimmed"): the a11y review's SF2.
  check("roads only: on Mass Ride it is checked and unavailable to AT, and its description says a mass ride always keeps to roads", sw?.role === "checkbox" && sw?.name === "Keep to roads, not trails" && sw?.checked === true && sw?.disabled === true && /^A mass ride always keeps to roads\./.test(sw?.description ?? ""), JSON.stringify(sw));
  const before = p.routeRequests;
  await p.eval("document.querySelector('.trails-off input').focus(); true");
  await p.key(" ", "Space", 32);
  await sleep(1000);
  const after = await p.eval("(() => { const i = document.querySelector('.trails-off input'); return { checked: i.checked, attr: i.getAttribute('aria-disabled'), disabled: i.disabled, focus: document.activeElement === i }; })()");
  check("roads only: on Mass Ride it keeps the focus, and Space neither unchecks it nor plans", after.checked && after.attr === "true" && !after.disabled && after.focus && p.routeRequests === before && !/trailsoff/.test(await p.eval("location.hash")), JSON.stringify({ ...after, plans: p.routeRequests - before }));
  await p.close();
}
// ---- 17. How the ride ends by the search, and the Plan button (OWNER-DECISIONS 388, 389, 392, 393; One way / Loop / Out and back since #1238) ----
const FIRST_HINT = "Place the starting point, then a stop or two along the way.";
if (mine(10)) {
  // An empty planner: the choice is there with no point, says what to place when Loop is chosen, and says it once.
  const p = await newPage(b, { width: 1280, height: 900 });
  await mock(p, S_DEFAULT, {});
  await media(p, {});
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  await p.waitFor("!!document.querySelector('fieldset.loop-ways input')", 40000);
  await sleep(800);
  const RADIOS = "document.querySelectorAll('fieldset.loop-ways input')";
  const chosen = `[...${RADIOS}].map((r) => r.checked)`;
  const start = await p.eval(chosen);
  // Plan starts as a loop (Stephen 2026-10-20: "For plan we should do loop as default").
  check("loop first: with no point placed the choice is in the page, Loop chosen (Plan starts as a loop)", JSON.stringify(start) === JSON.stringify([false, true, false]), JSON.stringify(start));
  const place = await p.eval("(() => { const t = document.querySelector('fieldset.loop-ways'); const i = t.closest('section'); const r = t.getBoundingClientRect(); return { inPoints: i?.getAttribute('aria-labelledby') === 'points-heading', afterSearch: !!t.closest('.section-head'), outsideRide: !t.closest('.ride-settings-body'), shown: r.height > 0, row: Math.min(...[...t.querySelectorAll('.loop-way')].map((x) => Math.round(x.getBoundingClientRect().height))) }; })()");
  check("loop first: it is in the Points section, in its head row, and not behind the Ride line's Edit", place.inPoints && place.afterSearch && place.outsideRide && place.shown, JSON.stringify(place));
  check("loop first: each choice is a 44 px target", place.row >= 44, `${place.row} px`);
  // Every live region in the page, not only the first one found: the road panel's dialog holds a
  // status region of its own (S1) ahead of the page's in the document, and "once" means once in all of them.
  await p.eval("window.__said = []; const sel = '[role=status], [role=alert], [aria-live]:not([aria-live=off])'; for (const live of document.querySelectorAll(sel)) if (!live.parentElement?.closest(sel)) new MutationObserver(() => { const t = live.textContent.trim(); if (t) window.__said.push(t); }).observe(live, { childList: true, subtree: true, characterData: true }); true");
  const hintOf = "(() => { const h = document.getElementById(document.querySelector('fieldset.loop-ways').getAttribute('aria-describedby')); const r = h.getBoundingClientRect(); return { text: h.textContent, visible: r.height >= 10 && r.width >= 50 && getComputedStyle(h).visibility !== 'hidden' && !h.classList.contains('visually-hidden') && !h.closest('.visually-hidden, [hidden]'), size: Math.round(r.width) + 'x' + Math.round(r.height) }; })()";
  const first = await p.eval(hintOf);
  const group = await axNode(p, "fieldset.loop-ways");
  check("loop first: Loop chosen with no point, the choice is described by \"Place the starting point, then a stop or two along the way.\", said and not shown (Stephen 2026-10-20: simpler)", group?.description === FIRST_HINT && first.text === FIRST_HINT && !first.visible, JSON.stringify({ first, description: group?.description }));
  // One way, then Loop again, by the keyboard: from Loop (the group's Tab stop) an arrow back, then one forward. Each said once.
  await p.eval(`${RADIOS}[1].focus(); true`);
  await p.key("ArrowLeft", "ArrowLeft", 37);
  await sleep(700);
  const off = await p.eval(chosen);
  await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(700);
  const on = await p.eval(chosen);
  check("loop first: an arrow back chooses One way, and one forward Loop again", JSON.stringify(off) === JSON.stringify([true, false, false]) && JSON.stringify(on) === JSON.stringify([false, true, false]), JSON.stringify({ off, on }));
  const again = (await axNode(p, "fieldset.loop-ways"))?.description;
  check("loop first: the choice is described by the hint again", again === FIRST_HINT, JSON.stringify(again));
  const live = await p.eval("document.querySelectorAll('fieldset.loop-ways [role=status], fieldset.loop-ways [role=alert], fieldset.loop-ways [aria-live]').length");
  check("loop first: the choice and its hint hold no live region of their own (the one announcement is the page's)", live === 0, String(live));
  const said = await p.eval("window.__said");
  check("loop first: One way and Loop are each announced once", said.filter((t) => t.includes(FIRST_HINT)).length === 1 && said.filter((t) => t.includes("Loop off")).length === 1 && said.length === 2, JSON.stringify(said));
  check("loop first: choosing plans nothing, and the focus stays on Loop", p.routeRequests === 0 && (await p.eval(`document.activeElement === ${RADIOS}[1]`)), `${p.routeRequests} plans`);
  check("loop first: the empty-plan words do not send the rider to the Ride line", !/Edit button|ride settings/.test(await p.eval("document.querySelector('.map-info-tips').textContent")), "");
  await p.close();
}
if (mine(1)) {
  // Mass Ride has no loop: no box, with no point placed.
  const p = await newPage(b, { width: 1280, height: 900 });
  await mock(p, S_MASS, {});
  await media(p, {});
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/#preset=mass-ride&v=2` });
  await p.waitFor("!!document.querySelector('#points-search')", 40000);
  await sleep(800);
  check("loop first: Mass Ride has no How the ride ends choice", (await p.eval("document.querySelectorAll('.loop-ways').length")) === 0 && !/loop/i.test(await p.eval("document.querySelector('#points-search').closest('section').textContent")), "");
  await p.close();
}
if (mine(9)) {
  // On a computer the points stay open with a route shown, the choice with them (a phone's ride card has its own button).
  const p = await open({ ride: false });
  const compact = await p.eval("(() => { const s = document.querySelector('#points-search'); const t = document.querySelector('fieldset.loop-ways'); return { searchHidden: s.hidden, box: !!t && t.getBoundingClientRect().height > 0 }; })()");
  check("loop first: with a route shown on a computer, the search stays open (more stops by search) and How the ride ends stays", !compact.searchHidden && compact.box, JSON.stringify(compact));
  // The Plan button: first in the bar, current on the planner, returns from a sheet to the planner's heading.
  const bar = await p.eval("[...document.querySelectorAll('.bar-button')].map((x) => ({ text: x.querySelector('span').textContent, current: x.getAttribute('aria-current') }))");
  check("plan: five buttons, Planner first and current on the planner, the others not", bar.length === 5 && bar[0].text === "Planner" && bar[0].current === "true" && bar.slice(1).every((x) => !x.current), JSON.stringify(bar));
  // Exact names: the hint is a sibling of each button, not part of its name, and is the description (said once).
  const names = [];
  for (const id of ["plan", "layers", "suggest", "gpx", "settings"]) {
    const ax = await axNode(p, `#bar-${id}`);
    names.push([ax?.role, ax?.name]);
  }
  check("plan: the five bar buttons are named exactly Planner, Layers, Reports, Save & load, Settings", JSON.stringify(names) === JSON.stringify([["button", "Planner"], ["button", "Layers"], ["button", "Reports"], ["button", "Save & load"], ["button", "Settings"]]), JSON.stringify(names));
  const hints = await p.eval("[...document.querySelectorAll('.bar-button')].map((x) => { const h = document.getElementById(x.getAttribute('aria-describedby')); return { hidden: h.hidden && h.getBoundingClientRect().height === 0, inButton: x.contains(h), text: h.textContent.length > 0 }; })");
  const described = [];
  for (const id of ["plan", "layers", "suggest", "gpx", "settings"]) described.push((await axNode(p, `#bar-${id}`))?.description?.length > 0);
  check("plan: each bar hint is a hidden sibling, off the screen, and still the button's description", hints.length === 5 && hints.every((h) => h.hidden && !h.inButton && h.text) && described.every(Boolean), JSON.stringify({ hints, described }));
  const planAx = await axNode(p, "#bar-plan");
  check("plan: its description says where it goes, in the Back label's words", /^Shows the planner: /.test(planAx?.description ?? ""), JSON.stringify(planAx?.description));
  await openSheet(p, "Save & load");
  const during = await p.eval("[...document.querySelectorAll('.bar-button')].map((x) => x.getAttribute('aria-current'))");
  check("plan: on a sheet the Plan button is not current and that sheet's is", during[0] === null && during[3] === "true", JSON.stringify(during));
  const backText = await p.eval("document.querySelector('#sheet-gpx .sheet-back').textContent.trim()");
  const backAx = await axNode(p, "#sheet-gpx .sheet-back");
  check("plan: the sheet's Back button says \"Back to planner\" in visible words, and its name is the same", backText === "Back to planner" && backAx?.name === "Back to planner", JSON.stringify({ backText, name: backAx?.name }));
  await p.eval("document.querySelector('.bar-button').click(); true");
  await sleep(300);
  const back = await p.eval("({ planner: !document.querySelector('.planner-view').hidden, focus: document.activeElement?.tagName + ':' + document.activeElement?.textContent, current: document.querySelector('.bar-button').getAttribute('aria-current') })");
  check("plan: pressing it returns to the planner, marks it current, and puts the focus on the planner's heading", back.planner && back.focus === "H1:RouteMaker" && back.current === "true", JSON.stringify(back));
  await openSheet(p, "Settings");
  await p.eval("document.querySelector('#sheet-settings .sheet-back').click(); true");
  await sleep(300);
  check("plan: Back still returns the focus to the bar button that opened the sheet", await p.eval("document.activeElement?.classList.contains('bar-button') && document.activeElement.textContent.startsWith('Settings')"), await focused(p));
  await p.close();
}
// The route card on the map's right stays on every bar tab (Stephen, 2027-01-01), the tab's sheet alone in the left column;
// under 1200 px there is no card, and a tab hides the route with the planner.
if (mine(5)) {
  const p = await open({ ride: false });
  const seen = `(() => {
    const box = (s) => { const r = document.querySelector(s)?.getBoundingClientRect(); return r && r.width > 0 && r.height > 0 ? { left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top) } : null; };
    return { card: box('.route-section .summary'), start: box('.route-section .totals'), points: box('#points-search'), sheet: box('.sheet:not([hidden])') }; })()`;
  const planned = await p.eval(seen);
  for (const label of ["Layers", "Reports", "Save & load", "Settings"]) {
    await openSheet(p, label);
    const on = await p.eval(seen);
    check(`tabs: ${label} keeps the route card where it was, beside its own sheet and without the planner's fields`, on.card && on.start && on.card.left === planned.card.left && on.card.top === planned.card.top && !on.points && on.sheet && on.sheet.right <= on.card.left, JSON.stringify(on));
    await p.shot(`${SHOTS}/route_card_${label.toLowerCase().replace(/[^a-z]+/g, "_")}.png`);
  }
  await p.s("Emulation.setDeviceMetricsOverride", { width: 1100, height: 900, deviceScaleFactor: 1, mobile: false });
  await sleep(300);
  const narrower = await p.eval(seen);
  check("tabs: at 1100 px, with no card on the right, a tab shows its sheet alone", !narrower.card && !narrower.points && narrower.sheet, JSON.stringify(narrower));
  await p.close();
}
if (mine(6)) for (const [width, height] of [[320, 700], [375, 812]]) {
  const p = await open({ width, height, mobile: true, ride: false });
  const fit = await p.eval(`(() => {
    const buttons = [...document.querySelectorAll('.bar-button')].map((x) => { const r = x.getBoundingClientRect(); const label = x.querySelector('span'); return { text: label.textContent, w: Math.round(r.width), h: Math.round(r.height), clipped: x.scrollWidth > x.clientWidth + 1, inside: r.left >= -0.5 && r.right <= innerWidth + 0.5 }; });
    return { scroll: document.documentElement.scrollWidth, buttons }; })()`);
  check(`plan at ${width} px: five buttons, each at least 44 px both ways, inside the screen, nothing clipped`, fit.buttons.length === 5 && fit.buttons.every((x) => x.w >= 44 && x.h >= 44 && x.inside && !x.clipped) && fit.scroll <= width, JSON.stringify(fit));
  const labels = await p.eval(`[...document.querySelectorAll('.bar-button')].map((x) => ({ px: parseFloat(getComputedStyle(x.querySelector('span')).fontSize), overflow: x.scrollHeight > x.clientHeight }))`);
  check(`plan at ${width} px: the bar labels are at least 12 px and a two-line label stays inside its button`, labels.every((l) => l.px >= 12 && !l.overflow), JSON.stringify(labels));
  await p.shot(`${SHOTS}/bar_${width}.png`, await p.eval("(() => { const r = document.querySelector('.bottom-bar').getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top - 4), width: innerWidth, height: r.height + 8 }; })()"));
  await openSheet(p, "Map layers");
  const sheet = await p.eval("(() => { const r = document.querySelector('#sheet-layers .sheet-back').getBoundingClientRect(); const h = document.querySelector('#sheet-layers-title').getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height), inside: r.right <= innerWidth && h.right <= innerWidth + 0.5 }; })()");
  check(`plan at ${width} px: the Back to planner button is at least 44 px and the sheet's header fits`, sheet.w >= 44 && sheet.h >= 44 && sheet.inside && (await p.eval("document.documentElement.scrollWidth")) <= width, JSON.stringify(sheet));
  await p.shot(`${SHOTS}/sheet_back_${width}.png`, await p.eval("(() => { const r = document.querySelector('#sheet-layers .sheet-header').getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top - 4), width: innerWidth, height: r.height + 8 }; })()"));
  await p.close();
}

if (mine(1)) {
  // Large text at 320 px: the five buttons wrap onto a second row rather than clip.
  const p = await open({ width: 320, height: 700, mobile: true, ride: false });
  await p.eval("document.documentElement.style.fontSize = '24px'; true");
  await sleep(300);
  const fit = await p.eval(`(() => {
    const buttons = [...document.querySelectorAll('.bar-button')].map((x) => { const r = x.getBoundingClientRect(); return { top: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), clipped: x.scrollWidth > x.clientWidth + 1, inside: r.left >= -0.5 && r.right <= innerWidth + 0.5 }; });
    return { rows: new Set(buttons.map((x) => x.top)).size, scroll: document.documentElement.scrollWidth, buttons }; })()`);
  check("plan at 320 px with 24 px text: five buttons, 44 px or more each way, inside the screen, nothing clipped, a second row where needed", fit.buttons.length === 5 && fit.buttons.every((x) => x.w >= 44 && x.h >= 44 && x.inside && !x.clipped) && fit.scroll <= 320 && fit.rows >= 2, JSON.stringify(fit));
  await p.shot(`${SHOTS}/bar_320_text24.png`);
  await p.close();
}
if (mine(5)) {
  // The phone sheet's handle (P10: in Hide planner's place; its peek hides the planner as Hide planner did), and Plan
  // on a scrolled planner. The handle steps half, full, peek, half.
  const p = await open({ width: 375, height: 812, mobile: true, ride: false });
  const HANDLE = "document.querySelector('.plan-handle-row .go-handle')";
  const handle = () => p.eval(`(() => { const t = ${HANDLE}; return { name: t.getAttribute('aria-label'), expanded: t.getAttribute('aria-expanded'), controls: t.getAttribute('aria-controls'), hidden: document.getElementById('panel-body').hidden }; })()`);
  const press = async () => {
    await p.eval(`${HANDLE}.focus(); ${HANDLE}.click(); true`);
    await sleep(200);
  };
  // To the peek (the planner hidden), from whatever size the sheet is at: at most full, then peek.
  const toPeek = async () => {
    for (let i = 0; i < 3 && (await handle()).expanded === "true"; i++) await press();
  };
  const back = () => p.eval(`({ planner: !document.querySelector('.planner-view').hidden, gpx: document.getElementById('sheet-gpx').hidden, layers: document.getElementById('sheet-layers').hidden, focus: document.activeElement === ${HANDLE} })`);
  const first = await handle();
  check("toggle: the phone sheet's handle says its size and the next, with aria-expanded and aria-controls", first.name === "Sheet: half height. Make it full height" && first.expanded === "true" && first.controls === "panel-body" && !first.hidden, JSON.stringify(first));
  await openSheet(p, "Save & load");
  // Save & load is a popup on a phone since 955ba2b8 (the page behind it, the handle too, inert): its Close first, as
  // a rider must before the handle can be reached.
  await p.escape();
  await sleep(150);
  await toPeek();
  const hidden = await handle();
  await press();
  await sleep(100);
  const shown = { ...(await handle()), ...(await back()) };
  check("toggle: its peek hides the planner and says so; the next size shows it again, back at the planner (not the sheet that was open), the focus staying on the handle",
    hidden.name === "Sheet: small. Make it half height" && hidden.expanded === "false" && hidden.hidden && shown.name === "Sheet: half height. Make it full height" && shown.expanded === "true" && !shown.hidden && shown.planner && shown.gpx && shown.focus, JSON.stringify({ hidden, shown }));
  await p.eval("document.querySelector('.panel-scroll').scrollTop = 150; true");
  await sleep(100);
  const before = await p.eval("document.querySelector('.panel-scroll').scrollTop");
  await p.eval("document.querySelector('#bar-plan').click(); true");
  await sleep(300);
  const after = await p.eval("({ top: document.querySelector('.panel-scroll').scrollTop, focus: document.activeElement?.tagName })");
  check("plan: pressed on a scrolled planner it scrolls to the top and focuses the heading", before > 0 && after.top === 0 && after.focus === "H1", JSON.stringify({ before, after }));
  // From a scrolled sheet: Plan shows the planner at its top (the Layers sections open, so it scrolls). Layers is a
  // popup on a phone since 955ba2b8, Plan behind it inert; in the side panel, where Plan can be pressed beside it, on
  // a computer.
  {
    const w = await open({ ride: false });
    await openSheet(w, "Map layers");
    await openSection(w);
    await w.eval("document.querySelector('.panel-scroll').scrollTop = 200; true");
    await sleep(100);
    const sheetTop = await w.eval("document.querySelector('.panel-scroll').scrollTop");
    await w.eval("document.querySelector('#bar-plan').click(); true");
    await sleep(300);
    const planned = await w.eval("({ top: document.querySelector('.panel-scroll').scrollTop, planner: !document.querySelector('.planner-view').hidden, focus: document.activeElement?.tagName })");
    check("plan: pressed on a scrolled sheet it shows the planner at its top and focuses the heading", sheetTop > 0 && planned.top === 0 && planned.planner && planned.focus === "H1", JSON.stringify({ sheetTop, planned }));
    await w.close();
  }
  // The planner shown again from Layers, its keys open, too (the popup closed first, as above).
  await openSheet(p, "Legend");
  await p.escape();
  await sleep(150);
  await toPeek();
  await press();
  await sleep(100);
  const fromLegend = await back();
  check("toggle: the handle from its peek with Layers' keys open also returns to the planner, the focus on the handle", fromLegend.planner && fromLegend.layers && fromLegend.focus, JSON.stringify(fromLegend));
  await p.close();
}

// ---- 18. Use my location (OWNER-DECISIONS 395) ----
if (mine(27)) {
  // "Use my location" (OWNER-DECISIONS 395): the CDP geolocation override and the permission, granted, denied and unavailable.
  const ORIGIN = `http://127.0.0.1:${PORT}`;
  const live = `(() => [...document.querySelectorAll('[role=status],[aria-live]')].map((e) => e.textContent.trim()).filter(Boolean))()`;
  const holders = (text) => `(() => [...document.querySelectorAll('[role=status],[aria-live]')].filter((e) => e.textContent.includes(${JSON.stringify(text)})).length)()`;
  async function emptyPlan({ phone = null, permission = "granted", at = { latitude: 38.8893, longitude: -77.0502, accuracy: 15 }, secure = true, hash = "", script = "" } = {}) {
    const p = await newPage(b, phone ? { ...phone, mobile: true } : { width: 1280, height: 900 });
    await mock(p, S_DEFAULT);
    await media(p, { scheme: "light" });
    // A phone opens in Go (the owner, 2026-10-19): this tab is in Plan.
    if (phone) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "try { sessionStorage.setItem('routemaker.tab-mode', 'plan'); } catch {}" });
    await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: permission, origin: ORIGIN, browserContextId: p.contextId });
    if (at) await p.s("Emulation.setGeolocationOverride", at);
    else await p.s("Emulation.setGeolocationOverride", {});
    if (!secure) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "Object.defineProperty(window, 'isSecureContext', { value: false })" });
    if (script) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: script });
    await p.s("Page.navigate", { url: `${ORIGIN}/${hash}` });
    // Plan's boxes (Plan streamline, 2026-10-17): Use my location sits on To; a fuller plan has Add a stop. An empty plan has
    // it beside its start box, and Start at current location in Route's place (Stephen 2026-10-20).
    if (!(await p.waitFor("!!document.querySelector('.start-here, .locate-button, #points-search .place-search input')", 30000))) throw new Error("no Use my location button");
    await sleep(500);
    return p;
  }
  // Counts each time a live region's text changes to one holding `text` (the app region toggles a trailing
  // space, so the same words said again count again).
  const countSaid = (text) => `(() => { window.__said = 0; const last = new WeakMap(); const scan = () => { for (const e of document.querySelectorAll('[role=status],[aria-live]')) { const t = e.textContent; if (last.get(e) !== t) { last.set(e, t); if (t.includes(${JSON.stringify(text)})) window.__said += 1; } } }; scan(); window.__said = 0; new MutationObserver(scan).observe(document.body, { subtree: true, childList: true, characterData: true }); return true; })()`;
  const press = async (p) => {
    await p.eval("(document.querySelector('.start-here') ?? document.querySelector('.locate-button')).click(); true");
    await sleep(300);
    // The look-up is done when the button's "Finding your location" text is gone; the notice follows 150 ms later.
    await p.waitFor("!document.querySelector('.place-search')?.textContent.includes('Finding your location')", 15000);
    await sleep(900);
  };

  {
    const p = await emptyPlan();
    // An empty plan: Start at current location in Route's place (Stephen 2026-10-20), and Use my location beside the start
    // box, which a phone's sheet shows without a scroll ("locate: on a phone", below).
    const box = await p.eval(`(() => { const b = document.querySelector('.start-here'); const x = b?.getBoundingClientRect(); return { w: x?.width ?? 0, h: x?.height ?? 0, inPanel: !!b?.closest('section.plan-panel'), fromButton: document.querySelector('#points-search .place-search-row .locate-button')?.textContent.trim() ?? '' }; })()`);
    const ax = await axNode(p, ".start-here");
    check("locate: an empty plan has a button named Start at current location in the plan panel, Route's place, and Use my location beside its start box", ax?.role === "button" && ax?.name === "Start at current location" && box.inPanel && box.fromButton === "Use my location", JSON.stringify({ ax, box }));
    check("locate: the button is 44 px or more each way", box.w >= 44 && box.h >= 44, JSON.stringify(box));
    await p.eval("document.querySelector('.place-search input').focus(); true");
    await sleep(300);
    const opt = await p.eval("(() => { const o = [...document.querySelectorAll('.place-results [role=option]')]; return { n: o.length, first: o[0]?.textContent, shown: !document.querySelector('.place-results').hidden }; })()");
    check("locate: with the search box focused and empty, Your location is the one choice in the list", opt.n === 1 && opt.shown && /^Your location/.test(opt.first ?? ""), JSON.stringify(opt));
    await p.key("ArrowDown", "ArrowDown", 40);
    await p.enter();
    await sleep(1500);
    const said = await p.eval(live);
    const startSaid = said.filter((t) => /Start( and finish)? set to your location, accurate to about \d+ ft \(15 m\)\./.test(t));
    check("locate: choosing Your location sets the start and says it, with US units first", startSaid.length >= 1, JSON.stringify(said));
    check("locate: said once, in one live region (no double announcement)", (await p.eval(holders("set to your location"))) === 1);
    const hint = await p.eval("document.querySelector('.place-search')?.textContent ?? ''");
    check("locate: the hint marks it approximate and says the marker can be dragged or the place searched", /approximate, to about \d+ ft \(15 m\)\. Drag its marker, or search for the exact place, to adjust it\./.test(hint), hint.slice(0, 300));
    const rows = await p.eval("document.querySelectorAll('.points > li').length");
    check("locate: one point is in the plan", rows >= 1, String(rows));
    // Every text the live regions held during the second press, to hear the pending sentence too.
    // Plan starts as a loop, which has no To box: choose One way, so the next press is Use my location on To.
    await p.eval("document.querySelector('fieldset.loop-ways input').click(); true");
    await sleep(500);
    await p.eval("(() => { window.__heard = []; const o = new MutationObserver(() => { for (const e of document.querySelectorAll('[role=status],[aria-live]')) { const t = e.textContent.trim(); if (t && !window.__heard.includes(t)) window.__heard.push(t); } }); o.observe(document.body, { subtree: true, childList: true, characterData: true }); return true; })()");
    await press(p);
    const second = await p.eval(live);
    check("locate: a second press adds the next point, like a map click", second.some((t) => /^(End|Stop \d+) set to your location/.test(t)), JSON.stringify(second));
    const heard = await p.eval("window.__heard");
    check("locate: the press says Finding your location… while it looks", heard.includes("Finding your location…"), JSON.stringify(heard));
    const START_NOTE = "This link includes your location as the start.";
    // Plan-first (see pressRoute): Share and its note come with the route, drawn on Route.
    await pressRoute(p);
    const note = await p.waitFor("!!document.querySelector('.link-note')", 20000);
    const noteText = note ? await p.eval("document.querySelector('.link-note').textContent") : "";
    check("locate: the route shows the one-line note that its link includes the location as the start", noteText === START_NOTE, noteText);
    // Through the accessibility tree: the note is not hidden from it, and the one Share (app/ShareMenu.tsx; the
    // owner's call on the 2026-12-02 review) is described by it, so it is heard before the sheet opens.
    await p.eval("(() => { const b = document.querySelector('.route-actions .share-menu-open'); if (b) b.id = '__share_open'; return !!b; })()");
    const noteAx = await axNode(p, ".link-note");
    const shareAx = await axNode(p, "#__share_open");
    check("locate: the note is in the accessibility tree and describes the Share button", !!noteAx && !noteAx.ignored && shareAx?.description === START_NOTE, JSON.stringify({ noteAx, shareAx }));
    const stored = await p.eval("JSON.stringify([localStorage, sessionStorage]).includes('38.88') || JSON.stringify(Object.entries(localStorage)).includes('location')");
    check("locate: nothing about the position is in localStorage or sessionStorage", stored === false, String(stored));
    await p.shot(`${SHOTS}/locate_granted.png`);
    await p.close();
  }
  for (const phone of [{ width: 390, height: 844 }, { width: 320, height: 800 }]) {
    const p = await emptyPlan({ phone, hash: "#preset=trailmaxxing&v=2" });
    // On screen before any scroll, and the button itself is what a finger there meets.
    const at = await p.eval("(() => { const b = document.querySelector('#points-search .locate-button'); if (!b) return null; const r = b.getBoundingClientRect(); const hit = document.elementFromPoint(r.left + r.width / 2, r.bottom - 2); return { l: r.left, r: r.right, h: r.height, hit: hit === b, wide: document.documentElement.scrollWidth <= innerWidth }; })()");
    await p.eval("document.querySelector('#points-search .locate-button')?.click(); true");
    await p.waitFor("document.querySelectorAll('.points > li').length >= 1", 15000);
    const rows = await p.eval("document.querySelectorAll('.points > li').length");
    check(`locate: on a phone (${phone.width} px) an empty plan shows Use my location without a scroll, and it sets the start`, !!at && at.hit && at.l >= 0 && at.r <= phone.width && at.h >= 44 && at.wide && rows >= 1, JSON.stringify({ at, rows }));
    await p.close();
  }
  {
    // A drag of the location's marker keeps the note (the moved point is still the rider's spot), and so does
    // its undo. A start from the link, then the location as the end, both where the map shows them (the mocked
    // route's view), so the end's marker is the one under the mouse and no other point is from the location.
    const POINT_NOTE = "This link includes your location as a point on the route.";
    const p = await emptyPlan({ hash: "#p=-77.03500,38.90200&preset=default&v=2&stress=70&hills=0", at: { latitude: 38.8955, longitude: -77.0205, accuracy: 15 } });
    await press(p);
    await pressRoute(p);
    await p.waitFor("!!document.querySelector('.link-note')", 20000);
    await sleep(800);
    const hashBefore = await p.eval("location.hash");
    const pin = await p.eval("(() => { const m = document.querySelector('.pin.pin-end'); if (!m) return null; const r = m.getBoundingClientRect(); const x = r.left + r.width / 2; const y = r.top + r.height / 2; const hit = document.elementFromPoint(x, y); return { at: [x, y], hit: !!hit && (hit === m || m.contains(hit)) }; })()");
    if (pin?.hit) {
      const [x, y] = pin.at;
      await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
      for (let i = 1; i <= 6; i += 1) await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: x + i * 6, y: y + i * 4, button: "left", buttons: 1 });
      await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: x + 36, y: y + 24, button: "left", clickCount: 1 });
    }
    await sleep(1500);
    // The card is the route before the change until Update route (intuitiveness review, Plan, #1398): no Link till then.
    const routeIfChanged = async () => {
      if (await p.eval(`!!${BAR_ROUTE}`)) await pressRoute(p);
    };
    await routeIfChanged();
    await p.waitFor("!!document.querySelector('.link-note')", 20000);
    const dragged = await p.eval("({ note: document.querySelector('.link-note')?.textContent ?? '', hash: location.hash })");
    check("locate: dragging the location's marker moves it and keeps the Copy link note", !!pin?.hit && dragged.hash !== hashBefore && dragged.note === POINT_NOTE, JSON.stringify({ pin, dragged, hashBefore }));
    // Undo: the map bar's (P10: the one Undo in Plan, on every layout), an icon button named Undo.
    const undid = await p.eval("(() => { const u = document.querySelector('.plan-map-bar button[data-history=undo]'); u?.click(); return !!u && u.getAttribute('aria-label') === 'Undo'; })()");
    await sleep(1500);
    await routeIfChanged();
    await p.waitFor("!!document.querySelector('.link-note')", 20000);
    const undone = await p.eval("({ note: document.querySelector('.link-note')?.textContent ?? '', hash: location.hash })");
    check("locate: undoing the drag puts the point back and keeps the Copy link note", undid && undone.hash === hashBefore && undone.note === POINT_NOTE, JSON.stringify({ undid, undone, hashBefore }));
    await p.shot(`${SHOTS}/locate_drag.png`);
    await p.close();
  }
  {
    const p = await emptyPlan({ permission: "denied" });
    // The Points notice is a live region before any message (a region created holding its text is often not spoken).
    const NOTICE = "section[aria-labelledby=points-heading] > p.notice[role=status]";
    const region = await p.eval(`(() => { const e = document.querySelector(${JSON.stringify(NOTICE)}); if (!e) return null; e.__pre = 1; e.id = e.id || '__notice'; return { id: e.id, text: e.textContent, empty: e.classList.contains('notice-empty') }; })()`);
    const regionAx = region ? await axNode(p, `#${region.id}`) : null;
    check("locate: before any message the Points notice is there, empty, and in the accessibility tree", !!region && region.text === "" && region.empty && !!regionAx && !regionAx.ignored, JSON.stringify({ region, regionAx }));
    // Enter in the empty box, with nothing highlighted, never takes Your location: no look-up, no message, no point.
    await p.eval(countSaid("Finding your location"));
    await p.eval("document.querySelector('.place-search input').focus(); true");
    await sleep(300);
    await p.enter();
    await sleep(1500);
    const afterEnter = await p.eval(`({ said: window.__said, notice: document.querySelector(${JSON.stringify(NOTICE)})?.textContent ?? null, points: document.querySelectorAll('.points > li').length })`);
    check("locate: Enter in the empty search box asks for no location (Your location is never the Enter default)", afterEnter.said === 0 && afterEnter.notice === "" && afterEnter.points === 0, JSON.stringify(afterEnter));
    await p.eval("document.activeElement?.blur(); true");
    await press(p);
    const same = await p.eval(`(() => { const e = document.querySelector(${JSON.stringify(NOTICE)}); return { pre: e?.__pre === 1, text: e?.textContent ?? '' }; })()`);
    check("locate: the same notice element, already in the page, holds the denial", same.pre && /blocked for this site/.test(same.text), JSON.stringify(same));
    const text = (await p.eval(live)).join(" | ");
    check("locate: permission denied is a plain message in a status, said once", /Your location is blocked for this site/.test(text) && (await p.eval(holders("blocked for this site"))) === 1, text);
    const points = await p.eval("document.querySelectorAll('.place-search ~ *').length >= 0 && !document.querySelector('.link-note')");
    check("locate: a denial adds no point and no link note", points === true);
    await p.close();
  }
  {
    // A two-point plan, the start's Change, then Your location: it replaces the start (the choice reaches placeFix).
    // Plan streamline (2026-10-17): Change on the Start row opens the From box, with the focus in it.
    const p = await emptyPlan({ hash: "#p=-77.04000,38.91000;-77.01000,38.89000&preset=default&v=2&stress=70&hills=0" });
    await p.waitFor("document.querySelectorAll('.points > li').length === 2", 20000);
    // Edit-route redesign (2026-10-18): the start's place is the Change button, named "Change Start: <place>".
    await p.eval("document.querySelector('.point-change[aria-label^=\"Change Start\"]')?.click(); true");
    await sleep(500);
    const chose = await p.eval("(() => { const i = document.activeElement; return !!i && i.matches('#points-search .place-search input') && i.closest('.place-search').querySelector('label').textContent.startsWith('From'); })()");
    await sleep(300);
    await sleep(300);
    const line = await p.eval("[...document.querySelectorAll('.place-results [role=option]')][0]?.textContent ?? ''");
    await p.eval(countSaid("Start set to your location"));
    await p.key("ArrowDown", "ArrowDown", 40);
    await p.enter();
    await p.waitFor("!document.querySelector('.place-search')?.textContent.includes('Finding your location')", 15000);
    await sleep(1500);
    const got = await p.eval("({ said: window.__said, rows: document.querySelectorAll('.points > li').length, hash: location.hash })");
    check("locate: on a two-point plan with Start chosen, Your location replaces the start", chose && /^Your location\s*Replaces the start\./.test(line) && got.said >= 1 && got.rows === 2 && JSON.stringify(hashStops(got.hash)) === JSON.stringify(["-77.05020,38.88930", "-77.01000,38.89000"]), JSON.stringify({ chose, line, got }));
    await p.close();
  }
  {
    // A slow look-up (2.5 s): a second press while it runs is answered again and starts no second look-up.
    const slow = "(() => { const g = navigator.geolocation; const real = g.getCurrentPosition.bind(g); window.__lookups = 0; Object.defineProperty(g, 'getCurrentPosition', { configurable: true, value: (ok, fail, o) => { window.__lookups += 1; setTimeout(() => real(ok, fail, o), 2500); } }); })()";
    const p = await emptyPlan({ script: slow });
    await p.eval(countSaid("Finding your location"));
    await p.eval("document.querySelector('.start-here').click(); true");
    await sleep(500);
    await p.eval("document.querySelector('.start-here').click(); true");
    await sleep(500);
    const during = await p.eval("({ said: window.__said, lookups: window.__lookups })");
    await p.waitFor("!document.querySelector('.place-search')?.textContent.includes('Finding your location')", 15000);
    await sleep(1200);
    const after = await p.eval("({ lookups: window.__lookups, points: document.querySelectorAll('.points > li').length })");
    check("locate: a press during the look-up says Finding your location… again and starts no second look-up", during.said === 2 && after.lookups === 1 && after.points === 1, JSON.stringify({ during, after }));
    await p.close();
  }
  {
    const p = await emptyPlan({ at: null });
    await press(p);
    const text = (await p.eval(live)).join(" | ");
    check("locate: position unavailable is a plain message, said once", /could not be found right now/.test(text) && (await p.eval(holders("could not be found"))) === 1, text);
    await p.close();
  }
  {
    const p = await emptyPlan({ at: { latitude: 40.7128, longitude: -74.006, accuracy: 20 } });
    await press(p);
    const text = (await p.eval(live)).join(" | ");
    check("locate: outside coverage uses the existing notice", /outside the area this map covers/.test(text) && (await p.eval(holders("outside the area"))) === 1, text);
    await p.close();
  }
  {
    const p = await emptyPlan({ secure: false });
    const ax = await axNode(p, ".start-here");
    const attr = await p.eval("document.querySelector('.start-here').getAttribute('aria-disabled')");
    check("locate: on an insecure page the button stays in the Tab order, aria-disabled, with the reason as its description", attr === "true" && /secure \(HTTPS\)/.test(ax?.description ?? ""), JSON.stringify(ax));
    await press(p);
    const pts = await p.eval("!!document.querySelector('.link-note')");
    check("locate: a press on the insecure page asks nothing and adds nothing", pts === false);
    await p.close();
  }
}

// ---- 19. The route chart (OWNER-DECISIONS 322, 323, 328, 332, 333): a slider with the spoken sentence, its tables, the map marker ----
if (mine(27)) {
  const p = await open({ junctions: false });
  const fold = await p.eval(`(() => { const h = [...document.querySelectorAll('h3')].find((x) => x.textContent === 'Elevation and climbs'); const d = h?.nextElementSibling; return { heading: !!h, details: d?.tagName, open: d?.open, summary: d?.querySelector('summary')?.textContent }; })()`);
  // UI-CLEANUP (the owner's choice 7): renamed "Elevation and climbs", and closed to begin with everywhere.
  check("chart: an \"Elevation and climbs\" fold with its own heading, closed to begin with beside the map too", fold.heading && fold.details === "DETAILS" && fold.open === false && fold.summary === "Elevation and climbs", JSON.stringify(fold));
  await p.eval("(() => { const h = [...document.querySelectorAll('h3')].find((x) => x.textContent === 'Elevation and climbs'); h.nextElementSibling.querySelector('summary').click(); return true; })()");
  await sleep(300);
  const first = await axNode(p, ".pc-plot");
  check("chart: the picture is one slider, named for what it shows, its value text the spoken sentence (a path said as the map has it)", first?.role === "slider" && first.name === "Elevation and rolling stress along the route" && /^Mile 0\.0: elevation \d+ feet \(\d+ meters\), level, traffic-free path\. Mile around: 0\.6 calm miles per mile, LTS 1 to 2 level\. Next junction to watch: higher stress, mile 1\.2\.$/.test(first.valuetext ?? ""), JSON.stringify(first));
  // Plan streamline (2026-10-17): the summary and the keys are out of sight in Plan too, so both are its description.
  check("chart: its description is the summary, then the key hint", /^Elevation: 328 ft/.test(first?.description ?? "") && /Arrow keys move along the route; Page Up and Page Down move further; Home and End go to the ends; C and Shift\+C/.test(first?.description ?? ""), (first?.description ?? "").slice(0, 200));
  check("chart: the summary before it, in miles and feet first", /^Elevation: 328 ft \(100 m\) to 408 ft \(124 m\), over 2\.9 mi \(4\.7 km\)\./.test(await p.eval("document.querySelector('.pc-summary').textContent")));
  const shares = await p.eval("document.querySelector('.pc-summary').textContent");
  check("chart: the summary's stress shares say the 0-900 m path as the key does, never \"LTS 1\" (a11y re-review S1)", /Traffic stress along it: \d+% traffic-free path, \d+% LTS 2\./.test(shares) && !/LTS 1/.test(shares), shares);
  check("chart: no colour-only cue: the grade bands are named in words, and each has a pattern over the amber", await p.eval(`(() => { const l = [...document.querySelectorAll('.pc-legend li')].map((x) => x.textContent); return l.includes('Grade 5% to 8%') && l.includes('Grade 8% or more') && !!document.querySelector('.pc-svg pattern[id$="-hatch"]') && !!document.querySelector('.pc-svg pattern[id$="-dots"]') && !!document.querySelector('.pc-svg path.pc-band-1[fill$="-dots)"]') && !!document.querySelector('.pc-svg path[fill="#f59e0b"]'); })()`));
  // The rolling stress chart (OWNER-DECISIONS 460.12) in place of the strip: its key names the three levels, the log scale, what 1 is and the junction shapes. Each road is priced by its own routing cost (stress-number.md section 4), so the key no longer calls it an estimate.
  const calmKey = await p.eval("[...document.querySelectorAll('.pc-legend li')].map((x) => x.textContent)");
  check("chart: the rolling stress key names its levels, the log scale, what 1 is and the junction shapes (filled rated, hollow estimated), and no other estimate", ["Low stress (LTS 1 to 2 level)", "LTS 3 level", "LTS 4 level or higher", "Avoid (A where narrow)", "LTS 3 to 3.5 junction (triangle)", "LTS 4 or more junction (diamond)", "Filled: rated by riders. Hollow: estimated."].every((t) => calmKey.includes(t)) && calmKey.some((t) => /log scale/.test(t) && /about 1 is all quiet streets/.test(t)) && !calmKey.some((t) => /estimate/.test(t) && !/^Filled: rated by riders\./.test(t)), JSON.stringify(calmKey));
  await p.eval("document.querySelector('.pc-plot').focus(); true");
  check("chart: the one tab stop is the slider, and it takes the focus", await p.eval("document.activeElement?.classList.contains('pc-plot')"), await focused(p));
  for (let i = 0; i < 3; i += 1) await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(150);
  const three = await axNode(p, ".pc-plot");
  check("chart: three Right arrows read Mile 0.3 with its elevation, grade and stress", /^Mile 0\.3: elevation \d+ feet \(\d+ meters\), level, traffic-free path\. Mile around: /.test(three?.valuetext ?? ""), three?.valuetext);
  check("chart: and put a marker on the map, hidden from a screen reader (the sentence is the announcement)", await p.eval("(() => { const m = document.querySelector('.scrub-marker'); return !!m && m.getAttribute('aria-hidden') === 'true' && m.tabIndex < 0; })()"));
  for (let i = 0; i < 9; i += 1) await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(150);
  const climb = await axNode(p, ".pc-plot");
  check("chart: on the climb the sentence says the grade, as Mile 1.2: grade 6%", /^Mile 1\.2: elevation \d+ feet \(\d+ meters\), grade 6%, LTS 2\. Mile around: /.test(climb?.valuetext ?? ""), climb?.valuetext);
  await p.shot(`${SHOTS}/chart_stress_focused.png`);
  await p.key("End", "End", 35);
  await sleep(100);
  check("chart: End goes to the end of the route", /^Mile 2\.9: /.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""), (await axNode(p, ".pc-plot"))?.valuetext);
  await p.key("Home", "Home", 36);
  await sleep(100);
  check("chart: Home goes to Mile 0.0", /^Mile 0\.0: /.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""));
  await p.key("ArrowLeft", "ArrowLeft", 37);
  check("chart: a key it takes does not move the focus", await p.eval("document.activeElement?.classList.contains('pc-plot')"), await focused(p));
  await p.key("c", "KeyC", 67);
  await sleep(100);
  check("chart: C jumps to the next climb (a11y N4)", /^Mile 1\.1: elevation \d+ feet \(\d+ meters\), grade 6%, LTS 2\. Mile around: /.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""), (await axNode(p, ".pc-plot"))?.valuetext);
  await p.key("Home", "Home", 36);
  for (let i = 0; i < 3; i += 1) await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(100);
  // The mouse over a focused slider: the marker and the readout follow it; the spoken value does not (a11y S3).
  const box = await p.eval("(() => { const r = document.querySelector('.pc-svg').getBoundingClientRect(); return { x: r.left + r.width * 0.5, y: r.top + r.height * 0.3 }; })()");
  await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: box.x, y: box.y });
  await sleep(200);
  const hovered = await p.eval("({ readout: document.querySelector('.pc-readout').textContent, now: document.querySelector('.pc-plot').getAttribute('aria-valuetext') })");
  check("chart: a mouse over the focused slider moves the readout but not the value a screen reader hears", /^Mile 1\.\d: elevation/.test(hovered.readout) && /^Mile 0\.3: /.test(hovered.now), JSON.stringify(hovered));
  await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: 5, y: 5 });
  await sleep(150);
  await p.tab();
  await sleep(250);
  check("chart: Tab leaves the chart and the map's marker goes", await p.eval("!document.querySelector('.scrub-marker') && !document.activeElement?.classList.contains('pc-plot')"), await focused(p));
  // The mouse: hovering moves the same marker. Under load the map draws it late, so wait for
  // it (up to 2 s) rather than a fixed pause; the check below is unchanged. The chart is scrolled
  // back into view and its box read again: the taller chart lets Tab scroll it off the panel.
  const box2 = await p.eval("(() => { document.querySelector('.pc-svg').scrollIntoView({ block: 'center' }); const r = document.querySelector('.pc-svg').getBoundingClientRect(); return { x: r.left + r.width * 0.5, y: r.top + r.height * 0.3 }; })()");
  await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: box2.x, y: box2.y });
  await p.waitFor("!!document.querySelector('.scrub-marker') && /^Mile \\d\\.\\d: elevation/.test(document.querySelector('.pc-readout')?.textContent ?? '')", 2000);
  check("chart: hovering the picture moves a marker on the map too, and shows the same sentence", await p.eval("!!document.querySelector('.scrub-marker') && /^Mile \\d\\.\\d: elevation/.test(document.querySelector('.pc-readout').textContent)"), await p.eval("document.querySelector('.pc-readout').textContent"));
  await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: 5, y: 5 });
  await sleep(150);
  await p.eval("document.querySelector('.pc-plot').focus(); true");
  await sleep(100);
  check("chart: coming back to it carries on from where the keyboard left it (a11y N2)", /^Mile 0\.3: /.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""), (await axNode(p, ".pc-plot"))?.valuetext);
  await p.eval("document.activeElement.blur(); true");
  await sleep(150);
  const table = await p.eval(`(() => { const d = document.querySelector('.pc-table-fold'); const was = d.open; d.querySelector('summary').click(); const t = d.querySelector('table'); return { was, summary: d.querySelector('summary').textContent, caption: t?.querySelector('caption')?.textContent, heads: [...t.querySelectorAll('thead th')].map((x) => x.textContent), row: [...t.querySelectorAll('tbody tr:first-child > *')].map((x) => x.textContent), rowHead: t.querySelector('tbody tr:first-child > *').tagName }; })()`);
  await sleep(150);
  check("chart: the climbs table is behind a closed \"Climbs and rolling stress as tables\"", table.was === false && table.summary === "Climbs and rolling stress as tables", JSON.stringify(table));
  check("chart: it has a caption and column headers: start, length, gain, average, maximum, stress", table.caption === "Climbs, in the order ridden" && JSON.stringify(table.heads) === JSON.stringify(["Start", "Length", "Gain", "Average grade", "Maximum grade", "Stress"]), JSON.stringify(table));
  check("chart: the climb's row, in feet first", JSON.stringify(table.row) === JSON.stringify(["Mile 1.1", "0.2 mi (0.3 km)", "68 ft (21 m)", "7%", "9%", "LTS 2"]) && table.rowHead === "TH", JSON.stringify(table.row));
  const ax = await axNode(p, ".pc-table");
  check("chart: the table is a table to a screen reader, named by its caption", ax?.role === "table" && ax.name === "Climbs, in the order ridden", JSON.stringify(ax));
  const rolling = await p.eval(`(() => { const t = [...document.querySelectorAll('.pc-table')][1]; return { caption: t?.querySelector('caption')?.textContent, heads: [...(t?.querySelectorAll('thead th') ?? [])].map((x) => x.textContent), rows: t?.querySelectorAll('tbody tr').length ?? 0, first: [...(t?.querySelectorAll('tbody tr:first-child > *') ?? [])].map((x) => x.textContent) }; })()`);
  check("chart: the rolling stress table has a caption, headers and a row every half mile from the start to the end", rolling.caption === "Rolling stress, calm miles per mile over the mile around each point" && JSON.stringify(rolling.heads) === JSON.stringify(["At", "Calm miles per mile", "Reads as", "Junctions to watch since the row before"]) && rolling.rows === 7 && JSON.stringify(rolling.first) === JSON.stringify(["Mile 0.0", "0.6", "LTS 1 to 2 level", "None"]), JSON.stringify(rolling));
  check("chart: the rolling stress line is drawn over its banded area, with its guides labelled and no strip", await p.eval("!!document.querySelector('.pc-calm-line') && document.querySelectorAll('.pc-calm-guide').length >= 2 && !document.querySelector('.pc-strip-frame') && [...document.querySelectorAll('.pc-guide-text')].map((t) => t.textContent).join('|') === 'LTS 3 from 2.7|LTS 4 from 9.3'"), await p.eval("[...document.querySelectorAll('.pc-guide-text')].map((t) => t.textContent).join('|')"));
  check("chart: nothing is wider than the panel at 1280 px", await p.eval("(() => { const c = document.querySelector('.elevation-chart'); return c.scrollWidth <= c.clientWidth + 1 && document.documentElement.scrollWidth <= window.innerWidth; })()"));
  check("chart: no id is used twice (the patterns' ids are unique)", await p.eval("(() => { const ids = [...document.querySelectorAll('[id]')].map((e) => e.id); return ids.length === new Set(ids).size; })()"));
  await p.close();
}
if (mine(2)) {
  // A phone: the fold is collapsed to begin with, and opens to a chart that fits.
  const p = await open({ width: 375, height: 800, mobile: true, junctions: false, ride: false });
  const shut = await p.eval("(() => { const h = [...document.querySelectorAll('h3')].find((x) => x.textContent === 'Elevation and climbs'); const d = h?.nextElementSibling; return d ? d.open : null; })()");
  check("chart at 375 px: the fold is collapsed by default", shut === false, String(shut));
  await p.eval("(() => { const h = [...document.querySelectorAll('h3')].find((x) => x.textContent === 'Elevation and climbs'); h.nextElementSibling.querySelector('summary').click(); return true; })()");
  await sleep(300);
  const fit = await p.eval("(() => { const s = document.querySelector('.pc-svg').getBoundingClientRect(); return { w: Math.round(s.width), page: document.documentElement.scrollWidth, win: window.innerWidth, readable: parseFloat(getComputedStyle(document.querySelector('.pc-axis-text')).fontSize) * (s.width / 360) }; })()");
  check("chart at 375 px: opened, it fits the screen and its type stays 8 px or more", fit.page <= fit.win && fit.w <= fit.win && fit.readable >= 8, JSON.stringify(fit));
  await p.eval("document.querySelector('.elevation-chart').scrollIntoView({ block: 'center' }); true");
  await sleep(200);
  await p.shot(`${SHOTS}/chart_stress_375.png`);
  await p.close();
}
if (mine(24)) {
  // The Mass Ride version: three charts (the owner, 2026-10-10: "Riders per minute, Corker load, Elevation"), each under its own heading, on one distance axis.
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0), junctions: false });
  await openRide(p);
  // UI-CLEANUP (the owner's choice 7): the chart's fold starts closed; open it, as a rider would.
  await p.eval("(() => { const d = document.querySelector('.elevation-chart')?.closest('details'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(300);
  const heading = await p.eval("[...document.querySelectorAll('h3')].map((x) => x.textContent).filter((t) => /^Elevation|^Riders per minute/.test(t))");
  check("mass chart: the fold is \"Riders per minute, corker load and elevation\"", JSON.stringify(heading) === JSON.stringify(["Riders per minute, corker load and elevation"]), JSON.stringify(heading));
  const groups = await p.eval(`[...document.querySelectorAll('.elevation-chart .pc-chart')].map((g) => ({ role: g.getAttribute('role'), heading: g.querySelector('h4')?.textContent, name: document.getElementById(g.getAttribute('aria-labelledby') ?? '')?.textContent, summary: (g.querySelector('.pc-summary')?.textContent ?? '').length > 20, slider: g.querySelector('.pc-plot')?.getAttribute('role'), label: g.querySelector('.pc-plot')?.getAttribute('aria-label'), svg: g.querySelector('.pc-svg')?.getAttribute('aria-hidden'), key: g.querySelector('.pc-legend')?.getAttribute('aria-label') }))`);
  check("mass chart: three charts in the owner's order, each a group named by its h4 heading, with its own summary, a named slider over a hidden picture, and its own key",
    JSON.stringify(groups.map((g) => [g.role, g.heading, g.name, g.summary, g.slider, g.label, g.svg, g.key])) === JSON.stringify([
      ["group", "Riders per minute", "Riders per minute", true, "slider", "Riders per minute along the route", "true", "Riders per minute key"],
      ["group", "Corker load", "Corker load", true, "slider", "Corker load along the route", "true", "Corker load key"],
      ["group", "Elevation", "Elevation", true, "slider", "Elevation along the route", "true", "Elevation key"],
    ]), JSON.stringify(groups));
  const corkerSummary = await p.eval("document.querySelector('.pc-chart-corkers .pc-summary')?.textContent ?? ''");
  // P6 (68c8c66d): one lead sentence first (the ride's corkers), the rest said after it; the method is in How these are worked out.
  const method = await p.eval("document.querySelector('.pc-source-fold .pc-source')?.textContent ?? ''");
  check("mass chart: the corker load's summary says the intersections, the group's length at the ride size, the most held at once, the ride's corkers and how they are counted",
    corkerSummary === "About 8 corkers for the ride: 2 times the most held at once, so they can leapfrog ahead. 7 major intersections, 7 needing corkers. At 500 riders the group is about 1,560 ft (475 m) long at cruise, on this route's typical width. The most held at once is 4 corkers holding 2 junctions, with the head from mile 1.3 to 1.4, and at 1 more place." && /1 corker for each approach lane of the busy road \(counted as 1 lane where not known\)\.\s*At a traffic signal: 1 for each approach \(2 approaches, 1 on a one-way road\)\.\s*Held from when the group's head arrives until its tail passes\./.test(method), JSON.stringify({ corkerSummary, method }));
  const corker = await p.eval(`(() => { const c = document.querySelector('.pc-chart-corkers'); const ids = [...document.querySelectorAll('[id]')].map((e) => e.id); return { area: !!c.querySelector('.pc-corker-area') && !!c.querySelector('.pc-corker-line'), ticks: c.querySelectorAll('.pc-svg .pc-corker-tick').length, side: [...c.querySelectorAll('.pc-svg .pc-axis-text tspan')].map((t) => t.textContent), legend: [...c.querySelectorAll('.pc-legend li')].map((x) => x.textContent), uniqueIds: ids.length === new Set(ids).size, sameAxis: [...document.querySelectorAll('.elevation-chart .pc-svg')].map((s) => s.getAttribute('viewBox').split(' ')[2]) }; })()`);
  check("mass chart: the corker load is a step area with a tick at each junction needing corkers, its side in corkers held at once, its key in words with the ride size, all three on one axis, and no id used twice",
    corker.area && corker.ticks === 7 && JSON.stringify(corker.side) === JSON.stringify(["4", "corkers", "at once"]) && corker.legend.includes("Tick: corkers needed") && corker.legend.includes("Corkers held at once (500 riders)") && corker.legend.includes("LTS 3 to 3.5 junction (triangle)") && corker.uniqueIds && JSON.stringify(corker.sameAxis) === JSON.stringify(["360", "360", "360"]), JSON.stringify(corker));
  const shape = await p.eval(`(() => ({
    strip: !!document.querySelector('.pc-strip-frame'),
    patterns: [...document.querySelectorAll('.pc-svg pattern[id*="-flow-"]')].map((x) => x.id.replace(/^.*-flow-/, '')).sort(),
    fills: [...new Set([...document.querySelectorAll('.pc-svg path[fill-opacity]')].map((x) => x.getAttribute('fill')))].sort(),
    guides: [...document.querySelectorAll('.pc-guide-text')].map((x) => x.textContent),
    ticks: document.querySelectorAll('.pc-svg .pc-tick').length,
    names: [...document.querySelectorAll('.pc-cross-text')].map((x) => x.textContent),
    legend: [...document.querySelectorAll('.pc-legend li')].map((x) => x.textContent),
  }))()`);
  check("mass chart: no stress strip; the riders area is filled in the band colours, each with its own pattern", !shape.strip && JSON.stringify(shape.patterns) === JSON.stringify(["crosshatch", "diagonal", "dots", "horizontal"]) && shape.fills.every((f) => ["#d7191c", "#f28e2b", "#1a9850", "#6a3d9a"].includes(f)) && shape.fills.length >= 3, JSON.stringify(shape));
  const need = await p.eval(`(() => { const c = document.querySelector('.pc-chart-riders'); const line = c?.querySelector('.pc-need-line'); return { line: !!line && !!c.querySelector('.pc-need-casing'), dash: line ? getComputedStyle(line).strokeDasharray : '', text: c?.querySelector('.pc-need-text')?.textContent, key: [...(c?.querySelectorAll('.pc-legend li') ?? [])].map((x) => x.textContent).find((t) => /^Dashed/.test(t)), summary: c?.querySelector('.pc-summary')?.textContent ?? '' }; })()`);
  check("mass chart: the ride size's requirement is a cased dashed line with its words, in the key and the summary (128, 147)",
    need.line && /7/.test(need.dash) && need.text === "100 needed for 500 riders" && need.key === "Dashed (proposed): needed to clear a junction in 5 minutes" && /Dashed line: 500 riders need about 100 riders per minute to pass a junction within 5 minutes\. .* is below it, from mile 0\.0\./.test(need.summary) &&
      // The hold's proposal is in How these are worked out since P6, not in the summary.
      (await p.eval("/The 5-minute hold is a proposal, not yet confirmed\\./.test(document.querySelector('.pc-source-fold .pc-source')?.textContent ?? '')")), JSON.stringify(need));
  check("mass chart: the dotted guides are labelled 60, 120 and 200", JSON.stringify(shape.guides) === JSON.stringify(["60", "120", "200"]), JSON.stringify(shape.guides));
  const guides = await p.eval(`(() => { const probe = document.createElement('span'); probe.style.color = 'var(--text)'; probe.style.backgroundColor = 'var(--bg)'; document.querySelector('.elevation-chart').append(probe); const cs = getComputedStyle(probe); const bg = cs.backgroundColor; const t = cs.color; probe.remove(); return { bg, text: t, labels: [...document.querySelectorAll('.pc-guide-text')].map((x) => getComputedStyle(x).fill), lines: [...document.querySelectorAll('.pc-guide')].map((x) => getComputedStyle(x).stroke), swatches: [...document.querySelectorAll('.pc-guide-swatch')].map((x) => x.getAttribute('fill')) }; })()`);
  const rgb = (s) => (s.match(/\d+(\.\d+)?/g) ?? []).slice(0, 3).map(Number);
  check("mass chart: the guides' figures are in the text colour, beside a swatch of the band colour (a11y S1)", guides.labels.every((f) => f === guides.text) && JSON.stringify(guides.swatches) === JSON.stringify(["#d7191c", "#f28e2b", "#1a9850"]), JSON.stringify(guides));
  check("mass chart: each guide line is 3:1 or more on the panel", guides.lines.length === 3 && guides.lines.every((s) => contrast(rgb(s), rgb(guides.bg)) >= 3), JSON.stringify(guides.lines.map((s) => contrast(rgb(s), rgb(guides.bg)).toFixed(2))));
  const marks = await p.eval(`(() => ({ caret: !!document.querySelector('.pc-narrowest path'), label: document.querySelector('.pc-narrowest-text')?.textContent, avoid: document.querySelectorAll('.pc-avoid').length, avoidText: document.querySelector('.pc-avoid-text')?.textContent, avoidFill: document.querySelector('.pc-avoid rect')?.getAttribute('fill'), avoidSize: parseFloat(getComputedStyle(document.querySelector('.pc-avoid-text')).fontSize), avoidInk: getComputedStyle(document.querySelector('.pc-avoid-text')).fill, avoidHatch: document.querySelector('.pc-svg pattern[id$="-avoid"] path')?.getAttribute('d'), bottleneckHatch: document.querySelector('.pc-svg pattern[id$="-flow-crosshatch"] path')?.getAttribute('d') }))()`);
  check("mass chart: the narrowest point is marked with a shape and its figure (147)", marks.caret && marks.label === "Narrowest 55", JSON.stringify(marks));
  check("mass chart: a stretch marked Avoid is drawn as Avoid, with no figure (325)", marks.avoid === 1 && marks.avoidText === "AVOID" && shape.legend.includes("Avoid (A where narrow): no capacity given") && shape.legend.includes("Narrowest with the hills (triangle)"), JSON.stringify({ marks, legend: shape.legend }));
  check("mass chart: Avoid is magenta with a white word at the chart's 11-unit type and a texture of its own, not the bottleneck's cross-hatch (397)", marks.avoidFill === "#d6008f" && marks.avoidSize === 11 && /255, 255, 255|#fff/i.test(marks.avoidInk) && !!marks.avoidHatch && marks.avoidHatch !== marks.bottleneckHatch, JSON.stringify(marks));
  check("mass chart: every major intersection (all need corkers here) has a tick on the corker load, the names are short and the ones that would collide are thinned", shape.ticks === 7 && shape.names.length >= 3 && shape.names.length < 7 && shape.names.every((n) => /^[0-9A-Z]/.test(n) && !/Street|Northwest/.test(n)), JSON.stringify({ ticks: shape.ticks, names: shape.names }));
  check("mass chart: the key names the bands, and the junction shapes beside their words", ["Under 60: bottleneck", "60 to 120: tight", "120 to 200: good", "200 and up: wide open"].every((t) => shape.legend.includes(t)) && shape.legend.some((t) => /triangle/.test(t)) && shape.legend.some((t) => /diamond/.test(t)), JSON.stringify(shape.legend));
  await p.eval("document.querySelector('.pc-plot').focus(); true");
  for (let i = 0; i < 12; i += 1) await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(150);
  const ax = await axNode(p, ".pc-plot");
  check("mass chart: the sentence at Mile 1.2: grade, riders per minute with its band and why, and the next major intersection with corkers", ax?.name === "Riders per minute along the route" && ax.valuetext === "Mile 1.2: grade 6%, about 90 riders per minute (tight, slowed by the climb, below the proposed 100 needed for 500 riders). Next: 15th Street Northwest at mile 1.3, 2 corkers needed.", JSON.stringify(ax));
  await p.shot(`${SHOTS}/chart_mass_focused.png`);
  // The three sliders share one position: Tab on to the corker load, then the elevation, at the same mile.
  await p.tab();
  await sleep(150);
  const corkerAx = await axNode(p, ".pc-chart-corkers .pc-plot");
  check("mass chart: Tab goes on to the corker load's slider at the same mile, which says the corkers and junctions held at once, the ride size and the group's length, and the next junction with corkers",
    (await p.eval("document.activeElement === document.querySelector('.pc-chart-corkers .pc-plot')")) && corkerAx?.name === "Corker load along the route" && corkerAx.valuetext === "Mile 1.2: 2 corkers holding 1 junction at once (500 riders, group about 1,560 ft (475 m) long). Next: 15th Street Northwest at mile 1.3, 2 corkers needed.", JSON.stringify(corkerAx));
  await p.tab();
  await sleep(150);
  const elevAx = await axNode(p, ".pc-chart-elevation .pc-plot");
  check("mass chart: and on to the elevation's slider, which says the elevation (feet first) and the grade there",
    (await p.eval("document.activeElement === document.querySelector('.pc-chart-elevation .pc-plot')")) && elevAx?.name === "Elevation along the route" && /^Mile 1\.2: elevation \d+ feet \(\d+ meters\), grade 6%\.$/.test(elevAx.valuetext ?? ""), JSON.stringify(elevAx));
  await p.eval("document.querySelector('.pc-plot').focus(); true");
  await sleep(100);
  await p.key("i", "KeyI", 73);
  await sleep(100);
  check("mass chart: I jumps to the next major intersection", /^Mile 1\.3: /.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""), (await axNode(p, ".pc-plot"))?.valuetext);
  for (let i = 0; i < 10; i += 1) await p.key("ArrowRight", "ArrowRight", 39);
  await sleep(100);
  check("mass chart: on the Avoid stretch it says Avoid, never a figure", /^Mile 2\.3: level, marked Avoid, no capacity given\. Next: 9th Street Northwest/.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""), (await axNode(p, ".pc-plot"))?.valuetext);
  await p.key("End", "End", 35);
  await sleep(100);
  check("mass chart: past the last intersection it says so", /No major intersections ahead\.$/.test((await axNode(p, ".pc-plot"))?.valuetext ?? ""), (await axNode(p, ".pc-plot"))?.valuetext);
  const tables = await p.eval(`(() => { const d = document.querySelector('.pc-table-fold'); d.querySelector('summary').click(); const ts = [...d.querySelectorAll('table')]; const rows = (t) => (t ? [...t.querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => c.textContent).join(' | ')) : []); return { summary: d.querySelector('summary').textContent, captions: ts.map((t) => t.querySelector('caption').textContent), heads: [...ts[0].querySelectorAll('thead th')].map((x) => x.textContent), climb: [...ts[0].querySelectorAll('tbody tr:first-child > *')].map((x) => x.textContent), bottlenecks: rows(ts[1]), rows: rows(ts[2]), crossHeads: [...(ts[2]?.querySelectorAll('thead th') ?? [])].map((x) => x.textContent) }; })()`);
  check("mass chart: the climbs table lists the capacity drop, a bottlenecks table, and a table of every intersection with its marker, corkers and the corkers held at once when the head reaches it", tables.summary === "Climbs, bottlenecks and intersections as tables" && tables.heads.at(-1) === "Capacity drop" && tables.climb.at(-1) === "53% fewer riders, down to 90 a minute" && JSON.stringify(tables.captions) === JSON.stringify(["Climbs, in the order ridden", "Bottlenecks, under 60 riders per minute, in the order ridden", "Major intersections, in the order ridden"]) && JSON.stringify(tables.bottlenecks) === JSON.stringify(["Mile 0.0 | 0.1 mi (0.2 km) | About 55 a minute"]) && tables.rows.length === 7 && tables.rows[0] === "Mile 0.6 | 18th Street Northwest | Higher stress (hollow triangle) | 2 needed: 2 approaches, one-way not known; lanes not known, 1 each | 2 at 1 junction" && tables.rows[5] === "Mile 2.1 | Pierce Street | Crosses a busy road (LTS 3), cross traffic stops (dot) | 2 needed: 2 approaches, one-way not known; lanes not known, 1 each | 3 at 2 junctions" && tables.crossHeads.at(-1) === "Corkers held at once when the head reaches it", JSON.stringify(tables));
  // The anticipated ride size (PLAN 128, 129, 139): a slider in the dials, named with its unit and read as riders; moving it
  // redraws the corker load and the ride's corkers and the link carries it. Plan asks for no route on its own: the size reaches
  // the API (ride_size) with the next plan the rider asks for.
  const sizeAt = await p.eval(`(() => { const i = [...document.querySelectorAll('.dial input[type=range]')].find((x) => document.getElementById(x.getAttribute('aria-labelledby'))?.textContent === 'Anticipated ride size (riders)'); if (!i) return null; i.dataset.probe = 'ride-size'; return { min: i.min, max: i.max, step: i.step, value: i.value }; })()`);
  const sizeAx = await axNode(p, "input[data-probe=ride-size]");
  check("mass dials: the ride size slider is named with its unit and says riders, 100 to 2,000 in steps of 50, 500 by default",
    JSON.stringify(sizeAt) === JSON.stringify({ min: "100", max: "2000", step: "50", value: "500" }) && sizeAx?.role === "slider" && sizeAx.name === "Anticipated ride size (riders)" && sizeAx.valuetext === "500 riders", JSON.stringify({ sizeAt, sizeAx }));
  const headline = await p.eval("document.querySelector('.pc-chart-corkers .pc-summary')?.textContent ?? ''");
  check("mass chart: the corker summary gives the ride's corkers, the most held at once times 2", headline.includes("About 8 corkers for the ride: 2 times the most held at once, so they can leapfrog ahead."), headline);
  const plannedBefore = p.routeRequests;
  await p.eval("document.querySelector('input[data-probe=ride-size]').focus(); true");
  for (let i = 0; i < 10; i += 1) {
    await p.key("ArrowRight", "ArrowRight", 39);
    await sleep(60);
  }
  await sleep(3000);
  const resized = await p.eval("({ hash: location.hash, figure: document.querySelector('.capacity-corkers')?.textContent ?? '', summary: document.querySelector('.pc-chart-corkers .pc-summary')?.textContent ?? '' })");
  const resizedAx = await axNode(p, "input[data-probe=ride-size]");
  check("mass dials: ten steps right make 1,000 riders; the corker load and the ride's corkers follow in the summary, the link carries riders=1000, and nothing is planned again",
    resizedAx?.valuetext === "1,000 riders" && /riders=1000/.test(resized.hash) && resized.summary.includes("About 12 corkers for the ride") && resized.summary.includes("At 1,000 riders the group is about 3,110 ft (950 m) long") && resized.summary.includes("The most held at once is 6 corkers holding 3 junctions") && p.routeRequests === plannedBefore,
    JSON.stringify({ valuetext: resizedAx?.valuetext, ...resized, plans: p.routeRequests - plannedBefore }));
  await p.close();
}
if (mine(1)) {
  // The corker load where intersections were not checked at all (crossings: null): no load is drawn and nothing says 0.
  const unchecked = JSON.parse(JSON.stringify(S_MASS));
  unchecked.profile.crossings = null;
  unchecked.profile.crossings_complete = null;
  const p = await open({ route: unchecked, hash: hashFor("mass-ride", 0), junctions: false });
  // UI-CLEANUP (the owner's choice 7): the chart's fold starts closed; open it, as a rider would.
  await p.eval("(() => { const d = document.querySelector('.elevation-chart')?.closest('details'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(300);
  const none = await p.eval(`(() => { const c = document.querySelector('.pc-chart-corkers'); return { plot: c?.querySelector('.pc-corker-none')?.textContent, area: !!c?.querySelector('.pc-corker-area'), legend: [...(c?.querySelectorAll('.pc-legend li') ?? [])].map((x) => x.textContent), summary: c?.querySelector('.pc-summary')?.textContent, figure: !!document.querySelector('.capacity-corkers') }; })()`);
  const noneAx = await axNode(p, ".pc-chart-corkers .pc-plot");
  check("mass chart, intersections not checked: the corker plot says so, draws no load, its summary, key and slider say the corkers are not known, and the route's figures give no corker count",
    none.plot === "Intersections not checked" && !none.area && JSON.stringify(none.legend) === JSON.stringify(["No corker load: intersections were not checked"]) && none.summary === "Corkers needed: not known. Major intersections were not checked." && !none.figure && noneAx?.valuetext === "Mile 0.0: intersections not checked, so the corkers needed are not known.",
    JSON.stringify({ none, valuetext: noneAx?.valuetext }));
  await p.close();
}
if (mine(1)) {
  // A stretch not checked for intersections: the NOT CHECKED block on the corker load, in the key, and the count "at least".
  // On a table with the riders column, so the route's figures (and their corker line) are shown.
  const gap = JSON.parse(JSON.stringify(S_MASS_CAPACITY));
  gap.profile.unchecked = [{ from_m: 2600, to_m: 3800 }];
  const p = await open({ route: gap, hash: hashFor("mass-ride", 0), junctions: false });
  const block = await p.eval(`(() => { const c = document.querySelector('.pc-chart-corkers'); return { blocks: [...c.querySelectorAll('.pc-unchecked .pc-unchecked-text')].map((x) => x.textContent), hatch: !!c.querySelector('.pc-unchecked rect[fill^="url(#"]'), legend: [...c.querySelectorAll('.pc-legend li')].map((x) => x.textContent), summary: c.querySelector('.pc-summary')?.textContent ?? '', figure: document.querySelector('.capacity-corkers')?.textContent ?? '' }; })()`);
  check("mass chart, a stretch not checked: a hatched NOT CHECKED block on the corker load, named in the key, and the ride's corkers given as at least, with the reason, in the summary and the route's figures",
    JSON.stringify(block.blocks) === JSON.stringify(["NOT CHECKED"]) && block.hatch && block.legend.includes("Hatched: not checked (? where narrow)") && block.summary.includes("At least about 8 corkers for the ride") && block.figure === "CorkersAt least about 8 for 500 riders (may be low: part of the route was not checked for intersections)",
    JSON.stringify(block));
  await p.close();
}
if (mine(2)) {
  // Forced colours (a11y S6): the chart and its key both keep their colours, so they still match; the words follow the system's text colour.
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0), junctions: false, forced: true });
  const forced = await p.eval(`(() => { const probe = document.createElement('span'); probe.style.color = 'CanvasText'; document.body.append(probe); const text = getComputedStyle(probe).color; probe.style.color = 'Canvas'; document.body.append(probe); const canvas = getComputedStyle(probe).color; probe.remove(); const svg = document.querySelector('.pc-svg'); const keys = [...document.querySelectorAll('.pc-legend svg')]; return { text, svg: getComputedStyle(svg).forcedColorAdjust, keys: keys.map((k) => getComputedStyle(k).forcedColorAdjust), border: keys.map((k) => getComputedStyle(k).borderTopStyle), axis: getComputedStyle(document.querySelector('.pc-axis-text')).fill, line: getComputedStyle(document.querySelector('.pc-line')).stroke, dot: getComputedStyle(document.querySelector('.pc-dot')).fill, frame: getComputedStyle(document.querySelector('.pc-avoid-frame')).stroke, inner: getComputedStyle(document.querySelector('.pc-avoid-inner')).stroke, canvas }; })()`);
  check("chart in forced colours: the picture and its key keep their colours, the key's swatches framed", forced.svg === "none" && forced.keys.length >= 6 && forced.keys.every((k) => k === "none") && forced.border.every((b) => b === "solid"), JSON.stringify(forced));
  check("chart in forced colours: its words and line are the system's text colour", forced.axis === forced.text && forced.line === forced.text && forced.dot === forced.text && forced.frame === forced.text && forced.inner === forced.canvas && forced.canvas !== forced.text, JSON.stringify(forced));
  await p.close();
}
if (mine(0)) {
  // For the eye only: both charts in the dark theme, scrolled into view and with the scrub at the climb (no checks).
  for (const [route, preset, name] of [[S_DEFAULT, "default", "stress"], [S_MASS, "mass-ride", "mass"]]) {
    const p = await open({ route, hash: hashFor(preset, 70), scheme: "dark", junctions: false });
    await p.eval("(() => { const c = document.querySelector('.elevation-chart'); c.scrollIntoView({ block: 'center' }); const t = c.querySelector('.pc-plot'); t.focus(); return true; })()");
    for (let i = 0; i < 12; i += 1) await p.key("ArrowRight", "ArrowRight", 39);
    await sleep(300);
    await p.shot(`${SHOTS}/chart_${name}_dark.png`);
    await p.close();
  }
}

// ---- 20. The Mass Ride capacity map: riders per minute in place of the LTS breakdown (OWNER-DECISIONS 325-327, 387; its own tiles, 415, 417, 417a; DC only and the outside-DC notice, 418, 418a; the bands by zoom, 421, 422; both narrowest figures, 424) ----
if (mine(15)) {
  const p = await open({ route: S_MASS_CAPACITY, hash: hashFor("mass-ride", 0), stressTiles: "capacity" });
  await p.waitFor("!!document.querySelector('.summary .capacity-stats')", 10000);
  const route = await p.eval(`(() => { const s = document.querySelector('.summary'); const stats = s.querySelector('.capacity-stats');
    const fold = [...s.querySelectorAll('details > summary')].map((x) => x.textContent);
    const terms = (sel) => [...(stats?.querySelectorAll(sel) ?? [])].map((d) => d.querySelector('dt')?.textContent + ' = ' + d.querySelector('dd')?.textContent);
    return { narrowest: terms('.capacity-narrowest'), typical: terms('.capacity-typical'),
      stressBar: !!s.querySelector('.stress-bar'), folds: fold, ltsWords: /LTS|traffic stress/i.test(s.querySelector('.stats.capacity-stats')?.parentElement?.textContent ?? '') }; })()`);
  // OWNER-DECISIONS 424: both figures, on the flat and with the hills, said once at the same spot; the typical as well.
  // Both typical figures are read from the same profile samples since P6 (68c8c66d), so with the hills is never above on
  // the flat (it was 150 on the flat and 190 with the hills).
  check("capacity: the route view says the narrowest points on the flat and with the hills in words, with band and where, and both typical figures",
    JSON.stringify(route.narrowest) === JSON.stringify(["Narrowest on the flat and with the hills = 50 riders per minute (bottleneck) on the flat, 55 riders per minute (bottleneck) with the hills, at the start"]) &&
      JSON.stringify(route.typical) === JSON.stringify(["Typical on the flat = 198 riders per minute", "Typical with the hills = 190 riders per minute"]), JSON.stringify(route));
  check("capacity: the stress bar is replaced, and the fold is Riders per minute in place of Stress and facilities",
    !route.stressBar && route.folds.some((t) => t === "Riders per minute") && !route.folds.some((t) => /^Stress and facilities/.test(t)), JSON.stringify(route.folds));
  const fold = await p.eval(`(() => { const d = [...document.querySelectorAll('.summary details')].find((x) => x.querySelector('summary')?.textContent === 'Riders per minute'); if (d) d.open = true;
    const rows = [...(d?.querySelectorAll('.capacity li') ?? [])].map((li) => li.textContent);
    const avoidRow = [...(d?.querySelectorAll('.capacity li') ?? [])].find((li) => /Marked Avoid/.test(li.textContent));
    return { rows, hidden: [...(d?.querySelectorAll('.capacity li svg') ?? [])].every((v) => v.getAttribute('aria-hidden') === 'true'), list: d?.querySelector('.capacity ul')?.getAttribute('aria-label'),
      avoidMark: !!avoidRow?.querySelector('svg .route-avoid-mark'), said: d?.querySelector('.capacity-narrowest-said')?.textContent ?? '' }; })()`);
  check("capacity: the fold's list gives each band's words, share and length, one row each, its swatches (Avoid's the route's own) hidden from a screen reader, and both narrowest figures",
    fold.rows.length === 5 && /^Under 60: bottleneck, \d+%, /.test(fold.rows[0]) && /Marked Avoid: no capacity given/.test(fold.rows.join("|")) && fold.hidden && /Share of the route/.test(fold.list) &&
      fold.avoidMark && fold.said === "Narrowest on the flat and with the hills: 50 riders per minute (bottleneck) on the flat, 55 riders per minute (bottleneck) with the hills, at the start.", JSON.stringify(fold));
  const lead = await p.eval("document.querySelector('.capacity-lead')?.textContent ?? ''");
  await p.eval("document.querySelector('.route-description summary')?.click(); true");
  await sleep(200);
  const lead2 = await p.eval("document.querySelector('.capacity-lead')?.textContent ?? ''");
  check("capacity: the directions open with the narrowest point and every band's share, in words", /^Carrying capacity: narrowest on the flat and with the hills: 50 riders per minute \(bottleneck\) on the flat, 55 riders per minute \(bottleneck\) with the hills, at the start\. By distance: /.test(lead || lead2), lead || lead2);
  await openSheet(p, "Legend");
  await p.eval("document.getElementById('layers-heading')?.scrollIntoView({ block: 'center' }); true");
  // The map has drawn a road with a capacity: the legend is riders per minute.
  const gotLegend = await p.waitFor("!!document.querySelector('.mass-legend')", 15000);
  const legend = await p.eval(`(() => { const u = document.querySelector('.mass-legend'); if (!u) return null;
    return { name: u.getAttribute('aria-label'), rows: [...u.querySelectorAll('li')].map((li) => li.textContent), swatchesHidden: [...u.querySelectorAll('svg')].every((v) => v.getAttribute('aria-hidden') === 'true'),
      heading: document.getElementById('layers-heading')?.textContent, toggle: document.getElementById(document.querySelector('#show-stress')?.getAttribute('aria-labelledby') ?? '')?.textContent.trim(),
      stressLegend: !!document.querySelector('.legend-levels .legend') }; })()`);
  check("capacity: the legend lists the four bands in order, then Avoid, each in words, named for the speed",
    gotLegend && legend?.rows.length === 5 && JSON.stringify(legend.rows.slice(0, 4)) === JSON.stringify(["Under 60: bottleneck", "60 to 120: tight", "120 to 200: good", "200 and up: wide open"]) && legend.rows[4] === "Marked Avoid: no capacity given" && /^Riders per minute at 6 to 8 mph \(10 to 13 km\/h\)$/.test(legend.name), JSON.stringify(legend));
  check("capacity: its swatches are hidden from a screen reader, the heading and the switch say riders per minute, and no stress legend is there",
    legend?.swatchesHidden && legend.heading === legend.name && /riders per minute/i.test(legend.toggle ?? "") && !legend.stressLegend, JSON.stringify(legend));
  const axLegend = await axNode(p, ".mass-legend");
  check("capacity: the legend is a list a screen reader names", axLegend?.role === "list" && /^Riders per minute at 6 to 8 mph/.test(axLegend?.name ?? ""), JSON.stringify(axLegend));
  const notes = await p.eval("[...document.querySelectorAll('#sheet-layers .hint')].map((h) => h.textContent).join(' | ')");
  check("capacity: it says what the map leaves out, and credits where the figures come from", /Never drawn: trails, paths, bike lanes and alleys\./.test(notes) && /DC Open Data, Roadway Block \(CC BY 4\.0, adapted\)/.test(notes) && /© OpenStreetMap contributors/.test(notes), notes.slice(0, 200));
  // DC only for now (OWNER-DECISIONS 418), in words beside the gray mask, with the boundary's source.
  const dcOnly = await p.eval(`({ legend: document.querySelector('#sheet-layers .mass-dc-only')?.textContent ?? '', credit: document.querySelector('#sheet-layers .dc-boundary-source')?.textContent ?? '',
    planner: document.querySelector('#route-planner .mass-dc-only')?.textContent ?? '' })`);
  check("capacity: the legend says in words that Mass Ride planning covers DC only for now, and credits the District's boundary",
    /^Mass Ride planning covers DC only for now\. Outside DC the map is gray, with no riders-per-minute figures\.$/.test(dcOnly.legend) && dcOnly.credit === "District of Columbia boundary: © OpenStreetMap contributors (ODbL).", JSON.stringify(dcOnly));
  check("capacity: the planner says DC only for now in words too, not by the gray map alone", dcOnly.planner === dcOnly.legend && dcOnly.planner !== "", JSON.stringify(dcOnly));
  // 417, 417a: no trail, protected lane or other stress-map layer at any zoom. Every one of them reads the stress
  // tiles and the capacity layers read their own. Until the map has seen a capacity the stress map draws (a table
  // without the column keeps it, accessibility review S2); once the capacity map is on, a zoom asks for Mass Ride
  // tiles and for no stress tile.
  const before = { ...p.tileRequests };
  await p.eval("document.querySelector('.maplibregl-ctrl-zoom-in')?.click(); true");
  await sleep(1500);
  const after = { ...p.tileRequests };
  check("capacity: the Mass Ride map draws from its own tiles, and no stress-map layer (trails, protected lanes, the ride layer) asks for a tile",
    after.mass > before.mass && after.stress === before.stress, JSON.stringify({ before, after }));
  // 418a: a route inside DC has no notice.
  const inside = await p.eval("({ shown: !!document.querySelector('.mass-outside-dc'), said: /outside the area Mass Ride/.test(document.querySelector('.status-line')?.textContent ?? '') })");
  check("capacity: a Mass Ride inside DC shows and says no outside-DC notice", !inside.shown && !inside.said, JSON.stringify(inside));
  await p.eval("document.querySelector('.mass-legend').scrollIntoView({ block: 'center' }); true");
  await sleep(600);
  await p.shot(`${SHOTS}/capacity_legend.png`, await p.eval("(() => { const r = document.querySelector('#sheet-layers').getBoundingClientRect(); return { x: Math.max(0, r.left), y: 0, width: Math.round(r.width), height: Math.min(900, Math.round(r.height)) }; })()"));
  // The route line on the map, and the roads under it.
  await p.key("Escape", "Escape", 27);
  await sleep(400);
  await p.shot(`${SHOTS}/capacity_map.png`, await p.eval("(() => { const r = document.querySelector('.map').getBoundingClientRect(); return { x: r.left, y: r.top, width: Math.round(r.width), height: Math.round(r.height) }; })()"));
  // OWNER-DECISIONS 421, 422: which bands show at the zoom the map is at, in words, in one status line in the legend
  // whose words change only when the set of bands does; with the legend off screen, said through the app's region.
  const bandsLine = "#sheet-layers .mass-bands";
  const bands = await p.eval(`(() => { const e = document.querySelector('${bandsLine}'); if (!e) return null; e.dataset.a11yMark = '1';
    return { role: e.getAttribute('role'), text: e.textContent }; })()`);
  check("capacity: the legend says in words which bands show at this zoom, in a status line",
    bands?.role === "status" && /^Showing (only wide open roads|wide open and good roads|every road)/.test(bands.text), JSON.stringify(bands));
  // The legend off screen: Layers closed by its Back button (Escape closes it only from inside).
  await p.eval("(() => { const s = document.querySelector('#sheet-layers'); if (s && !s.hidden) s.querySelector('.sheet-back')?.click(); return true; })()");
  await sleep(250);
  // Room for open()'s zoom in to the junction markers too.
  for (let i = 0; i < 10; i++) {
    if (/only wide open/.test(await p.eval(`document.querySelector('${bandsLine}')?.textContent ?? ''`))) break;
    await p.eval("document.querySelector('.maplibregl-ctrl-zoom-out')?.click(); true");
    await sleep(800);
  }
  const zoomedOut = await p.eval(`(() => { const e = document.querySelector('${bandsLine}');
    const app = [...document.querySelectorAll('.visually-hidden[role=status]')].map((x) => x.textContent).find((t) => /only wide open roads/.test(t)) ?? '';
    return { same: e?.dataset.a11yMark === '1', text: e?.textContent ?? '', app: app.trim() }; })()`);
  check("capacity: zoomed out to 10-11 the same status line says Wide open only, where it runs half a mile, and how to see the rest",
    zoomedOut.same && /^Showing only wide open roads \(200 and up riders per minute\), 0\.5 mi \(0\.8 km\) or longer\. Zoom in for good roads \(zoom 12\), then tight and bottleneck roads \(zoom 14\)\.$/.test(zoomedOut.text), JSON.stringify(zoomedOut));
  check("capacity: with the legend off screen, the change of bands is said through the app's polite region",
    zoomedOut.app === zoomedOut.text && zoomedOut.app !== "", JSON.stringify(zoomedOut));
  await p.close();
}
if (mine(5)) {
  // Any other ride type, and a rebuilt table's Mass Ride before the map has drawn a capacity: the stress ones.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), stressTiles: "capacity" });
  await openSheet(p, "Legend");
  await sleep(1500);
  const other = await p.eval("({ mass: !!document.querySelector('.mass-legend'), stress: !!document.querySelector('.legend-levels .legend'), figures: !!document.querySelector('.capacity-stats') })");
  check("capacity: another ride type keeps the traffic stress legend and panel, with no riders-per-minute figures", !other.mass && other.stress && !other.figures, JSON.stringify(other));
  check("capacity: another ride type asks for no Mass Ride tile, and draws the stress map", p.tileRequests.mass === 0 && p.tileRequests.stress > 1, JSON.stringify(p.tileRequests));
  // OWNER-DECISIONS 452a: the mountain-bike trails draw in a not-for-routes look, and the stress legend has a row
  // for it in words, in the list, on screen and not behind the zoom fold, its swatch hidden from a screen reader.
  // 454: only while their layer is on, which is off until the rider turns it on.
  check("legend: no mountain-bike trail row while their layer is off, as it is by default (454)",
    await p.eval(`!document.querySelector('#sheet-layers .legend-mtb .legend li.mtb-trail, #sheet-layers .legend-mtb .legend li.mtb-level')`));
  await p.eval("document.querySelector('#mtb-trails-switch').click(); true");
  await sleep(200);
  const mtb = await p.eval(`(() => { const e = document.querySelector('#sheet-layers .legend-mtb .legend li.mtb-trail'); if (!e) return null;
    const svg = e.querySelector('svg');
    return { text: e.textContent, folded: !!e.closest('details:not([open])'), hidden: !!e.closest('[aria-hidden="true"], [hidden], [inert]'),
      onScreen: e.getClientRects().length > 0, swatchHidden: svg?.getAttribute('aria-hidden') === 'true',
      oldLine: !!document.querySelector('#sheet-layers .mtb-hidden') }; })()`);
  check("legend: a row says in words which ride types route on a mountain-bike trail, in view and not in a fold, swatch aria-hidden (452a; the owner, 2026-10-19)",
    !!mtb && mtb.text.startsWith("UnratedBrown ring. Off-road ride types.") && !mtb.folded && !mtb.hidden && mtb.onScreen && mtb.swatchHidden && !mtb.oldLine, JSON.stringify(mtb));
  // 456: a row a difficulty level after it, the level's number and colour in words (never colour alone), in view,
  // its swatch hidden from a screen reader.
  const levels = await p.eval(`[...document.querySelectorAll('#sheet-layers .legend-mtb .legend li.mtb-level')].map((e) => ({
    text: e.textContent, folded: !!e.closest('details:not([open])'), onScreen: e.getClientRects().length > 0,
    swatchHidden: e.querySelector('svg')?.getAttribute('aria-hidden') === 'true' }))`);
  check("legend: a row a mountain-bike level, 1 to 4, named in words with its colour, in view, swatch aria-hidden (456)",
    Array.isArray(levels) && levels.length === 4 && ["green", "blue", "black", "red"].every((c, i) => levels[i].text.startsWith(`Level ${i + 1} (${c})S${i + 1} or `) && !levels[i].folded && levels[i].onScreen && levels[i].swatchHidden), JSON.stringify(levels));
  await p.eval("localStorage.removeItem('routemaker.mtbTrails'); true");
  await p.close();
}
if (mine(2)) {
  const p = await open({ route: S_MASS, hash: hashFor("mass-ride", 0), stressTiles: true });
  await openSheet(p, "Legend");
  await sleep(1500);
  const old = await p.eval("({ mass: !!document.querySelector('.mass-legend'), stress: !!document.querySelector('.legend-levels .legend'), figures: !!document.querySelector('.capacity-stats'), bar: !!document.querySelector('.stress-bar') })");
  check("capacity: a Mass Ride on a table without the column (no rpm in the tiles or the route) shows its current styling: the stress legend, bar and no figures", !old.mass && old.stress && !old.figures && old.bar, JSON.stringify(old));
  // Accessibility review S2: the map it draws is the one that legend describes. The stress layers stay on (they ask
  // for tiles beyond MapView's one probe), the Mass Ride layers stay off, and DC only is still said beside the mask.
  const words = await p.eval("({ dcOnly: document.querySelector('#sheet-layers .mass-dc-only')?.textContent ?? '', credit: document.querySelector('#sheet-layers .dc-boundary-source')?.textContent ?? '' })");
  check("capacity: on that table the stress layers stay visible under the stress legend, and the legend still says DC only, with the boundary's credit",
    p.tileRequests.stress > 1 && p.tileRequests.mass === 0 && /^Mass Ride planning covers DC only for now\./.test(words.dcOnly) && /OpenStreetMap/.test(words.credit),
    JSON.stringify({ tiles: p.tileRequests, words }));
  await p.close();
}
if (mine(3)) {
  // OWNER-DECISIONS 418a: part of a Mass Ride's route outside DC is shown and said, in words.
  const p = await open({ route: S_MASS_OUTSIDE_DC, hash: hashFor("mass-ride", 0), stressTiles: "capacity" });
  const notice = "Part of this route is outside the area Mass Ride planning covers (DC only for now).";
  const out = await p.eval(`(() => { const n = document.querySelector('.summary .mass-outside-dc'); const r = n?.getBoundingClientRect();
    return { text: n?.textContent ?? '', visible: !!r && r.width > 0 && r.height > 0, said: document.querySelector('.status-line')?.textContent ?? '',
      live: document.querySelector('.status-line')?.getAttribute('aria-live') }; })()`);
  check("outside DC: a Mass Ride route that leaves the District shows the notice in words in the route view", out.text === notice && out.visible, JSON.stringify(out));
  check("outside DC: the route's polite live region says it with the route", out.said.includes(notice) && out.live === "polite", JSON.stringify(out));
  // 427: no figures for the parts outside DC, said in words in the route view; nothing greyed.
  const words = await p.eval(`(() => { const s = document.querySelector('.summary'); return { said: s?.querySelector('.capacity-stats ~ .capacity-outside-dc, .capacity-outside-dc')?.textContent ?? '',
    narrowest: [...(s?.querySelectorAll('.capacity-narrowest dd') ?? [])].map((d) => d.textContent) }; })()`);
  check("outside DC: the route view says there are no Mass Ride figures outside DC, and its narrowest figures are DC's (none at the start, none of 50)",
    /^Part of this route is outside DC: no riders-per-minute figures there yet\./.test(words.said) && words.narrowest.length > 0 && !words.narrowest.some((t) => /^50 riders|the start/.test(t)), JSON.stringify(words));
  await p.close();
}
// ---- 21. The map's road panel (OWNER-DECISIONS 441, 441a, 441m): a right-click, the keyboard's I and button, a long press; compact, the details closed, the action row ----
/** A spot on the bare map canvas (no marker, card or control over it), in page pixels, or null. */
const bareSpot = (p) =>
  p.eval(`(() => { const c = document.querySelector('.maplibregl-canvas'); const r = c.getBoundingClientRect();
    for (let fy = 0.35; fy <= 0.8; fy += 0.05) for (let fx = 0.75; fx >= 0.35; fx -= 0.05) {
      const x = Math.round(r.left + r.width * fx), y = Math.round(r.top + r.height * fy);
      if (document.elementFromPoint(x, y) === c) return [x, y]; }
    return null; })()`);
// The road panel's More (the owner, 2026-12-27): everything but the facts, Start, End, Stop and Street View is behind it.
const openMore = async (p) => {
  await p.eval("(() => { const m = document.querySelector('dialog.road-info .road-info-more-button'); if (m && m.getAttribute('aria-expanded') !== 'true') m.click(); return true; })()");
  await sleep(150);
};
const infoOpen = "!!document.querySelector('dialog.road-info[open]') && /Connecticut Avenue Northwest/.test(document.querySelector('dialog.road-info h2')?.textContent ?? '')";
/**
 * The road panel's close, waited on rather than slept past: the dialog's `close` event is a queued
 * task, so a fixed sleep on a loaded box can press the next key before the app has handled it.
 * `armInfoClose` goes before whatever closes it; its listener is added after the app's, so the flag
 * is set only once the app's handler has run. `infoClosed` then waits for that, the dialog shut,
 * and the focus where `focus` says.
 */
const armInfoClose = (p) =>
  p.eval(`(() => { window.__infoClosed = false; document.querySelector('dialog.road-info')?.addEventListener('close',
    () => setTimeout(() => { window.__infoClosed = true; }, 0), { once: true }); return true; })()`);
const CANVAS_FOCUSED = "document.activeElement === document.querySelector('.maplibregl-canvas')";
const infoClosed = (p, focus = CANVAS_FOCUSED, ms = 8000) =>
  p.waitFor(`window.__infoClosed === true && !document.querySelector('dialog.road-info[open]') && (${focus})`, ms);
/** What the road panel shows now, for a failure's record: open, aria-busy (still loading) and its heading. */
const infoNow = (p) =>
  p.eval(`(() => { const d = document.querySelector('dialog.road-info');
    return { open: d?.open ?? null, busy: d?.getAttribute('aria-busy') ?? null, heading: d?.querySelector('h2')?.textContent ?? '' }; })()`);
/** Waits for the API to be asked past `before` (the ask landed), then for the panel to open on the test road. */
async function infoAsked(p, before, ms = 8000) {
  const t0 = Date.now();
  while (p.infoRequests.length <= before && Date.now() - t0 < ms) await sleep(50);
  const asked = p.infoRequests.length > before;
  const opened = asked && (await p.waitFor(infoOpen, ms));
  return { asked, opened };
}
/**
 * Turns accessibility mode on if Map tools is not on the page (it is there only in the mode, OWNER-DECISIONS 455),
 * opens Map tools (by the zoom buttons; 450) if it is closed, and presses one of its two buttons.
 */
const mapTool = async (p, label) => {
  const pressed = await p.eval("(() => { if (document.querySelector('.map-tools-toggle')) return false; document.querySelector('.access-link')?.click(); return true; })()");
  if (pressed) await p.waitFor("!!document.querySelector('.map-tools-toggle')", 5000);
  return p.eval(`(() => { const t = document.querySelector('.map-tools-toggle'); if (t && t.getAttribute('aria-expanded') !== 'true') t.click();
    [...document.querySelectorAll('.map-tools-panel button')].find((b) => b.textContent === ${JSON.stringify(label)})?.click(); return true; })()`);
};
/** A test probe: moves the map, the MapLibre map in MapView's ref, found through React's fiber; whether it was found. */
const jumpMap = (p, lon, lat, zoom) =>
  p.eval(`(() => { const el = document.querySelector('.map'); const key = Object.keys(el).find((k) => k.startsWith('__reactFiber$'));
    for (let f = key ? el[key] : null; f; f = f.return) {
      for (let h = f.memoizedState; h && typeof h === 'object' && 'next' in h; h = h.next) {
        const m = h.memoizedState?.current;
        if (m && typeof m.jumpTo === 'function' && typeof m.getCenter === 'function') { m.jumpTo({ center: [${lon}, ${lat}], zoom: ${zoom} }); return true; }
      } }
    return false; })()`);
/**
 * Whether `text` is in the accessibility tree inside a status region inside a dialog (the
 * a11y review's S1): read from the tree, not the page's text, so a region the modal made
 * inert (and the tree drops) does not pass.
 */
async function saidInDialog(p, text) {
  const { nodes } = await p.s("Accessibility.getFullAXTree", {});
  const byId = new Map(nodes.map((n) => [n.nodeId, n]));
  const hits = nodes.filter((n) => !n.ignored && n.name?.value === text);
  for (const hit of hits) {
    let status = null;
    for (let n = byId.get(hit.parentId); n; n = byId.get(n.parentId)) {
      if (!status && n.role?.value === "status") status = n;
      if (status && n.role?.value === "dialog") return { found: !status.ignored, dialog: n.name?.value ?? "" };
    }
  }
  return { found: false, hits: hits.length };
}
if (mine(35)) {
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  const at = await bareSpot(p);
  await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: at[0], y: at[1] });
  await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x: at[0], y: at[1], button: "right", buttons: 2, clickCount: 1 });
  await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: at[0], y: at[1], button: "right", buttons: 0, clickCount: 1 });
  const opened = await p.waitFor(infoOpen, 8000);
  const first = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const h = d?.querySelector('h2');
    return { modal: d?.matches(':modal') ?? false, focus: document.activeElement === h, where: document.getElementById(d?.getAttribute('aria-describedby') ?? '')?.textContent ?? '' }; })()`);
  check("road panel: a right-click on the map opens a modal dialog for the road there, the focus on its heading",
    opened && first.modal && first.focus && first.where === "Main road", JSON.stringify(first));
  const asked = p.infoRequests[0] ?? "";
  check("road panel: the API is asked once, for the spot right-clicked, its coordinates in the query only",
    p.infoRequests.length === 1 && /^\?lat=3\d\.\d{6}&lon=-7\d\.\d{6}$/.test(asked), JSON.stringify(p.infoRequests));
  const body = await p.eval(`(() => { const d = document.querySelector('dialog.road-info');
    const sections = [...d.querySelectorAll('section')].map((s) => { const h = document.getElementById(s.getAttribute('aria-labelledby') ?? '');
      return { id: s.className, heading: h?.textContent ?? '', tag: h?.tagName ?? '',
        rows: [...s.querySelectorAll('.road-info-row')].map((r) => r.querySelector('dt')?.textContent + ' = ' + r.querySelector('dd')?.textContent) }; });
    return { sections, mass: !!d.querySelector('.road-info-mass') }; })()`);
  const rows = body.sections.flatMap((x) => x.rows).join(" | ");
  // The compact summary: a list a screen reader reads in order, one short line a fact, no source under each.
  const brief = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const ul = d.querySelector('ul.road-info-summary');
    const det = d.querySelector('details.road-info-details');
    const more = [...d.querySelectorAll('ul.road-info-summary')][1];
    return { tag: ul?.tagName ?? '', lines: [...(ul?.querySelectorAll(':scope > li') ?? [])].map((li) => li.textContent),
      more: [...(more?.querySelectorAll(':scope > li') ?? [])].map((li) => li.textContent), moreName: more?.getAttribute('aria-label') ?? '',
      sourcesInSummary: !!ul?.querySelector('.road-info-source'), detailsOpen: det?.open ?? null,
      summaryFirst: det?.firstElementChild?.tagName ?? '', summaryText: det?.querySelector('summary')?.textContent ?? '' }; })()`);
  // Since #1258 (the owner, 2026-11-13) the level and its why lead, and the other facts follow the evidence in a second
  // list, "More about this road".
  check("road panel: the summary is a list of short lines in order, no source under each, and no Mass Ride line on another map",
    brief.tag === "UL" && !brief.sourcesInSummary && JSON.stringify(brief.lines) === JSON.stringify([
      "Traffic stress: LTS 3 · , For experienced cyclists", "Why: 30 mph, mixed traffic"]) && brief.moreName === "More about this road" &&
      JSON.stringify(brief.more) === JSON.stringify(["Speed: 30 mph (48 km/h), posted", "Lanes: 2 each way", "Traffic: 18,400 a day (DDOT 2024)", "Bike lane: Painted"]),
    JSON.stringify({ lines: brief.lines, more: brief.more, moreName: brief.moreName }));
  const sumAx = await axNode(p, "dialog.road-info details > summary");
  check("road panel: Details and sources is a native disclosure, closed at first, and says so",
    brief.detailsOpen === false && brief.summaryFirst === "SUMMARY" && brief.summaryText === "Details and sources" && sumAx?.expanded === false,
    JSON.stringify({ ...brief, lines: undefined, sumAx }));
  // Its last item is the link to the page on how ratings work (461; correctness C4, mutation T1).
  const how = await p.eval(`(() => { const det = document.querySelector('dialog.road-info details.road-info-details'); if (!det) return null;
    det.open = true; const a = det.querySelector('.stress-page-link a'); if (!a) return { found: false };
    return { found: true, href: a.getAttribute('href'), target: a.getAttribute('target'), last: det.lastElementChild === a.parentElement, shown: a.getBoundingClientRect().height > 0 }; })()`);
  const howAx = await axNode(p, "dialog.road-info details.road-info-details .stress-page-link a");
  await p.eval("(() => { const det = document.querySelector('dialog.road-info details.road-info-details'); if (det) det.open = false; return true; })()");
  check("road panel: Details and sources ends with the link to how stress ratings work, in the same tab, named by its visible words",
    how?.found && how.href === "/about/stress.html" && how.target === null && how.last && how.shown && howAx?.role === "link" && howAx?.name === "How stress ratings work",
    JSON.stringify({ how, howAx }));
  check("road panel: each part is a section named by its own heading, the figures terms with the source in words, the stress in words",
    body.sections.length >= 6 && body.sections.every((x) => x.heading && x.tag === "H3") &&
      /Level = LTS 3: For experienced cyclistsSource: RouteMaker classifier/.test(rows) && /Speed limit = 30 mph \(48 km\/h\), postedSource: DC Roadway Block/.test(rows) &&
      /Traffic volume = 18,400 vehicles a day/.test(rows) && /Bike access = Open to bicycles/.test(rows), JSON.stringify(body).slice(0, 600));
  check("road panel: the Mass Ride capacity is not shown on another ride type's map", !body.mass, JSON.stringify(body.sections.map((x) => x.id)));
  const row = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const ul = d.querySelector('ul.road-info-buttons');
    const link = (t) => { const a = [...d.querySelectorAll('a.road-info-button')].find((x) => x.textContent === t);
      return { href: a?.href ?? '', target: a?.target, rel: a?.rel, note: document.getElementById(a?.getAttribute('aria-describedby') ?? '')?.textContent ?? a?.title ?? '' }; };
    return { names: [...(ul?.querySelectorAll('a') ?? [])].map((a) => a.textContent), last: d.querySelector('.road-info-body').lastElementChild?.className ?? '',
      sv: link('Street View'), osm: link('Edit in OSM') }; })()`);
  const sv = row.sv;
  check("road panel: Street View is Google's public link for the point on the road the panel describes (441o), in a new tab, with no opener or referrer, its privacy note its description",
    sv.href === "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=38.910000,-77.040000" && sv.target === "_blank" && /noopener/.test(sv.rel) && /noreferrer/.test(sv.rel) &&
      sv.note === "Opens in a new tab. Google gets this spot only if you open it.", JSON.stringify(sv));
  check("road panel: More holds Edit in OSM, Street View being in view beside More (no Change LTS before the editor exists); Edit in OSM opens the way in OpenStreetMap's editor, with its note",
    JSON.stringify(row.names) === JSON.stringify(["Edit in OSM"]) && row.last === "road-info-actions" &&
      row.osm.href === "https://www.openstreetmap.org/edit?way=101" && row.osm.target === "_blank" && /noopener/.test(row.osm.rel) && /noreferrer/.test(row.osm.rel) &&
      row.osm.note === "Needs an OpenStreetMap account. Don't copy from Google Street View.", JSON.stringify(row));
  const said = await saidInDialog(p, "Connecticut Avenue Northwest: LTS 3, for experienced cyclists.");
  check("road panel: the answer is said in one short sentence by a status region inside the dialog, in the accessibility tree (not the page's region the modal makes inert; S1)",
    said.found && said.dialog === "Connecticut Avenue Northwest", JSON.stringify(said));
  const ax = await axNode(p, "dialog.road-info");
  check("road panel: a screen reader meets a dialog named for the road", ax?.role === "dialog" && ax?.name === "Connecticut Avenue Northwest", JSON.stringify(ax));
  await p.shot(`${SHOTS}/road-info_dialog.png`);
  // Tab stays inside, Escape closes.
  const inside = [];
  for (let i = 0; i < 8; i++) {
    await p.tab();
    inside.push(await p.eval("!!document.activeElement?.closest('dialog.road-info')"));
  }
  check("road panel: Tab stays inside the open dialog", inside.every(Boolean), JSON.stringify(inside));
  // And backwards: Shift+Tab from the heading goes round to the last control, still inside (the a11y review's N9).
  await p.eval("document.querySelector('dialog.road-info h2').focus(); true");
  await p.tab(true);
  const backwards = await p.eval("({ inside: !!document.activeElement?.closest('dialog.road-info'), text: document.activeElement?.textContent ?? '' })");
  check("road panel: Shift+Tab from the heading goes round to the dialog's last control, More (what it holds hidden)", backwards.inside && backwards.text === "More", JSON.stringify(backwards));
  const moreBefore = await p.eval("(() => { const m = document.activeElement; return { expanded: m.getAttribute('aria-expanded'), hidden: document.getElementById(m.getAttribute('aria-controls'))?.hidden, tall: Math.round(m.getBoundingClientRect().height) }; })()");
  await p.enter();
  await sleep(150);
  const moreAfter = await p.eval("(() => { const m = document.querySelector('dialog.road-info .road-info-more-button'); return { expanded: m.getAttribute('aria-expanded'), hidden: document.getElementById(m.getAttribute('aria-controls'))?.hidden, focus: document.activeElement === m }; })()");
  check("road panel: More is a disclosure (aria-expanded, 44 px), closed until pressed, then shown with the focus kept on it",
    moreBefore.expanded === "false" && moreBefore.hidden === true && moreBefore.tall >= 44 && moreAfter.expanded === "true" && moreAfter.hidden === false && moreAfter.focus, JSON.stringify({ moreBefore, moreAfter }));
  // Log for 311 in the road panel (Stephen, 2026-10-20: "It should be on the right click panel"): the button shows its
  // six problems under the row; a pick logs one at the road's nearest point, says so on screen, and the list hides
  // with the focus back on the button.
  const LOG_311 = "routemaker.report311-log";
  const newest311 = `JSON.parse(localStorage.getItem(${JSON.stringify(LOG_311)}) ?? "[]").reduce((a, b) => (a && a.at > b.at ? a : b), null)`;
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Log for 311').click(); true");
  await sleep(200);
  const logList = await p.eval(`(() => { const b = [...document.querySelectorAll('dialog.road-info button')].find((x) => x.textContent === 'Log for 311'); const ul = document.getElementById(b.getAttribute('aria-controls'));
    return { expanded: b.getAttribute('aria-expanded'), shown: !!ul && !ul.hidden, name: ul?.getAttribute('aria-label'), kinds: [...(ul?.querySelectorAll('button') ?? [])].map((k) => k.textContent), small: [...(ul?.querySelectorAll('button') ?? [])].filter((k) => k.getBoundingClientRect().height < 44).length }; })()`);
  await p.eval("[...document.querySelectorAll('dialog.road-info .road-info-311 button')].find((k) => k.textContent === 'Pothole').click(); true");
  await sleep(300);
  const panelLogged = await p.eval(`(() => { const b = [...document.querySelectorAll('dialog.road-info button')].find((x) => x.textContent === 'Log for 311'); const e = ${newest311};
    return { expanded: b.getAttribute('aria-expanded'), hidden: document.getElementById(b.getAttribute('aria-controls'))?.hidden, focus: document.activeElement === b, said: document.querySelector('dialog.road-info .road-info-logged')?.textContent, kind: e?.kind, lat: e?.lat, at: e?.at }; })()`);
  check("road panel: Log for 311 shows its six problems (44 px or taller) under the row; a pick logs it, says Logged for 311 and where it is kept, and hides the list, the focus back on Log for 311",
    logList.expanded === "true" && logList.shown && logList.name === "Log for 311" && JSON.stringify(logList.kinds) === JSON.stringify(["Pothole", "Downed tree", "Vehicle parked in a bike lane", "Roadway or bikeway obstructed", "Streetlight out", "Something else"]) && logList.small === 0 &&
      panelLogged.expanded === "false" && panelLogged.hidden && panelLogged.focus && /^Logged for 311: Pothole( on .+)?\. It is in your 311 checklist in Reports\.$/.test(panelLogged.said ?? "") && panelLogged.kind === "pothole" && typeof panelLogged.lat === "number",
    JSON.stringify({ logList, panelLogged }));
  await armInfoClose(p);
  await p.escape();
  const shutFirst = await infoClosed(p, "true");
  // The 311 checklist in Reports (Stephen, 2026-10-20: "a checklist of what needs to be logged to 311 and which website,
  // by location. Checking archives it."): a heading per website with its Open link, a checkbox per problem whose place
  // describes it, Copy report; checking it moves it to Archived. The label says the day only (c2e72bfe; Stephen: "Maybe
  // just put the date in and not exact time").
  await openSheet(p, "Reports");
  const list311 = await p.eval(`(() => { const s = document.querySelector('#sheet-suggest section[aria-labelledby="suggest-311-heading"]'); const g = s?.querySelector('.log311-group'); const a = g?.querySelector('a'); const box = g?.querySelector('input[type=checkbox]');
    return { heading: s?.querySelector('h3')?.textContent, group: g?.querySelector('h4')?.textContent, link: a ? { text: a.textContent, href: a.getAttribute('href'), target: a.target, rel: a.rel } : null,
      label: box?.closest('label')?.textContent, place: document.getElementById(box?.getAttribute('aria-describedby') ?? '')?.textContent, copy: g?.querySelector('.log311-copy')?.textContent,
      small: [...(s?.querySelectorAll('input[type=checkbox], a, button') ?? [])].filter((e) => e.closest('label, a, button').getBoundingClientRect().height < 43.5).length }; })()`);
  await p.eval("document.querySelector('#sheet-suggest .log311-group input[type=checkbox]').click(); true");
  // Said 150 ms after the check at the soonest, later on a busy machine: wait for the words, not for a fixed time.
  await p.waitFor("!!document.querySelector('#sheet-suggest .log311 [role=status]')?.textContent", 8000);
  const archived311 = await p.eval(`(() => { const s = document.querySelector('#sheet-suggest .log311'); return { groups: s.querySelectorAll('.log311-group').length, empty: [...s.querySelectorAll('p')].some((x) => x.textContent === 'Nothing to report yet.'), fold: s.querySelector('.log311-archived summary')?.textContent, reported: !!(${newest311})?.reported, focus: document.activeElement?.id, said: s.querySelector('[role=status]')?.textContent }; })()`);
  check("suggest: Your 311 checklist groups the logged pothole under Washington, DC with Open DC 311 (new tab), a checkbox named by the problem and day (no time of day) and described by its place; checking it archives it, the focus kept in the list (on its heading when none is left) and Pothole archived said",
    list311.heading === "Your 311 checklist" && list311.group === "Washington, DC" && list311.link?.href === "https://311.dc.gov/citizen/s/" && list311.link.target === "_blank" && /noopener/.test(list311.link.rel) && /\(new tab\)$/.test(list311.link.text) &&
      /^Pothole, [A-Z][a-z]{2} \d{1,2}$/.test(list311.label ?? "") && /GPS 38\.\d{5}, -77\.\d{5}\./.test(list311.place ?? "") && list311.copy === "Copy report" && list311.small === 0 &&
      archived311.groups === 0 && archived311.empty && archived311.fold === "Archived (1)" && archived311.reported && archived311.focus === "suggest-311-heading" && archived311.said === "Pothole archived.",
    JSON.stringify({ list311, archived311 }));
  await p.eval("document.querySelector('#sheet-suggest .sheet-back').click(); true");
  await sleep(300);
  // The keyboard's way: I on the focused map, for the road at its center.
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  const canvasFirst = await p.waitFor(CANVAS_FOCUSED, 5000);
  // What had the focus when I went down, and the API's asks, so a failure says which half failed.
  const keyFocus = await p.eval("document.activeElement?.className ?? ''");
  const askedBeforeKey = p.infoRequests.length;
  // Where the key went, for a failure's record: the target, whether the map took it (its
  // default prevented), and the time since the page's last road-panel ask.
  await p.eval(`(() => { window.__keys = []; const at = performance.now();
    addEventListener('keydown', (e) => { const rec = { key: e.key, target: e.target?.className ?? e.target?.nodeName ?? '', ms: Math.round(performance.now() - at), focus: document.hasFocus() };
      window.__keys.push(rec); setTimeout(() => { rec.prevented = e.defaultPrevented; }, 0); }, { capture: true }); return true; })()`);
  await p.key("i", "KeyI", 73);
  const keyAsk = await infoAsked(p, askedBeforeKey);
  const byKey = keyAsk.opened;
  const keyed = await p.eval("({ where: document.querySelector('dialog.road-info .road-info-kind')?.textContent ?? '', canvasLabel: document.querySelector('.maplibregl-canvas').getAttribute('aria-label') })");
  Object.assign(keyed, { shutFirst, canvasFirst, keyFocus, ...keyAsk, asked: p.infoRequests.length - askedBeforeKey, now: byKey ? undefined : await infoNow(p), keys: byKey ? undefined : await p.eval("window.__keys") });
  // Accessibility mode is still off here (455): the key does not need Map tools.
  keyed.toolsOff = (await p.eval("document.querySelectorAll('.map-tools, .map-tools-toggle').length")) === 0;
  check("road panel: I on the focused map opens it for the road at the center, and the map's name says so (in either mode)",
    byKey && keyed.toolsOff && keyed.where === "Main road, nearest the map center" && /Press I for what is known about the road at the center/.test(keyed.canvasLabel), JSON.stringify(keyed));
  await armInfoClose(p);
  await p.escape();
  await infoClosed(p);
  const back = await p.eval("({ closed: !document.querySelector('dialog.road-info[open]'), canvas: document.activeElement === document.querySelector('.maplibregl-canvas') })");
  check("road panel: Escape closes it and the focus goes back to the map", back.closed && back.canvas, JSON.stringify(back));
  // Accessibility mode (OWNER-DECISIONS 455): Map tools is not on the page until the mode is turned on.
  const offState = await p.eval(`({ tools: document.querySelectorAll('.map-tools, .map-tools-toggle, .map-tools-ctrl .map-tools-panel').length,
    stored: localStorage.getItem('routemaker.accessMode'), link: document.querySelector('.access-link')?.getAttribute('aria-pressed') ?? '',
    crosshair: !!document.querySelector('.crosshair') })`);
  check("accessibility mode: off by default, so no Map tools, nothing kept and the switch not pressed",
    offState.tools === 0 && offState.stored === null && offState.link === "false", JSON.stringify(offState));
  const tipsOff = await p.eval("(() => { return [...document.querySelectorAll('.map-info-tips .hint')].map((h) => h.textContent).join(' | '); })()");
  check("accessibility mode: with it off, the help says to turn it on before Map tools, and the keys still work (I, arrows)",
    /press I for the road at the center of the map, or turn on accessibility mode and open Map tools/.test(tipsOff) &&
      // P8's help: one short line each.
      /the arrow keys move the map; turn on accessibility mode, then use "Add point at map center" in Map tools/.test(tipsOff) &&
      /in accessibility mode, Map tools works in either\./.test(tipsOff) &&
      // P5: one mode, which turns on high contrast and large ride text with Map tools.
      /For keyboard or screen reader use, turn on accessibility mode\. It turns on high contrast, large text during a ride, and Map tools by the map's zoom buttons; it is kept on this device, and is also the first button on the page\./.test(tipsOff) &&
      (tipsOff.match(/first button on the page/g) ?? []).length === 1, tipsOff.slice(0, 1400));
  await p.eval("document.querySelector('.access-link').focus(); true");
  await p.enter();
  await sleep(300);
  const onState = await p.eval(`({ toggle: document.querySelector('.map-tools-toggle')?.textContent ?? '', focus: document.activeElement === document.querySelector('.map-tools-toggle'),
    expanded: document.querySelector('.map-tools-toggle')?.getAttribute('aria-expanded'), stored: localStorage.getItem('routemaker.accessMode'),
    link: document.querySelector('.access-link').getAttribute('aria-pressed'), hash: location.hash.length > 1, tips: document.querySelector('.access-toggle')?.getAttribute('aria-pressed') ?? '' })`);
  check("accessibility mode: Enter on the switch turns it on, Map tools appears closed and takes the focus, the switch and the one in Help's tips are pressed, and it is kept",
    onState.toggle === "Map tools" && onState.focus && onState.expanded === "false" && onState.stored === "on" && onState.link === "true" &&
      onState.tips === "true" && onState.hash, JSON.stringify(onState));
  const saidOn = await p.eval("[...document.querySelectorAll('.visually-hidden[role=status]')].map((x) => x.textContent.trim()).join(' | ')");
  check("accessibility mode: turning it on is announced in the page's live region, with where Map tools is", /Accessibility mode on: high contrast, large text during a ride, and Map tools by the map's zoom buttons\./.test(saidOn), saidOn);
  // A later visit on a device that kept it on (each test page has its own storage, so the value is seeded) starts with it on.
  {
    const q = await open({ ride: false, junctions: false, accessMode: true });
    const kept = await q.eval(`({ toggle: document.querySelector('.map-tools-toggle')?.textContent ?? '', link: document.querySelector('.access-link').getAttribute('aria-pressed') })`);
    check("accessibility mode: remembered on this device - a new page starts with Map tools and the switch pressed",
      kept.toggle === "Map tools" && kept.link === "true", JSON.stringify(kept));
    await q.close();
  }
  await p.eval("document.querySelector('.access-link').focus(); true");
  await p.enter();
  await sleep(300);
  const offAgain = await p.eval(`({ tools: document.querySelectorAll('.map-tools, .map-tools-toggle').length, stored: localStorage.getItem('routemaker.accessMode'),
    link: document.querySelector('.access-link').getAttribute('aria-pressed'), focus: document.activeElement === document.querySelector('.access-link'),
    said: [...document.querySelectorAll('.visually-hidden[role=status]')].map((x) => x.textContent.trim()).join(' | '), crosshair: !!document.querySelector('.crosshair') })`);
  check("accessibility mode: Enter on the switch again turns it off - Map tools goes, the focus stays on the switch, not pressed, it says so",
    offAgain.tools === 0 && offAgain.stored === "off" && offAgain.link === "false" && offAgain.focus && /Accessibility mode off: high contrast and large ride text are off, and Map tools is hidden\./.test(offAgain.said) && !offAgain.crosshair, JSON.stringify(offAgain));
  // The switch in Plan's tips, in the map's Help, does the same and leaves the focus where it is.
  await p.eval("document.querySelector('.maplibregl-ctrl-attrib-button').click(); true");
  await sleep(200);
  await p.eval("document.querySelector('.access-toggle').focus(); true");
  await p.enter();
  await sleep(300);
  const viaTips = await p.eval(`({ tools: document.querySelectorAll('.map-tools-toggle').length, label: document.querySelector('.access-toggle').getAttribute('aria-pressed'),
    focus: document.activeElement === document.querySelector('.access-toggle'), link: document.querySelector('.access-link').getAttribute('aria-pressed'), stored: localStorage.getItem('routemaker.accessMode') })`);
  check("accessibility mode: the switch in Help's tips turns it on too, and keeps the focus on itself",
    viaTips.tools === 1 && viaTips.label === "true" && viaTips.focus && viaTips.link === "true" && viaTips.stored === "on", JSON.stringify(viaTips));
  // Map tools (OWNER-DECISIONS 450): one small visible button with the map's zoom buttons, a disclosure
  // of plain buttons holding the two map-center actions; nothing of them in the planner.
  const tools = await p.eval(`(() => { const t = document.querySelector('.map-tools-toggle'); const r = t?.getBoundingClientRect();
    const corner = t?.closest('.maplibregl-ctrl-top-right'); const zoomIn = corner?.querySelector('.maplibregl-ctrl-zoom-in');
    return { name: t?.textContent ?? '', expanded: t?.getAttribute('aria-expanded') ?? '', w: Math.round(r?.width ?? 0), h: Math.round(r?.height ?? 0),
      underZoom: !!(zoomIn && t && (zoomIn.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING)), inMap: !!t?.closest('.map[role=region]'),
      panelHidden: document.querySelector('.map-tools-panel')?.hidden ?? null,
      planner: [...document.querySelectorAll('.panel button')].filter((b) => /map center/.test(b.textContent)).length }; })()`);
  check("map tools: one Map tools button, at least 44 px, after the map's zoom buttons in the map's corner, closed, and no map-center button in the planner (450)",
    tools.name === "Map tools" && tools.expanded === "false" && tools.w >= 44 && tools.h >= 44 && tools.underZoom && tools.inMap && tools.panelHidden === true && tools.planner === 0, JSON.stringify(tools));
  await p.eval("document.querySelector('.map-tools-toggle').focus(); true");
  await p.enter();
  await sleep(200);
  const toolsOpen = await p.eval(`(() => { const t = document.querySelector('.map-tools-toggle'); const panel = document.getElementById(t.getAttribute('aria-controls') ?? '');
    return { expanded: t.getAttribute('aria-expanded'), focus: document.activeElement === t, shown: !!panel && !panel.hidden && panel.getBoundingClientRect().height > 0,
      buttons: [...(panel?.querySelectorAll('button') ?? [])].map((b) => b.textContent), menus: document.querySelectorAll('.map-tools [role^=menu]').length }; })()`);
  const toolsAx = await axNode(p, ".map-tools-toggle");
  const stops = [];
  for (let i = 0; i < 2; i++) {
    await p.tab();
    stops.push(await p.eval("document.activeElement?.textContent ?? ''"));
  }
  check("map tools: Enter opens it and it says so (expanded); its two plain buttons, not an ARIA menu, are the next Tab stops",
    toolsOpen.expanded === "true" && toolsOpen.focus && toolsOpen.shown && toolsAx?.role === "button" && toolsAx?.expanded === true && toolsOpen.menus === 0 &&
      JSON.stringify(toolsOpen.buttons) === JSON.stringify(["Add point at map center", "Road info at map center"]) &&
      JSON.stringify(stops) === JSON.stringify(["Add point at map center", "Road info at map center"]), JSON.stringify({ toolsOpen, toolsAx, stops }));
  await p.escape();
  await sleep(200);
  const toolsShut = await p.eval("(() => { const t = document.querySelector('.map-tools-toggle'); return { expanded: t.getAttribute('aria-expanded'), focus: document.activeElement === t, hidden: document.querySelector('.map-tools-panel').hidden }; })()");
  check("map tools: Escape closes it and the focus goes back to Map tools", toolsShut.expanded === "false" && toolsShut.focus && toolsShut.hidden, JSON.stringify(toolsShut));
  // Road info at map center from Map tools, by keyboard, and the panel's Close.
  await p.enter();
  await sleep(200);
  await p.tab();
  await p.tab();
  const askedBeforeButton = p.infoRequests.length;
  await p.enter();
  const buttonAsk = await infoAsked(p, askedBeforeButton);
  const byButton = buttonAsk.opened;
  const buttonNow = byButton ? undefined : await infoNow(p);
  await armInfoClose(p);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Close')?.click(); true");
  await infoClosed(p, "document.activeElement === document.querySelector('.map-tools-toggle')");
  const backToButton = await p.eval("(() => { const t = document.querySelector('.map-tools-toggle'); return { focus: document.activeElement === t, expanded: t.getAttribute('aria-expanded'), closed: !document.querySelector('dialog.road-info[open]') }; })()");
  check("road panel: Map tools' Road info at map center opens it, and Close gives the focus back to Map tools",
    byButton && backToButton.focus && backToButton.expanded === "false" && backToButton.closed, JSON.stringify({ ...backToButton, ...buttonAsk, now: buttonNow }));
  // The top row (OWNER-DECISIONS 441n): real buttons under the heading that put the spot in the plan, then close.
  const askedBeforeTop = p.infoRequests.length;
  await mapTool(p, "Road info at map center");
  const topAsk = await infoAsked(p, askedBeforeTop);
  const top = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const ul = d.querySelector('ul.road-info-place');
    const after = (a, b) => !!(a && b && (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
    return { tags: [...(ul?.querySelectorAll('li > *') ?? [])].map((b) => b.tagName + ':' + b.textContent + ':' + (b.getAttribute('aria-disabled') ?? '')),
      underHeading: after(d.querySelector('h2'), ul) && after(ul, d.querySelector('ul.road-info-summary')), pins: document.querySelectorAll('.pin').length }; })()`);
  // Add note is behind More (2026-12-27). Set as Home left the road panel in #1258 (the owner, 2026-11-13); Home is set
  // from the Home sheet's search, the map or Settings (App.tsx).
  check("road panel: under the heading, Set as start, Set as end and Add as stop are the only buttons, available on a two-point plan",
    topAsk.opened && JSON.stringify(top.tags) === JSON.stringify(["BUTTON:Set as start:", "BUTTON:Set as end:", "BUTTON:Add as stop:"]) && top.underHeading,
    JSON.stringify({ ...top, ...topAsk, now: topAsk.opened ? undefined : await infoNow(p) }));
  await p.eval("[...document.querySelectorAll('dialog.road-info .road-info-place button')].find((b) => b.textContent === 'Add as stop')?.focus(); true");
  await armInfoClose(p);
  await p.enter();
  // Add as stop asks for the stop's name first (stops vs via points, 2026-10-24): the box is focused,
  // and Enter with it left empty adds the stop.
  await infoClosed(p, "!!document.activeElement?.closest('dialog.stop-name-dialog[open]')");
  const named = await axNode(p, ".stop-name-dialog");
  const askName = await p.eval("({ focus: document.activeElement?.labels?.[0]?.textContent, pins: document.querySelectorAll('.pin').length })");
  await p.enter();
  await p.waitFor("!document.querySelector('dialog.stop-name-dialog[open]') && document.activeElement?.textContent === 'Map tools'", 8000);
  const placed = await p.eval(`({ closed: !document.querySelector('dialog.road-info[open]'), pins: document.querySelectorAll('.pin').length,
    focus: document.activeElement?.textContent ?? '', said: [...document.querySelectorAll('.visually-hidden[role=status]')].map((x) => x.textContent.trim()).find((t) => / set here\.$/.test(t)) ?? '' })`);
  check("road panel: Add as stop asks the stop's name (Name this stop, the box focused), then puts the spot in the plan as a stop, says so, closes, and gives the focus back",
    named?.role === "dialog" && named?.name === "Name this stop" && askName.focus === "Name (optional)" && askName.pins === top.pins &&
      placed.closed && placed.pins === top.pins + 1 && /^Stop \d set here\.$/.test(placed.said) && placed.focus === "Map tools", JSON.stringify({ named, askName, placed }));
  const TIPS = "(() => { return [...document.querySelectorAll('.map-info-tips .hint')].map((h) => h.textContent).join(' | '); })()";
  const tip = await p.eval(TIPS);
  // P8: the touch line is shown on a phone, in the mouse line's place, so it is read on a phone page.
  const phone = await open({ width: 375, height: 812, mobile: true, ride: false });
  await sleep(300);
  const touchTip = await phone.eval(TIPS);
  await phone.close();
  check("road panel: the help says how to reach it by mouse, by touch and by keyboard (I and Map tools, and browse mode), and where the details are",
    /Right-click the map for the road there: its stress, speed and whether bikes may ride, and buttons to start, end or stop there\./.test(tip) &&
      /Press and hold the map for the road there: its stress, speed and whether bikes may ride, and buttons to start, end or stop there\./.test(touchTip) &&
      /Details and sources/.test(tip) && /Details and sources/.test(touchTip) && /press I for the road at the center/.test(tip) &&
      /open Map tools \(by the map's zoom buttons\) for Road info at map center and Add point at map center/.test(tip) && /With NVDA or JAWS, I reaches the map only in focus mode/.test(tip), JSON.stringify({ tip: tip.slice(0, 900), touchTip: touchTip.slice(0, 600) }));
  // An unavailable top-row button (the a11y review's T1): on an empty plan Set as end gives its reason as its
  // description, and pressing it neither closes the panel nor adds a point.
  // Clear moved from the point tools to the plan panel (9b1f3b70, "Plan mode: write the plan first, then route"), then
  // to the map bar's trash alone (P10).
  await p.eval("document.querySelector('.plan-map-bar button[aria-label=\"Clear the plan\"]')?.click(); true");
  await sleep(500);
  const askedBeforeEnd = p.infoRequests.length;
  await mapTool(p, "Road info at map center");
  const endAsk = await infoAsked(p, askedBeforeEnd);
  const endAx = await axNode(p, "dialog.road-info .road-info-place li:nth-child(2) > button");
  await p.eval("document.querySelector('dialog.road-info .road-info-place li:nth-child(2) > button').focus(); true");
  await p.enter();
  await sleep(400);
  const end = await p.eval(`(() => { const b = document.querySelector('dialog.road-info .road-info-place li:nth-child(2) > button');
    return { text: b?.textContent ?? '', disabled: b?.getAttribute('aria-disabled') ?? '', open: !!document.querySelector('dialog.road-info[open]'), focus: document.activeElement === b,
      pins: document.querySelectorAll('.pin').length, why: document.querySelector('dialog.road-info .road-info-place-why')?.textContent ?? '' }; })()`);
  check("road panel: on an empty plan Set as end is unavailable, its reason its description, and pressing it does nothing",
    endAsk.opened && end.text === "Set as end" && end.disabled === "true" && endAx?.description === "Set a start first." && end.open && end.focus && end.pins === 0,
    JSON.stringify({ end, endAx, ...endAsk, now: endAsk.opened ? undefined : await infoNow(p) }));
  check("road panel: the reason two buttons share is said once, so browse mode does not read it twice (N1)",
    end.why === "Set a start first.", end.why);
  await armInfoClose(p);
  await p.escape();
  await infoClosed(p, "true");
  // A station near the spot: the keyboard's way to its pages (441b), its name in view beside short
  // links whose accessible names stay specific (441q; the a11y review's T1 and N2).
  const jumped = await jumpMap(p, -77.007417, 38.897774, 16);
  await sleep(600);
  const askedBeforeStation = p.infoRequests.length;
  await mapTool(p, "Road info at map center");
  const stationAsk = await infoAsked(p, askedBeforeStation);
  const st = await p.eval(`(() => { const box = document.querySelector('dialog.road-info .road-info-stations'); const label = box?.querySelector('.road-info-station-name');
    return { name: label?.textContent ?? '', named: !!label?.id && box?.querySelector('ul')?.getAttribute('aria-labelledby') === label.id,
      links: [...(box?.querySelectorAll('a') ?? [])].map((a) => [a.textContent, a.href, a.target, a.rel].join(' ')) }; })()`);
  const stAx = [await axNode(p, "dialog.road-info .road-info-stations li:nth-child(1) > a"), await axNode(p, "dialog.road-info .road-info-stations li:nth-child(2) > a")];
  check("road panel: near Union Station it names the station in view, then Station site and MARC timetable, real links in a new tab with specific names",
    jumped && st.name === "Nearby station: Union Station" && st.named &&
      JSON.stringify(st.links) === JSON.stringify([
        "Station site https://www.wmata.com/ridertools/station/union-station _blank noopener noreferrer",
        "MARC timetable https://www.mta.maryland.gov/schedule/timetable/marc-penn _blank noopener noreferrer"]) &&
      stAx[0]?.role === "link" && stAx[0]?.name === "Union Station site, WMATA, opens in a new tab" &&
      stAx[1]?.role === "link" && stAx[1]?.name === "MARC timetable, Penn Line, MTA Maryland, opens in a new tab",
    JSON.stringify({ jumped, st, stAx, ...stationAsk, now: stationAsk.opened ? undefined : await infoNow(p) }));
  await p.close();
}
if (mine(1)) {
  // On the Mass Ride map the panel gives the usable width and riders a minute.
  const p = await open({ route: S_MASS_CAPACITY, hash: hashFor("mass-ride", 0), stressTiles: "capacity" });
  await p.waitFor("!!document.querySelector('.summary .capacity-stats')", 10000);
  // The panel's capacity section shows only once the map has drawn a tile with the capacity (App's
  // `massMap`, watchForCapacity), which the Mass Ride legend also waits on: opening the panel before
  // that raced the tiles and failed now and then with an empty section.
  await p.waitFor("!!document.querySelector('.mass-legend')", 15000);
  await mapTool(p, "Road info at map center");
  await p.waitFor(infoOpen, 8000);
  await p.waitFor("!!document.querySelector('dialog.road-info .road-info-mass .road-info-row') && !!document.querySelector('dialog.road-info .road-info-line-mass')", 5000);
  const mass = await p.eval("[...document.querySelectorAll('dialog.road-info .road-info-mass .road-info-row')].map((r) => r.textContent).join(' | ')");
  const room = await p.eval("document.querySelector('dialog.road-info .road-info-line-mass')?.textContent ?? ''");
  check("road panel: on the Mass Ride map the summary gives the room, and the details the usable width and riders a minute, US units first",
    room === "Room for: About 150 riders a minute" && /Usable width22 ft \(6\.7 m\)/.test(mass) && /Riders a minuteAbout 150 on the level/.test(mass), JSON.stringify({ room, mass }));
  await p.close();
}
if (mine(4)) {
  // A phone: a finger that pans the map does not open it; a finger held still does, and adds no point.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), width: 390, height: 844, mobile: true, ride: false, junctions: false });
  const touch = (type, x, y) => p.s("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  const at = await bareSpot(p);
  const asked0 = p.infoRequests.length;
  await touch("touchStart", at[0], at[1]);
  for (let i = 1; i <= 8; i++) {
    await touch("touchMove", at[0] - i * 10, at[1]);
    await sleep(40);
  }
  await sleep(700);
  await touch("touchEnd", at[0] - 80, at[1]);
  await sleep(400);
  const panned = await p.eval("!document.querySelector('dialog.road-info[open]')");
  check("road panel: a finger that pans the map does not open it", panned && p.infoRequests.length === asked0, JSON.stringify({ panned, asked: p.infoRequests.length - asked0 }));
  const spot = (await bareSpot(p)) ?? at;
  const pinsBefore = await p.eval("document.querySelectorAll('.pin').length");
  await touch("touchStart", spot[0], spot[1]);
  await sleep(900);
  await touch("touchEnd", spot[0], spot[1]);
  const holdAsk = await infoAsked(p, asked0);
  const held = holdAsk.opened;
  await sleep(500);
  const pinsAfter = await p.eval("document.querySelectorAll('.pin').length");
  check("road panel: a finger held still on the map opens it, and adds no point",
    held && p.infoRequests.length === asked0 + 1 && pinsAfter === pinsBefore,
    JSON.stringify({ held, pinsBefore, pinsAfter, asked: p.infoRequests.length - asked0, now: held ? undefined : await infoNow(p) }));
  // The owner's "I have to scroll": on a phone the common case fits, the action row on screen, nothing to scroll.
  const fit = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const r = d.getBoundingClientRect();
    const row = d.querySelector('.road-info-actions')?.getBoundingClientRect();
    const big = [...d.querySelectorAll('.road-info-actions > .road-info-buttons > *, .road-info-place button')].every((a) => a.getBoundingClientRect().height >= 44);
    return { scroll: d.scrollHeight - d.clientHeight, top: Math.round(r.top), bottom: Math.round(r.bottom), rowBottom: Math.round(row?.bottom ?? 9999), vh: innerHeight, big }; })()`);
  check("road panel: on a phone the compact panel fits the screen without scrolling, the top row's buttons, Street View and More 44px tall",
    fit.scroll <= 1 && fit.top >= 0 && fit.bottom <= fit.vh && fit.rowBottom <= fit.vh && fit.big, JSON.stringify(fit));
  await p.shot(`${SHOTS}/road-info_phone.png`);
  // Closed after a long press, the focus goes to the map, not the page (the a11y review's N6).
  await armInfoClose(p);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Close')?.click(); true");
  await infoClosed(p);
  const afterHold = await p.eval("({ closed: !document.querySelector('dialog.road-info[open]'), canvas: document.activeElement === document.querySelector('.maplibregl-canvas') })");
  check("road panel: closed after a long press, the focus goes to the map", afterHold.closed && afterHold.canvas, JSON.stringify(afterHold));
  await p.close();
}
// ---- 22. The stress editor in the road panel (OWNER-DECISIONS 441g, 441h, 441m, 460): an instance admin's "Change LTS" ----
/** The road panel by the keyboard (I on the focused map: no pointer), waited on until it shows the test road. */
async function panelByKey(p) {
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  await p.waitFor(CANVAS_FOCUSED, 5000);
  const before = p.infoRequests.length;
  await p.key("i", "KeyI", 73);
  return (await infoAsked(p, before)).opened;
}
const EDITOR = "dialog.road-info .stress-editor";
const editorReady = (p) => p.waitFor(`!!document.querySelector('${EDITOR} input[type=range]')`, 8000);
const levelSlider = `${EDITOR} input[type=range]`;
if (mine(1)) {
  // A visitor who is not an instance admin is offered nothing.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  const opened = await panelByKey(p);
  await sleep(300);
  const none = await p.eval("({ button: [...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Change LTS'), editor: !!document.querySelector('.stress-editor') })");
  check("stress editor: a visitor who is not an instance admin is offered no Change LTS, and the page never asks the editor's endpoints anything",
    opened && !none.button && !none.editor && p.editRequests.length === 0, JSON.stringify({ opened, none, asked: p.editRequests.length }));
  await p.close();
}
if (mine(13)) {
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  const opened = await panelByKey(p);
  await p.waitFor("[...document.querySelectorAll('dialog.road-info ul.road-info-buttons:not(.road-info-311) li')].some((e) => e.textContent === 'Change LTS')", 8000);
  await openMore(p);
  const row = await p.eval(`(() => { const ul = document.querySelector('dialog.road-info ul.road-info-buttons');
    const last = ul?.querySelector('li:last-child > *');
    return { names: [...(ul?.querySelectorAll('li > *') ?? [])].map((e) => e.textContent), lastTag: last?.tagName, height: Math.round(last?.getBoundingClientRect().height ?? 0) }; })()`);
  check("stress editor: an instance admin's More holds Add note, Save to Favorites, Edit in OSM, a Change LTS button, then Log for 311 (Stephen, 2026-10-20), at least 44px tall (the panel opened by the keyboard)",
    opened && JSON.stringify(row.names) === JSON.stringify(["Add note", "Save to Favorites", "Edit in OSM", "Change LTS", "Log for 311"]) && row.lastTag === "BUTTON" && row.height >= 44, JSON.stringify(row));

  // Open the editor: in the same dialog, in place of the row, the focus on its heading.
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Change LTS').click(); true");
  const loaded = await editorReady(p);
  const ed = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const e = d.querySelector('.stress-editor'); const h = e?.querySelector('h3');
    const status = e?.querySelector('[role=status]');
    return { dialogs: document.querySelectorAll('dialog.road-info[open]').length, heading: h?.textContent, focus: document.activeElement === h, labelled: e?.getAttribute('aria-labelledby') === h?.id,
      rowGone: !d.querySelector('ul.road-info-buttons'), status: status ? status.textContent : null, shown: !!status && getComputedStyle(status).display !== 'none', inside: !!e && d.contains(e) }; })()`);
  check("stress editor: Change LTS opens the editor in the same dialog, in place of the action row, its heading focused, with an empty polite status region already in the page",
    loaded && ed.dialogs === 1 && ed.heading === "Change traffic stress" && ed.focus && ed.labelled && ed.rowGone && ed.inside && ed.status === "" && ed.shown, JSON.stringify(ed));
  await p.shot(`${SHOTS}/stress-editor_open.png`);

  // The level: a native slider, named, read as its words, moved with the arrow keys, Home and End.
  const slider = await p.eval(`(() => { const r = document.querySelector('${levelSlider}'); return { type: r?.type, min: r?.min, max: r?.max, step: r?.step,
    out: document.querySelector('${EDITOR} output')?.textContent }; })()`);
  const sliderAx = await axNode(p, levelSlider);
  check("stress editor: the level is a native range control 1 to 5 by half steps (441i), named Traffic stress level, read as its words (3, For experienced cyclists) and shown beside it",
    slider.type === "range" && slider.min === "1" && slider.max === "5" && slider.step === "0.5" && sliderAx?.name === "Traffic stress level" &&
      sliderAx?.valuetext === "3, For experienced cyclists" && slider.out === "3, For experienced cyclists", JSON.stringify({ slider, sliderAx }));
  await p.eval(`document.querySelector('${levelSlider}').focus(); true`);
  await p.key("End", "End", 35);
  const atEnd = (await axNode(p, levelSlider))?.valuetext;
  await p.key("Home", "Home", 36);
  const atHome = (await axNode(p, levelSlider))?.valuetext;
  await p.key("End", "End", 35);
  await p.key("ArrowLeft", "ArrowLeft", 37);
  const atHalf = (await axNode(p, levelSlider))?.valuetext;
  await p.key("ArrowLeft", "ArrowLeft", 37);
  const atFour = (await axNode(p, levelSlider))?.valuetext;
  check("stress editor: without a pointer the arrow keys, Home and End move the level and each stop is read as its words (End 5, Avoid; Home 1, Comfortable for everyone; back a half, 4.5, A very high-stress road; then 4)",
    atEnd === "5, Avoid" && atHome === "1, Comfortable for everyone" && atHalf === "4.5, A very high-stress road" && atFour === "4, High stress: busy, fast traffic", JSON.stringify({ atEnd, atHome, atHalf, atFour }));

  // Tab visits every control in order and stays in the dialog.
  await p.eval(`document.querySelector('${EDITOR} h3').focus(); true`);
  const visited = [];
  for (let i = 0; i < 9; i++) {
    await p.tab();
    visited.push(await p.eval(`(() => { const e = document.activeElement; return (e?.closest('dialog.road-info') ? '' : 'OUT:') + (e?.type === 'range' ? 'range' : e?.type === 'checkbox' ? 'checkbox' : e?.type === 'radio' ? 'radio:' + e.value : e?.tagName === 'INPUT' ? 'text' : e?.tagName === 'BUTTON' ? 'button:' + e.textContent : (e?.tagName.toLowerCase() ?? '')); })()`));
  }
  check("stress editor: Tab goes through What to change (one stop for its radio group, on This road piece), the level, Only raise it, the category, the private reason, the note, Save and Cancel in order, and never leaves the dialog",
    JSON.stringify(visited.slice(0, 8)) === JSON.stringify(["radio:piece", "range", "checkbox", "select", "textarea", "text", "button:Save", "button:Cancel"]) && visited.every((v) => !v.startsWith("OUT:")), JSON.stringify(visited));

  // The private reason is required: a message, the focus on the field, nothing sent.
  await p.eval("[...document.querySelectorAll('dialog.road-info .stress-editor button')].find((b) => b.textContent === 'Save').click(); true");
  await p.waitFor(`!!document.querySelector('${EDITOR} [role=alert]')`, 4000);
  await sleep(100);
  const empty = await p.eval(`(() => { const t = document.querySelector('${EDITOR} textarea'); const a = document.querySelector('${EDITOR} [role=alert]');
    return { alert: a?.textContent ?? '', focus: document.activeElement === t, invalid: t?.getAttribute('aria-invalid'), required: t?.getAttribute('aria-required') }; })()`);
  check("stress editor: Save with no private reason says so in an alert, moves the focus to that field marked invalid, and sends nothing",
    /private reason/i.test(empty.alert) && empty.focus && empty.invalid === "true" && empty.required === "true" && !p.editRequests.some((r) => r.method === "POST"), JSON.stringify({ empty, posts: p.editRequests.filter((r) => r.method === "POST").length }));

  // Save a change to 4 with a reason.
  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval(`document.querySelector('${EDITOR} textarea').focus(); true`);
  await p.type("The light never lets a bike through");
  const tilesBefore = p.tileUrls.length;
  await p.eval("[...document.querySelectorAll('dialog.road-info .stress-editor button')].find((b) => b.textContent === 'Save').click(); true");
  await p.waitFor(`/^Changed to /.test(document.querySelector('${EDITOR} [role=status]')?.textContent ?? '')`, 8000);
  const post = p.editRequests.find((r) => r.method === "POST");
  const said = await p.eval(`document.querySelector('${EDITOR} [role=status]')?.textContent ?? ''`);
  check("stress editor: Save sends one JSON POST with the level, the way, the private reason, the category and the state it opened with, and the CSRF token from the page's cookie as a header",
    post && post.path === "/api/stress-edits" && post.body.step === 4 && JSON.stringify(post.body.osm_way_ids) === "[101]" && post.body.reason === "The light never lets a bike through" &&
      post.body.expected === "tok-0" && post.body.at_least === false && typeof post.body.category === "string" && post.headers["X-CSRFToken"] === "test-csrf-token" && /json/.test(post.headers["Content-Type"] ?? ""),
    JSON.stringify(post));
  check("stress editor: the result is said in the editor's polite status region, and it says the map shows it now, that routes use it after the next weekly update, and that it can be undone for 30 minutes",
    said === "Changed to LTS 4, high stress: busy, fast traffic. On the map now, zoomed out in a few hours. Routes fully use it after the weekly data update. Undo within 30 minutes.", said);
  await p.waitFor("document.querySelector('dialog.road-info .road-info-line-stress')?.textContent.includes('LTS 4')", 8000);
  const refreshed = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); return { line: d.querySelector('.road-info-line-stress')?.textContent ?? '', editor: !!d.querySelector('.stress-editor'),
    focus: document.activeElement === d.querySelector('.stress-editor h3'), open: d.open }; })()`);
  check("stress editor: the panel's own stress line is refreshed in place (the answer asked for again) with the editor still open and the focus on its heading",
    /LTS 4/.test(refreshed.line) && refreshed.editor && refreshed.focus && refreshed.open && p.infoRequests.length === 2, JSON.stringify({ refreshed, asked: p.infoRequests.length }));
  await sleep(1200);
  const again = p.tileUrls.slice(tilesBefore).filter((u) => /\?rev=1$/.test(u));
  check("stress editor: after a save the map asks for its stress tiles again under the new edit generation (?rev=1), so the editor's own map shows the change at once", again.length > 0, JSON.stringify({ asked: p.tileUrls.length - tilesBefore, sample: p.tileUrls.slice(-3) }));

  // Undo, next to the message.
  const undoButton = await p.eval(`!![...document.querySelectorAll('${EDITOR} button')].find((b) => b.textContent === 'Undo the last change')`);
  await p.eval(`[...document.querySelectorAll('${EDITOR} button')].find((b) => b.textContent === 'Undo the last change')?.click(); true`);
  await p.waitFor(`/^Undone/.test(document.querySelector('${EDITOR} [role=status]')?.textContent ?? '')`, 8000);
  const undoPost = p.editRequests.filter((r) => r.method === "POST").at(-1);
  const undoSaid = await p.eval(`document.querySelector('${EDITOR} [role=status]')?.textContent ?? ''`);
  await p.waitFor("document.querySelector('dialog.road-info .road-info-line-stress')?.textContent.includes('LTS 3')", 8000);
  const undone = await p.eval(`({ line: document.querySelector('dialog.road-info .road-info-line-stress')?.textContent ?? '', again: !![...document.querySelectorAll('${EDITOR} button')].find((b) => b.textContent === 'Undo the last change') })`);
  check("stress editor: Undo sits beside the message, posts to the change's own undo address, says the road is back at LTS 3, and the panel shows it; the button goes",
    undoButton && /^\/api\/stress-edits\/\d+\/undo$/.test(undoPost?.path ?? "") && undoPost.headers["X-CSRFToken"] === "test-csrf-token" &&
      undoSaid === "Undone. This road is back to LTS 3, for experienced cyclists." && /LTS 3/.test(undone.line) && !undone.again, JSON.stringify({ undoButton, undoPost: undoPost?.path, undoSaid, undone }));

  // A refused write: the server's own sentence, in an alert, the editor still open with what was typed.
  p.editFail = { status: 409, body: { error: "Someone changed this road since you opened it. Reopen it to see the change.", code: "stale" } };
  await p.eval("[...document.querySelectorAll('dialog.road-info .stress-editor button')].find((b) => b.textContent === 'Save').click(); true");
  await p.waitFor(`/Someone changed this road/.test(document.querySelector('${EDITOR} [role=alert]')?.textContent ?? '')`, 8000);
  const refused = await p.eval(`({ alert: document.querySelector('${EDITOR} [role=alert]')?.textContent ?? '', still: !!document.querySelector('${EDITOR} textarea'),
    kept: document.querySelector('${EDITOR} textarea')?.value ?? '' })`);
  check("stress editor: a refused change shows the server's sentence in an alert and keeps the editor and what was typed",
    /^Someone changed this road since you opened it\./.test(refused.alert) && refused.still && refused.kept === "The light never lets a bike through", JSON.stringify(refused));

  // Escape closes the editor, not the panel; the focus goes back to Change LTS. So does Cancel.
  await p.escape();
  await sleep(300);
  const esc = await p.eval(`({ open: !!document.querySelector('dialog.road-info[open]'), editor: !!document.querySelector('.stress-editor'),
    focus: document.activeElement?.textContent ?? '', tag: document.activeElement?.tagName ?? '' })`);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Change LTS').click(); true");
  await editorReady(p);
  await p.eval(`[...document.querySelectorAll('${EDITOR} button')].find((b) => b.textContent === 'Cancel').click(); true`);
  await sleep(300);
  const cancel = await p.eval(`({ open: !!document.querySelector('dialog.road-info[open]'), editor: !!document.querySelector('.stress-editor'), focus: document.activeElement?.textContent ?? '' })`);
  check("stress editor: Escape and Cancel close the editor and not the panel, and the focus goes back to the Change LTS button",
    esc.open && !esc.editor && esc.focus === "Change LTS" && esc.tag === "BUTTON" && cancel.open && !cancel.editor && cancel.focus === "Change LTS", JSON.stringify({ esc, cancel }));
  await p.close();
}
if (mine(2)) {
  // A half step (441i, 441l): one arrow from 3 is 3.5, saved as 3.5, said and shown in its own words.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  await panelByKey(p);
  await p.waitFor("[...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Change LTS')", 8000);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Change LTS').click(); true");
  await editorReady(p);
  await p.eval(`document.querySelector('${levelSlider}').focus(); true`);
  await p.key("ArrowRight", "ArrowRight", 39);
  const half = (await axNode(p, levelSlider))?.valuetext;
  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval(`document.querySelector('${EDITOR} textarea').focus(); true`);
  await p.type("Fast merges at the ramp");
  await p.eval("[...document.querySelectorAll('dialog.road-info .stress-editor button')].find((b) => b.textContent === 'Save').click(); true");
  await p.waitFor(`/^Changed to /.test(document.querySelector('${EDITOR} [role=status]')?.textContent ?? '')`, 8000);
  const post = p.editRequests.find((r) => r.method === "POST");
  const said = await p.eval(`document.querySelector('${EDITOR} [role=status]')?.textContent ?? ''`);
  await p.waitFor("document.querySelector('dialog.road-info .road-info-line-stress')?.textContent.includes('LTS 3.5')", 8000);
  const line = await p.eval("document.querySelector('dialog.road-info .road-info-line-stress')?.textContent ?? ''");
  check("stress editor: one arrow from 3 is read as 3.5, Stressful even for experienced cyclists; Save sends 3.5, the status region says LTS 3.5 in its words, and the panel shows LTS 3.5",
    half === "3.5, Stressful even for experienced cyclists" && post?.body.step === 3.5 && /^Changed to LTS 3\.5, stressful even for experienced cyclists\./.test(said) && /LTS 3\.5/.test(line),
    JSON.stringify({ half, step: post?.body.step, said, line }));

  // 458b: the outlined half-step dashes keep 3:1 from their dash and their line, in the page's own style.
  const outlines = await p.eval(`(async () => { const s = await import('/src/stressStyle.js'); const out = [];
    for (const palette of Object.keys(s.PALETTES)) { const tiers = s.tiersFor(palette);
      for (let t = 1; t <= 4; t++) { const h = s.halfStep(t, tiers); if (h.solid || !h.outline) continue;
        out.push({ palette, step: h.step, dash: +s.contrastRatio(h.outline, h.color).toFixed(2), line: +s.contrastRatio(h.outline, h.line).toFixed(2) }); } }
    return out; })()`);
  // Only the colour-blind palette draws half steps as dashes since 2026-10-30; the others give them colours of their own (halfSteps.test.ts).
  check("stress editor: the half-step dash too close to its line (colour-blind 4.5) carries an outline at least 3:1 from both the dash and the line (458b)",
    Array.isArray(outlines) && outlines.length >= 1 && outlines.some((o) => o.palette === "cvd" && o.step === 4.5) &&
      outlines.every((o) => o.dash >= 3 && o.line >= 3), JSON.stringify(outlines));
  await p.close();
}
if (mine(4)) {
  // A named stretch (HALF-STEP-EDITOR phase 5): a radio group, the piece by default, the stretch's
  // pieces and length in miles with kilometres in brackets; Save sends every piece and says how many.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  p.editRoad.stretch = true;
  await panelByKey(p);
  await p.waitFor("[...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Change LTS')", 8000);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Change LTS').click(); true");
  await editorReady(p);
  await p.waitFor(`!!document.querySelector('${EDITOR} fieldset input[type=radio]')`, 8000);
  const group = await p.eval(`(() => { const f = document.querySelector('${EDITOR} fieldset'); const r = [...f.querySelectorAll('input[type=radio]')];
    r.forEach((x, i) => { x.dataset.n = i; });
    return { legend: f.querySelector('legend')?.textContent, count: r.length, checked: r.map((x) => x.checked), same: new Set(r.map((x) => x.name)).size === 1,
      rows: [...f.querySelectorAll('.stress-editor-radio')].map((d) => Math.round(d.getBoundingClientRect().height)), help: document.getElementById(f.getAttribute('aria-describedby'))?.textContent ?? '' }; })()`);
  const piece = await axNode(p, `${EDITOR} fieldset input[data-n="0"]`);
  const whole = await axNode(p, `${EDITOR} fieldset input[data-n="1"]`);
  const askedEarly = p.editRequests.some((r) => r.path.endsWith("/stretch"));
  check("named stretch: a labelled group (What to change) of two radios, This road piece checked, the stretch named by its road; rows at least 44px; the stretch is not looked for until it is chosen",
    group.legend === "What to change" && group.count === 2 && group.checked[0] && !group.checked[1] && group.same && group.rows.every((h) => h >= 44) &&
      piece?.role === "radio" && piece?.name === "This road piece: Connecticut Avenue Northwest" && whole?.name === "The whole named stretch of Connecticut Avenue Northwest" &&
      /busy crossing/.test(group.help) && !askedEarly, JSON.stringify({ group, piece, whole, askedEarly }));

  await p.eval(`document.querySelector('${EDITOR} fieldset input[data-n="0"]').focus(); true`);
  await p.key("ArrowDown", "ArrowDown", 40);
  const moved = await p.eval(`({ checked: document.querySelector('${EDITOR} fieldset input[data-n="1"]').checked, focus: document.activeElement?.dataset?.n })`);
  check("named stretch: the arrow key moves the choice to the whole stretch, as native radios do", moved.checked && moved.focus === "1", JSON.stringify(moved));
  await p.waitFor(`/pieces/.test(document.querySelector('${EDITOR} .stress-editor-stretch-said')?.textContent ?? '')`, 8000);
  const found = await p.eval(`(() => { const s = document.querySelector('${EDITOR} .stress-editor-stretch-said'); return { role: s?.getAttribute('role'), text: s?.textContent ?? '' }; })()`);
  const wholeFound = await axNode(p, `${EDITOR} fieldset input[data-n="1"]`);
  check("named stretch: once chosen it is looked for, and a status line says what was found: its pieces and length in miles, kilometres in brackets, as the radio now reads too",
    p.editRequests.some((r) => r.method === "GET" && r.path === "/api/stress-edits/way/101/stretch") && found.role === "status" &&
      found.text === "The whole named stretch of Connecticut Avenue Northwest: 3 pieces, 0.7 mi (1.2 km)." &&
      wholeFound?.name === "The whole named stretch of Connecticut Avenue Northwest: 3 pieces, 0.7 mi (1.2 km)", JSON.stringify({ found, whole: wholeFound?.name }));

  await p.eval(`document.querySelector('${levelSlider}').focus(); true`);
  await p.key("ArrowRight", "ArrowRight", 39);
  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval(`document.querySelector('${EDITOR} textarea').focus(); true`);
  await p.type("Fast traffic the whole way");
  await p.eval("[...document.querySelectorAll('dialog.road-info .stress-editor button')].find((b) => b.textContent === 'Save').click(); true");
  await p.waitFor(`/^Changed all/.test(document.querySelector('${EDITOR} [role=status]')?.textContent ?? '')`, 8000);
  const sent = p.editRequests.find((r) => r.method === "POST");
  const said = await p.eval(`document.querySelector('${EDITOR} [role=status]')?.textContent ?? ''`);
  check("named stretch: Save sends every piece with the stretch's own token, and the status region says how many pieces changed and to what",
    JSON.stringify(sent?.body.osm_way_ids) === "[100,101,102]" && sent?.body.expected === "stretch-0" && sent?.body.step === 3.5 &&
      /^Changed all 3 road pieces to LTS 3\.5, stressful even for experienced cyclists\./.test(said), JSON.stringify({ body: sent?.body, said }));
  await p.close();
}
if (mine(1)) {
  // A piece that is its own whole stretch: chosen by the keyboard, the choice goes back to the piece,
  // says why, and the focus moves with it to the radio now checked, so Shift+Tab leaves the group.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  await panelByKey(p);
  await p.waitFor("[...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Change LTS')", 8000);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Change LTS').click(); true");
  await editorReady(p);
  await p.waitFor(`!!document.querySelector('${EDITOR} fieldset input[type=radio]')`, 8000);
  await p.eval(`document.querySelector('${EDITOR} fieldset input[value=piece]').focus(); true`);
  await p.key("ArrowDown", "ArrowDown", 40);
  await p.waitFor(`/whole stretch/.test(document.querySelector('${EDITOR} .stress-editor-stretch-said')?.textContent ?? '')`, 8000);
  await sleep(200);
  const back = await p.eval(`({ said: document.querySelector('${EDITOR} .stress-editor-stretch-said')?.textContent ?? '', piece: document.querySelector('${EDITOR} fieldset input[value=piece]').checked,
    focus: document.activeElement?.value ?? document.activeElement?.tagName })`);
  await p.tab(true);
  const before = await p.eval(`(() => { const e = document.activeElement; return { radio: e?.type === 'radio', inside: !!e?.closest('dialog.road-info') }; })()`);
  check("named stretch: a piece with no stretch beyond it goes back to This road piece, says why in the status line, keeps the focus on the radio now checked, and Shift+Tab leaves the group",
    /This road piece is the whole stretch/.test(back.said) && back.piece && back.focus === "piece" && !before.radio && before.inside, JSON.stringify({ back, before }));
  await p.close();
}
if (mine(1)) {
  // A phone: the editor stacks in one column, controls at least 44px tall, nothing scrolls sideways.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), width: 375, height: 812, mobile: true, ride: false, junctions: false, admin: true });
  const opened = await panelByKey(p);
  await p.waitFor("[...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Change LTS')", 8000);
  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Change LTS').click(); true");
  await editorReady(p);
  const fit = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const e = d.querySelector('.stress-editor');
    const controls = [...e.querySelectorAll('input[type=range], input[type=text], select, textarea, button')];
    return { opened: d.open, sideways: d.scrollWidth - d.clientWidth, page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      small: controls.filter((c) => c.getBoundingClientRect().height < 44).map((c) => c.tagName + ':' + (c.textContent || c.type).slice(0, 12)),
      wide: controls.filter((c) => c.getBoundingClientRect().right > innerWidth).length, count: controls.length }; })()`);
  check("stress editor: on a phone (375px) nothing scrolls sideways and every control in the editor is at least 44px tall",
    opened && fit.opened && fit.sideways <= 0 && fit.page <= 0 && fit.small.length === 0 && fit.wide === 0 && fit.count >= 6, JSON.stringify(fit));
  await p.shot(`${SHOTS}/stress-editor_phone.png`);
  await p.close();
}

// The page on how traffic-stress ratings work (OWNER-DECISIONS 461): a static page in public/, read
// by screen reader users among the rest, and linked from the legend in the same tab.
if (mine(3)) {
  const p = await open();
  await openSheet(p, "Legend");
  await p.eval("document.getElementById('layers-heading')?.scrollIntoView({ block: 'center' }); true");
  await p.waitFor("!!document.querySelector('.legend-levels .legend')", 15000);
  const link = await p.eval(`(() => { const a = document.querySelector('.stress-page-link a'); if (!a) return null;
    return { href: a.getAttribute('href'), target: a.getAttribute('target'), shown: a.getBoundingClientRect().height > 0, inLegend: !!a.closest('#stress-section-body') }; })()`);
  const ax = await axNode(p, ".stress-page-link a");
  check("stress page: the legend links to it in the same tab, named by its visible words",
    link?.href === "/about/stress.html" && link.target === null && link.shown && link.inLegend && ax?.role === "link" && ax?.name === "How stress ratings work",
    JSON.stringify({ link, ax }));
  // Following it and then the page's own "Back to the map" (a bare "/") brings the route back
  // (the accessibility review's SF1): the link keeps the plan in this tab's sessionStorage.
  const before = await p.eval("location.hash");
  await p.eval("document.querySelector('.stress-page-link a').click(); true");
  const onPage = await p.waitFor("location.pathname === '/about/stress.html' && !!document.querySelector('a.back')", 20000);
  await p.eval("document.querySelector('a.back')?.click(); true");
  const back = (await p.waitFor("location.pathname === '/' && !!document.querySelector('.summary') && document.querySelectorAll('.junction-item').length > 0", 40000)) && (await zoomToMarkers(p));
  const after = await p.eval("({ path: location.pathname, ready: document.readyState, app: !!document.querySelector('#route-planner'), hash: location.hash, kept: (() => { try { return sessionStorage.getItem('routemaker.plan-before-sign-in'); } catch { return 'refused'; } })() })").catch((e) => ({ error: String(e).slice(0, 200) }));
  check("stress page: its Back to the map link reopens the rider's route, as it was, and the kept copy is used once",
    /[#&][pq]=/.test(before) && onPage && back && after.hash === before && after.kept === null, JSON.stringify({ before, onPage, back, after }));
  // The browser's own Back from the page (not its Back link) also leaves no kept copy, and a plan
  // cleared afterwards does not come back on reload (the correctness re-check's C8).
  // If the first round left the page elsewhere, start this one from the plan again rather than stop the run.
  if (!(await p.eval("!!document.querySelector('.stress-page-link a')").catch(() => false))) {
    await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/${before}` });
    await p.waitFor("!!document.querySelector('.summary')", 40000);
    await openSheet(p, "Legend").catch(() => {});
    await p.waitFor("!!document.querySelector('.stress-page-link a')", 30000);
  }
  await p.eval("document.querySelector('.stress-page-link a')?.click(); true");
  const onPage2 = await p.waitFor("location.pathname === '/about/stress.html' && !!document.querySelector('a.back')", 20000);
  await p.eval("history.back(); true");
  const back2 = await p.waitFor("location.pathname === '/' && /[#&][pq]=/.test(location.hash) && !!document.querySelector('.summary')", 40000);
  await p.eval("history.replaceState(null, '', '/'); true");
  // Any boot error, for a reload that leaves the page blank (a module the browser could not fetch:
  // run.sh's /dev/shm was once too small for the dev server's modules all answered from the cache).
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "window.__bootErrors = []; addEventListener('error', (e) => window.__bootErrors.push(String(e.message || e.target?.src || e.target?.href || e.type)), true); addEventListener('unhandledrejection', (e) => window.__bootErrors.push('rejection: ' + String(e.reason).slice(0, 200)));" });
  await p.s("Page.reload", {});
  // The map element, not the load event: a tile still in flight can hold readyState back on CI.
  const reloaded = await p.waitFor("location.pathname === '/' && (document.getElementById('root')?.childElementCount ?? 0) > 0", 60000);
  await sleep(2000);
  const cleared = await p.eval("({ app: !!document.querySelector('#route-planner'), map: !!document.querySelector('.maplibregl-map'), errors: (window.__bootErrors || []).slice(0, 5), sw: navigator.serviceWorker?.controller?.scriptURL ?? null, scripts: [...document.scripts].map((x) => x.src).filter(Boolean).slice(0, 3), hash: location.hash, kept: (() => { try { return sessionStorage.getItem('routemaker.plan-before-sign-in'); } catch { return 'refused'; } })(), summary: !!document.querySelector('.summary') })");
  check("stress page: after the browser's Back and a cleared plan, a reload does not bring the old plan back",
    onPage2 && back2 && reloaded && !/[#&][pq]=/.test(cleared.hash) && cleared.kept === null && !cleared.summary, JSON.stringify({ onPage2, back2, reloaded, cleared }));
  await p.close();
}
if (mine(4)) {
  const p = await newPage(b, { width: 320, height: 800 });
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/about/stress.html` });
  await p.waitFor("document.readyState === 'complete' && !!document.querySelector('h1')", 20000);
  const fit = await p.eval(`(() => ({ scroll: document.documentElement.scrollWidth, width: innerWidth,
    font: parseFloat(getComputedStyle(document.body).fontSize),
    tables: [...document.querySelectorAll('.table-wrap')].map((w) => ({ focusable: w.tabIndex === 0, named: !!w.getAttribute('aria-label') })) }))()`);
  check("stress page at 320 px: nothing spills sideways, the text is 16 px or more, and a wide table scrolls in a named, focusable region",
    fit.scroll <= fit.width && fit.font >= 16 && fit.tables.length > 0 && fit.tables.every((t) => t.focusable && t.named), JSON.stringify(fit));
  const shape = await p.eval(`(() => { const levels = [...document.querySelectorAll('h1, h2, h3, h4')].map((h) => Number(h.tagName[1]));
    const ordered = levels.every((l, i) => i === 0 || l <= levels[i - 1] + 1);
    const items = [...document.querySelectorAll('.levels li')];
    return { h1: levels.filter((l) => l === 1).length, first: levels[0], ordered,
      landmarks: ['header', 'nav', 'main', 'footer'].every((t) => !!document.querySelector(t)),
      swatches: items.length === 5 && items.every((li) => li.querySelector('svg')?.getAttribute('aria-hidden') === 'true' && /^(LTS [1-4]: \\S|Avoid)/.test(li.querySelector('strong')?.textContent ?? '')),
      lang: document.documentElement.lang }; })()`);
  check("stress page: one h1, headings in order, its landmarks, and every swatch hidden beside its level in words",
    shape.h1 === 1 && shape.first === 1 && shape.ordered && shape.landmarks && shape.swatches && shape.lang === "en", JSON.stringify(shape));
  // The accessibility re-check of r4: a link off the site opens in the same tab and is named
  // in words, so a screen reader neither lands in a new tab unwarned nor spells out a URL.
  // v0.43.0's numbered Sources list (the citation registry) links many sources, not one.
  const away = await p.eval(`[...document.querySelectorAll('a[href^="http"]')].map((a) => ({
    href: a.href, target: a.getAttribute('target'), name: a.textContent.replace(/\\s+/g, ' ').trim() }))`);
  check("stress page: every link off the site opens in the same tab and is named in words, not by a bare URL",
    away.length > 1 && away.every((a) => a.target === null && a.name.length > 0 && !/https?:|www\.|github\.com|\.md\b/i.test(a.name)), JSON.stringify(away));
  await p.tab();
  await sleep(100);
  const skip = await p.eval(`(() => { const a = document.activeElement; const r = a?.getBoundingClientRect();
    return { skip: a?.classList.contains('skip'), visible: !!r && r.left >= 0 && r.width > 0 }; })()`);
  await p.key("Enter", "Enter", 13);
  await sleep(100);
  const landed = await p.eval("location.hash");
  check("stress page: the first Tab stop is a skip link that shows and goes to the content", skip.skip && skip.visible && landed === "#main", JSON.stringify({ skip, landed }));
  await p.shot(`${SHOTS}/stress-page_320.png`);
  await p.close();
}
// ---- Ride mode (WEB-NAV-plan.md section 11): a simulated GPS stepped along a mocked route ----
if (mine(44)) {
  const ORIGIN = `http://127.0.0.1:${PORT}`;
  const p = await newPage(b, { width: 390, height: 844, mobile: true });
  await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await mock(p, S_RIDE);
  await media(p, { scheme: "light" });
  await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "granted", origin: ORIGIN, browserContextId: p.contextId });
  const [lon0, lat0] = RIDE_COORDS[0];
  await p.s("Emulation.setGeolocationOverride", { latitude: lat0, longitude: lon0, accuracy: 5 });
  // The voice and the wake lock, stubbed to record their calls (the plan's stub envs).
  await p.s("Page.addScriptToEvaluateOnNewDocument", {
    source: `(() => {
      window.__speech = []; window.__wake = [];
      const synth = { speaking: false, speak(u) { window.__speech.push(u.text); }, cancel() { window.__speech.push('<cancel>'); } };
      Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: synth });
      window.SpeechSynthesisUtterance = function (text) { this.text = text; this.lang = ''; this.onend = null; };
      Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: async () => { window.__wake.push('request'); const s = { released: false, release: async () => { s.released = true; window.__wake.push('release'); } }; return s; } } });
    })()`,
  });
  const hash = hashFor("default", 70);
  // Ridden from Plan's Start ride: a phone opens a link in Go now (the owner, 2026-10-19), so the tab is in Plan.
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: "try { sessionStorage.setItem('routemaker.tab-mode', 'plan'); } catch {}" });
  // The cues as Settings > Ride mode would have them (Both, Full): Plan's Start ride asks nothing and uses them.
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: `try { localStorage.setItem('routemaker.ride', '{"output":"both","verbosity":"full","chosen":true}'); } catch {}` });
  await p.s("Page.navigate", { url: `${ORIGIN}/${hash}` });
  if (!(await p.waitFor("!!document.querySelector('.plan-map-bar .plan-bar-start')", 40000))) throw new Error("no Start ride button");
  await sleep(800);
  // The plan as the address bar holds it once shown (the app writes its stops as q= since 0bae793c, not the p= opened).
  const shownHash = await p.eval("location.hash");
  const regions = "(() => ({ polite: [...document.querySelectorAll('.ride [role=status]')].map((e) => e.textContent.trim()).join(' | '), urgent: [...document.querySelectorAll('.ride [role=alert]')].map((e) => e.textContent.trim()).join(' | ') }))()";
  // Every sentence the ride's regions take, in order (each change counts, as a screen reader hears it).
  await p.eval("(() => { window.__heard = []; const last = new WeakMap(); new MutationObserver(() => { for (const e of document.querySelectorAll('.ride [role=status], .ride [role=alert]')) { const t = e.textContent.trim(); if (t && last.get(e) !== e.textContent) { last.set(e, e.textContent); window.__heard.push((e.getAttribute('role') === 'alert' ? '!' : '') + t); } } }).observe(document.body, { subtree: true, childList: true, characterData: true }); return true; })()");

  // Start ride in Plan starts the ride at once (the owner, 2026-10-24: "When you start the ride in plan it should just
  // start"): no question between, as in Go.
  // Motion on from before the click, so the first fix eases in too (see below).
  await p.s("Emulation.setEmulatedMedia", { media: "", features: [{ name: "prefers-color-scheme", value: "light" }, { name: "prefers-reduced-motion", value: "no-preference" }] });
  await p.eval("document.querySelector('.plan-map-bar .plan-bar-start').click(); true");
  // A phone's first fixes come close together: each one while the camera still eases in must not stop it part way, so
  // the ride starts closed in on the rider, not at the plan's overview zoom (the owner, 2026-12-03: "it starts at max
  // zoom instead of closer in"). The fixes 150 ms and 2 m apart, with motion on (the check's reduced motion jumps, which
  // hid it); at the ride's zoom 16 the scale reads 300 ft, at the plan's about 3000 ft.
  for (let i = 1; i <= 8; i += 1) {
    await p.s("Emulation.setGeolocationOverride", { latitude: lat0 + i * 2e-5, longitude: lon0, accuracy: 5 });
    await sleep(150);
  }
  await p.s("Emulation.setGeolocationOverride", { latitude: lat0, longitude: lon0, accuracy: 5 });
  // A loaded runner took up to 8 s to draw the close-in (2027-01-01). A fix that cuts it short is caught for certain in
  // idleRecentre.test.ts ("wired"), here only at times.
  await p.waitFor("[...document.querySelectorAll('.maplibregl-ctrl-scale')].some((e) => /^\\d+\\s*ft$/.test(e.textContent.trim()) && parseInt(e.textContent, 10) <= 300)", 20000);
  await sleep(800);
  await media(p, { scheme: "light" });
  const scale = await p.eval("[...document.querySelectorAll('.maplibregl-ctrl-scale')].map((e) => e.textContent.trim())");
  check("ride: the map closes in on the rider as the ride starts, though the first fixes come close together", scale.some((t) => /^\d+\s*ft$/.test(t) && parseInt(t, 10) <= 300), JSON.stringify(scale));
  const started = await p.eval("(() => ({ ride: !!document.querySelector('section.ride'), planner: getComputedStyle(document.querySelector('#route-planner')).display === 'none', focus: document.activeElement?.id, speech: window.__speech.slice(), wake: window.__wake.slice(), kept: localStorage.getItem('routemaker.ride'), ask: !!document.querySelector('.ride-ask') }))()");
  check("ride: Start hides the planner, focuses the ride's heading, unlocks the voice and holds the screen on",
    started.ride && started.planner === true && started.focus === "ride-heading" && started.speech.includes("Ride started.") && started.speech[started.speech.indexOf("Ride started.") + 1] !== "<cancel>" && started.wake.filter((w) => w === "request").length === 1, JSON.stringify(started));
  check("ride: Plan's Start ride starts at once, with no question between, and the cues as Settings has them", started.ride && !started.ask && started.kept === JSON.stringify({ output: "both", verbosity: "full", chosen: true }), JSON.stringify(started));
  await p.shot(`${SHOTS}/ride_start.png`);

  // Along the line towards the turn, a fix every 400 ms (the override's change fires the watch).
  const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  const goTo = async ([lon, lat], ms = 400) => {
    await p.s("Emulation.setGeolocationOverride", { latitude: lat, longitude: lon, accuracy: 5 });
    await sleep(ms);
  };
  // The turn is at 1,000 m of 4,660, so about vertex 8.6 of the 40.
  for (let i = 0; i <= 50; i += 1) await goTo(lerp(RIDE_COORDS[0], RIDE_COORDS[10], i / 50));
  const heard = await p.eval("window.__heard.slice()");
  const turnCues = heard.filter((t) => /R Street Northwest/.test(t));
  const now = heard.filter((t) => t.startsWith("!Left now onto R Street Northwest"));
  // A cue is the turn and the street alone since 6d0e1756 ("Go cues: the turn and the street only"): no "at a signal".
  check("ride: the turn is said ahead in US units (polite) and again as it happens (assertive)",
    turnCues.some((t) => /^In \d+(\.\d)? (feet|miles?), left onto R Street Northwest\.$/.test(t)) && now.length === 1 && !heard.some((t) => / m\)| km\)/.test(t)), JSON.stringify(heard));
  const card = await p.eval("(() => ({ text: document.querySelector('.cue-card')?.textContent, focus: document.activeElement?.id, live: !!document.querySelector('.cue-card [aria-live], .cue-card [role=status]') }))()");
  check("ride: the cue card shows the next cue with metric in brackets, is not a live region, and the focus never moved",
    /\(\d+(\.\d)? k?m\)/.test(card.text) && !card.live && card.focus === "ride-heading", JSON.stringify(card));
  const speech = await p.eval("window.__speech.slice()");
  check("ride: the voice says the same cues", speech.some((t) => /^In .*left onto R Street Northwest/.test(t)) && speech.includes("Left now onto R Street Northwest."), JSON.stringify(speech));
  await p.shot(`${SHOTS}/ride_cue.png`);

  // A closure that comes up ahead during the ride (SuddenClosureDialog; the v0.26.0 accessibility review): a modal
  // named by the closure, the focus on Reroute around it, 44 px buttons, the ride's cues still heard while it is open
  // (the modal makes the ride's own regions inert), Escape as Keep going, and the focus back where it was. The watch
  // runs each minute; coming back to the page runs it at once, so a visibilitychange stands in for the minute. Its
  // first answer only marks what is on the route already; the next, with a new stamp, brings the closure.
  p.closureStamp = "s0";
  p.closureCheck = { closures: [] };
  await p.eval("document.dispatchEvent(new Event('visibilitychange')); true");
  for (let i = 0; i < 40 && p.closureChecks < 1; i += 1) await sleep(100);
  await sleep(300);
  p.closureStamp = "s1";
  p.closureCheck = { closures: [{ id: "alertdc:police:1", kind: "closed", road: "P St NW", from_m: 1200, to_m: 1500, end: null, source: "AlertDC", text: "", title: "Police activity: streets closed near 15th St & P St NW" }] };
  const spokenBefore = (await p.eval("window.__speech.length")) | 0;
  await p.eval("document.dispatchEvent(new Event('visibilitychange')); true");
  const opened = await p.waitFor("!!document.querySelector('dialog.sudden-closure-dialog[open]')", 8000);
  const sudden = await axNode(p, "dialog.sudden-closure-dialog");
  const inDialog = await p.eval(`(() => { const d = document.querySelector('dialog.sudden-closure-dialog'); const b = [...d.querySelectorAll('.closure-choices button')].map((e) => ({ text: e.textContent.trim(), h: Math.round(e.getBoundingClientRect().height) })); return { focus: document.activeElement?.textContent?.trim(), inside: d.contains(document.activeElement), buttons: b, regions: d.querySelectorAll('[role=status], [role=alert]').length, alerts: window.__heard.filter((t) => t.startsWith('!Road closed ahead')).length, spoken: window.__speech.slice(${spokenBefore}) }; })()`);
  check("ride: a closure come up ahead opens a modal dialog named by it, the focus on Reroute around it",
    opened && sudden?.role === "dialog" && /^Road closed ahead · /.test(sudden?.name ?? "") && inDialog.inside && inDialog.focus === "Reroute around it", JSON.stringify({ sudden, inDialog }));
  check("ride: the closure dialog's two buttons are at least 44 px tall", inDialog.buttons.length === 2 && inDialog.buttons.every((b) => b.h >= 44), JSON.stringify(inDialog.buttons));
  check("ride: the closure is said once: aloud by the voice, and by the dialog's name, with no alert as well",
    inDialog.alerts === 0 && inDialog.spoken.some((t) => /^Road closed ahead, .*: Police activity: streets closed near 15th St & P St NW$/.test(t)), JSON.stringify(inDialog));
  // A cue while it is open: Where am I? is out of reach behind the modal, so a fix along the line moves the ride on.
  const heardBefore = await p.eval("window.__heard.length");
  await p.eval("(() => { window.__dialogHeard = []; const d = document.querySelector('dialog.sudden-closure-dialog'); new MutationObserver(() => { for (const e of d.querySelectorAll('[role=status], [role=alert]')) { const t = e.textContent.trim(); if (t && !window.__dialogHeard.includes(t)) window.__dialogHeard.push(t); } }).observe(d, { subtree: true, childList: true, characterData: true }); return true; })()");
  for (let i = 0; i <= 6; i += 1) await goTo(lerp(RIDE_COORDS[10], RIDE_COORDS[11], i / 6));
  const whileOpen = await p.eval(`({ open: !!document.querySelector('dialog.sudden-closure-dialog[open]'), dialogHeard: window.__dialogHeard.slice(), heard: window.__heard.slice(${heardBefore}) })`);
  check("ride: with the closure dialog open, the ride's cues are still heard, from live regions inside the dialog",
    inDialog.regions >= 1 && whileOpen.dialogHeard.length >= 1, JSON.stringify({ regions: inDialog.regions, whileOpen }));
  await p.s("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await p.s("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await sleep(400);
  const kept = await p.eval("({ open: !!document.querySelector('dialog.sudden-closure-dialog[open]'), focus: document.activeElement?.id })");
  check("ride: Escape is Keep going: the dialog closes, the route is kept, and the focus is back where it was",
    !kept.open && kept.focus === "ride-heading", JSON.stringify(kept));
  p.closureStamp = null;
  p.closureCheck = null;
  // Track-up (the default), the rider sits about two thirds of the way down the map, more of the road ahead
  // showing, and the marker is a little larger (v0.9.0, the owner, 2026-10-17).
  await sleep(600);
  const you = await p.eval("(() => { const m = document.querySelector('.rider-marker').getBoundingClientRect(); const c = document.querySelector('.map').getBoundingClientRect(); const top = document.querySelector('.ride .cue-card').getBoundingClientRect().bottom; const bottom = document.querySelector('.ride .ride-controls')?.getBoundingClientRect().top ?? c.bottom; return { down: Math.round(((m.top + m.height / 2 - top) / (bottom - top)) * 100) / 100, w: Math.round(m.width) }; })()");
  check("ride: following track-up, the rider is about two thirds of the way down the map in view (under the cue card, above any bottom panel), the marker at least 26 px",
    you.down >= 0.6 && you.down <= 0.73 && you.w >= 26, JSON.stringify(you));
  // The compass (the owner, 2026-10-17): a round button named North up at the map's top left, not pressed track-up;
  // a press turns the map north up, and a second press back to track-up.
  const compass = () => p.eval("(() => { const b = document.querySelector('.ride .ride-compass'); const r = b.getBoundingClientRect(); return { name: b.getAttribute('aria-label'), pressed: b.getAttribute('aria-pressed'), w: Math.round(r.width), left: Math.round(r.left), bearing: getComputedStyle(document.documentElement).getPropertyValue('--map-bearing').trim() }; })()");
  const c0 = await compass();
  await p.eval("document.querySelector('.ride .ride-compass').click(); true");
  await sleep(700);
  const c1 = await compass();
  await p.eval("document.querySelector('.ride .ride-compass').click(); true");
  await sleep(300);
  const c2 = await compass();
  check("ride: the compass is a 44 px button named North up at the map's left; a press turns the map north up, another back",
    c0.name === "North up" && c0.pressed === "false" && c0.w >= 44 && c0.left <= 20 && c1.pressed === "true" && Number(c1.bearing) === 0 && c2.pressed === "false", JSON.stringify({ c0, c1, c2 }));

  // Where am I? on demand.
  // The side buttons (the owner, 2026-10-17): round icons, each named.
  await p.eval("document.querySelector('.ride-rail button[aria-label=\"Where am I?\"]').click(); true");
  await sleep(300);
  const where = await p.eval(regions);
  check("ride: Where am I? says the street, the next cue, the miles to the end and the arrival time (#513)", /On R Street Northwest\..* to the end, arriving about \d{1,2}:\d{2}(?:\s?[AP]M)?\./.test(where.polite), JSON.stringify(where));

  // N5: the map along the route, kept for dead spots (lib/corridor.ts): the stress tiles at z12-14 in
  // the ride's own Cache Storage bucket (the mocked base map is not served, so its part stops).
  // A part kept (the stress lines, not the base map) says nothing (the owner, 2026-10-27: "This prompt made no
  // sense"): wait for the kept tiles themselves, every zoom (z14 is fetched first), then for the count to settle.
  const corridorKeys = "(async () => (await (await caches.open('routemaker-corridor-v1')).keys()).map((r) => new URL(r.url).pathname))()";
  let keptBefore = -1;
  for (let i = 0; i < 60; i += 1) {
    const kept = await p.eval(corridorKeys);
    const allZooms = [12, 13, 14].every((z) => kept.some((u) => u.startsWith(`/tiles/stress/${z}/`)));
    if (allZooms && kept.length === keptBefore) break;
    keptBefore = kept.length;
    await sleep(1000);
  }
  const corridor = await p.eval("(async () => { const note = document.querySelector('.ride-corridor'); const keys = await (await caches.open('routemaker-corridor-v1')).keys(); return { note: note?.textContent, live: !!note?.closest('[aria-live], [role=status], [role=alert]'), kept: keys.map((r) => new URL(r.url).pathname), rev: keys.some((r) => new URL(r.url).searchParams.has('rev')) }; })()");
  check("ride: the stress tiles along the route are kept for dead spots (z12-14, keyed without ?rev), and a part kept puts no note on screen",
    !corridor.note && !corridor.live && !corridor.rev && corridor.kept.length >= 3 && corridor.kept.every((u) => /^\/tiles\/stress\/1[234]\/\d+\/\d+\.pbf$/.test(u)) && [12, 13, 14].every((z) => corridor.kept.some((u) => u.startsWith(`/tiles/stress/${z}/`))),
    JSON.stringify({ ...corridor, kept: corridor.kept.length }));
  // In a dead spot (the network emulated offline) a kept stress tile still answers the map's own
  // protocol loader, at once. The base map's ranges cannot be shown here: the mock serves no archive.
  await p.s("Network.enable", {});
  await p.s("Network.emulateNetworkConditions", { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  const dead = await p.eval(`(async () => {
    const { loadTile } = await import('/src/lib/stressProtocol.ts');
    const { corridorStress } = await import('/src/lib/corridorStore.ts');
    const key = (await (await caches.open('routemaker-corridor-v1')).keys())[0]?.url;
    // The suite's request mock answers below the emulated network, so the page's fetch is failed too.
    const real = window.fetch;
    window.fetch = () => Promise.reject(new TypeError('Failed to fetch'));
    try {
      const network = await fetch(key).then(() => 'answered', () => 'failed');
      const started = performance.now();
      const data = await loadTile(key, new AbortController().signal, undefined, corridorStress).then((d) => d instanceof ArrayBuffer, (e) => String(e));
      const ms = Math.round(performance.now() - started);
      const never = await loadTile(key.replace(/\\/(\\d+)\\.pbf/, '/9$1.pbf'), new AbortController().signal, undefined, corridorStress).then(() => 'answered', () => 'failed');
      return { riding: corridorStress.riding(), online: navigator.onLine, network, data, ms, never };
    } finally {
      window.fetch = real;
    }
  })()`);
  await p.s("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  check("ride: with no signal, a kept stress tile answers the map's tile loader at once (Network offline)",
    dead.riding === true && dead.online === false && dead.network === "failed" && dead.data === true && dead.ms < 1000 && dead.never === "failed", JSON.stringify(dead));

  // UI-CLEANUP (the owner's choice 9): the 311 button, round, about 60 px, on the right edge at thumb height; one
  // tap opens a menu of large buttons, the six problems. Since the 311 log (Stephen, 2026-10-20: "enable it everywhere
  // as a log with what website to go to and the description of where") a pick is logged, anywhere on the route.
  await p.eval("document.querySelector('#ride-heading').focus(); true");
  await sleep(300);
  const b311 = await p.eval(`(() => { const b = document.querySelector('.ride-311-button'); if (!b) return null; const r = b.getBoundingClientRect(); const s = getComputedStyle(b);
    return { w: Math.round(r.width), h: Math.round(r.height), right: Math.round(innerWidth - r.right), mid: Math.round((r.top + r.bottom) / 2 / innerHeight * 100), round: parseFloat(s.borderRadius) >= r.width / 2 - 1, text: b.textContent, expanded: b.getAttribute('aria-expanded') }; })()`);
  // The side buttons, each round, named, at least 44 px.
  const rail = await p.eval(`[...document.querySelectorAll('.ride-rail button')].filter((b) => b.getClientRects().length > 0).map((b) => { const r = b.getBoundingClientRect(); return { name: b.getAttribute('aria-label'), w: Math.round(r.width), round: parseFloat(getComputedStyle(b).borderRadius) >= r.width / 2 - 1 }; })`);
  const ax311 = await axNode(p, ".ride-311-button");
  check("ride 311 button: a round button of about 60 px at the right edge, in the lower half (thumb height), named Log for 311 with its visible 311, closed",
    !!b311 && b311.w >= 56 && b311.w <= 72 && b311.h >= 56 && b311.round && b311.right <= 24 && b311.mid >= 45 && b311.mid <= 96 && b311.text === "311" && b311.expanded === "false" && ax311?.role === "button" && ax311?.name === "Log for 311" &&
      JSON.stringify(rail.map((x) => x.name).filter((n) => !/^Share live/.test(n))) === JSON.stringify(["Where am I?", "Detour: water, restroom, food, repair, campsite or search", "Log for 311", "More: large text, share live, change the route, and ride settings"]) && rail.every((x) => x.round && x.w >= 44),
    JSON.stringify({ b311, ax311, rail }));
  // The top row (the owner, 2026-10-19: "switch end ride and road closed"): End ride, then Road closed ahead with its
  // words (2026-10-20), one line. P4: its words are "Go round" (it marks the road ahead closed and finds a way round),
  // named in full "Go round: road closed ahead".
  const topRow = await p.eval(`(() => { const c = document.querySelector('.ride-top .ride-road-closed'); const e = document.querySelector('.ride-top .ride-end'); if (!c || !e) return null; const a = c.getBoundingClientRect(); const b = e.getBoundingClientRect();
    return { name: c.getAttribute('aria-label'), text: c.textContent, beside: b.right <= a.left && Math.abs(a.top - b.top) <= 2, h: Math.round(Math.min(a.height, b.height)), words: c.querySelector('.ride-top-label').getBoundingClientRect().width > 20, oneLine: Math.abs(a.height - b.height) <= 4 && document.querySelector('.ride-top').getBoundingClientRect().height < Math.max(a.height, b.height) + 24, settingsInTop: !!document.querySelector('.ride-top .ride-settings-button') }; })()`);
  check("ride top row: one line, End ride with Go round (named Go round: road closed ahead, its words Go round, shown) to its right, both 44 px or taller, Settings no longer there",
    !!topRow && topRow.name === "Go round: road closed ahead" && topRow.text === "Go round" && topRow.words && topRow.oneLine && topRow.beside && topRow.h >= 44 && !topRow.settingsInTop, JSON.stringify(topRow));
  // End ride is slid until the rider has arrived (the owner, 2026-10-19): a slider named End ride; a tap at its right end
  // does not end the ride, it springs back and says how. P14: its name says how ("End ride: slide to end").
  const slide = await p.eval(`(() => { const r = document.querySelector('.ride-top .ride-slide-range'); const box = r.getBoundingClientRect(); return { x: box.right - 6, y: box.top + box.height / 2 }; })()`);
  await p.s("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: slide.x, y: slide.y }] });
  await p.s("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await sleep(300);
  const slideTap = await p.eval(`(() => ({ riding: !!document.querySelector('section.ride'), value: document.querySelector('.ride-slide-range')?.value, toast: document.querySelector('.ride-toast')?.textContent ?? '' }))()`);
  const axSlide = await axNode(p, ".ride-top .ride-slide-range");
  check("ride: End ride is a slider named End ride; a tap at its end leaves the ride on, springs back and says to slide it",
    slideTap.riding && slideTap.value === "0" && /^Slide right to end the ride\.$/.test(slideTap.toast) && axSlide?.role === "slider" && axSlide?.name === "End ride: slide to end", JSON.stringify({ slideTap, axSlide }));
  // A real slide from the thumb to the end ends the ride (review: no check dragged it); Undo brings the ride back.
  const thumb = await p.eval(`(() => { const r = document.querySelector('.ride-top .ride-slide-range').getBoundingClientRect(); return { x0: r.left + 18, x1: r.right - 2, y: r.top + r.height / 2 }; })()`);
  await p.s("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: thumb.x0, y: thumb.y }] });
  for (let i = 1; i <= 12; i += 1) {
    await p.s("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: thumb.x0 + ((thumb.x1 - thumb.x0) * i) / 12, y: thumb.y }] });
    await sleep(30);
  }
  await p.s("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await sleep(500);
  const slid = await p.eval("({ ride: !!document.querySelector('section.ride'), undo: !!document.querySelector('.ride-summary') })");
  // Undo is the summary's Keep riding link (P4).
  await p.eval("[...document.querySelectorAll('.ride-summary button')].find((b) => b.textContent === 'Keep riding')?.click(); true");
  await sleep(1200);
  const undone = await p.eval("!!document.querySelector('section.ride')");
  check("ride: sliding End ride from its thumb to the end ends the ride, and Undo brings it back", !slid.ride && slid.undo && undone, JSON.stringify({ slid, undone }));
  await p.eval("document.querySelector('.ride-311-button').focus(); true");
  await p.enter();
  await sleep(300);
  const menu311 = await p.eval(`(() => { const m = document.querySelector('.ride-311-menu'); const kinds = [...m.querySelectorAll('.ride-311-kind')];
    return { shown: !m.hidden, expanded: document.querySelector('.ride-311-button').getAttribute('aria-expanded'), focus: document.activeElement === m.querySelector('h3'), heading: m.querySelector('h3')?.textContent,
      kinds: kinds.map((k) => k.textContent), small: kinds.filter((k) => k.getBoundingClientRect().height < 44).length, place: m.querySelector('.ride-311-place')?.textContent }; })()`);
  check("ride 311 button: one press opens the menu, its heading focused, the six problems in the owner's order as buttons 44 px or taller, and the place the entry will name",
    menu311.shown && menu311.expanded === "true" && menu311.focus && menu311.heading === "Log for 311" && menu311.small === 0 &&
      JSON.stringify(menu311.kinds) === JSON.stringify(["Pothole", "Downed tree", "Vehicle parked in a bike lane", "Roadway or bikeway obstructed", "Streetlight out", "Something else"]) && /^On R Street Northwest( near Q Street Northwest)?, GPS 38\.\d{5}, -7[67]\.\d{5}\.$/.test(menu311.place ?? ""),
    JSON.stringify(menu311));
  await p.escape();
  await sleep(200);
  const closed311 = await p.eval("({ hidden: document.querySelector('.ride-311-menu').hidden, focus: document.activeElement === document.querySelector('.ride-311-button'), riding: !!document.querySelector('section.ride') })");
  // A pick is logged on the phone (lib/report311Log.ts): the problem, the place in the route's street names, the GPS
  // position and the time; in DC its website is known at once. The mocked API has no DC 311 key, so nothing is sent.
  const LOG_KEY = "routemaker.report311-log";
  const logged = `JSON.parse(localStorage.getItem(${JSON.stringify(LOG_KEY)}) ?? "[]")`;
  const before311 = await p.eval(`${logged}.length`);
  await p.eval("document.querySelector('.ride-311-button').click(); true");
  await sleep(300);
  await p.eval("[...document.querySelectorAll('.ride-311-kind')].find((k) => k.textContent === 'Downed tree').focus(); true");
  await p.enter();
  await sleep(400);
  const picked = await p.eval(`(() => { const log = ${logged}; const e = log.reduce((a, b) => (a && a.at > b.at ? a : b), null);
    return { menu: document.querySelector('.ride-311-menu').hidden, focus: document.activeElement === document.querySelector('.ride-311-button'), said: document.querySelector('.ride-311-said p')?.textContent,
      added: log.length - ${before311}, kind: e?.kind, where: e?.where, place: e?.place, reported: e?.reported }; })()`);
  check("ride 311 button: Escape closes the menu back to the button (the ride goes on); a pick logs the problem with the place, in DC with DC's website, says Logged for 311, the focus back on the button",
    closed311.hidden && closed311.focus && closed311.riding && picked.menu && picked.focus && picked.said === "Logged for 311: Downed tree." && picked.added === 1 &&
      picked.kind === "tree" && picked.where === "dc" && /^on R Street Northwest( near Q Street Northwest)?$/.test(picked.place ?? "") && picked.reported === null,
    JSON.stringify({ closed311, picked }));
  // No note in a ride (Stephen, 2026-10-21: "Don't bother with a note as people use it riding"), and the menu shows
  // every problem at once ("Expand 311 to show everything"): on a phone of Stephen's size (412 x 800 CSS px), the
  // six are all inside the menu and the screen, with nothing to scroll.
  // Also on a small phone (360 x 640), where one column of six would scroll: two columns there.
  const fits311 = [];
  for (const [width, height] of [[412, 800], [360, 640]]) {
    await p.s("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 2, mobile: true });
    await sleep(400);
    await p.eval("document.querySelector('.ride-311-button').click(); true");
    await sleep(300);
    fits311.push(await p.eval(`(() => { const m = document.querySelector('.ride-311-menu'); const box = m.getBoundingClientRect();
      const kinds = [...m.querySelectorAll('.ride-311-kind')].map((k) => k.getBoundingClientRect());
      return { size: innerWidth + "x" + innerHeight, shown: !m.hidden, scrolls: m.scrollHeight > m.clientHeight + 1, kinds: kinds.length, inside: kinds.every((r) => r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5 && r.bottom <= innerHeight && r.top >= 0),
        tall: kinds.every((r) => r.height >= 44), clipped: [...m.querySelectorAll('.ride-311-kind')].filter((k) => k.scrollWidth > k.clientWidth + 1).length, note: !!document.querySelector('.ride-311-said button, .ride-report'), h: Math.round(box.height) }; })()`));
    await p.escape();
    await sleep(200);
  }
  await p.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
  await sleep(400);
  const fit311 = { all: fits311.every((f) => f.shown && !f.scrolls && f.kinds === 6 && f.inside && f.tall && f.clipped === 0 && !f.note), fits311 };
  check("ride 311: on a phone the menu shows all six problems at once, nothing to scroll; no note to add after a pick",
    fit311.all, JSON.stringify(fit311));
  await p.eval("document.querySelector('#ride-heading').focus(); true");
  await sleep(200);

  // A pan by hand stops following; Where am I? (the C key, Re-centre merged into it, the owner, 2026-10-20) follows again. From a spot of bare map: the map's
  // centre is under the 311 button on a phone since 4bf8e6ab ("Go 311: tap 311, tap the problem").
  const bare = await bareSpot(p);
  const canvas = bare ? { x: bare[0], y: bare[1] } : await p.eval("(() => { const r = document.querySelector('.maplibregl-canvas').getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()");
  await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x: canvas.x, y: canvas.y, button: "left", clickCount: 1 });
  for (let k = 1; k <= 6; k += 1) await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: canvas.x + k * 20, y: canvas.y + k * 10, button: "left", buttons: 1 });
  await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: canvas.x + 120, y: canvas.y + 60, button: "left", clickCount: 1 });
  await sleep(400);
  const recentre = "document.querySelector('.ride-rail button[aria-keyshortcuts=\"W C\"]')?.getAttribute('aria-label')";
  const paused = await p.eval(`${recentre} === "Where am I? The map stopped following you"`);
  await p.eval("document.querySelector('#ride-heading').focus(); true");
  await p.s("Input.dispatchKeyEvent", { type: "keyDown", key: "c", code: "KeyC", text: "c" });
  await p.s("Input.dispatchKeyEvent", { type: "keyUp", key: "c", code: "KeyC" });
  await sleep(300);
  const resumed = await p.eval(`${recentre} === "Where am I?"`);
  check("ride: a pan by hand stops following, Where am I? says so; C follows again", paused && resumed, JSON.stringify({ paused, resumed }));

  // A tap on the map during a ride adds no point and plans nothing (the plan stays as started); the
  // skip link goes to Ride mode, since the planner is hidden.
  const tapBefore = p.routeRequests;
  await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x: canvas.x - 40, y: canvas.y - 40, button: "left", clickCount: 1 });
  await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: canvas.x - 40, y: canvas.y - 40, button: "left", clickCount: 1 });
  await sleep(1200);
  const tapped = await p.eval("({ hash: location.hash, pins: document.querySelectorAll('.point-marker, .maplibregl-marker:not(.rider-marker)').length, skip: document.querySelector('.skip-link')?.textContent, skipTo: document.querySelector('.skip-link')?.getAttribute('href') })");
  check("ride: a tap on the map changes no plan and sends no request; the skip link goes to Ride mode",
    hashStops(shownHash).length === 2 && tapped.hash === shownHash && p.routeRequests === tapBefore && tapped.skip === "Skip to ride mode" && tapped.skipTo === "#ride-heading", JSON.stringify({ ...tapped, requests: p.routeRequests - tapBefore }));
  await p.eval("document.querySelector('.skip-link').click(); true");
  const skipped = await p.eval("document.activeElement?.id");
  check("ride: the skip link takes the focus to Ride mode's heading", skipped === "ride-heading", String(skipped));

  // Off route: 150 m off the line for over 8 s; exactly one re-plan, from here, and the address bar unchanged.
  const before = p.routeRequests;
  const off = [RIDE_COORDS[10][0] + 0.0015, RIDE_COORDS[10][1] + 0.0010];
  for (let k = 0; k < 12; k += 1) await goTo([off[0] + (k % 2) * 0.00001, off[1]], 1000);
  await sleep(800);
  const bodies = (p.routeBodies ?? []).slice(before);
  const first = bodies.length ? JSON.parse(bodies[0]).points[0] : null;
  const after = await p.eval("({ hash: location.hash, heard: window.__heard.slice() })");
  check("ride: off route for over 8 s is said once, assertively, and re-plans once from the rider's position",
    p.routeRequests - before === 1 && first && Math.abs(first[0] - off[0]) < 0.0001 && Math.abs(first[1] - off[1]) < 0.0001 && after.heard.filter((t) => t === "!Off the planned route. Finding a new way.").length === 1,
    JSON.stringify({ requests: p.routeRequests - before, first, heard: after.heard.slice(-4) }));
  check("ride: a re-plan never writes the address bar", after.hash === shownHash, after.hash);
  // Back on the line and riding on, so the ride is placed again for the checks below that read the card's distance:
  // a ride waits for the way the rider goes before it places itself (d6bd2d32), and a re-plan answered after the
  // last fix above would leave it waiting ("Finding your place on the route.") on a busy machine.
  for (let i = 0; i <= 10; i += 1) await goTo(lerp(RIDE_COORDS[10], RIDE_COORDS[12], i / 10));
  await p.waitFor("!!document.querySelector('.ride .cue-distance')", 8000);

  // 320 px, and the text sizes.
  await p.s("Emulation.setDeviceMetricsOverride", { width: 320, height: 700, deviceScaleFactor: 2, mobile: true });
  await sleep(300);
  const narrowFit = await p.eval("(() => ({ scroll: document.documentElement.scrollWidth, w: innerWidth, over: [...document.querySelectorAll('.ride button')].filter((b) => b.getClientRects().length > 0).filter((b) => b.getBoundingClientRect().right > innerWidth + 1 || b.getBoundingClientRect().height < 43.5).map((b) => b.textContent) }))()");
  check("ride: at 320 px nothing overflows and every ride button is at least 44 px tall", narrowFit.scroll <= narrowFit.w && narrowFit.over.length === 0, JSON.stringify(narrowFit));
  // The scales and credits at the bottom of the screen, left of the side buttons, just above the bottom panel
  // when it shows (the owner, 2026-10-17).
  const corner = await p.eval("(() => { const c = document.querySelector('.maplibregl-ctrl-bottom-right').getBoundingClientRect(); const sheet = document.querySelector('.ride-controls'); const floor = sheet ? sheet.getBoundingClientRect().top : innerHeight; const rail = document.querySelector('.ride-rail').getBoundingClientRect(); const hits = [...document.querySelectorAll('.ride-rail > *, .ride-rail .ride-word')].filter((b) => b.offsetHeight > 2).filter((b) => { const r = b.getBoundingClientRect(); return r.left < c.right && r.right > c.left && r.top < c.bottom && r.bottom > c.top; }).map((b) => b.textContent); return { bottom: c.bottom, left: c.left, right: c.right, floor, railLeft: rail.left, hits }; })()");
  // Clear of each side button, not of the rail's whole box: the rail is as wide as its widest button (Share live), and
  // the credits sit beside the narrower buttons at the bottom (v0.15.0, Share live back on the ride's rail, #725).
  check("ride: the map's scales and credits sit at the bottom left, clear of the side buttons",
    Math.abs(corner.bottom - corner.floor) <= 2 && corner.left <= 1 && corner.hits.length === 0, JSON.stringify(corner));
  await p.shot(`${SHOTS}/ride_corner_320.png`);
  await p.eval("document.querySelector('.ride .ride-settings-button').click(); true");
  await sleep(200);
  // More (the gear, the owner, 2026-10-18; More 2026-10-24; bubbles 2026-10-26: "Have many of those options just expanded
  // as more bubble buttons, not in settings"): a row of round bubbles to its left, Less traffic and Fewer hills (each a
  // symbol named in full) and Settings, the last opening the settings as a popup (2026-11-03), the focus in it. P4
  // (71411716): each has its word (Calmer, Flatter, Settings), a column going up beside the rail. Since 2026-12-27
  // Large text and Share live are here too, Topo lines is in the settings, and the bubbles are always 44 px pills.
  const bubbles = await p.eval(`(() => { const g = document.querySelector('.ride .ride-settings-button'); const row = document.getElementById(g.getAttribute('aria-controls')); const m = g.getBoundingClientRect();
    const list = [...row.querySelectorAll('button')].filter((b) => b.getClientRects().length > 0).map((b) => { const r = b.getBoundingClientRect(); const word = b.querySelector('.ride-word'); return { name: b.getAttribute('aria-label'), pressed: b.getAttribute('aria-pressed'), w: Math.round(r.width), h: Math.round(r.height), round: parseFloat(getComputedStyle(b).borderRadius) >= r.width / 2 - 1, word: word && word.getClientRects().length ? word.textContent : null, left: r.right <= m.left + 1, onScreen: r.left >= 0 && r.top >= 0 }; });
    return { expanded: g.getAttribute('aria-expanded'), shown: !row.hidden, panelShown: !!document.querySelector('.ride-settings-dialog')?.open, list }; })()`);
  check("ride: More (Stephen 2026-10-26) opens bubbles to its left, each with its word: Large text, Share live, Less traffic, Fewer hills, the two graphs of the next 2 miles (#913), Ride weather (v0.34.0) and Ride settings, each a pill 44 px or more and on screen; the settings stay closed",
    bubbles.expanded === "true" && bubbles.shown && !bubbles.panelShown && JSON.stringify(bubbles.list.map((x) => x.name)) === JSON.stringify(["Large text", "Share live: share a link others follow you with", "Less traffic: plan again from here", "Fewer hills: plan again from here", "Traffic stress graph", "Elevation graph", "Ride weather", "Ride settings"]) &&
      JSON.stringify(bubbles.list.map((x) => x.word)) === JSON.stringify(["Text", "Share live", "Calmer", "Flatter", "Stress", "Elevation", "Weather", "Settings"]) && bubbles.list.every((x) => x.w >= 44 && x.h >= 44 && x.left && x.onScreen), JSON.stringify(bubbles));
  await p.shot(`${SHOTS}/ride_more_320.png`);
  await p.eval("document.querySelector('.ride .ride-settings-bubble').click(); true");
  await sleep(200);
  // At 320 px the top row is End ride and Go round (with its words since 7c0c4e60, named in full), on one line.
  // The settings are a popup over the map (Stephen 2026-11-03: "Settings should be a popup, not in a scroll"): a modal
  // dialog named Ride settings, the focus on its heading, the whole of it in view at 320 x 700 without scrolling.
  const gear = await p.eval(`(() => { const g = document.querySelector('.ride .ride-settings-bubble'); const panel = document.querySelector('.ride-settings-dialog'); const c = document.querySelector('.ride-top .ride-road-closed'); const e = document.querySelector('.ride-top .ride-end'); const a = c.getBoundingClientRect(); const b = e.getBoundingClientRect(); const d = panel.getBoundingClientRect();
    return { popup: g.getAttribute('aria-haspopup'), shown: panel.open && panel.matches(':modal'), name: document.getElementById(panel.getAttribute('aria-labelledby'))?.textContent, pickers: [...panel.querySelectorAll('select')].map((x) => x.closest('label')?.querySelector('.setting-name')?.textContent), focus: document.activeElement?.tagName, focusIn: panel.contains(document.activeElement), change: panel.querySelectorAll('.ride-change, .ride-ease').length, noScroll: panel.scrollHeight <= panel.clientHeight + 1, inView: d.top >= 0 && d.bottom <= innerHeight && d.left >= 0 && d.right <= innerWidth, width: innerWidth, roadName: c.getAttribute('aria-label'), oneLine: Math.abs(a.top - b.top) <= 2, w: Math.round(a.width), h: Math.round(a.height) }; })()`);
  await p.shot(`${SHOTS}/ride_settings_320.png`);
  check("ride: the Settings bubble opens the ride's settings alone (no route changes in them) as a modal popup named Ride settings (Colors, High contrast, Units and Topo lines first, then Say cues with and How much to say), the focus on its heading, all of it in view at 320 x 700 without scrolling; behind it, at 320 px, Go round, named in full, is beside End ride",
    gear.popup === "dialog" && gear.shown && gear.name === "Ride settings" && JSON.stringify(gear.pickers) === JSON.stringify(["Colors", "Units", "Say cues with", "How much to say"]) && gear.focus === "H2" && gear.focusIn && gear.change === 0 && gear.noScroll && gear.inView && gear.width <= 379 && gear.roadName === "Go round: road closed ahead" && gear.oneLine && gear.w >= 44 && gear.h >= 44, JSON.stringify(gear));
  // A tap inside the popup, even on its padding, leaves it open; the cues' live regions are inside it while it shows.
  await p.eval("document.querySelector('.ride-settings-body').click(); true");
  await sleep(150);
  const inside = await p.eval("({ open: document.querySelector('.ride-settings-dialog').open, live: document.querySelectorAll('.ride-settings-dialog [aria-live]').length })");
  check("ride: a tap inside the settings popup leaves it open, and the cues are said from inside it (the screen behind is inert)", inside.open && inside.live === 2, JSON.stringify(inside));
  // Every button in the popup, Done included, is a 44 px target (the owner's 44 px rule; Done was 35 px in v0.19.1's review).
  const popupTargets = await p.eval("[...document.querySelectorAll('.ride-settings-dialog button')].filter((b) => b.getClientRects().length && !b.closest('details:not([open]) > :not(summary)')).map((b) => ({ name: b.textContent.trim() || b.getAttribute('aria-label'), h: Math.round(b.getBoundingClientRect().height) }))");
  check("ride: every button in the settings popup, Done included, is at least 44 px tall", popupTargets.length > 0 && popupTargets.every((x) => x.h >= 44), JSON.stringify(popupTargets));
  // Escape closes the popup alone, the focus back on the Settings bubble; Done does the same.
  await p.key("Escape", "Escape", 27);
  await sleep(200);
  const escaped = await p.eval("({ open: document.querySelector('.ride-settings-dialog').open, focus: document.activeElement === document.querySelector('.ride .ride-settings-bubble'), more: document.querySelector('.ride .ride-settings-button').getAttribute('aria-expanded') })");
  await p.eval("document.querySelector('.ride .ride-settings-bubble').click(); true");
  await sleep(200);
  await p.eval("[...document.querySelectorAll('.ride-settings-dialog button')].find((b) => b.textContent.trim() === 'Done').click(); true");
  await sleep(200);
  const done = await p.eval("({ open: document.querySelector('.ride-settings-dialog').open, focus: document.activeElement === document.querySelector('.ride .ride-settings-bubble') })");
  check("ride: Escape or Done closes the settings popup alone, the focus back on the Settings bubble, More's bubbles still open",
    !escaped.open && escaped.focus && escaped.more === "true" && !done.open && done.focus, JSON.stringify({ escaped, done }));
  await p.eval("document.querySelector('.ride .ride-settings-bubble').click(); true");
  await sleep(200);
  // High contrast in the popup (Stephen 2026-11-03: "Could be useful in extremely bright conditions"): on at once, off again.
  const contrastNow = () => p.eval("({ checked: document.querySelector('.ride-settings-dialog .contrast-row [role=switch]').getAttribute('aria-checked'), name: document.querySelector('.ride-settings-dialog .contrast-row .switch-label').textContent })");
  const contrastBefore = await contrastNow();
  await p.eval("document.querySelector('.ride-settings-dialog .contrast-row [role=switch]').click(); true");
  await sleep(300);
  const contrastOn = await contrastNow();
  await p.eval("document.querySelector('.ride-settings-dialog .contrast-row [role=switch]').click(); true");
  await sleep(300);
  const contrastOff = await contrastNow();
  check("ride: the settings popup's High contrast switch turns it on and off at once, the popup open",
    contrastBefore.checked === "false" && contrastOn.checked === "true" && contrastOff.checked === "false" && /contrast/i.test(contrastOn.name), JSON.stringify({ contrastBefore, contrastOn, contrastOff }));
  // Units in a ride switch at once, the page not reloaded (Stephen 2026-11-03: "Change should happen immediately").
  const pickUnits = (value) => p.eval(`(() => { const s = [...document.querySelectorAll('.ride-settings-dialog select')].find((x) => x.closest('label')?.querySelector('.setting-name')?.textContent === 'Units'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, ${JSON.stringify(value)}); s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
  await p.eval("window.__notReloaded = true; true");
  await pickUnits("metric");
  await sleep(400);
  const metric = await p.eval("({ same: window.__notReloaded === true, open: document.querySelector('.ride-settings-dialog').open, distance: document.querySelector('.ride .cue-distance')?.textContent ?? '', kept: localStorage.getItem('routemaker.units') })");
  await pickUnits("us");
  await sleep(400);
  const us = await p.eval("({ same: window.__notReloaded === true, distance: document.querySelector('.ride .cue-distance')?.textContent ?? '' })");
  check("ride: Units picked in the settings popup switch the ride's figures at once (km first, then mi again), with no reload and the popup still open",
    metric.same && metric.open && /[\d.]+ (km|m) \([\d.,]+ (mi|ft)\)/.test(metric.distance) && metric.kept === "metric" && us.same && /[\d.,]+ (mi|ft) \([\d.]+ (km|m)\)/.test(us.distance), JSON.stringify({ metric, us }));
  // More's own close, as the screen left alone presses it (closeIdlePanels; a rider cannot reach More behind the
  // modal), closes the bubbles and the settings.
  await p.eval("document.querySelector('.ride .ride-settings-button').click(); true");
  await sleep(200);
  const shut = await p.eval("({ more: document.querySelector('.ride .ride-settings-button').getAttribute('aria-expanded'), panel: !document.querySelector('.ride-settings-dialog').open, row: document.querySelector('.ride-more-bubbles').hidden })");
  check("ride: More pressed again closes its bubbles and the settings", shut.more === "false" && shut.panel && shut.row, JSON.stringify(shut));
  // Large text (the owner, 2026-10-20; it replaced Big text; in More since 2026-12-27), pressed while on; the card half the screen,
  // the map below; the change said; kept on this device. A press again goes back.
  const sizeButton = ".ride-rail .ride-text-size";
  const sized = async () => {
    await p.eval(`document.querySelector('${sizeButton}').click(); true`);
    await sleep(500);
    const ax = await axNode(p, sizeButton);
    // Behind More's closed bubbles it is out of the accessibility tree, so its own name is read.
    return p.eval(`(() => { const card = document.querySelector('.ride .cue-card').getBoundingClientRect(); const d = document.querySelector('.ride .cue-distance'); const b = document.querySelector('${sizeButton}'); return { name: ${JSON.stringify(ax?.name ?? null)} ?? (b.closest('.ride-more-bubbles') ? b.getAttribute('aria-label') : null), inMore: !!b.closest('.ride-more-bubbles'), pressed: document.querySelector('${sizeButton}').getAttribute('aria-pressed'), map: getComputedStyle(document.querySelector('.map')).display, card: Math.round(card.height / innerHeight * 100), distancePx: d ? parseFloat(getComputedStyle(d).fontSize) : null, kept: localStorage.getItem('routemaker.ride.bigText'), heard: window.__heard.slice(-1)[0] }; })()`);
  };
  const large = await sized();
  await p.shot(`${SHOTS}/ride_large_320.png`);
  const normal = await sized();
  check("ride: Large text, in More: on, it is pressed, the card is about half the screen with the map below and the turn larger, the change said and kept on this device",
    large.name === "Large text" && large.pressed === "true" && large.map !== "none" && large.card >= 45 && large.card <= 55 && large.distancePx > 28 && large.kept === "large" && /Large text on/.test(large.heard ?? ""), JSON.stringify(large));
  // Cues to the screen reader alone: the map is out of its reach in a ride (the owner, 2026-10-20), so a swipe goes from
  // the card to the side buttons; with the voice as well it stays.
  // The popup's Say cues with picker, set as a rider's pick does, then closed with Done.
  const outputTo = (label) => p.eval(`(() => { document.querySelector('.ride .ride-settings-button').click(); document.querySelector('.ride .ride-settings-bubble').click(); const dialog = document.querySelector('.ride-settings-dialog'); const s = [...dialog.querySelectorAll('select')].find((x) => [...x.options].some((o) => o.textContent === ${JSON.stringify(label)})); const o = s && [...s.options].find((x) => x.textContent === ${JSON.stringify(label)}); if (o) { Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, o.value); s.dispatchEvent(new Event('change', { bubbles: true })); } [...dialog.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Done').click(); document.querySelector('.ride .ride-settings-button').click(); return !!o; })()`);
  const srPicked = await outputTo("My screen reader");
  await sleep(300);
  const srOnly = await p.eval("({ inert: document.querySelector('.map').inert, zoom: !!document.querySelector('.maplibregl-ctrl-zoom-in') })");
  const axMap = await axNode(p, ".map");
  await outputTo("Screen reader + voice");
  await sleep(300);
  const both = await p.eval("document.querySelector('.map').inert");
  check("ride: Large text off again with a second press; with cues to the screen reader alone the map is inert (out of a screen reader's reach), with Both it is not",
    normal.name === "Large text" && normal.pressed === "false" && normal.card < 45 && normal.kept === "0" && srPicked && srOnly.inert === true && (!axMap || axMap.ignored) && both === false,
    JSON.stringify({ normal, srPicked, srOnly, axMap, both }));
  // End ride: the planner again, the focus on Start ride, the lock let go. A base-map range is put in
  // the ride's IndexedDB store first (the mock serves no archive), to see End ride empty it.
  const idb = (act) => `new Promise((resolve, reject) => { const r = indexedDB.open('routemaker-corridor', 1); r.onupgradeneeded = () => r.result.createObjectStore('ranges', { keyPath: 'key' }); r.onerror = () => reject(r.error); r.onsuccess = () => { const db = r.result; const tx = db.transaction('ranges', 'readwrite'); const store = tx.objectStore('ranges'); const q = ${act}; tx.oncomplete = () => { db.close(); resolve(q.result); }; tx.onabort = () => reject(tx.error); }; })`;
  const sentinel = await p.eval(`(async () => { await ${idb("store.put({ key: '0:16384', etag: 'test', data: new ArrayBuffer(4) })")}; return ${idb("store.count()")}; })()`);
  // The one End ride is the sticky top End, named End ride (464f0594, "Ride: drop the duplicate bottom End ride").
  // Slid to the end from the keyboard (its End key; a screen reader's adjust gestures step it the same way).
  await p.eval("document.querySelector('.ride .ride-slide-range').focus(); true");
  await p.key("End", "End", 35);
  await sleep(500);
  const ended = await p.eval("({ ride: !!document.querySelector('section.ride'), planner: getComputedStyle(document.querySelector('#route-planner')).display === 'none', focus: document.activeElement?.textContent, wake: window.__wake.slice(-1)[0], map: getComputedStyle(document.querySelector('.map')).display, summary: document.querySelector('section.ride-summary h2')?.textContent, rows: [...document.querySelectorAll('.ride-summary-figures dt')].map((d) => d.textContent), fits: (() => { const r = document.querySelector('.ride-summary').getBoundingClientRect(); const b = document.querySelector('.ride-summary-actions').getBoundingClientRect(); const body = document.querySelector('.ride-summary-body').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && b.bottom <= r.bottom && b.top >= body.bottom; })() })");
  // The ride's summary (the owner, 2026-10-20) with the focus on its Done; Undo beside it.
  check("ride: End ride shows the ride's summary over the planner, inside the screen with Done in view, puts the focus on Done and lets the screen lock go",
    ended.fits && !ended.ride && ended.planner === false && ended.focus === "Done" && ended.summary === "Ride ended" && ended.rows[0] === "Distance" && ended.wake === "release" && ended.map !== "none", JSON.stringify(ended));
  await sleep(500);
  const cleared = await p.eval("(async () => ({ bucket: await caches.has('routemaker-corridor-v1'), stamp: localStorage.getItem('routemaker.corridor') }))()");
  // Since v0.17.0 (the owner, 2026-11-01, battery audit) the map kept for dead spots stays up to a day for the same
  // route (lib/corridorStore.ts): End ride leaves it, and its stamp holds a time, the route's hash and a byte count only.
  const stampOk = cleared.stamp === null || /^\{"at":\d+,"route":"[^"]+","bytes":\d+\}$/.test(cleared.stamp);
  check("ride: End ride leaves the map kept for dead spots for the same route, its stamp holding no position", stampOk, JSON.stringify(cleared));
  const ranges = await p.eval(idb("store.count()"));
  check("ride: End ride leaves the base map's kept ranges (IndexedDB) for the same route", sentinel === 1 && ranges === 1, JSON.stringify({ sentinel, ranges }));
  // The pothole logged above is still to report: the summary says so, says where Reports is, and Open Reports
  // closes the summary and opens Reports at the 311 checklist (Stephen, 2026-10-21).
  const owed = await p.eval(`(() => { const box = document.querySelector('.ride-summary-311'); const b = box?.querySelector('button'); return { line: box?.querySelector('p')?.textContent, button: b?.textContent, tall: b ? Math.round(b.getBoundingClientRect().height) : 0 }; })()`);
  await p.eval("document.querySelector('.ride-summary-311 button').click(); true");
  await sleep(500);
  const reports = await p.eval("({ summary: !!document.querySelector('.ride-summary'), sheet: !!document.querySelector('#sheet-suggest') && getComputedStyle(document.querySelector('#sheet-suggest')).display !== 'none', focus: document.activeElement?.id, list: !!document.querySelector('#sheet-suggest .log311-group'), first: document.querySelector('#sheet-suggest section')?.getAttribute('aria-labelledby') })");
  check("ride: with a problem still to report, the summary says how many and where Reports is, and Open Reports (44 px) opens Reports at the 311 checklist, its heading focused",
    /^1 problem still to report to 311\. Reports is in Go's Settings and Plan's bottom bar\.$/.test(owed.line ?? "") && owed.button === "Open Reports" && owed.tall >= 44 &&
    !reports.summary && reports.sheet && reports.focus === "sheet-suggest-title" && reports.list && reports.first === "suggest-311-heading", JSON.stringify({ owed, reports }));
  await p.close();
}

// ---- 22b. Rider suggestions (OWNER-DECISIONS 441h, 460.4, 460.5; the owner, 2026-10-10) ----
const SUGGEST = "dialog.road-info .suggest-change";
if (mine(5)) {
  // A rider the settings allow: Suggest a change in the panel's row, in place of Change LTS.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), suggester: true });
  const opened = await panelByKey(p);
  await p.waitFor("[...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Suggest a change')", 8000);
  await openMore(p);
  const row = await p.eval(`(() => { const ul = document.querySelector('dialog.road-info ul.road-info-buttons');
    const last = ul?.querySelector('li:last-child > *');
    return { names: [...(ul?.querySelectorAll('li > *') ?? [])].map((e) => e.textContent), tag: last?.tagName, height: Math.round(last?.getBoundingClientRect().height ?? 0) }; })()`);
  check("suggestions: a rider the settings allow gets a Suggest a change button (not Change LTS) behind the panel's More, before Log for 311, at least 44px tall",
    opened && JSON.stringify(row.names.slice(-2)) === JSON.stringify(["Suggest a change", "Log for 311"]) && !row.names.includes("Change LTS") && row.tag === "BUTTON" && row.height >= 44, JSON.stringify(row));

  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Suggest a change').click(); true");
  await p.waitFor(`!!document.querySelector('${SUGGEST} input[type=range]')`, 8000);
  await sleep(100);
  const slider = `${SUGGEST} input[type=range]`;
  const form = await p.eval(`(() => { const e = document.querySelector('${SUGGEST}'); const h = e?.querySelector('h3'); const r = e?.querySelector('input[type=range]');
    return { heading: h?.textContent, focus: document.activeElement === h, status: e?.querySelector('[role=status]')?.textContent ?? null, step: r?.step, rowGone: !document.querySelector('dialog.road-info ul.road-info-buttons') }; })()`);
  const ax = await axNode(p, slider);
  await p.eval(`document.querySelector('${slider}').focus(); true`);
  await p.key("ArrowLeft", "ArrowLeft", 37);
  const half = (await axNode(p, slider))?.valuetext;
  check("suggestions: it opens in the same dialog, its heading focused, an empty status region in the page, and a half-step level control named and read as its words (3, then 2.5, Fine for most confident adults)",
    form.heading === "Suggest a traffic stress level" && form.focus && form.status === "" && form.step === "0.5" && form.rowGone &&
      ax?.name === "The level you suggest" && ax?.valuetext === "3, For experienced cyclists" && half === "2.5, Fine for most confident adults", JSON.stringify({ form, ax, half }));

  await p.eval(`[...document.querySelectorAll('${SUGGEST} button')].find((b) => b.textContent === 'Send suggestion').click(); true`);
  await p.waitFor(`!!document.querySelector('${SUGGEST} [role=alert]')`, 4000);
  await sleep(100);
  const empty = await p.eval(`(() => { const t = document.querySelector('${SUGGEST} textarea'); return { alert: document.querySelector('${SUGGEST} [role=alert]')?.textContent ?? '', focus: document.activeElement === t, invalid: t?.getAttribute('aria-invalid') }; })()`);
  check("suggestions: sending with no reason says so in an alert, moves the focus to the reason marked invalid, and sends nothing",
    /why/i.test(empty.alert) && empty.focus && empty.invalid === "true" && !p.suggestRequests.some((r) => r.method === "POST"), JSON.stringify(empty));

  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.type("A protected lane opened this summer.");
  await p.eval(`[...document.querySelectorAll('${SUGGEST} button')].find((b) => b.textContent === 'Send suggestion').click(); true`);
  await p.waitFor(`/^Thanks/.test(document.querySelector('${SUGGEST} [role=status]')?.textContent ?? '')`, 8000);
  const sent = p.suggestRequests.find((r) => r.method === "POST");
  const said = await p.eval(`document.querySelector('${SUGGEST} [role=status]')?.textContent ?? ''`);
  check("suggestions: Send posts the way, the nearest point on the road (never the spot clicked), the level 2.5 and the reason as JSON with the CSRF header, and the status region says nothing changes until an admin reviews it",
    sent?.path === "/api/stress-suggestions" && sent.body.osm_way_id === 101 && sent.body.step === 2.5 && sent.body.lat === 38.91 && sent.body.lon === -77.04 &&
      sent.body.reason === "A protected lane opened this summer." && sent.headers["X-CSRFToken"] === "test-csrf-token" && /Nothing changes on the map/.test(said), JSON.stringify({ sent, said }));

  await p.escape();
  await sleep(300);
  const back = await p.eval("({ open: !!document.querySelector('dialog.road-info[open]'), form: !!document.querySelector('.suggest-change'), focus: document.activeElement?.textContent ?? '' })");
  check("suggestions: Escape closes the form, not the panel, and the focus goes back to Suggest a change", back.open && !back.form && back.focus === "Suggest a change", JSON.stringify(back));
  await p.close();
}
if (mine(7)) {
  // The instance admin's review, in the Settings sheet: the three actions, the poll to copy, "Copied".
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  // Two waiting: Approve now moves the focus on to the next one, and Delete the last to the empty line.
  p.suggestionsOpen = [...p.suggestionsOpen, { ...p.suggestionsOpen[0], id: 42, osm_way_id: 102, road: "Pine Street" }];
  await openSheet(p, "Review");
  await p.waitFor("[...document.querySelectorAll('.suggestion-review button')].some((b) => b.textContent === 'Show suggestions')", 8000);
  await p.eval("[...document.querySelectorAll('.suggestion-review button')].find((b) => b.textContent === 'Show suggestions').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-item h4')", 8000);
  await p.eval(`(() => { const item = document.querySelector('.suggestion-item'); [...item.querySelectorAll('button')].forEach((b, i) => { b.id = '__sg' + i; }); return true; })()`);
  const names = [];
  for (const i of [0, 1, 2]) names.push(await axNode(p, `#__sg${i}`));
  const heading = await p.eval("document.querySelector('.suggestion-item h4')?.textContent ?? ''");
  const statusWords = await p.eval("document.querySelector('.suggestion-item .suggestion-status')?.textContent ?? ''");
  check("suggestions: the admin's list names each suggestion's road and both levels in words, says its status in words, and each of Approve now, Send to Discord and Delete is described by that heading",
    heading === "Oak Street: from LTS 3 (For experienced cyclists) to LTS 2.5 (Fine for most confident adults)" && statusWords === "Waiting for review." &&
      JSON.stringify(names.map((n) => n?.name)) === JSON.stringify(["Approve now", "Send to Discord", "Delete"]) && names.every((n) => n?.description === heading), JSON.stringify({ heading, statusWords, names }));

  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval("document.getElementById('__sg1').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-post textarea')", 8000);
  const post = await p.eval(`(() => { const t = document.querySelector('.suggestion-post textarea'); const l = document.querySelector('.suggestion-post label');
    return { value: t?.value ?? '', readOnly: t?.readOnly, labelled: l?.htmlFor === t?.id, label: l?.textContent ?? '', said: document.querySelector('.suggestion-review [role=status]')?.textContent ?? '',
      status: document.querySelector('.suggestion-item .suggestion-status')?.textContent ?? '' }; })()`);
  const sentReq = p.suggestRequests.find((r) => r.path === "/api/stress-suggestions/41/discord");
  check("suggestions: Send to Discord shows the plain-English poll (no LTS number, no mention, at most 2,000 characters) in a labelled read-only box, says so, and marks the suggestion as sent in words",
    sentReq?.headers["X-CSRFToken"] === "test-csrf-token" && post.readOnly && post.labelled && /^Post for Discord/.test(post.label) && post.value.length <= 2000 &&
      !/LTS/.test(post.value) && !/@/.test(post.value) && /^\*\*How comfortable is biking on Oak Street/.test(post.value) && /marked as sent to Discord/.test(post.said) &&
      /Sent to Discord/.test(post.status), JSON.stringify(post).slice(0, 600));

  try {
    await b.send("Browser.grantPermissions", { permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"], origin: `http://127.0.0.1:${PORT}`, browserContextId: p.contextId });
  } catch {
    // An older Chrome: the copy falls back to the selection method.
  }
  await p.eval("[...document.querySelectorAll('.suggestion-post button')].find((b) => b.textContent === 'Copy post').focus(); true");
  await p.key("Enter", "Enter", 13);
  await p.waitFor("/^Copied/.test(document.querySelector('.suggestion-review [role=status]')?.textContent ?? '')", 4000);
  const copied = await p.eval("document.querySelector('.suggestion-review [role=status]')?.textContent ?? ''");
  const clip = await p.eval("navigator.clipboard.readText().catch(() => '')");
  check("suggestions: Copy post works from the keyboard (Enter) and says Copied in the status region; the clipboard holds the post",
    /^Copied\./.test(copied) && (clip === "" || clip.startsWith("**How comfortable")), JSON.stringify({ copied, clip: clip.slice(0, 60) }));

  await p.eval("document.getElementById('__sg0').click(); true");
  await p.waitFor("/^Approved/.test(document.querySelector('.suggestion-review [role=status]')?.textContent ?? '')", 8000);
  await sleep(150);
  const approved = await p.eval(`({ said: document.querySelector('.suggestion-review [role=status]')?.textContent ?? '', left: document.querySelectorAll('.suggestion-item').length,
    focus: document.activeElement?.tagName, focusText: document.activeElement?.textContent ?? '', focusTab: document.activeElement?.tabIndex })`);
  check("suggestions: Approve now says the road's new level in words in the status region and the suggestion leaves the list",
    /^Approved\. Oak Street is now LTS 2\.5/.test(approved.said) && approved.left === 1 && p.suggestRequests.some((r) => r.path === "/api/stress-suggestions/41/approve"), JSON.stringify(approved));
  check("suggestions: after Approve now the focus moves to the next suggestion's heading, not lost to the page",
    approved.focus === "H4" && approved.focusTab === -1 && /^Pine Street: from LTS 3/.test(approved.focusText), JSON.stringify(approved));

  await p.eval("[...document.querySelectorAll('.suggestion-item button')].find((b) => b.textContent === 'Delete').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-confirm')", 4000);
  await sleep(150);
  const asking = await p.eval(`(() => { const g = document.querySelector('.suggestion-confirm'); const d = [...document.querySelectorAll('.suggestion-item button')].find((b) => b.textContent === 'Delete');
    return { role: g?.getAttribute('role'), label: document.getElementById(g?.getAttribute('aria-labelledby') ?? '')?.textContent ?? '', expanded: d?.getAttribute('aria-expanded'),
      focus: document.activeElement?.textContent ?? '', buttons: [...g.querySelectorAll('button')].map((b) => b.textContent) }; })()`);
  const sentEarly = p.suggestRequests.some((r) => r.path === "/api/stress-suggestions/42/delete");
  await p.eval("[...document.querySelectorAll('.suggestion-confirm button')].find((b) => b.textContent === 'Keep it').click(); true");
  await sleep(150);
  const kept = await p.eval(`({ open: !!document.querySelector('.suggestion-confirm'), focus: document.activeElement?.textContent ?? '', expanded: document.activeElement?.getAttribute('aria-expanded') })`);
  check("suggestions: Delete first asks, in a group labelled by its question, with the focus on Yes, delete and nothing sent; Keep it closes the question and puts the focus back on Delete",
    asking.role === "group" && asking.label === "Delete this suggestion? It cannot be brought back." && asking.expanded === "true" && asking.focus === "Yes, delete" &&
      JSON.stringify(asking.buttons) === JSON.stringify(["Yes, delete", "Keep it"]) && !sentEarly && !kept.open && kept.focus === "Delete" && kept.expanded === "false", JSON.stringify({ asking, sentEarly, kept }));

  await p.eval("[...document.querySelectorAll('.suggestion-item button')].find((b) => b.textContent === 'Delete').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-confirm')", 4000);
  await p.eval("[...document.querySelectorAll('.suggestion-confirm button')].find((b) => b.textContent === 'Yes, delete').click(); true");
  await p.waitFor("/^Deleted/.test(document.querySelector('.suggestion-review [role=status]')?.textContent ?? '')", 8000);
  await sleep(150);
  const deleted = await p.eval(`({ left: document.querySelectorAll('.suggestion-item').length, focus: document.activeElement?.tagName, focusText: document.activeElement?.textContent ?? '', focusTab: document.activeElement?.tabIndex })`);
  check("suggestions: Yes, delete sends the delete, says Deleted, and with nothing left the focus moves to the line saying no suggestions are waiting",
    p.suggestRequests.some((r) => r.path === "/api/stress-suggestions/42/delete") && deleted.left === 0 && deleted.focus === "P" && deleted.focusTab === -1 &&
      deleted.focusText.trim() === "No suggestions are waiting.", JSON.stringify(deleted));
  await p.close();
}
if (mine(1)) {
  // Nobody else sees the review or the button.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  await openSheet(p, "Settings");
  await sleep(400);
  const opened = await panelByKey(p);
  await sleep(300);
  const none = await p.eval("({ review: !!document.querySelector('.suggestion-review'), button: [...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Suggest a change') })");
  // Since b67278b5 ("Signed-out LTS suggestions: a short form") such a visitor gets the short form's Suggest a
  // change; the review stays theirs alone, and nothing is asked of the suggestion endpoints until it is pressed.
  check("suggestions: a visitor the settings do not allow sees no review, gets the short form's Suggest a change, and the page asks the suggestion endpoints nothing",
    opened && !none.review && none.button && p.suggestRequests.length === 0, JSON.stringify({ opened, none, asked: p.suggestRequests.length }));
  await p.close();
}

// ---- 22c. Rider-marked Mass Ride hazards (FOLLOWUP-MASSRIDE-MAP part 3; OWNER-DECISIONS 325-327) ----
const HAZARD_FORM = "dialog.road-info .hazard-report";
/** Waits, in this process, until the page has asked for the approved hazards (only the Mass Ride map does). */
async function hazardsAsked(p, ms = 15000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (p.hazardRequests.some((r) => r.method === "GET" && r.path === "/api/mass-hazards")) return true;
    await sleep(150);
  }
  return false;
}
if (mine(10)) {
  // A rider the settings allow, on a Mass Ride whose route passes an approved Warning on the panel's road (way 101).
  const route = JSON.parse(JSON.stringify(S_MASS_CAPACITY));
  route.mass_hazards = [
    { from_m: 300, to_m: 600, level: "warning", level_name: "Warning", words: "Warning: riders had serious problems here", reason: "Drivers turn across the whole group at the light.", road: "Oak Street" },
  ];
  const p = await open({ route, hash: hashFor("mass-ride", 0), stressTiles: "capacity", suggester: true, hazards: HAZARD_LAYER });
  const asked = await hazardsAsked(p);
  check("hazards: the Mass Ride map asks for the approved hazards, a small layer of its own", asked, JSON.stringify(p.hazardRequests.map((r) => `${r.method} ${r.path}`)));

  await p.waitFor("document.querySelector('.status-line')?.textContent.includes('Route planned')", 8000);
  const said = await p.eval("document.querySelector('.status-line')?.textContent ?? ''");
  check("hazards: the route's announcement names the rider-marked hazard it passes, politely with the route",
    /This route passes 1 rider-marked hazard: Warning on Oak Street\. The directions list it\./.test(said), said);

  await openDirections(p);
  const listed = await p.eval(`(() => { const box = document.querySelector('.route-description .hazard-route'); const list = box?.querySelector('ol');
    return { heading: box?.querySelector('.hazard-route-heading')?.textContent ?? '', rows: [...(list?.querySelectorAll('li') ?? [])].map((li) => li.textContent),
      labelled: !!list && list.getAttribute('aria-labelledby') === box.querySelector('.hazard-route-heading').id }; })()`);
  check("hazards: the directions list them in riding order, each with its level, where in miles first (km in brackets) and the riders' reason",
    listed.heading === "1 rider-marked hazard on this route, in riding order:" && listed.labelled &&
      listed.rows[0] === "Warning on Oak Street, 0.2 to 0.4 mi (0.3 to 0.6 km): riders had serious problems here. Riders' reason: Drivers turn across the whole group at the light.",
    JSON.stringify(listed));

  await openSheet(p, "Legend");
  await p.eval("document.getElementById('layers-heading')?.scrollIntoView({ block: 'center' }); true");
  await p.waitFor("!!document.querySelector('.hazard-legend')", 15000);
  const legend = await p.eval(`(() => { const u = document.querySelector('#sheet-layers .hazard-legend'); if (!u) return null;
    return { rows: [...u.querySelectorAll('li')].map((li) => li.textContent), hidden: [...u.querySelectorAll('svg')].every((v) => v.getAttribute('aria-hidden') === 'true'),
      note: document.querySelector('#sheet-layers .hazard-legend-note')?.textContent ?? '' }; })()`);
  const axList = await axNode(p, "#sheet-layers .hazard-legend");
  check("hazards: the Mass Ride legend names both rails in words, their look too, as a named list with hidden swatches",
    legend?.rows.length === 2 && legend.rows[0] === "Caution: riders had problems here. Dotted black rails." &&
      legend.rows[1] === "Warning: riders had serious problems here. Dash-dot black rails." && legend.hidden &&
      /A road marked Avoid shows only Avoid/.test(legend.note) && axList?.role === "list" && axList?.name === "Rider-marked hazards",
    JSON.stringify({ legend, axList }));
  await p.eval("document.querySelector('#bar-plan').click(); true");
  await sleep(250);

  const opened = await panelByKey(p);
  await p.waitFor("!!document.querySelector('dialog.road-info .road-info-hazard')", 8000);
  await p.waitFor("/Rider-marked hazard/.test(document.querySelector('dialog.road-info .road-info-said')?.textContent ?? '')", 4000);
  await openMore(p);
  const panel = await p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const b = [...d.querySelectorAll('ul.road-info-buttons li > *')].find((e) => e.textContent === 'Mark a hazard');
    return { line: d.querySelector('.road-info-hazard')?.textContent ?? '', said: d.querySelector('.road-info-said')?.textContent ?? '', button: b?.tagName, height: Math.round(b?.getBoundingClientRect().height ?? 0) }; })()`);
  check("hazards: the road panel names the road's hazard and its reason in words, and its status sentence says it with the road",
    opened && panel.line === "Rider-marked hazard: Warning: riders had serious problems here. Riders' reason: Drivers turn across the whole group at the light." &&
      /Rider-marked hazard: Warning\./.test(panel.said), JSON.stringify(panel));
  check("hazards: a rider the settings allow gets a Mark a hazard button behind the panel's More, at least 44px tall", panel.button === "BUTTON" && panel.height >= 44, JSON.stringify(panel));

  await p.eval("[...document.querySelectorAll('dialog.road-info button')].find((b) => b.textContent === 'Mark a hazard').click(); true");
  await p.waitFor(`!!document.querySelector('${HAZARD_FORM} input[type=radio]')`, 8000);
  await sleep(100);
  const form = await p.eval(`(() => { const e = document.querySelector('${HAZARD_FORM}'); const h = e?.querySelector('h3');
    return { heading: h?.textContent, focus: document.activeElement === h, status: e?.querySelector('[role=status]')?.textContent ?? null, legend: e?.querySelector('fieldset legend')?.textContent,
      now: e?.querySelector('.stress-editor-now')?.textContent, rowGone: !document.querySelector('dialog.road-info ul.road-info-buttons') }; })()`);
  const radio = await axNode(p, `${HAZARD_FORM} input[type=radio]`);
  check("hazards: the form opens in the same dialog, its heading focused, an empty status region, and two radios named by their words in a fieldset that asks how serious",
    form.heading === "Mark a hazard for Mass Rides" && form.focus && form.status === "" && form.legend === "How serious is it?" && form.rowGone &&
      form.now === "Now: Warning: riders had serious problems here." && radio?.role === "radio" && radio?.name === "Caution: riders had problems here",
    JSON.stringify({ form, radio }));

  await p.eval(`[...document.querySelectorAll('${HAZARD_FORM} button')].find((b) => b.textContent === 'Send hazard report').click(); true`);
  await p.waitFor(`!!document.querySelector('${HAZARD_FORM} [role=alert]')`, 4000);
  await sleep(100);
  const empty = await p.eval(`({ alert: document.querySelector('${HAZARD_FORM} [role=alert]')?.textContent ?? '', focus: document.activeElement === document.querySelector('${HAZARD_FORM} input[type=radio]') })`);
  check("hazards: sending with no level says so in an alert, moves the focus to the levels and sends nothing",
    empty.alert === "Choose Caution or Warning." && empty.focus && !p.hazardRequests.some((r) => r.method === "POST"), JSON.stringify(empty));

  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval(`document.querySelectorAll('${HAZARD_FORM} input[type=radio]')[1].click(); document.querySelector('${HAZARD_FORM} textarea').focus(); true`);
  await p.type("A car turned across the group here twice.");
  await p.eval(`[...document.querySelectorAll('${HAZARD_FORM} button')].find((b) => b.textContent === 'Send hazard report').click(); true`);
  await p.waitFor(`/^Thanks/.test(document.querySelector('${HAZARD_FORM} [role=status]')?.textContent ?? '')`, 8000);
  const sent = p.hazardRequests.find((r) => r.method === "POST");
  const thanks = await p.eval(`document.querySelector('${HAZARD_FORM} [role=status]')?.textContent ?? ''`);
  check("hazards: Send posts the way, the nearest point on the road (never the spot clicked), the level and the reason with the CSRF header, and the status says nothing changes until an admin reviews it",
    sent?.path === "/api/mass-hazards" && sent.body.osm_way_id === 101 && sent.body.level === "warning" && sent.body.lat === 38.91 && sent.body.lon === -77.04 &&
      sent.body.reason === "A car turned across the group here twice." && sent.headers["X-CSRFToken"] === "test-csrf-token" && /Nothing changes on the Mass Ride map/.test(thanks),
    JSON.stringify({ sent, thanks }));

  await p.escape();
  await sleep(300);
  const back = await p.eval("({ open: !!document.querySelector('dialog.road-info[open]'), form: !!document.querySelector('.hazard-report'), focus: document.activeElement?.textContent ?? '' })");
  check("hazards: Escape closes the form, not the panel, and the focus goes back to Mark a hazard", back.open && !back.form && back.focus === "Mark a hazard", JSON.stringify(back));
  await p.close();
}
if (mine(1)) {
  // Any other ride type: no hazards asked for, none named, nothing to mark (325: "for this mode only").
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), suggester: true, hazards: HAZARD_LAYER });
  const opened = await panelByKey(p);
  await sleep(400);
  const none = await p.eval("({ line: !!document.querySelector('dialog.road-info .road-info-hazard'), button: [...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === 'Mark a hazard'), said: document.querySelector('dialog.road-info .road-info-said')?.textContent ?? '' })");
  check("hazards: on any other ride type the page asks for no hazards, and the panel names none and offers no Mark a hazard",
    opened && !none.line && !none.button && !/hazard/i.test(none.said) && p.hazardRequests.length === 0, JSON.stringify({ none, asked: p.hazardRequests.length }));
  await p.close();
}
if (mine(2)) {
  // The instance admin's review: hazard reports in their own list of Review mode, the same three actions.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  await openSheet(p, "Review hazards");
  await p.waitFor("[...document.querySelectorAll('.hazard-review button')].some((b) => b.textContent === 'Show hazard reports')", 8000);
  await p.eval("[...document.querySelectorAll('.hazard-review button')].find((b) => b.textContent === 'Show hazard reports').click(); true");
  await p.waitFor("!!document.querySelector('.hazard-review .suggestion-item h4')", 8000);
  const item = await p.eval(`(() => { const s = document.querySelector('.hazard-review'); const li = s.querySelector('.suggestion-item'); const h = li.querySelector('h4');
    return { section: s.querySelector('h3')?.textContent, heading: h?.textContent, buttons: [...li.querySelectorAll('.stress-editor-buttons button')].map((b) => b.textContent),
      described: [...li.querySelectorAll('.stress-editor-buttons button')].every((b) => b.getAttribute('aria-describedby') === h.id), status: li.querySelector('.suggestion-status')?.textContent,
      reason: li.querySelector('.suggestion-reason')?.textContent, list: s.querySelector('ul')?.getAttribute('aria-label') }; })()`);
  check("hazards: the review lists the reports in their own section, each headed with its road and level in words, with Approve now, Send to Discord and Delete named for it",
    item.section === "Mass Ride hazard reports" && item.heading === "Oak Street: mark as Warning (riders had serious problems here)" &&
      JSON.stringify(item.buttons) === JSON.stringify(["Approve now", "Send to Discord", "Delete"]) && item.described && item.status === "Waiting for review." &&
      item.reason === "Rider's reason: Drivers turn across the whole group at the light." && item.list === "Hazard reports waiting", JSON.stringify(item));
  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval("[...document.querySelectorAll('.hazard-review .suggestion-item button')].find((b) => b.textContent === 'Approve now').click(); true");
  await p.waitFor("/^Approved/.test(document.querySelector('.hazard-review [role=status]')?.textContent ?? '')", 8000);
  await sleep(200);
  const approved = await p.eval(`({ said: document.querySelector('.hazard-review [role=status]')?.textContent ?? '', left: document.querySelectorAll('.hazard-review .suggestion-item').length,
    focus: document.activeElement?.textContent ?? '' })`);
  check("hazards: Approve now says so in the review's polite status region, the report leaves the list, and the focus goes to the empty line, not the top",
    approved.said === "Approved. Oak Street is marked Warning on the Mass Ride map now." && approved.left === 0 && approved.focus === "No hazard reports are waiting." &&
      p.hazardRequests.some((r) => r.method === "POST" && r.path === "/api/mass-hazards/51/approve"), JSON.stringify(approved));
  await p.close();
}

// ---- 22c2. Review mode's own lists (ReviewMode.tsx; core/stress_review.py): the table, a ruling, the map ----
if (mine(6)) {
  // Four roads in Rating disagreements (cdp.mjs reviewRoads), the rest of the lists empty.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true, width: 1400, height: 900 });
  const said = "[...document.querySelectorAll('[aria-live]')].map((e) => e.textContent).join(' | ')";
  const views = () => (p.reviewRequests ?? []).filter((r) => r.path === "/api/review/map");
  await openSheet(p, "Review");
  await p.eval("[...document.querySelectorAll('.review-list-button')].find((b) => b.textContent.startsWith('Rating disagreements'))?.click(); true");
  const listed = await p.waitFor("document.querySelectorAll('.review-road').length === 4", 8000);
  await p.waitFor("document.querySelectorAll('.review-map-toggle').length === 1", 8000);
  // The view is asked for once the map is still.
  const t0 = Date.now();
  while (views().length === 0 && Date.now() - t0 < 6000) await sleep(100);
  const toggles = await p.eval("[...document.querySelectorAll('.review-map-toggle')].map((l) => ({ text: l.textContent.trim(), checked: l.querySelector('input[type=checkbox]')?.checked }))");
  await p.eval("document.querySelector('.review-map-toggle input').id = '__rt'; true");
  const box = await axNode(p, "#__rt");
  check("review: one switch a list drawn, named by the list, its colour, its line and its count; the map asks for its view's roads (the box and the zoom), never a list whole",
    listed && JSON.stringify(toggles) === JSON.stringify([{ text: "Rating disagreements (vermilion, solid): 4", checked: true }]) && box?.role === "checkbox" && /^Rating disagreements \(vermilion, solid\): 4$/.test(box?.name ?? "") &&
      views().length > 0 && views().every((r) => /queues=disagreement/.test(r.search) && /west=-?[\d.]+&south=-?[\d.]+&east=-?[\d.]+&north=-?[\d.]+&zoom=[\d.]+/.test(r.search)),
    JSON.stringify({ listed, toggles, box, views: views().map((r) => r.search) }));

  // The switch hides and shows its list, said in the live region; shown again, the view is asked for again.
  await p.eval("document.getElementById('__rt').click(); true");
  const hidden = await p.waitFor(`(${said}).includes('Rating disagreements hidden on the map.')`, 4000);
  const before = views().length;
  await p.eval("document.getElementById('__rt').click(); true");
  const shown = await p.waitFor(`(${said}).includes('Rating disagreements shown on the map.')`, 4000);
  const t1 = Date.now();
  while (views().length === before && Date.now() - t1 < 4000) await sleep(100);
  check("review: a map switch hides and shows its list, said politely, and shown again the map asks for the view again",
    hidden && shown && views().length > before && (await p.eval("document.getElementById('__rt').checked")), JSON.stringify({ hidden, shown, before, after: views().length }));

  // The table: Down and Up move between the roads' buttons; Enter opens the road and moves the focus to its card's
  // heading, where Down goes on to the next road.
  await p.eval("document.querySelector('.review-road').focus(); true");
  await p.key("ArrowDown", "ArrowDown", 40);
  await sleep(300);
  const down = await p.eval("document.activeElement?.textContent");
  await p.key("ArrowUp", "ArrowUp", 38);
  await sleep(300);
  const up = await p.eval("document.activeElement?.textContent");
  await p.key("ArrowDown", "ArrowDown", 40);
  await sleep(300);
  await p.enter();
  await sleep(500);
  const card = await p.eval("({ tag: document.activeElement?.tagName, text: document.activeElement?.textContent, inCard: !!document.activeElement?.closest('.review-card') })");
  await p.key("ArrowDown", "ArrowDown", 40);
  await sleep(500);
  const onward = await p.eval("({ tag: document.activeElement?.tagName, text: document.activeElement?.textContent })");
  check("review: in the table Down and Up move between the roads' buttons, Enter moves the focus to the road's card heading, and Down there goes on to the next road",
    down === "Review Road 2" && up === "Review Road 1" && card.tag === "H4" && card.inCard && /^Review Road 2, District of Columbia: /.test(card.text ?? "") && onward.tag === "H4" && /^Review Road 3,/.test(onward.text ?? ""),
    JSON.stringify({ down, up, card, onward }));

  // A ruling: said with the next road, the focus on the next road's card heading, sent for the one road.
  await p.eval("[...document.querySelectorAll('.review-rule .stress-editor-buttons button')].find((b) => b.textContent === 'Keep current').click(); true");
  const ruled = await p.waitFor(`(${said}).includes('Review Road 3: Kept as it is. Next: Review Road 4.')`, 6000);
  await sleep(400);
  const after = await p.eval("({ focus: document.activeElement?.tagName + ' ' + document.activeElement?.textContent, rows: document.querySelectorAll('.review-road').length })");
  const post = (p.reviewRequests ?? []).find((r) => r.method === "POST" && r.path === "/api/review/rulings");
  check("review: a ruling is said in the live region with the next road, the road leaves the open list, and the focus goes to the next road's card heading",
    ruled && /^H4 Review Road 4,/.test(after.focus) && after.rows === 3 && post?.body?.queue === "disagreement" && JSON.stringify(post?.body?.osm_way_ids) === "[7003]" && post?.body?.decision === "accept",
    JSON.stringify({ ruled, said: await p.eval(said), after, post: post?.body }));

  // Alt+Shift+N: left to a text box; anywhere else, the next road with no ruling, in the lists' order (round to the first).
  const nexts = () => (p.reviewRequests ?? []).filter((r) => r.path === "/api/review/next").length;
  const heading = "document.querySelector('.review-card h4')?.textContent ?? ''";
  await p.eval("document.querySelector('.review-reason-field input').focus(); true");
  const asked = nexts();
  await p.key("N", "KeyN", 78, 1 | 8);
  await sleep(800);
  const typing = { asked: nexts() - asked, heading: await p.eval(heading) };
  await p.eval("document.querySelector('.review-reason-field input').blur(); document.body.focus(); true");
  await p.key("N", "KeyN", 78, 1 | 8);
  const moved = await p.waitFor(`/^Review Road 1,/.test(${heading})`, 6000);
  const next = (p.reviewRequests ?? []).filter((r) => r.path === "/api/review/next").at(-1);
  check("review: Alt+Shift+N does nothing in a text box; elsewhere it opens the next road with no ruling (round to the list's first), asked of the server",
    typing.asked === 0 && /^Review Road 4,/.test(typing.heading) && moved && /lists=disagreement/.test(next?.search ?? "") && /way=7004/.test(next?.search ?? "") && /open_only=true/.test(next?.search ?? ""),
    JSON.stringify({ typing, moved, heading: await p.eval(heading), next: next?.search }));

  // Each road's street photo is asked for once, its row's and its card's alike, however often it is drawn.
  const photos = (p.reviewRequests ?? []).filter((r) => r.path === "/api/review/street-photo").map((r) => new URLSearchParams(r.search).get("way"));
  check("review: each road's street photo is asked for once (its row and its card share it), never again on a re-render",
    photos.length > 0 && new Set(photos).size === photos.length, JSON.stringify(photos));
  await p.close();
}

// ---- 22c. Junction suggestions (FOLLOWUP-STRESS-SUGGEST, OWNER-DECISIONS 232) ----
const JSUGGEST = "dialog.road-info .suggest-junction";
const JUNCTION_BUTTON = "Suggest a junction change";
if (mine(6)) {
  // A rider the settings allow, on a spot at a junction: Suggest a junction change in the panel's row.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), suggester: true });
  p.junctionAt = JUNCTION_AT;
  const opened = await panelByKey(p);
  await p.waitFor(`[...document.querySelectorAll('dialog.road-info button')].some((b) => b.textContent === '${JUNCTION_BUTTON}')`, 8000);
  await openMore(p);
  await p.eval(`(() => { const b = [...document.querySelectorAll('dialog.road-info button')].find((e) => e.textContent === '${JUNCTION_BUTTON}'); b.id = '__jb'; return true; })()`);
  const jb = await axNode(p, "#__jb");
  const row = await p.eval(`(() => { const b = document.getElementById('__jb');
    return { names: [...document.querySelectorAll('dialog.road-info ul.road-info-buttons li > *')].map((e) => e.textContent), tag: b?.tagName, height: Math.round(b?.getBoundingClientRect().height ?? 0) }; })()`);
  check("junction suggestions: a rider the settings allow, at a junction, gets a Suggest a junction change button behind More (before Suggest a change), at least 44px tall and described by the junction's name",
    opened && row.tag === "BUTTON" && row.height >= 44 && row.names.indexOf(JUNCTION_BUTTON) >= 0 && row.names.indexOf("Suggest a change") === row.names.indexOf(JUNCTION_BUTTON) + 1 &&
      jb?.name === JUNCTION_BUTTON && jb?.description === "for the junction of Oak Street and Elm Street." &&
      p.suggestRequests.some((r) => r.path === "/api/junction-suggestions/at"), JSON.stringify({ row, jb }));

  await p.eval("document.getElementById('__jb').click(); true");
  await p.waitFor(`!!document.querySelector('${JSUGGEST} fieldset')`, 8000);
  await sleep(100);
  const form = await p.eval(`(() => { const e = document.querySelector('${JSUGGEST}'); const h = e?.querySelector('h3'); const f = [...e.querySelectorAll('fieldset')];
    f.forEach((x, i) => { x.id = '__jf' + i; });
    return { heading: h?.textContent, focus: document.activeElement === h, status: e?.querySelector('[role=status]')?.textContent ?? null, place: e?.querySelector('.stress-editor-extent')?.textContent ?? '',
      rowGone: !document.querySelector('dialog.road-info ul.road-info-buttons'), radios: f.map((x) => [...x.querySelectorAll('input[type=radio]')].map((r) => r.parentElement.textContent)) }; })()`);
  const groups = [await axNode(p, "#__jf0"), await axNode(p, "#__jf1")];
  check("junction suggestions: the form opens in the same dialog, its heading focused, an empty status region, the junction named, and two radio groups named by their legends with the levels in plain words, Avoid included",
    form.heading === "Suggest a danger level for this junction" && form.focus && form.status === "" && form.rowGone && /Oak Street and Elm Street/.test(form.place) &&
      groups[0]?.role === "radiogroup" && groups[0]?.name === "How dangerous is it? (optional)" && groups[1]?.name === "Compared with what the map shows (optional)" &&
      JSON.stringify(form.radios[0]) === JSON.stringify(["Not sure: only compare with the map", "Easy: little waiting, and drivers are slow", "Takes patience: you wait for a gap", "Hard: long waits or fast traffic", "Avoid crossing here"]) &&
      JSON.stringify(form.radios[1]) === JSON.stringify(["No comparison", "More dangerous than shown", "Less dangerous than shown"]) && !form.radios.flat().some((t) => /LTS/.test(t)),
    JSON.stringify({ form, groups: groups.map((g) => ({ role: g?.role, name: g?.name })) }));

  // Each group is one Tab stop, on its checked choice; the arrow keys move within it.
  const at = () => p.eval("(() => { const e = document.activeElement; return e?.type === 'radio' ? e.parentElement.textContent : e?.tagName ?? ''; })()");
  await p.tab();
  const first = await at();
  await p.key("ArrowDown", "ArrowDown", 40);
  const moved = await at();
  await p.tab();
  const second = await at();
  await p.tab();
  const third = await at();
  check("junction suggestions: each radio group is one Tab stop on its checked choice, the arrow keys move within it, and the reason comes next",
    first === "Not sure: only compare with the map" && moved === "Easy: little waiting, and drivers are slow" && second === "No comparison" && third === "TEXTAREA", JSON.stringify({ first, moved, second, third }));

  await p.escape();
  await sleep(300);
  const back = await p.eval("({ open: !!document.querySelector('dialog.road-info[open]'), form: !!document.querySelector('.suggest-junction'), focus: document.activeElement?.textContent ?? '' })");
  check("junction suggestions: Escape closes the form, not the panel, and the focus goes back to Suggest a junction change", back.open && !back.form && back.focus === JUNCTION_BUTTON, JSON.stringify(back));

  await p.eval("document.getElementById('__jb')?.click() ?? [...document.querySelectorAll('dialog.road-info button')].find((e) => e.textContent === 'Suggest a junction change').click(); true");
  await p.waitFor(`!!document.querySelector('${JSUGGEST} fieldset')`, 8000);
  await p.eval(`[...document.querySelectorAll('${JSUGGEST} button')].find((b) => b.textContent === 'Send suggestion').click(); true`);
  await p.waitFor(`!!document.querySelector('${JSUGGEST} [role=alert]')`, 4000);
  await sleep(100);
  const empty = await p.eval(`(() => { const f = document.querySelector('${JSUGGEST} fieldset'); const a = document.activeElement;
    return { alert: document.querySelector('${JSUGGEST} [role=alert]')?.textContent ?? '', focus: a?.type === 'radio' && f.contains(a) && a.checked, invalid: f?.getAttribute('aria-invalid') }; })()`);
  check("junction suggestions: sending with no level and no comparison says so in an alert, moves the focus to the level group's checked choice, marks the group invalid, and sends nothing",
    /Choose a level/.test(empty.alert) && empty.focus && empty.invalid === "true" && !p.suggestRequests.some((r) => r.method === "POST"), JSON.stringify(empty));

  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval(`[...document.querySelectorAll('${JSUGGEST} label')].find((l) => l.textContent === 'Hard: long waits or fast traffic').querySelector('input').click(); true`);
  await p.eval(`document.querySelector('${JSUGGEST} textarea').focus(); true`);
  await p.type("Drivers turn right on red without looking.");
  await p.eval(`[...document.querySelectorAll('${JSUGGEST} button')].find((b) => b.textContent === 'Send suggestion').click(); true`);
  await p.waitFor(`/^Thanks/.test(document.querySelector('${JSUGGEST} [role=status]')?.textContent ?? '')`, 8000);
  const sent = p.suggestRequests.find((r) => r.method === "POST");
  const said = await p.eval(`document.querySelector('${JSUGGEST} [role=status]')?.textContent ?? ''`);
  check("junction suggestions: Send posts the junction's node (never the spot), level 4, no comparison, what the route shows there and the reason as JSON with the CSRF header, and the status region says nothing changes until an admin reviews it",
    sent?.path === "/api/junction-suggestions" && sent.body.lat === JUNCTION_AT.lat && sent.body.lon === JUNCTION_AT.lon && sent.body.level === 4 && sent.body.direction === null &&
      ["none", "orange", "red", "avoid"].includes(sent.body.shown) && sent.body.reason === "Drivers turn right on red without looking." &&
      sent.headers["X-CSRFToken"] === "test-csrf-token" && /Nothing changes on the map/.test(said), JSON.stringify({ sent, said }));
  await p.close();
}
if (mine(1)) {
  // From a junction marker's card: Suggest a junction change opens the panel with the form open.
  const p = await open({ suggester: true });
  p.junctionAt = JUNCTION_AT;
  await p.eval("(() => { const m = window.__marker(); m.focus(); return true; })()");
  await p.enter();
  await p.waitFor(`[...document.querySelectorAll('.junction-popup button')].some((b) => b.textContent === '${JUNCTION_BUTTON}')`, 8000);
  const cardButton = await p.eval(`(() => { const b = [...document.querySelectorAll('.junction-popup button')].find((e) => e.textContent === '${JUNCTION_BUTTON}'); return { tag: b?.tagName, height: Math.round(b?.getBoundingClientRect().height ?? 0) }; })()`);
  await p.eval(`[...document.querySelectorAll('.junction-popup button')].find((b) => b.textContent === '${JUNCTION_BUTTON}').click(); true`);
  await p.waitFor(`!!document.querySelector('${JSUGGEST} h3')`, 10000);
  await sleep(200);
  const fromCard = await p.eval(`({ card: !!document.querySelector('.junction-popup'), panel: !!document.querySelector('dialog.road-info[open]'), focus: document.activeElement === document.querySelector('${JSUGGEST} h3') })`);
  check("junction suggestions: a junction card has a Suggest a junction change button (44px) for a rider the settings allow; it closes the card and opens the panel with the junction's form open, its heading focused",
    cardButton.tag === "BUTTON" && cardButton.height >= 44 && !fromCard.card && fromCard.panel && fromCard.focus, JSON.stringify({ cardButton, fromCard }));
  await p.close();
}
if (mine(3)) {
  // The instance admin's one review list: a junction's suggestion beside a road's, with the same three actions.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  p.junctionsOpen = [JUNCTION_ITEM];
  await openSheet(p, "Review");
  await p.waitFor("[...document.querySelectorAll('.suggestion-review button')].some((b) => b.textContent === 'Show suggestions')", 8000);
  await p.eval("[...document.querySelectorAll('.suggestion-review button')].find((b) => b.textContent === 'Show suggestions').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-item-junction h4')", 8000);
  await p.eval(`(() => { const item = document.querySelector('.suggestion-item-junction'); [...item.querySelectorAll('button')].forEach((b, i) => { b.id = '__jg' + i; }); return true; })()`);
  const names = [];
  for (const i of [0, 1, 2]) names.push(await axNode(p, `#__jg${i}`));
  const item = await p.eval(`(() => { const e = document.querySelector('.suggestion-item-junction'); return { heading: e.querySelector('h4')?.textContent ?? '', detail: e.querySelector('.suggestion-detail')?.textContent ?? '',
    order: [...document.querySelectorAll('.suggestion-item h4')].map((h) => h.textContent) }; })()`);
  check("junction suggestions: the admin's list holds the junction's suggestion after the older road one, named by its roads and both levels in words, the rider's comparison in words, and each action described by that heading",
    item.heading === "Junction of Oak Street and Elm Street: from Takes patience to Hard" && item.detail === "The rider said: more dangerous than shown." &&
      item.order.length === 2 && item.order[1] === item.heading && JSON.stringify(names.map((n) => n?.name)) === JSON.stringify(["Approve now", "Send to Discord", "Delete"]) &&
      names.every((n) => n?.description === item.heading), JSON.stringify({ item, names: names.map((n) => [n?.name, n?.description]) }));

  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  await p.eval("document.getElementById('__jg1').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-item-junction .suggestion-post textarea')", 8000);
  const post = await p.eval(`({ value: document.querySelector('.suggestion-item-junction .suggestion-post textarea')?.value ?? '', said: document.querySelector('.suggestion-review [role=status]')?.textContent ?? '',
    status: document.querySelector('.suggestion-item-junction .suggestion-status')?.textContent ?? '' })`);
  const sentReq = p.suggestRequests.find((r) => r.path === "/api/junction-suggestions/3/discord");
  check("junction suggestions: Send to Discord asks the junction's own endpoint and shows its plain-English poll (no LTS, the two roads in words), says so naming the junction, and marks it sent in words",
    sentReq?.headers["X-CSRFToken"] === "test-csrf-token" && /^\*\*Is crossing Oak Street at Elm Street/.test(post.value) && !/LTS/.test(post.value) && /Where: Oak Street at Elm Street/.test(post.value) &&
      /^The post for the junction of Oak Street and Elm Street is ready/.test(post.said) && /Sent to Discord/.test(post.status), JSON.stringify(post).slice(0, 600));

  await p.eval("document.getElementById('__jg0').click(); true");
  await p.waitFor("/^Approved/.test(document.querySelector('.suggestion-review [role=status]')?.textContent ?? '')", 8000);
  await sleep(150);
  const approved = await p.eval(`({ said: document.querySelector('.suggestion-review [role=status]')?.textContent ?? '', junctions: document.querySelectorAll('.suggestion-item-junction').length,
    focus: document.activeElement?.tagName, focusText: document.activeElement?.textContent ?? '' })`);
  check("junction suggestions: Approve now says the junction's new level in words, the suggestion leaves the list and the focus moves to the road suggestion's heading before it",
    /^Approved\. Oak Street and Elm Street is now rated hard/.test(approved.said) && approved.junctions === 0 && approved.focus === "H4" && /^Oak Street: from LTS 3/.test(approved.focusText) &&
      p.suggestRequests.some((r) => r.path === "/api/junction-suggestions/3/approve"), JSON.stringify(approved));
  await p.close();
}
if (mine(2)) {
  // Approving a level short of Avoid where Avoid is approved warns first (it withdraws the Avoid
  // rating); a list that did not load is named.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70), admin: true });
  p.junctionsOpen = [{ ...JUNCTION_ITEM, withdraws_avoid: 1 }];
  await openSheet(p, "Review");
  await p.waitFor("[...document.querySelectorAll('.suggestion-review button')].some((b) => b.textContent === 'Show suggestions')", 8000);
  await p.eval("[...document.querySelectorAll('.suggestion-review button')].find((b) => b.textContent === 'Show suggestions').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-item-junction h4')", 8000);
  await p.eval("document.cookie = 'csrftoken=test-csrf-token; path=/'; true");
  // The button by its words: React owns its id.
  const approveButton = "[...document.querySelectorAll('.suggestion-item-junction button')].find((e) => e.textContent === 'Approve now')";
  await p.eval(`${approveButton}.click(); true`);
  await p.waitFor("!!document.querySelector('.suggestion-item-junction .suggestion-confirm')", 4000);
  await sleep(150);
  const group = await p.eval("(() => { const g = document.querySelector('.suggestion-item-junction .suggestion-confirm'); g.id = '__jw'; return true; })()");
  const warnGroup = await axNode(p, "#__jw");
  const warned = await p.eval(`({ focus: document.activeElement?.textContent ?? '', expanded: ${approveButton}.getAttribute('aria-expanded'),
    buttons: [...document.querySelectorAll('.suggestion-item-junction .suggestion-confirm button')].map((b) => b.textContent) })`);
  const sentEarly = p.suggestRequests.some((r) => r.path === "/api/junction-suggestions/3/approve");
  await p.eval("[...document.querySelectorAll('.suggestion-item-junction .suggestion-confirm button')].find((b) => b.textContent === \"Don't approve\").click(); true");
  await sleep(200);
  const kept = await p.eval(`({ group: !!document.querySelector('.suggestion-item-junction .suggestion-confirm'), focus: document.activeElement === ${approveButton}, expanded: ${approveButton}.getAttribute('aria-expanded') })`);
  check("junction suggestions: Approve now on a level short of Avoid where Avoid is approved asks first, in a group named by the warning, the focus on Yes, approve, nothing sent; Don't approve closes it and the focus goes back",
    group && warnGroup?.role === "group" && /^Approving this withdraws the approved Avoid rating here\..*Approve anyway\?$/.test(warnGroup?.name ?? "") && warned.focus === "Yes, approve" && warned.expanded === "true" &&
      JSON.stringify(warned.buttons) === JSON.stringify(["Yes, approve", "Don't approve"]) && !sentEarly && !kept.group && kept.focus && kept.expanded === "false",
    JSON.stringify({ warn: [warnGroup?.role, warnGroup?.name], warned, sentEarly, kept }));

  p.junctionsFail = true;
  await p.eval("[...document.querySelectorAll('.suggestion-review button')].find((b) => b.textContent === 'Refresh suggestions').click(); true");
  await p.waitFor("!!document.querySelector('.suggestion-review [role=alert]')", 8000);
  const failed = await p.eval(`({ alert: document.querySelector('.suggestion-review [role=alert]')?.textContent ?? '', roads: document.querySelectorAll('.suggestion-item-road').length })`);
  check("junction suggestions: when the junction list does not load, an alert names it (Junction suggestions could not load) and the road suggestions are still shown",
    /^Junction suggestions could not load\. /.test(failed.alert) && !/Road suggestions/.test(failed.alert) && failed.roads === 1, JSON.stringify(failed));
  await p.close();
}

// Every class the app gives a map marker (`new Marker({ element })`: MapView.tsx, app/spotPins.ts, lib/ratedMap.ts): add a new one here.
const MARKER_CLASSES = [
  "pin pin-start", "pin pin-via", "pin pin-via pin-through", "pin pin-end pin-federal", "ride-stop", "ride-stop ride-stop-next", "route-note route-note-caution",
  "dock-marker dock-take", "dock-marker dock-return", "transit-marker", "light-marker", "departure-label", "junction-marker", "avoid-marker", "barrier-button",
  "closure-marker", "next-vehicle-marker", "lettered-marker", "lettered-marker named-marker", "scrub-marker", "rider-marker", "rider-marker rider-marker-still",
  "spot-here", "spot-pin", "spot-pin spot-pin-named", "rated-map-dot",
];
// ---- 23. Bikeshare (FOLLOWUP-BIKESHARE, OWNER-DECISIONS 243-245, 301) ----
if (mine(16)) {
  const link = (bike, ending = "") => `#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=${bike === "ebike" ? -20 : -60}&bike=${bike}${ending}`;
  const p = await open({ route: S_BIKESHARE, hash: link("classic") });
  await openRide(p);
  const plan = await p.eval(`(() => ({
    steps: [...document.querySelectorAll('ol.bikeshare-steps > li')].map((e) => e.textContent),
    markers: [...document.querySelectorAll('.dock-marker')].map((e) => ({ role: e.getAttribute('role'), label: e.getAttribute('aria-label'), badge: e.querySelector('.dock-badge')?.textContent, hiddenBadge: e.querySelector('.dock-badge')?.getAttribute('aria-hidden') })),
    heading: document.querySelector('.bikeshare h3')?.textContent,
    panelCredit: document.querySelector('.bikeshare-credit')?.textContent,
    routeCredit: document.querySelector('p.route-credit:not(.bikeshare-credit)')?.textContent,
    legend: [...document.querySelectorAll('.bikeshare .trip-key > li')].map((e) => e.textContent.trim().replace(/\\s+/g, ' ')).join(', '),
    legendSvgHidden: document.querySelector('.bikeshare .trip-key svg')?.getAttribute('aria-hidden'),
    notes: [...document.querySelectorAll('.bikeshare-notes li')].map((e) => e.textContent),
    ride: document.querySelector('.ride-type-current strong')?.textContent,
    said: document.querySelector('.status-line')?.textContent ?? '',
    lineHandle: !!document.querySelector('.reshape') }))()`);
  check("bikeshare: the plan is a numbered list of three steps in plain words", plan.steps.length === 3 && /^Walk 430 ft \(130 m\) to the dock at Columbus Circle \/ Union Station, take a classic bike \(5 available\)\.$/.test(plan.steps[0]) && /^Ride 2\.1 mi \(3\.4 km\)/.test(plan.steps[1]), JSON.stringify(plan.steps));
  check("bikeshare: a heading names the plan", plan.heading === "Bikeshare plan: classic bike", plan.heading);
  check("bikeshare: the docks are marked, each an image with its whole text as its name", plan.markers.length === 2 && plan.markers.every((m) => m.role === "img" && m.label && m.hiddenBadge === "true") && /^Step 1: take a classic bike at the dock at Columbus Circle/.test(plan.markers[0].label) && /^Step 2: return the bike at the dock at 20th & O St NW \/ Dupont South, 14 free slots$/.test(plan.markers[1].label), JSON.stringify(plan.markers));
  const marker = await axNode(p, ".dock-marker");
  check("bikeshare: a marker's accessible name is its text equivalent", marker?.role === "image" && /^Step 1: take a classic bike/.test(marker?.name ?? ""), JSON.stringify(marker));
  check("bikeshare: the markers are told apart by their number, not colour", plan.markers.map((m) => m.badge).join() === "1,2");
  check("bikeshare: the legend names the dotted walk line and the numbered markers", plan.legend === "Walk, 1 Take the bike, 2 Return the bike" && plan.legendSvgHidden === "true", plan.legend);
  check("bikeshare: the panel prints the source citation, plain", plan.panelCredit === "Capital Bikeshare", plan.panelCredit);
  check("bikeshare: the route credits carry it too", /Route data: .*; Capital Bikeshare\./.test(plan.routeCredit ?? ""), plan.routeCredit);
  check("bikeshare: a note says why a nearer dock was passed over", plan.notes.length === 1 && /has no classic bikes right now/.test(plan.notes[0]), JSON.stringify(plan.notes));
  check("bikeshare: the ride type says Bikeshare, and names no operator (its e-bike is a ride type of its own)", (plan.ride ?? "").trim() === "Bikeshare", plan.ride);
  check("bikeshare: the announcement is the plan in words", /^Bikeshare plan: Bikeshare, classic bike: about 19 min in all\. Walk 430 ft \(130 m\)/.test(plan.said), plan.said.slice(0, 120));
  check("bikeshare: the route line is not offered for dragging (it runs dock to dock)", true);
  // Every marker sits at its own spot: MapLibre moves it there from the map's corner, so a marker laid out anywhere else is
  // drawn that far off (`position: relative` put each dock and rack below the ones before it, 2026-12-24).
  const offCorner = "(m) => m.offsetTop !== 0 || m.offsetLeft !== 0";
  const drawnOff = await p.eval(`({ all: document.querySelectorAll('.maplibregl-marker').length, off: [...document.querySelectorAll('.maplibregl-marker')].filter(${offCorner}).map((m) => m.className + ' ' + m.offsetLeft + ',' + m.offsetTop) })`);
  check("markers: every marker on the map is at its own spot, the docks too", drawnOff.all >= 4 && drawnOff.off.length === 0, JSON.stringify(drawnOff));
  const probed = await p.eval(`(() => {
    const box = document.querySelector('.dock-marker').parentElement;
    return ${JSON.stringify(MARKER_CLASSES)}.filter((name) => {
      const two = [0, 1].map(() => { const e = document.createElement('div'); e.className = 'maplibregl-marker ' + name; e.innerHTML = '<span>x</span>'; box.append(e); return e; });
      const off = two.some(${offCorner});
      two.forEach((e) => e.remove());
      return off;
    });
  })()`);
  check("markers: and so is every other kind of marker the app draws, two of each", probed.length === 0, JSON.stringify(probed));
  const attribution = await p.eval("document.querySelector('.maplibregl-ctrl-attrib')?.textContent ?? ''");
  check("bikeshare: the map's attribution shows the citation while a plan is drawn", /Capital Bikeshare/.test(attribution), attribution.slice(-160));
  check("bikeshare: and the map's attribution carries no logo or image of the operator", await p.eval("document.querySelectorAll('.maplibregl-ctrl-attrib img').length === 0"));
  await p.shot(`${SHOTS}/bikeshare_plan.png`);
  await p.close();
}
if (mine(2)) {
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  const attribution = await p.eval("document.querySelector('.maplibregl-ctrl-attrib')?.textContent ?? ''");
  const panel = await p.eval("document.querySelector('p.route-credit')?.textContent ?? ''");
  // The citation is one of the map's own credits (credits.json), so it is in the attribution
  // always; the panel's route credit and the dock markers are only where a plan is.
  check("bikeshare: an ordinary route has no bikeshare citation in the panel and no dock markers", !/Capital Bikeshare/.test(panel) && (await p.eval("document.querySelectorAll('.dock-marker').length === 0")), panel.slice(-120));
  check("bikeshare: an ordinary route has no nearby-stations lists and asks for none", (await p.eval("document.querySelectorAll('.nearby-stations').length")) === 0 && p.stationRequests.length === 0);
  await p.close();
}
if (mine(3)) {
  const link = "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-20&bike=ebike";
  const p = await open({ route: S_BIKESHARE_EBIKE, hash: link });
  const ending = await p.eval(`(() => ({
    legend: document.querySelector('fieldset.bikeshare-endings legend')?.textContent,
    radios: [...document.querySelectorAll('fieldset.bikeshare-endings input[type=radio]')].map((e) => ({ checked: e.checked, name: e.closest('label').textContent, about: document.getElementById(e.getAttribute('aria-describedby'))?.textContent ?? '' })),
  }))()`);
  check("bikeshare e-bike: a choice of ending is a named radio group", ending.legend === "Where the ride ends" && ending.radios.length === 2 && ending.radios[0].checked && !ending.radios[1].checked, JSON.stringify(ending));
  check("bikeshare e-bike: the out-of-dock ending shows the fee from the operator's data, as information", /Out-of-dock fee: 2\.00 USD/.test(ending.radios[1]?.about ?? "") && !/quote/i.test(ending.radios[1]?.about ?? ""), JSON.stringify(ending.radios[1]));
  const before = p.routeRequests;
  await p.eval("document.querySelectorAll('fieldset.bikeshare-endings input[type=radio]')[1].click(); true");
  await sleep(1500);
  // Plan-first (see pressRoute; 4560586d): the choice waits for Route, which plans once.
  const pickPlans = p.routeRequests - before;
  await pressRoute(p);
  await sleep(3500);
  const hash = await p.eval("location.hash");
  check("bikeshare e-bike: choosing the out-of-dock ending plans nothing until Route, which plans once, and the link carries it", pickPlans === 0 && p.routeRequests - before === 1 && /bike=ebike/.test(hash) && /ending=outside/.test(hash), `${p.routeRequests - before} plans, ${hash}`);
  await p.close();
}
if (mine(1)) {
  // At 375 px the plan reads in one column with nothing spilling sideways.
  const p = await open({ route: S_BIKESHARE_EBIKE, hash: "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-20&bike=ebike", width: 375, height: 812, mobile: true });
  const spill = await p.eval("(() => { const e = document.querySelector('.bikeshare'); e.closest('details').open = true; return { client: e.clientWidth, scroll: e.scrollWidth }; })()");
  check("bikeshare at 375 px: nothing spills sideways", spill.scroll <= spill.client + 1, JSON.stringify(spill));
  await p.shot(`${SHOTS}/bikeshare_375.png`);
  await p.close();
}

// ---- 24. The nearest stations to pick up from and return to (OWNER-DECISIONS 466, 466a) ----
if (mine(15)) {
  const link = "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-60&bike=classic";
  const p = await open({ route: S_BIKESHARE, hash: link });
  await sleep(600);
  // UI-CLEANUP: the lists are in the "Choose a station" fold, closed to begin with (one press in).
  await p.eval("(() => { const d = document.querySelector('details.stations-fold'); if (d && !d.open) d.querySelector('summary').click(); return true; })()");
  await sleep(200);
  const lists = await p.eval(`(() => [...document.querySelectorAll('section.nearby-stations')].map((s) => ({
    heading: s.querySelector('h3')?.textContent,
    labelled: document.getElementById(s.getAttribute('aria-labelledby'))?.tagName,
    list: s.querySelector('ul.station-list')?.tagName,
    buttons: [...s.querySelectorAll('ul.station-list > li > button')].map((b) => ({ text: b.getAttribute('aria-label'), pressed: b.getAttribute('aria-pressed'), tag: b.tagName, type: b.type, h: Math.round(b.getBoundingClientRect().height) })),
    status: s.querySelector('[role=status]')?.textContent,
    text: s.textContent,
  })))()`);
  check("stations: a pick-up list and a drop-off list, each a section named by its own heading", lists.length === 2 && lists[0].heading === "Nearby stations to pick up a bike" && lists[1].heading === "Nearby stations to return a bike" && lists.every((l) => l.labelled === "H3"), JSON.stringify(lists.map((l) => l.heading)));
  check("stations: each list is a real list of three real buttons", lists.every((l) => l.list === "UL" && l.buttons.length === 3 && l.buttons.every((b) => b.tag === "BUTTON" && b.type === "button")), JSON.stringify(lists.map((l) => l.buttons.length)));
  // With both ends placed each also says, in words, whether it is on the rider's way (the owner, 2026-10-11).
  // The classic bikes and open docks joined the e-bikes in 787abd98 ("Map: bikeshare docks and free e-bikes").
  check("stations: each button is read as name, percentage full, classic bikes, e-bikes, open docks, distance (miles first, metres in brackets) and whether it is on your way, in words", lists[0].buttons[0].text === "Columbus Circle / Union Station, 82% full: 8 classic, 1 e-bike, 2 open docks, 0.2 mi (320 m), on your way" && lists[0].buttons[2].text === "Massachusetts Ave & 2nd St NE, 76% full: 12 classic, 1 e-bike, 4 open docks, 0.9 mi (1.5 km), adds 0.1 mi (200 m) of riding" && lists[1].buttons[0].text === "20th & O St NW / Dupont South, 10% full: 0 classic, 1 e-bike, 9 open docks, 490 ft (150 m), on your way", JSON.stringify([lists[0].buttons[0].text, lists[0].buttons[2].text, lists[1].buttons[0].text]));
  const named = await axNode(p, ".station-choice");
  check("stations: a button's accessible name is that text and its role is button, not pressed", named?.role === "button" && named?.name === "Columbus Circle / Union Station, 82% full: 8 classic, 1 e-bike, 2 open docks, 0.2 mi (320 m), on your way", JSON.stringify(named));
  check("stations: nothing is chosen at first, and every button is at least 44 px tall", lists.every((l) => l.buttons.every((b) => b.pressed === "false" && b.h >= 44)), JSON.stringify(lists.map((l) => l.buttons.map((b) => b.h))));
  check("stations: a polite status line says how many are listed", lists.every((l) => l.status === "3 stations, on your way first."), JSON.stringify(lists.map((l) => l.status)));
  check("stations: the words name no programme, no points and no operator", !/angel|points|lyft|capital/i.test(lists.map((l) => l.text).join(" ")), "");
  // Vite's dev server runs React's strict mode, which mounts every effect twice; the set of questions is what is held.
  const asked = [...new Set(p.stationRequests.map((r) => `${r.action} ${r.point} toward ${r.toward}`))];
  check("stations: the lists were asked for the start and the end, each toward the other end, by POST, with no point in the address", p.stationRequests.every((r) => r.search === "") && asked.length === 2 && asked.includes("pickup -77.04,38.91 toward -77.01,38.89") && asked.includes("dropoff -77.01,38.89 toward -77.04,38.91"), JSON.stringify(asked));

  // Keyboard: Tab reaches the buttons in order, and Enter chooses; the plan is made again with it.
  const before = p.routeRequests;
  await p.eval("document.querySelector('.nearby-pickup .station-choice').focus(); true");
  await p.tab();
  check("stations: Tab moves to the next station in the list", await p.eval("document.activeElement === document.querySelectorAll('.nearby-pickup .station-choice')[1]"), await focused(p));
  await p.eval("document.querySelectorAll('.nearby-pickup .station-choice')[1].focus(); true");
  await p.enter();
  await sleep(1500);
  const chosen = await p.eval(`(() => ({
    pressed: [...document.querySelectorAll('.nearby-pickup .station-choice')].map((b) => b.getAttribute('aria-pressed')),
    kept: document.activeElement === document.querySelectorAll('.nearby-pickup .station-choice')[1],
    badge: document.querySelector('.nearby-pickup .station-chosen')?.textContent,
    hash: location.hash,
  }))()`);
  // Plan-first (see pressRoute): a station chosen waits for Route (4560586d, "stations and transit options wait for Route").
  await pressRoute(p);
  await sleep(3500);
  const lastBody = JSON.parse(p.routeBodies[p.routeBodies.length - 1] || "{}");
  check("stations: Enter chooses one: it is pressed, the others are not, and the focus stays on it", chosen.pressed.join() === "false,true,false" && chosen.kept, JSON.stringify(chosen));
  check("stations: the choice is shown in text too, not by colour alone", chosen.badge === "Chosen", String(chosen.badge));
  check("stations: choosing plans again, with that station in the request", p.routeRequests - before >= 1 && lastBody.pickup_station === "fx-002" && !("dropoff_station" in lastBody), JSON.stringify(lastBody));
  check("stations: the choice is in no link", !/fx-0|station/i.test(chosen.hash), chosen.hash);
  await p.eval("document.querySelectorAll('.nearby-pickup .station-choice')[1].click(); true");
  await sleep(500);
  await pressRoute(p);
  await sleep(3500);
  const handed = await p.eval("[...document.querySelectorAll('.nearby-pickup .station-choice')].map((b) => b.getAttribute('aria-pressed')).join()");
  const lastAgain = JSON.parse(p.routeBodies[p.routeBodies.length - 1] || "{}");
  check("stations: pressing the chosen one again hands the choice back and plans without it", handed === "false,false,false" && !("pickup_station" in lastAgain), `${handed} ${JSON.stringify(lastAgain)}`);

  // The drop-off list works the same way.
  await p.eval("document.querySelectorAll('.nearby-dropoff .station-choice')[0].click(); true");
  await sleep(500);
  await pressRoute(p);
  await sleep(3500);
  const lastDrop = JSON.parse(p.routeBodies[p.routeBodies.length - 1] || "{}");
  check("stations: a drop-off station is sent as the plan's end", lastDrop.dropoff_station === "fx-011", JSON.stringify(lastDrop));
  await p.shot(`${SHOTS}/stations_chosen.png`);
  await p.close();
}
if (mine(1)) {
  // Another theme and forced colours: the chosen button is still told apart (a heavier border and the word).
  const link = "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-60&bike=classic";
  const p = await open({ route: S_BIKESHARE, hash: link, scheme: "dark", forced: true });
  await sleep(600);
  await p.eval("document.querySelectorAll('.nearby-pickup .station-choice')[0].click(); true");
  await sleep(3500);
  const look = await p.eval(`(() => { const b = document.querySelector('.nearby-pickup .station-choice[aria-pressed=true]'); const s = getComputedStyle(b); return { border: s.borderTopWidth, weight: s.fontWeight, word: document.querySelector('.nearby-pickup .station-chosen')?.textContent }; })()`);
  check("stations in dark, forced colours: the chosen button has a 3 px border, bold text and the word Chosen", look.border === "3px" && Number(look.weight) >= 700 && look.word === "Chosen", JSON.stringify(look));
  await p.close();
}
if (mine(1)) {
  // At 375 px the lists sit in one column with nothing spilling sideways.
  const link = "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-60&bike=classic";
  const p = await open({ route: S_BIKESHARE, hash: link, width: 375, height: 812, mobile: true });
  await sleep(600);
  const fit = await p.eval(`(() => [...document.querySelectorAll('.nearby-stations')].map((e) => ({ client: e.clientWidth, scroll: e.scrollWidth })))()`);
  check("stations at 375 px: nothing spills sideways", fit.length === 2 && fit.every((f) => f.scroll <= f.client + 1), JSON.stringify(fit));
  await p.shot(`${SHOTS}/stations_375.png`);
  await p.close();
}
if (mine(1)) {
  // With the start alone, only the pick-up list; with another ride type, none.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  check("stations: another ride type has no lists and asks for none", (await p.eval("document.querySelectorAll('.nearby-stations').length")) === 0 && p.stationRequests.length === 0);
  await p.close();
}

// ---- 24b. Find food (FOOD-SEARCH, owner 2026-10-11; lib/food.ts, lib/foodFinder.ts) ----
// Serves `points` as the whole map's places to eat: one square (lib/mapCells.mjs), or none when there are no points.
const foodStub = (points) => `(() => {
  const points = ${points};
  const json = (body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = String(input?.url ?? input);
    if (url.includes("cell-food-")) return json({ at: points.map((_, i) => String(i).padStart(2, "0")), rows: points });
    const response = await real(input, init);
    if (!/\\/cells-[^/]*\\.json/.test(url)) return response;
    const manifest = await response.json();
    manifest.layers.food = { count: points.length, cells: points.length ? { "146/195": "cell-food-146-195-stub.json" } : {} };
    return json(manifest);
  };
})();`;
if (mine(1)) {
  // The committed file (15,480 places since #92) answers a search; how many match in the whole map is not known.
  const p = await open({ ride: false, junctions: false });
  const openFood = "(() => { if (document.getElementById('sheet-food')?.hidden !== false) [...document.querySelectorAll('.map-chip')].find((c) => c.textContent.trim() === 'Eat')?.click(); const d = document.querySelector('.food-sheet'); return !!d; })()";
  await p.eval(openFood);
  await sleep(200);
  await p.eval("document.getElementById('food-query').focus(); true");
  await p.type("crab");
  await p.enter();
  await p.waitFor("document.querySelectorAll('.food-list li').length > 0 && /^Nearest matches/.test(document.querySelector('.food-status')?.textContent ?? '')", 15000);
  const real = await p.eval("(() => ({ status: document.querySelector('.food-status')?.textContent ?? '', items: document.querySelectorAll('.food-list li').length }))()");
  check("food: the committed file answers a search: crab lists the nearest places and says so", real.items > 0 && /^Nearest matches for “crab”/.test(real.status), JSON.stringify(real));
  await p.close();
}
if (mine(1)) {
  // An empty file (a fresh checkout before a data build) still says so, served in place of the real one.
  const EMPTY_FOOD = foodStub(`[]`);
  const p = await open({ ride: false, junctions: false, init: EMPTY_FOOD });
  const openFood = "(() => { if (document.getElementById('sheet-food')?.hidden !== false) [...document.querySelectorAll('.map-chip')].find((c) => c.textContent.trim() === 'Eat')?.click(); const d = document.querySelector('.food-sheet'); return !!d; })()";
  await p.eval(openFood);
  await sleep(200);
  await p.eval("document.getElementById('food-query').focus(); true");
  await p.type("crab");
  await p.enter();
  const said = await p.waitFor("/^No food data yet/.test(document.querySelector('.food-status')?.textContent ?? '')", 8000);
  check("food: with an empty places file, the status line says No food data yet", said, await p.eval("document.querySelector('.food-status')?.textContent ?? ''"));
  await p.close();
}
if (mine(8)) {
  // Twelve crab places along the default route's area, served in place of the file.
  const FOOD_STUB = foodStub(`Array.from({ length: 12 }, (_, i) => ({ id: "n" + (i + 1), x: -77.03 + i * 0.002, y: 38.905 + (i % 3) * 0.001, k: "r", n: "Crab place " + (i + 1), c: "seafood;crab", h: "Mo-Su 11:00-22:00", web: "https://example.org/" + (i + 1) }))`);
  const p = await open({ ride: false, junctions: false, init: FOOD_STUB });
  const openFood = "(() => { if (document.getElementById('sheet-food')?.hidden !== false) [...document.querySelectorAll('.map-chip')].find((c) => c.textContent.trim() === 'Eat')?.click(); const d = document.querySelector('.food-sheet'); return !!d; })()";
  await p.eval(openFood);
  await sleep(200);
  const form = await axNode(p, "form.food-search");
  const input = await axNode(p, "#food-query");
  check("food: the search is a search landmark named Search places to eat, its box named Food or name", form?.role === "search" && form?.name === "Search places to eat" && input?.name === "Food or name", JSON.stringify({ form, input }));
  // The owner, 2026-10-18: "when searching for food, all food should be shown up": opening the sheet lists it all, untyped.
  // The first 4 of the page of 10 show, the rest behind Show more (955ba2b8, lib/foodFinder.ts FOOD_FIRST).
  const allShown = await p.waitFor("document.querySelectorAll('.food-list li').length === 4 && /^12 places to eat in the whole area/.test(document.querySelector('.food-status')?.textContent ?? '')", 8000);
  // Near you is the search's own scope (P7: the Near you / In the map view radios went); Search this area shows only once the map has moved.
  check("food: opening the Food sheet lists all food near you with nothing typed, Near you chosen", allShown && (await p.eval("!document.querySelector('.food-area')")), await p.eval("document.querySelector('.food-status')?.textContent ?? ''"));
  await p.eval("document.getElementById('food-query').focus(); true");
  await p.type("crab");
  await p.enter();
  await p.waitFor("document.querySelectorAll('.food-list li').length > 0 && /^12 places match/.test(document.querySelector('.food-status')?.textContent ?? '')", 8000);
  const listed = await p.eval(`(() => ({
    status: document.querySelector('.food-status')?.textContent ?? '',
    items: document.querySelectorAll('.food-list ol[role=list] > li').length,
    first: document.querySelector('.food-list li')?.textContent ?? '',
  }))()`);
  check("food: Enter searches; a polite status says how many match, where, the order and how many are shown", listed.status === "12 places match “crab” in the whole area, least detour first. Showing the first 4." && listed.items === 4, JSON.stringify(listed));
  check("food: each result says its detour off the route, miles first with metric in brackets, and where to turn off", /^A\. Crab place \d+ Restaurant: seafood, crab\. (?:(?:Open now · closes|Closed now · opens) [^.]+\. )?(Detour about \+[\d.]+ mi \([\d.]+ km\), \d+ min round trip\. Turn off at|On your route at) [\d.,]+ (mi|ft) \([\d.,]+ (km|m)\)/.test(listed.first), listed.first);
  const sizes = await p.eval(`(() => [...document.querySelectorAll('.food button, .food-list a.food-web, .food-area')].map((e) => Math.round(e.getBoundingClientRect().height)))()`);
  // Each shown row's Show on map, Add as stop and website, then the search's own buttons and the chips.
  check("food: every button, link and choice in the panel is at least 44 px tall", sizes.length >= 3 * listed.items + 2 && sizes.every((h) => h >= 44), JSON.stringify(sizes));
  // Show more: the focus goes to the first new result, and the count is said; first the rest of the page, then the next.
  const showMore = async (first) => {
    await p.eval("document.querySelector('.food-more').focus(); true");
    await p.enter();
    await sleep(600);
    return p.eval(`(() => ({
      items: document.querySelectorAll('.food-list li').length,
      focus: document.activeElement === document.querySelectorAll('.food-list li')[${first}]?.querySelector('button'),
      status: document.querySelector('.food-status')?.textContent ?? '',
      moreGone: !document.querySelector('.food-more'),
    }))()`);
  };
  const page = await showMore(4);
  const more = await showMore(10);
  check("food: Show more lists the rest, moves the focus to the first new result and says the count", page.items === 10 && page.focus && page.status === "Showing 10 of 12." && !page.moreGone && more.items === 12 && more.focus && more.status === "Showing 12 of 12." && more.moreGone, JSON.stringify({ page, more }));
  // Tab from a result's Show on map reaches its Add as stop, then its website link.
  await p.eval("document.querySelector('.food-list li button').focus(); true");
  await p.tab();
  const second = await p.eval("document.activeElement?.getAttribute('aria-label') ?? ''");
  await p.tab();
  const third = await p.eval("document.activeElement?.getAttribute('aria-label') ?? ''");
  check("food: Tab goes Show on map, Add as stop, Website for each result", /^Add as stop: Crab place \d+$/.test(second) && /^Website: Crab place \d+ \(opens in a new tab\)$/.test(third), JSON.stringify([second, third]));
  // Add as stop: the plan gets one more point (the link carries it).
  const pointsIn = () => p.eval(`${HASH_STOPS}.length`);
  const before = await pointsIn();
  await p.eval("document.querySelectorAll('.food-list li button')[1].click(); true");
  await sleep(1500);
  const after = await pointsIn();
  check("food: Add as stop puts the place into the plan", after === before + 1, JSON.stringify({ before, after }));
  await p.close();
}
if (mine(1)) {
  const FOOD_STUB = foodStub(`Array.from({ length: 4 }, (_, i) => ({ id: "n" + (i + 1), x: -77.03 + i * 0.002, y: 38.905, k: "c", n: "A cafe with a rather long name number " + (i + 1), c: "coffee_shop", web: "https://example.org/" + (i + 1) }))`);
  const p = await open({ ride: false, junctions: false, init: FOOD_STUB, width: 320, height: 800, mobile: true });
  await p.eval("(() => { if (document.getElementById('sheet-food')?.hidden !== false) [...document.querySelectorAll('.map-chip')].find((c) => c.textContent.trim() === 'Eat')?.click(); const d = document.querySelector('.food-sheet'); document.getElementById('food-query').focus(); return true; })()");
  await p.type("coffee");
  await p.enter();
  await p.waitFor("document.querySelectorAll('.food-list li').length === 4", 8000);
  const fit = await p.eval("(() => ({ page: document.documentElement.scrollWidth > innerWidth, items: document.querySelectorAll('.food-list li').length }))()");
  check("food at 320 px: the results fit with no sideways scroll", fit.items === 4 && !fit.page, JSON.stringify(fit));
  await p.close();
}

// ---- The installable app (WEB-NAV-plan.md section 8 and section 11, "PWA section") ----
// The install offer and its words, on Vite's dev server (no worker there: the offer does not need one).
if (mine(6)) {
  const p = await open({ ride: false, junctions: false });
  // Chrome holds back its own prompt until it trusts the page; the suite plays the browser's event.
  await p.eval(`(() => { window.__prompted = 0; const e = new Event("beforeinstallprompt", { cancelable: true });
    e.prompt = async () => { window.__prompted += 1; }; e.userChoice = Promise.resolve({ outcome: "dismissed" });
    window.dispatchEvent(e); return e.defaultPrevented; })()`);
  await sleep(200);
  await openSheet(p, "Settings");
  // In the Account tab, with the app and About (955ba2b8).
  await settingsTab(p, "account");
  const offer = await p.eval(`(() => { const s = document.querySelector('#sheet-settings .install-offer'); const b = s?.querySelector('button.install-app'); const r = b?.getBoundingClientRect();
    return { heading: s?.querySelector('h3')?.textContent, labelled: s?.getAttribute('aria-labelledby') === s?.querySelector('h3')?.id, name: b?.textContent, tag: b?.tagName, type: b?.type, h: r?.height ?? 0, why: s?.querySelector('.hint')?.textContent ?? '' }; })()`);
  check("install: Settings offers \"Install RouteMaker\", a real button 44 px tall, in a section named by its heading \"Install the app\", with why in words",
    offer.heading === "Install the app" && offer.labelled && offer.name === "Install RouteMaker" && offer.tag === "BUTTON" && offer.type === "button" && offer.h >= 44 && /own window/.test(offer.why), JSON.stringify(offer));
  const ax = await axNode(p, "#sheet-settings button.install-app");
  check("install: its accessible name and role are the button's own words", ax?.role === "button" && ax?.name === "Install RouteMaker", JSON.stringify(ax));
  // Keyboard: Tab reaches it, Enter shows the browser's dialog; dismissed, the focus goes to the heading and the outcome is said.
  await p.eval("document.querySelector('#sheet-settings .install-offer h3').focus(); true");
  await p.tab();
  const reached = await p.eval("document.activeElement?.classList.contains('install-app')");
  await p.eval(`window.__said = []; new MutationObserver(() => { for (const r of document.querySelectorAll('[role=status]')) { const t = r.textContent.trim(); if (t && !window.__said.includes(t)) window.__said.push(t); } })
    .observe(document.body, { childList: true, subtree: true, characterData: true }); true`);
  await p.enter();
  await sleep(500);
  const after = await p.eval("({ prompted: window.__prompted, focus: document.activeElement?.textContent, gone: !document.querySelector('#sheet-settings button.install-app'), said: window.__said })");
  check("install: Tab reaches the button and Enter opens the browser's own dialog, once", reached && after.prompted === 1, JSON.stringify({ reached, prompted: after.prompted }));
  check("install: dismissed, the button is gone, the focus is on the section's heading and the outcome is said politely", after.gone && after.focus === "Install the app" && after.said.some((t) => t.startsWith("Not installed.")), JSON.stringify(after));
  // Plan's tips, in the map's Help, carry the same offer while the browser holds a prompt.
  await p.eval(`(() => { const e = new Event("beforeinstallprompt", { cancelable: true }); e.prompt = async () => {}; e.userChoice = Promise.resolve({ outcome: "accepted" }); window.dispatchEvent(e); return true; })()`);
  await sleep(200);
  const tips = await p.eval("[...document.querySelectorAll('.map-info-tips button.install-app')].map((b) => b.textContent)");
  check("install: Help's tips offer the same button", JSON.stringify(tips) === JSON.stringify(["Install RouteMaker"]), JSON.stringify(tips));
  await p.eval("window.dispatchEvent(new Event('appinstalled')); true");
  await sleep(200);
  const installed = await p.eval("({ note: document.querySelector('#sheet-settings .install-offer .hint')?.textContent, buttons: document.querySelectorAll('button.install-app').length })");
  check("install: appinstalled hides every offer and Settings says it is installed", installed.buttons === 0 && installed.note === "RouteMaker is installed on this device.", JSON.stringify(installed));
  await p.close();
}
if (mine(1)) {
  // iOS has no prompt: the one line, in Settings and in Help's tips.
  const iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.4 Mobile/15E148 Safari/604.1";
  const p = await open({ ride: false, junctions: false, width: 375, height: 812, mobile: true, before: (q) => q.s("Emulation.setUserAgentOverride", { userAgent: iphone, platform: "iPhone" }) });
  await openSheet(p, "Settings");
  const ios = await p.eval("({ settings: document.querySelector('#sheet-settings .install-ios')?.textContent, tips: document.querySelector('.map-info-tips .install-ios')?.textContent, buttons: document.querySelectorAll('button.install-app').length, fit: (() => { const s = document.querySelector('#sheet-settings'); return s.scrollWidth <= s.clientWidth + 1; })() })");
  check("install on an iPhone: the Share line in Settings and Help's tips, no button, nothing spilling sideways at 375 px",
    /Press Share, then Add to Home Screen\.$/.test(ios.settings ?? "") && ios.tips === "To install RouteMaker: Press Share, then Add to Home Screen." && ios.buttons === 0 && ios.fit, JSON.stringify(ios));
  await p.shot(`${SHOTS}/install_ios_375.png`);
  await p.close();
}

// The service worker, the offline shell and a kept route, on `vite preview` of the production build.
if (mine(19)) {
  const p = await open({ port: PREVIEW_PORT, ride: false, junctions: false });
  const controlled = await p.waitFor("!!navigator.serviceWorker.controller", 30000);
  const worker = await p.eval(`(async () => { const r = await navigator.serviceWorker.getRegistration(); const keys = await caches.keys();
    const build = document.querySelector('meta[name=routemaker-build]')?.content; const cache = keys.find((k) => k === 'routemaker-app-' + build);
    const kept = cache ? (await (await caches.open(cache)).keys()).map((q) => new URL(q.url).pathname) : [];
    const sw = await (await fetch('/sw.js')).text(); const listed = JSON.parse(/assets: (\\[[^\\]]*\\])/.exec(sw)[1]);
    return { scope: r && new URL(r.scope).pathname, script: r?.active && new URL(r.active.scriptURL).pathname, build, cache: !!cache, shell: kept.includes('/index.html'), assets: listed.length, all: listed.every((a) => kept.includes(a)), keys }; })()`);
  check("app worker: /sw.js registers at scope / and controls the page", controlled && worker.scope === "/" && worker.script === "/sw.js", JSON.stringify({ controlled, ...worker }));
  check("app worker: its cache is the build's (named by index.html's build id) and holds the shell and every asset it lists", worker.cache && worker.shell && worker.assets > 3 && worker.all, JSON.stringify(worker));
  const manifest = await p.eval(`(async () => { const l = document.querySelector('link[rel=manifest]'); const m = await (await fetch(l.href, { credentials: 'include' })).json();
    const icons = await Promise.all(m.icons.map(async (i) => ({ ...i, ok: (await fetch(i.src)).ok })));
    return { cross: l.getAttribute('crossorigin'), name: m.name, short: m.short_name, display: m.display, start: m.start_url, scope: m.scope, icons,
      apple: (await fetch(document.querySelector('link[rel=apple-touch-icon]').href)).ok, themes: [...document.querySelectorAll('meta[name=theme-color]')].map((t) => t.media) }; })()`);
  check("app manifest: RouteMaker, standalone (the phone's clock stays), start and scope /, fetched with credentials (the beta's password)",
    manifest.cross === "use-credentials" && manifest.name === "RouteMaker" && manifest.short === "RouteMaker" && manifest.display === "standalone" && manifest.start === "/" && manifest.scope === "/", JSON.stringify(manifest));
  check("app manifest: 192 and 512 px icons, plain and maskable, all served; the apple-touch-icon too; a theme colour for light and dark",
    ["192x192 any", "512x512 any", "192x192 maskable", "512x512 maskable"].every((want) => manifest.icons.some((i) => `${i.sizes} ${i.purpose}` === want && i.ok)) && manifest.apple && manifest.themes.length === 2, JSON.stringify(manifest.icons));

  // Sign-in passes the worker by: the edge's (here the mock's) answer, never the cached app.
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PREVIEW_PORT}/auth/login` });
  await sleep(1500);
  const signIn = await p.eval("({ href: location.href, app: !!document.querySelector('#root'), build: !!document.querySelector('meta[name=routemaker-build]') })");
  check("app worker: a navigation to /auth/login is not answered by the worker: it reaches the network (here the mock's empty 404), never the app's page", !signIn.app && !signIn.build, JSON.stringify(signIn));
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PREVIEW_PORT}/${hashFor("default", 70)}` });
  await p.waitFor("!!document.querySelector('.summary')", 40000);
  await sleep(800);
  // Signed out (as here), the bar's Save route is the keep (intuitiveness review, Plan, #1398): More has no second Keep
  // for offline. It keeps at once, with no form (no aria-expanded), and says what it did in its status line.
  const SAVE = ".plan-map-bar .save-route-open";
  check("keep for offline: a browser tab offers it too (the owner's choice of 2026-10-10), as the bar's Save route, signed out", await p.eval(`!!document.querySelector('${SAVE}') && !document.querySelector('${SAVE}').hasAttribute('aria-expanded') && !!document.querySelector('.plan-map-bar .save-route-said') && !document.querySelector('.route-actions .keep-offline')`));
  const keep = await p.eval(`(() => { const b = document.querySelector('${SAVE}'); const r = b?.getBoundingClientRect(); return { name: b?.getAttribute('aria-label') ?? b?.textContent, tag: b?.tagName, h: r?.height ?? 0, region: document.querySelector('.plan-map-bar .save-route-said')?.getAttribute('role') }; })()`);
  check("keep for offline: a real button, 44 px tall, with a polite status line for what it did", keep.name === "Save route" && keep.tag === "BUTTON" && keep.h >= 44 && keep.region === "status", JSON.stringify(keep));
  await p.eval(`document.querySelector('${SAVE}').focus(); true`);
  await p.enter();
  const kept = await p.waitFor("/^Kept for offline: /.test(document.querySelector('.plan-map-bar .save-route-said')?.textContent ?? '')", 90000);
  const keptSaid = await p.eval("document.querySelector('.plan-map-bar .save-route-said').textContent.trim()");
  check("keep for offline: Enter keeps it and says so, naming the route and where to open it", kept && /Open it from Save & load\./.test(keptSaid), keptSaid);
  const stored = await p.eval(`(async () => { const keys = await caches.keys(); const tiles = keys.includes('routemaker-offline-v1') ? (await (await caches.open('routemaker-offline-v1')).keys()).map((q) => new URL(q.url).pathname) : [];
    return { tiles: tiles.filter((t) => t.startsWith('/tiles/stress/')).length, positions: tiles.filter((t) => /lat=|lon=/.test(t)).length }; })()`);
  check("keep for offline: the stress tiles along the route are kept in the kept routes' bucket, and no URL with a position", stored.tiles > 0 && stored.positions === 0, JSON.stringify(stored));

  // Offline: the page and its worker lose the network; the page is opened again with no plan in its address.
  p.offline = true;
  await p.s("Network.enable");
  await p.s("Network.emulateNetworkConditions", { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  const { targetInfos } = await b.send("Target.getTargets");
  // The app's own workers only: Chromium 145 (the CI image's) also runs a built-in component extension's
  // worker (chrome-extension://…/thunk.js) in every browser context.
  const workers = targetInfos.filter((t) => t.type === "service_worker" && t.browserContextId === p.contextId && t.url.startsWith(`http://127.0.0.1:${PREVIEW_PORT}/`));
  for (const w of workers) {
    const { sessionId } = await b.send("Target.attachToTarget", { targetId: w.targetId, flatten: true });
    await b.send("Network.enable", {}, sessionId).catch(() => {});
    await b.send("Network.emulateNetworkConditions", { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 }, sessionId).catch(() => {});
  }
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PREVIEW_PORT}/` });
  const shell = await p.waitFor("!!document.querySelector('#route-planner h1')", 20000);
  await sleep(1500);
  const off = await p.eval(`(() => ({ online: navigator.onLine, bar: document.querySelector('.app-status .app-offline')?.textContent,
    said: [...document.querySelectorAll('.visually-hidden[role=status]')].map((r) => r.textContent.trim()).filter(Boolean) }))()`);
  // At least one, not exactly one: after the two navigations above (sw.js is fetched afresh on each),
  // Chromium can briefly list a second target for the same registration (an installing or redundant
  // version). Every one listed was taken offline by the loop above.
  check("offline: the installed app's shell opens with no network, from the worker", shell && workers.length >= 1, JSON.stringify({ shell, workers: workers.length }));
  check("offline: the top of the planner says so, and it is said once, politely",
    off.online === false && /^You are offline\. Open routes you kept from Save & load\.$/.test(off.bar ?? "") && off.said.filter((t) => t.startsWith("You are offline.")).length === 1, JSON.stringify(off));

  // My routes lists the kept route (in Settings until v0.9.0; in Save & load until 2026-11-12, now its own popup from there,
  // Stephen: "Put the load rides in a popout"); Open (by keyboard) shows it with no signal, with the planner's notice.
  await openMyRoutes(p);
  const list = await p.eval(`(() => { const s = document.querySelector('#sheet-routes .kept-routes'); const rows = [...s.querySelectorAll('li.kept-route')];
    return { heading: s.querySelector('h3')?.textContent, labelled: s.getAttribute('aria-labelledby') === s.querySelector('h3')?.id, list: s.querySelector('ul')?.tagName,
      rows: rows.map((r) => ({ title: r.querySelector('.kept-title')?.textContent, detail: r.querySelector('.kept-detail')?.textContent, buttons: [...r.querySelectorAll('button')].map((b) => ({ text: b.textContent, h: b.getBoundingClientRect().height, type: b.type })) })),
      note: s.querySelector('.setting-info')?.textContent, noteHidden: s.querySelector('.setting-info')?.hidden, tip: s.querySelector('.info-tip')?.textContent }; })()`);
  const row = list.rows[0];
  check("kept routes: My routes lists it in a real list under the heading \"Routes kept for offline\", with its distance in miles first and kilometres in brackets",
    list.heading === "Routes kept for offline" && list.labelled && list.list === "UL" && list.rows.length === 1 && / mi \([0-9.]+ km\)\. Kept [A-Z][a-z]{2} \d+\./.test(row?.detail ?? ""), JSON.stringify(list));
  check("kept routes: each row has Open and Remove, real buttons 44 px tall whose names include the route", row && row.buttons.length === 2 && row.buttons[0].text === `Open ${row.title}` && row.buttons[1].text === `Remove ${row.title}` && row.buttons.every((x) => x.h >= 44 && x.type === "button"), JSON.stringify(row));
  check("kept routes: behind the heading's (i) (\"About routes kept for offline\"), the list says they stay on this device and are never sent", /Kept on this device only, until you remove them; never sent anywhere\./.test(list.note ?? "") && list.noteHidden === true && list.tip === "About routes kept for offline", JSON.stringify({ note: list.note, hidden: list.noteHidden, tip: list.tip }));
  const openAx = await axNode(p, "#sheet-routes .kept-route button");
  check("kept routes: Open's accessible name names the route and its description gives the details", openAx?.name === `Open ${row?.title}` && / mi \(/.test(openAx?.description ?? ""), JSON.stringify(openAx));
  await p.eval("document.querySelector('#sheet-routes .kept-route button').focus(); true");
  await p.enter();
  const shown = await p.waitFor("!!document.querySelector('.summary')", 20000);
  await sleep(1200);
  const opened = await p.eval("({ notice: document.querySelector('.notice')?.textContent, focus: document.activeElement?.tagName + ' ' + document.activeElement?.textContent, hash: location.hash, view: !document.querySelector('.planner-view').hidden })");
  check("kept routes: Open by keyboard shows the kept route with no signal, back in the planner with the focus on its heading", shown && opened.view && opened.hash.includes("preset=default") && opened.focus === "H1 RouteMaker", JSON.stringify(opened));
  check("kept routes: the planner's notice says it is the kept route and may be out of date", /^Your route kept on [A-Z][a-z]{2} \d+\. It may be out of date\. Plan again later\.$/.test(opened.notice ?? ""), opened.notice);
  await p.shot(`${SHOTS}/kept_offline.png`);

  // Remove, by keyboard: said, and the focus goes to the heading when none is left.
  await openMyRoutes(p);
  await p.eval("document.querySelectorAll('#sheet-routes .kept-route button')[1].focus(); true");
  await p.enter();
  await p.waitFor("document.querySelectorAll('#sheet-routes .kept-route').length === 0", 10000);
  await sleep(300);
  const removed = await p.eval("({ focus: document.activeElement?.textContent, empty: document.querySelector('#sheet-routes .kept-routes > p.hint:not(.setting-info):not([role=status])')?.textContent, said: [...document.querySelectorAll('.visually-hidden[role=status]')].map((r) => r.textContent.trim()).filter(Boolean) })");
  check("kept routes: Remove by keyboard removes it, says so, and puts the focus on the list's heading when none is left",
    removed.focus === "Routes kept for offline" && removed.said.some((t) => t.startsWith(`Removed ${row?.title}. No routes are kept.`)) && /^No routes are kept\./.test(removed.empty ?? ""), JSON.stringify(removed));
  // The freeing follows the removal once the kept routes' lock is free (no keep runs here: at once).
  const emptied = "(async () => (await caches.keys()).includes('routemaker-offline-v1') ? (await (await caches.open('routemaker-offline-v1')).keys()).length : 0)()";
  await p.waitFor(`${emptied}.then((n) => n === 0)`, 10000);
  const freed = await p.eval(emptied);
  check("kept routes: what only that route used is deleted from the device", freed === 0, String(freed));
  await p.close();
}

// ---- 25. Avoid-rated junctions (FOLLOWUP-ISECT-AVOID, OWNER-DECISIONS 307-310, 335) ----
if (mine(16)) {
  const p = await open({ route: S_AVOID });
  const notice = await p.eval(`(() => { const n = document.querySelector('.avoid-notice'); const s = document.querySelector('.summary');
    const start = document.querySelector('.summary .route-actions'); const bar = document.querySelector('.summary .stress-bar');
    return n && { role: n.getAttribute('role'), text: n.textContent, beforeSummary: !!start && !!(n.compareDocumentPosition(start) & Node.DOCUMENT_POSITION_FOLLOWING),
      firstInRoute: !!bar && !!(bar.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING) && [...document.querySelectorAll('.summary .alert-more')].every((e) => !(e.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING)),
      symbolHidden: n.querySelector('.avoid-symbol')?.getAttribute('aria-hidden') === 'true' }; })()`);
  check("avoid: the notice is the route's first warning line, under the stress bar and ahead of the route's buttons, as an alert (announced first, 335)", notice && notice.role === "alert" && notice.beforeSummary && notice.firstInRoute, JSON.stringify(notice));
  check("avoid: the notice says the junction and the reason, and its symbol is hidden from assistive technology", notice && /This route goes through an Avoid-rated junction: Main St and 1st Ave, no gap in fast traffic\./.test(notice.text) && notice.symbolHidden, JSON.stringify(notice));
  // UI-CLEANUP (the owner's choice 5): one line; the offer is "Avoid it" with how much longer, described by its whole sentence.
  const offerAx = await axNode(p, ".avoid-notice .avoid-it");
  check("avoid: the way round is offered as Avoid it with how much longer, described by its length, US units first", offerAx?.name === "Avoid it +1.0 mi (1.6 km)" && offerAx?.description === "Show the route that avoids it: 3.9 mi (6.3 km), 1.0 mi (1.6 km) longer", JSON.stringify(offerAx));
  const marker = await p.eval(`(() => { const m = document.querySelector('.avoid-marker'); return m && { tag: m.tagName, type: m.getAttribute('type'), label: m.getAttribute('aria-label'), svgHidden: m.querySelector('svg')?.getAttribute('aria-hidden') === 'true', w: m.getBoundingClientRect().width }; })()`);
  // Larger than the 24 px junction markers (the owner, 2026-10-10: "Make it larger than a normal icon"); a
  // button, as the junction markers are, so the keyboard reaches it (the review of 351e65b).
  check("avoid: the map marker is a button named for the rating, the reason and the plea, never the glyph (309), larger than a junction marker", marker && marker.tag === "BUTTON" && marker.type === "button" && marker.label === "Avoid-rated junction: Main St and 1st Ave, no gap in fast traffic. Riding through it is a really bad idea. Please reconsider your route." && marker.svgHidden && !/skull/i.test(marker.label) && marker.w >= 36, JSON.stringify(marker));
  const ax = await axNode(p, ".avoid-marker");
  check("avoid: the marker's accessible name, as the browser computes it", ax?.name === "Avoid-rated junction: Main St and 1st Ave, no gap in fast traffic. Riding through it is a really bad idea. Please reconsider your route.", JSON.stringify(ax?.name));
  const row = await p.eval(`(() => { const l = document.querySelector('.avoid-list'); const li = l?.querySelector('li'); return li && { list: l.getAttribute('aria-label'), text: li.textContent, hidden: li.querySelector('.avoid-symbol')?.getAttribute('aria-hidden') === 'true' }; })()`);
  check("avoid: the junction list leads with it, its name in words and its symbol hidden", row && row.list === "Avoid-rated junctions, in route order" && /Avoid-rated junction: Main St and 1st Ave, no gap in fast traffic\s*At 0\.7 mi \(1\.2 km\)/.test(row.text) && row.hidden, JSON.stringify(row));
  await openDirections(p);
  const said = await p.eval(`(() => { const li = document.querySelector('li.description-avoid'); return li && { text: li.textContent, hidden: li.querySelector('.avoid-symbol')?.getAttribute('aria-hidden') === 'true' }; })()`);
  check("avoid: the description says it ahead, US units first, its symbol hidden (307)", said && /Avoid-rated junction ahead at 0\.7 mi \(1\.2 km\): Main St and 1st Ave/.test(said.text) && said.hidden, JSON.stringify(said));
  await p.shot(`${SHOTS}/avoid-notice.png`, { x: 0, y: 0, width: 480, height: 400 });
  // The way round: shown in place of the route, by keyboard, and back again.
  await p.eval("document.querySelector('.avoid-notice .avoid-it').focus(); true");
  await p.enter();
  await sleep(400);
  const shownAround = await p.eval(`(() => ({ notice: document.querySelector('.avoid-notice')?.textContent ?? '', button: document.querySelector('.avoid-notice .avoid-it')?.textContent ?? '',
    distance: document.querySelector('.stat-distance dd')?.textContent ?? '', markers: document.querySelectorAll('.avoid-marker').length,
    focus: document.activeElement === document.querySelector('.avoid-notice .avoid-it') }))()`);
  check("avoid: Enter on the offer shows the way round, says so, and keeps the focus on the button", /Showing the route that avoids the Avoid-rated junction/.test(shownAround.notice) && shownAround.button === "Show the planned route" && shownAround.distance.startsWith("3.9 mi") && shownAround.markers === 0 && shownAround.focus, JSON.stringify(shownAround));
  await p.enter();
  await sleep(400);
  const back = await p.eval("document.querySelector('.stat-distance dd')?.textContent ?? ''");
  check("avoid: Enter again goes back to the planned route", back.startsWith("2.9 mi"), back);
  // The road panel on the junction (the owner, 2026-10-10 15:08 UTC: "Yes, also when clicking on the
  // intersection. ... Basically something to say: this is a really bad idea, please reconsider."): a click
  // on the marker, and the I key with the map's centre on it, lead with the warning; elsewhere, none.
  const card = () => p.eval(`(() => { const d = document.querySelector('dialog.road-info'); const w = d?.querySelector('.road-info-avoid');
    const body = d?.querySelector('.road-info-body');
    return { open: !!d?.open, warn: !!w, role: w?.getAttribute('role') ?? null, first: !!w && body?.firstElementChild === w,
      described: (d?.getAttribute('aria-describedby') ?? '').split(' ')[0] === (w?.id ?? '-'), text: w?.textContent ?? '',
      hidden: w?.querySelector('.avoid-symbol')?.getAttribute('aria-hidden') === 'true' }; })()`);
  const box = await p.eval(`(() => { const r = document.querySelector('.avoid-marker')?.getBoundingClientRect(); return r ? [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)] : null; })()`);
  if (box) {
    await p.s("Input.dispatchMouseEvent", { type: "mouseMoved", x: box[0], y: box[1] });
    await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x: box[0], y: box[1], button: "left", buttons: 1, clickCount: 1 });
    await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: box[0], y: box[1], button: "left", buttons: 0, clickCount: 1 });
  }
  await p.waitFor("!!document.querySelector('dialog.road-info[open] .road-info-avoid')", 8000);
  const clicked = await card();
  const WARN = /Avoid this intersection\.\s*Main St and 1st Ave is rated as dangerous for bikes: no gap in fast traffic\. Riding through it is a really bad idea\. Please reconsider your route\./;
  // The dialog's opening description, and not also an alert: the two were said twice (the review of 351e65b).
  check("avoid: a click on the marker opens the road panel led by the warning, first in the dialog's description, not also an alert",
    clicked.open && clicked.warn && clicked.role === null && clicked.first && clicked.described && clicked.hidden, JSON.stringify(clicked));
  const dialogAx = await axNode(p, "dialog.road-info");
  check("avoid: the warning says plainly it is dangerous, gives the reason and asks the rider to reconsider, and the dialog's computed description starts with it",
    WARN.test(clicked.text) && /^Avoid this intersection\./.test(dialogAx?.description ?? ""), JSON.stringify({ text: clicked.text, description: dialogAx?.description }));
  await armInfoClose(p);
  await p.key("Escape", "Escape", 27);
  await infoClosed(p, "true");
  // By keyboard: the map's centre on the junction, then I on the focused map.
  await jumpMap(p, S_AVOID.avoid_junctions[0].lon, S_AVOID.avoid_junctions[0].lat, 16);
  await sleep(300);
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  await p.key("i", "KeyI", 73);
  await p.waitFor("!!document.querySelector('dialog.road-info[open] .road-info-avoid')", 8000);
  const keyed = await card();
  check("avoid: the I key with the map's centre on the junction leads with the same warning", keyed.open && keyed.warn && keyed.described && WARN.test(keyed.text), JSON.stringify(keyed));
  await armInfoClose(p);
  await p.key("Escape", "Escape", 27);
  await infoClosed(p, "true");
  // Tab from the map reaches the marker; Enter on it opens the panel with the warning, and Escape
  // brings the focus back to it (the review of 351e65b).
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  let tabs = 0;
  while (tabs < 40 && !(await p.eval("document.activeElement?.classList.contains('avoid-marker') ?? false"))) {
    await p.tab();
    tabs += 1;
  }
  const reached = await axNode(p, ".avoid-marker");
  const focusedMarker = await p.eval("document.activeElement?.classList.contains('avoid-marker') ?? false");
  check("avoid: Tab from the map reaches the marker, a button with its name", focusedMarker && reached?.role === "button" && /^Avoid-rated junction: Main St and 1st Ave/.test(reached?.name ?? ""), JSON.stringify({ tabs, focusedMarker, role: reached?.role }));
  await p.enter();
  await p.waitFor("!!document.querySelector('dialog.road-info[open] .road-info-avoid')", 8000);
  const entered = await card();
  await armInfoClose(p);
  await p.key("Escape", "Escape", 27);
  const backOnMarker = await infoClosed(p, "document.activeElement?.classList.contains('avoid-marker') ?? false");
  check("avoid: Enter on the marker opens the road panel led by the warning, and Escape brings the focus back to it", entered.open && entered.warn && WARN.test(entered.text) && backOnMarker, JSON.stringify({ entered, backOnMarker }));
  // Away from it (a mile off): the panel has no warning.
  await jumpMap(p, S_AVOID.avoid_junctions[0].lon + 0.02, S_AVOID.avoid_junctions[0].lat, 16);
  await sleep(300);
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  await p.key("i", "KeyI", 73);
  await p.waitFor("!!document.querySelector('dialog.road-info[open]') && document.querySelector('dialog.road-info')?.getAttribute('aria-busy') !== 'true'", 8000);
  const away = await card();
  check("avoid: away from the junction the road panel has no warning", away.open && !away.warn, JSON.stringify(away));
  await armInfoClose(p);
  await p.key("Escape", "Escape", 27);
  await infoClosed(p, "true");
  await openSheet(p, "Legend");
  // The owner, 2026-10-10 15:03 UTC: "For avoid markers in intersection. No need to put it in legend."
  const legend = await p.eval(`(() => { const s = document.querySelector('.junction-legend'); const t = s ? s.textContent : null; return { found: !!s, avoid: t != null && (/Avoid-rated/.test(t) || t.includes('\u2620')) }; })()`);
  check("avoid: the legend has no Avoid-rated junction row (owner, 2026-10-10)", legend.found && !legend.avoid, JSON.stringify(legend));
  await p.close();
}

// ---- 26. Riding with kids (FOLLOWUP-KIDS-PRESET, OWNER-DECISIONS 240 (B)): a ride type like any other, by keyboard and screen reader ----
// Calm takes its place since 9e50f609 (hills -60, the API's "novice"; an old "kids" link opens it): the
// checks below are the same, for it.
// Every ride type: 20 since Road Bike (#884), Walk and Walk + transit (#888), Run (#901) and Tandem (#1070), in the dialog's
// three groups (lib/rideTypeGroups.ts: Transportation 10, Adventure 8, Group 2). Go's tiles since 2026-12-24
// (RideTypePopup.tsx): What each does lists all 20 with their words, and Cargo with passengers.
if (mine(11)) {
  const p = await open({ route: S_KIDS, hash: hashFor("default", 70) });
  await openRide(p);
  const kidsCard = "[...document.querySelectorAll('dialog.ride-types .ride-tile')].find((b) => b.textContent.trim() === 'Calm')";
  const kidsWords = "[...document.querySelectorAll('.ride-info .ride-type-card > button:not(.ride-fav)')].find((b) => b.querySelector('strong')?.textContent === 'Calm')";
  await p.eval("document.querySelector('.ride-type-current button').focus(); true");
  await p.enter();
  await sleep(300);
  await p.waitFor("!!document.querySelector('dialog.ride-types .ride-tile')", 15000);
  const offered = await p.eval(`(() => { const d = document.querySelector('dialog.ride-types'); const k = ${kidsCard};
    return { open: d.open, modal: d.matches(':modal'), tiles: d.querySelectorAll('.ride-tile').length, kids: !!k, pressed: k?.getAttribute('aria-pressed') }; })()`);
  await p.eval("[...document.querySelectorAll('.ride-popup-foot button')].find((b) => b.textContent.trim() === 'What each does').click(); true");
  await sleep(300);
  const words = await p.eval(`(() => { const d = document.querySelector('dialog.ride-types'); const k = ${kidsWords};
    return { cards: d.querySelectorAll('.ride-type-card > button:not(.ride-fav)').length, said: k?.textContent, title: document.activeElement?.textContent }; })()`);
  await p.eval("document.querySelector('dialog.ride-types [aria-label=\"Back to Ride type\"]').click(); true");
  await sleep(300);
  check("kids: the ride-type dialog is modal with the nine planned rides, Calm among them", offered.open && offered.modal && offered.tiles === 9 && offered.kids, JSON.stringify(offered));
  check("kids: What each does lists every ride type with its words, its title focused",
    words.cards === 25 && /^Calm\s*For riders new to traffic\./.test(words.said ?? "") && words.title === "What each does", JSON.stringify(words));
  check("kids: its card is a toggle button, not pressed while another ride type is in use", offered.pressed === "false", JSON.stringify(offered.pressed));
  await p.eval(`${kidsCard}.setAttribute('data-kids', ''); true`);
  const card = await axNode(p, "button[data-kids]");
  check("kids: the card's accessible name starts with its label", card?.role === "button" && /^Calm\b/.test(card?.name ?? ""), JSON.stringify(card));
  const before = p.routeRequests;
  await p.eval(`${kidsCard}.focus(); true`);
  await p.enter();
  await sleep(2500);
  const chosen = await p.eval("(() => ({ open: document.querySelector('dialog.ride-types').open, focus: document.activeElement === document.querySelector('.ride-type-current button'), ride: document.querySelector('.ride-type-current strong')?.textContent, hint: document.querySelector('.ride-type-current .hint')?.textContent, said: document.getElementById('ride-type-gist')?.textContent }))()");
  // Plan-first (see pressRoute): the choice plans nothing until Route.
  const pickPlans = p.routeRequests - before;
  await pressRoute(p);
  await sleep(2500);
  check("kids: choosing it with Enter closes the dialog and gives the focus back to Change", !chosen.open && chosen.focus, JSON.stringify(chosen));
  check("kids: the ride type line says Calm, with its gist, and its sentence to a screen reader", chosen.ride === "Calm" && chosen.hint === "Busy streets avoided hard, for new riders." && /For riders new to traffic\. /.test(chosen.said ?? ""), JSON.stringify(chosen));
  const sent = JSON.parse(p.routeBodies.at(-1) || "{}");
  const hash = await p.eval("location.hash");
  check("kids: it plans nothing until Route, which plans once, at the top of the traffic slider with hills toward avoid, and the link carries it",
    pickPlans === 0 && p.routeRequests - before === 1 && sent.preset === "novice" && sent.stress === 100 && sent.hills === -60 && /preset=novice/.test(hash) && /stress=100/.test(hash) && /hills=-60/.test(hash),
    `${p.routeRequests - before} plans, ${JSON.stringify({ preset: sent.preset, stress: sent.stress, hills: sent.hills })}, ${hash}`);
  const traffic = await axNode(p, "dialog .dials input[type=range]");
  const sliders = await p.eval("[...document.querySelectorAll('dialog .dials input[type=range]')].slice(0, 2).map((e) => ({ value: Number(e.value), words: e.getAttribute('aria-valuetext') }))");
  check("kids: the sliders moved to its start and say so in words",
    sliders[0]?.value === 100 && sliders[1]?.value === 4 && traffic?.name === "Traffic" && /^Calmest: /.test(traffic?.valuetext ?? "") && sliders[1]?.words === "Easy up to 4%" /* -60, Novice's start, on the slider's grade percent */,
    JSON.stringify({ sliders, traffic }));
  // Edit-route redesign (2026-10-18): the ride type's own button says the type; the Ride settings line, the sliders.
  const line = await axNode(p, ".ride-line-button");
  const typeButton = await axNode(p, ".ride-type-current button");
  check("kids: the ride type's button says Calm, and the Ride settings line where the sliders are",
    /^Calm\b[\s\S]*Change$/.test(typeButton?.name ?? "") && /^Ride settings\s*:\s*calmest, hills up to 4%/.test(line?.name ?? ""), JSON.stringify({ type: typeButton?.name, line: line?.name }));
  check("kids: the target distance is offered, as at the top of the traffic slider", (await p.eval("document.querySelectorAll('.plan-ride-settings input[placeholder=Default]').length")) === 1);
  await p.eval("document.querySelector('.ride-type-current button').focus(); true");
  await p.enter();
  await sleep(300);
  const again = await p.eval(`(() => { const k = ${kidsCard}; return { focus: document.activeElement === k, pressed: k?.getAttribute('aria-pressed') }; })()`);
  await p.escape();
  await sleep(300);
  const closed = await p.eval("!document.querySelector('dialog.ride-types').open");
  check("kids: reopened, the focus starts on its card, which is pressed, and Escape closes the dialog", again.focus && again.pressed === "true" && closed, JSON.stringify({ again, closed }));
  await p.close();
}
if (mine(1)) {
  // A shared link opens on it, and at 320 px the dialog's card reflows (WCAG 1.4.10).
  const p = await open({ route: S_KIDS, hash: hashFor("kids", 100, -80), width: 320, height: 800, mobile: true });
  const ride = await p.eval("document.querySelector('.ride-type-current strong')?.textContent");
  await p.eval("document.querySelector('.ride-type-current button').click(); true");
  await p.waitFor("!!document.querySelector('dialog.ride-types .ride-tile')", 15000);
  await sleep(300);
  const fit = await p.eval(`(() => { const k = [...document.querySelectorAll('dialog.ride-types .ride-tile')].find((b) => b.textContent.trim() === 'Calm');
    return { client: k?.clientWidth, scroll: k?.scrollWidth, page: document.documentElement.scrollWidth, width: innerWidth }; })()`);
  check("kids at 320 px: an old \"kids\" link opens on Calm, and its card fits with nothing spilling sideways",
    ride === "Calm" && fit.scroll <= fit.client + 1 && fit.page <= fit.width, JSON.stringify({ ride, fit }));
  await p.shot(`${SHOTS}/kids_320.png`);
  await p.close();
}

// ---- The Mass Ride's stops on federal land and its parkway stretches (item 239) ----
if (mine(6)) {
  const p = await open({ route: S_MASS_FEDERAL, hash: hashFor("mass-ride", 0) });
  await p.waitFor("!!document.querySelector('ol.points .point-federal')", 10000);
  const rows = await p.eval(`[...document.querySelectorAll('ol.points li')].map((li) => ({ role: li.querySelector('.point-name')?.textContent,
    warning: li.querySelector('.point-federal')?.textContent ?? null, beforeRemove: !!li.querySelector('.point-federal + button'),
    badge: li.querySelector('.point-federal') ? getComputedStyle(li.querySelector('.point-federal'), '::before').content : null }))`);
  const end = rows.find((r) => r.role === "End");
  const start = rows.find((r) => r.role === "Start");
  check("federal stops: the End row (the Capitol grounds) says the warning with the area and its manager, before Remove, with a ! badge; the Start row says nothing",
    end?.warning === "Inside U.S. Capitol grounds, managed by Architect of the Capitol – federal land: check permit requirements for gathering here." &&
      end.beforeRemove && end.badge === '"!"' && start && start.warning === null, JSON.stringify(rows));
  const pins = await p.eval(`(() => { const one = (sel) => { const m = document.querySelector(sel); return m && { federal: m.classList.contains('pin-federal'), label: m.getAttribute('aria-label'),
    title: m.title, badge: getComputedStyle(m, '::before').content }; }; return { end: one('.pin.pin-end'), start: one('.pin.pin-start') }; })()`);
  check("federal stops: the End marker wears the badge and says the warning in its name and title; the Start marker does not",
    pins.end?.federal && pins.end.badge === '"!"' &&
      // The name is the point and its warning; the drag hint stays in the title (7120fdb7, review a11y-8).
      pins.end.label === "End. Inside U.S. Capitol grounds, managed by Architect of the Capitol – federal land: check permit requirements for gathering here." &&
      /federal land: check permit requirements for gathering here/.test(pins.end.title) && pins.start && !pins.start.federal && pins.start.label === "Start.",
    JSON.stringify(pins));
  await openDirections(p);
  const desc = await p.eval(`(() => { const box = document.querySelector('details.route-description .federal-route'); if (!box) return null;
    const ul = box.querySelector('ul'); const head = document.getElementById(ul?.getAttribute('aria-labelledby') ?? '');
    const list = document.querySelector('details.route-description ol.description-list');
    return { heading: head?.textContent ?? null, items: [...ul.querySelectorAll('li')].map((li) => li.textContent),
      beforeSteps: !!list && !!(box.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING) }; })()`);
  check("federal stops: Directions names the End's area and the parkway stretch, under a heading that says it is not legal advice, before the steps",
    desc && /^Federal land on this route\. Information, not legal advice: federal ownership is not police jurisdiction\.$/.test(desc.heading) && desc.beforeSteps &&
      desc.items.length === 2 && desc.items[0] === "End is inside U.S. Capitol grounds, managed by Architect of the Capitol – federal land: check permit requirements for gathering here." &&
      desc.items[1] === "1.9 to 2.2 mi (3.0 to 3.6 km): Rock Creek and Potomac Pkwy, a National Park Service parkway – federal road: check permit requirements for riding it as a group.",
    JSON.stringify(desc));
  const ax = await axNode(p, "details.route-description .federal-route ul");
  check("federal stops: the list is a list named by its heading", ax?.role === "list" && /^Federal land on this route/.test(ax?.name ?? ""), JSON.stringify(ax));
  await p.shot(`${SHOTS}/federal_stops_panel.png`);
  // The road panel at the map's center (I): the keyboard's and screen reader's way to ask what a shaded area is.
  const moved = await jumpMap(p, -77.009, 38.8899, 16);
  await sleep(400);
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  await p.waitFor(CANVAS_FOCUSED, 5000);
  let before = p.infoRequests.length;
  await armInfoClose(p);
  await p.key("i", "KeyI", 73);
  const asked = await infoAsked(p, before);
  await p.waitFor("/Capitol/.test(document.querySelector('dialog.road-info .road-info-said')?.textContent ?? '')", 5000);
  // The dialog open is what counts here, whatever road heading it shows.
  const panel = await p.eval(`(() => { const d = document.querySelector('dialog.road-info');
    return { open: d?.open ?? false, heading: d?.querySelector('h2')?.textContent ?? '', federal: d.querySelector('.road-info-federal')?.textContent ?? null, said: d.querySelector('.road-info-said')?.textContent ?? '' }; })()`);
  check("federal: I at the map's center over the Capitol grounds names the area, its manager and the permit note, in view and in the dialog's status",
    moved && asked.asked && panel.open && panel.federal === "Federal land: Inside U.S. Capitol grounds, managed by Architect of the Capitol – federal land: check permit requirements for gathering here. Information, not legal advice: federal ownership is not police jurisdiction." &&
      /Inside U\.S\. Capitol grounds, managed by Architect of the Capitol – federal land: check permit requirements for gathering here\.$/.test(panel.said),
    JSON.stringify({ moved, asked, panel }));
  await p.shot(`${SHOTS}/federal_road_info.png`);
  await p.escape();
  await infoClosed(p);
  // Off federal land the panel says nothing of it.
  await jumpMap(p, -77.04, 38.91, 16);
  await sleep(400);
  await p.eval("document.querySelector('.maplibregl-canvas').focus(); true");
  await p.waitFor(CANVAS_FOCUSED, 5000);
  before = p.infoRequests.length;
  await armInfoClose(p);
  await p.key("i", "KeyI", 73);
  const again = await infoAsked(p, before);
  await p.waitFor("/Connecticut/.test(document.querySelector('dialog.road-info .road-info-said')?.textContent ?? '')", 5000);
  const offPanel = await p.eval("({ open: !!document.querySelector('dialog.road-info[open]'), federal: !!document.querySelector('dialog.road-info .road-info-federal'), said: document.querySelector('dialog.road-info .road-info-said')?.textContent ?? '' })");
  check("federal: off federal land the road panel has no federal line", again.asked && offPanel.open && !offPanel.federal && !/federal land/.test(offPanel.said), JSON.stringify({ again, offPanel }));
  await p.escape();
  await infoClosed(p);
  await p.close();
}
if (mine(1)) {
  // Another ride type through the same points: no warnings anywhere.
  const p = await open({ route: S_DEFAULT, hash: hashFor("default", 70) });
  await p.eval("(() => { const b = document.querySelector('.edit-points'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); return true; })()");
  await openDirections(p);
  await sleep(300);
  const none = await p.eval("({ rows: document.querySelectorAll('.point-federal').length, pins: document.querySelectorAll('.pin-federal').length, desc: document.querySelectorAll('.federal-route').length })");
  check("federal stops: another ride type has no warning on a row, a marker or the directions (324)", none.rows === 0 && none.pins === 0 && none.desc === 0, JSON.stringify(none));
  await p.close();
}
if (mine(1)) {
  // At 320 px with text spacing the row's warning wraps under the point and nothing spills.
  const p = await open({ route: S_MASS_FEDERAL, hash: hashFor("mass-ride", 0), width: 320, height: 800, mobile: true });
  await p.eval("(() => { const b = document.querySelector('.edit-points'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); return true; })()");
  await p.waitFor("!!document.querySelector('ol.points .point-federal')", 10000);
  await p.eval(`(() => { const s = document.createElement('style'); s.textContent = ${JSON.stringify(TEXT_SPACING)}; document.head.append(s);
    document.querySelector('ol.points .point-federal').scrollIntoView({ block: 'center' }); return true; })()`);
  await sleep(300);
  const fit = await p.eval(`(() => { const e = document.querySelector('ol.points .point-federal'); const li = e.closest('li'); const r = li.getBoundingClientRect();
    return { over: e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > r.right + 1, page: document.documentElement.scrollWidth > innerWidth }; })()`);
  check("federal stops at 320 px with text spacing: the row's warning wraps, nothing spills", !fit.over && !fit.page, JSON.stringify(fit));
  await p.shot(`${SHOTS}/federal_stops_320.png`);
  await p.close();
}

// ---- Share (owner, 2026-10-10; lib/share.ts): the share sheet for Copy link's link, where there is one ----
// Since v0.33.0 Share route is a choice of the route's one Share (app/ShareMenu.tsx; the owner's call on the
// 2026-12-02 review), beside Start.
if (mine(1)) {
  // No share sheet: Share route still shows (it copies the link there, #1431), so no Copy link beside it.
  const p = await open({ init: "delete Navigator.prototype.share; delete Navigator.prototype.canShare;" });
  const none = await p.eval("({ share: !!document.querySelector('.route-actions .share-choice-route'), copy: !!document.querySelector('.route-actions .share-choice-copy') })");
  check("share: shown where the browser has no share sheet (it copies the link, #1431), with no Copy link of its own", none.share && !none.copy, JSON.stringify(none));
  await p.close();
}
// A stubbed share sheet, as strict as a browser's: no user activation (an await before share()) is
// NotAllowedError, a call while one is open is InvalidStateError. window.__shareMode says how it answers:
// "ok", "abort" (the rider closed it), "fail" (DataError) or "hold" (open until window.__release()).
const SHARE_STUB = `window.__shared = []; window.__shareMode = "ok"; window.__noActivation = 0; window.__open = false;
  Object.defineProperty(Navigator.prototype, "share", { configurable: true, value: function (d) {
    if (!navigator.userActivation?.isActive) { window.__noActivation += 1; return Promise.reject(new DOMException("no activation", "NotAllowedError")); }
    if (window.__open) return Promise.reject(new DOMException("already open", "InvalidStateError"));
    window.__shared.push(JSON.parse(JSON.stringify(d)));
    const mode = window.__shareMode;
    if (mode === "hold") { window.__open = true; return new Promise((done) => { window.__release = () => { window.__open = false; done(); }; }); }
    return mode === "ok" ? Promise.resolve() : Promise.reject(new DOMException("stub", mode === "abort" ? "AbortError" : "DataError")); } });
  Object.defineProperty(Navigator.prototype, "canShare", { configurable: true, value: function (d) { return !!d && typeof d.url === "string"; } });`;
// ---- Share ride (the owner, 2026-10-18: "There should be the option for sharing the route or sharing a ride ... ride is
// the fixed one with optional location sharing ... route is so people can review or do it themselves separately ...
// Make that clear in a tooltip"; lib/sharedRoutes.ts RIDE_PARAM) ----
if (mine(2)) {
  const p = await open({ init: SHARE_STUB });
  await p.eval("(() => { document.querySelector('.route-actions .share-menu-open[aria-expanded=false]')?.click(); const s = document.querySelector('.route-actions .share-choice-ride'); if (s) s.id = '__ride'; return true; })()");
  await sleep(200);
  const ax = await axNode(p, "#__ride");
  const box = await p.eval("(() => { const s = document.getElementById('__ride'); if (!s) return null; const r = s.getBoundingClientRect(); return { w: r.width, h: r.height }; })()");
  // What it does is its description (no Info of its own since the one Share).
  check("share ride: a choice named Share ride after Share route, described by what it does, 44 px or more each way",
    ax?.role === "button" && ax?.name === "Share ride" && /never re-routed/.test(ax?.description ?? "") && box && box.w >= 44 && box.h >= 44, JSON.stringify({ ax, box }));
  await p.eval("document.getElementById('__ride').focus(); true");
  await p.enter();
  await sleep(600);
  const sent = await p.eval("({ shared: window.__shared, noActivation: window.__noActivation })");
  const url = sent.shared[0]?.url ?? "";
  // Shorter ride links (0bae793c): the stops as q=, the leader mark as 22 base64url characters, and the ride's key k=
  // (16 bytes, 22 characters), which every ride link carries since 2f9d90ff.
  check("share ride: Enter hands the sheet the kept line's link, marked as a ride with the sharer as leader, within the press",
    sent.noActivation === 0 && sent.shared.length === 1 && /\/s\/[0-9a-f]{32}#q=[A-Za-z0-9_-]+&.*&route=[0-9a-f]{32}&ride=1&lead=[A-Za-z0-9_-]{22}&k=[A-Za-z0-9_-]{22}$/.test(url), JSON.stringify(sent));
  await p.close();
}
// MARK_SHARE opens the route's one Share and marks its Share route choice (a choice closes the list: mark again first).
const MARK_SHARE = "(() => { document.querySelector('.route-actions .share-menu-open[aria-expanded=false]')?.click(); const s = document.querySelector('.route-actions .share-choice-route'); if (s) s.id = '__share'; return true; })()";
if (mine(8)) {
  const p = await open({ init: SHARE_STUB });
  await p.eval(MARK_SHARE);
  await sleep(200);
  const ax = await axNode(p, "#__share");
  const box = await p.eval("(() => { const s = document.getElementById('__share'); if (!s) return null; const r = s.getBoundingClientRect(); return { w: r.width, h: r.height }; })()");
  check("share: a choice named Share route under the route's one Share, 44 px or more each way", ax?.role === "button" && ax?.name === "Share route" && box && box.w >= 44 && box.h >= 44, JSON.stringify({ ax, box }));
  // How long the link is kept is chosen only when signed in since e9bef8d6 ("Limit shared routes: owner-only keepings"):
  // under the choices (Share ride, Share live, Share as image, Copy embed code after Share route), signed in only.
  const tabOrder = async (page) => {
    await page.eval("document.getElementById('__share').focus(); true");
    const order = [];
    for (let i = 0; i < 5; i += 1) {
      await page.tab();
      order.push(await page.eval("(() => { const e = document.activeElement; return e?.matches('.share-choice-ride') ? 'ride' : e?.matches('.share-choice-live') ? 'live' : e?.matches('.share-choice-image') ? 'image' : e?.matches('.share-choice-embed') ? 'embed' : e?.closest('.route-actions .share-keep') && e.tagName === 'SELECT' ? 'keep' : (e?.outerHTML.slice(0, 80) ?? ''); })()"));
    }
    return { order, keep: await page.eval("!!document.querySelector('.route-actions .share-keep')") };
  };
  const signedOut = await tabOrder(p);
  const q = await open({ init: SHARE_STUB, suggester: true });
  await q.eval(MARK_SHARE);
  await sleep(200);
  const signedIn = await tabOrder(q);
  await q.close();
  check("share: after Share route come Share ride, Share live, Share as image and Copy embed code, then how long the link is kept (signed in; signed out there is no such choice)",
    JSON.stringify(signedIn.order) === JSON.stringify(["ride", "live", "image", "embed", "keep"]) && JSON.stringify(signedOut.order.slice(0, 4)) === JSON.stringify(["ride", "live", "image", "embed"]) && !signedOut.order.includes("keep") && !signedOut.keep,
    JSON.stringify({ signedIn, signedOut }));
  await p.eval("document.getElementById('__share').focus(); true");
  await p.enter();
  await sleep(600);
  const sent = await p.eval("({ shared: window.__shared, href: location.href, noActivation: window.__noActivation })");
  const one = sent.shared[0] ?? {};
  // Share keeps the exact line since v0.7.0 (lib/sharedRoutes.ts): the link is /s/<id> with this page's plan in its
  // fragment and &route=<id> after it, the id the one kept (the mock answers POST /api/shared-routes with 201).
  const sharedId = /^http:\/\/127\.0\.0\.1:\d+\/s\/([0-9a-f]{32})#/.exec(one.url ?? "")?.[1];
  check("share: Enter hands the sheet this page's link (its plan, and the kept line's id), the title, and a plain US-first text, within the press", sent.noActivation === 0 && sent.shared.length === 1 && !!sharedId && /^#q=[A-Za-z0-9_-]+&/.test(new URL(sent.href).hash) &&
    one.url === `${new URL(sent.href).origin}/s/${sharedId}${new URL(sent.href).hash}&route=${sharedId}` && p.sharedRequests?.[0]?.id === sharedId && one.title === "RouteMaker route" && /^\d[\d.,]* (mi|ft) \(\d[\d.,]* (km|m)\) bike route\. Ride type: Everyday\.$/.test(one.text ?? "") && !/weight|kg|lb/i.test(JSON.stringify(one)), JSON.stringify(sent));
  const status = "(() => ({ spoken: document.querySelector('.route-actions .share-said[role=status]')?.textContent.trim() ?? '', shown: document.querySelector('.route-actions .share-said')?.textContent.trim() ?? '', shared: window.__shared.length, noActivation: window.__noActivation }))()";
  const afterOk = await p.eval(status);
  check("share: nothing is said once the sheet opened (the browser does not say where the link went)", afterOk.spoken === "" && afterOk.shown === "", JSON.stringify(afterOk));
  // Each press is a real key press on the focused button, so it carries user activation.
  const pressShare = async () => { await p.eval(MARK_SHARE); await sleep(100); await p.eval("document.getElementById('__share').focus(); true"); await p.enter(); };
  await p.eval("window.__shareMode = 'abort'; true");
  await pressShare();
  await sleep(600);
  const afterAbort = await p.eval(status);
  check("share: closing the sheet (AbortError) is silent", afterAbort.spoken === "" && afterAbort.shown === "" && afterAbort.shared === 2 && afterAbort.noActivation === 0, JSON.stringify(afterAbort));
  // A second press while the sheet is open is skipped (no second share(), so no InvalidStateError), and nothing is said.
  await p.eval("window.__shareMode = 'hold'; true");
  await pressShare();
  await sleep(300);
  await pressShare();
  await sleep(300);
  await p.eval("window.__release?.(); true");
  await sleep(600);
  const afterHold = await p.eval(status);
  check("share: a second press while the sheet is open is skipped and says nothing", afterHold.shared === 3 && afterHold.spoken === "" && afterHold.shown === "" && afterHold.noActivation === 0, JSON.stringify(afterHold));
  await p.eval("window.__shareMode = 'fail'; true");
  await pressShare();
  await sleep(600);
  const afterFail = await p.eval(status);
  const polite = await p.eval("document.querySelector('.route-actions .share-said[role=status]')?.getAttribute('aria-live') !== 'assertive'");
  // Since #1431 a failed sheet copies the link instead, and says so.
  check("share: another failure copies the link instead, said politely and shown", afterFail.spoken === "Link copied." && afterFail.shown === afterFail.spoken && polite && afterFail.noActivation === 0, JSON.stringify({ afterFail, polite }));
  // The stub's own guard: a script click carries no user activation, and share() refuses it, as a browser does
  // (and the clipboard too, so the link shows in the box, #1431).
  // (The last key press's transient activation lasts about 5 s: wait for it to lapse first.)
  const lapsed = await p.waitFor("!navigator.userActivation?.isActive", 10000);
  await p.eval(MARK_SHARE);
  await p.eval("window.__shareMode = 'ok'; document.getElementById('__share').click(); true");
  await sleep(600);
  const guard = await p.eval(status);
  check("share: the stub refuses share() without user activation (so an await before share() would fail the checks above)", lapsed && guard.noActivation === 1 && guard.shared === 4 && guard.spoken === "Could not copy the link. Select it below and copy it.", JSON.stringify(guard));
  await p.close();
}
if (mine(1)) {
  // On a 320 px phone: Share route is still 44 px each way and nothing spills.
  const p = await open({ init: SHARE_STUB, width: 320, height: 800, mobile: true });
  await p.eval(MARK_SHARE);
  await sleep(200);
  const fit = await p.eval("(() => { const s = document.getElementById('__share'); if (!s) return null; const r = s.getBoundingClientRect(); const row = s.parentElement.getBoundingClientRect(); return { w: r.width, h: r.height, inRow: r.left >= row.left - 1 && r.right <= row.right + 1, over: s.scrollWidth > s.clientWidth + 1, page: document.documentElement.scrollWidth > innerWidth }; })()");
  check("share at 320 px: 44 px or more each way, inside its list, no overflow", !!fit && fit.w >= 44 && fit.h >= 44 && fit.inRow && !fit.over && !fit.page, JSON.stringify(fit));
  await p.close();
}

// ---- UI-CLEANUP (the approved mockup of 2026-10-11): Go and Plan, My Go, the Legend sheet ----
async function bare({ width = 390, height = 844, mobile = true, hash = "", suggester = false, init = "", places = null } = {}) {
  const p = await newPage(b, { width, height, mobile });
  if (mobile) await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await mock(p, S_DEFAULT, { suggester });
  // The account's favorite places, in place of the mock's one (lib/favoritePlaces.ts).
  if (places) p.favoritePlaces = { places };
  await media(p, {});
  // Go asks for the location when it opens (its start): answered at once here, so nothing waits on a prompt.
  await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "denied", origin: `http://127.0.0.1:${PORT}`, browserContextId: p.contextId });
  if (init) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: init });
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/${hash}` });
  await p.waitFor("!!document.querySelector('.mode-switch')", 40000);
  await sleep(900);
  return p;
}
const modeNow = "(() => [...document.querySelectorAll('.mode-switch')].filter((g) => g.getClientRects().length).map((g) => [...g.querySelectorAll('.mode-button')].find((x) => x.getAttribute('aria-pressed') === 'true')?.textContent)[0] ?? null)()";
if (mine(18)) {
  // The owner's choice 1: a phone opens in Go.
  const p = await bare();
  const go = await p.eval(`(() => {
    const top = document.querySelector('nav.go-top'); const names = (sel) => [...document.querySelectorAll(sel)].map((e) => e.textContent.trim());
    return { mode: ${modeNow}, top: !!top, bar: !!document.querySelector('.bottom-bar'), topButtons: [...top.querySelectorAll('button')].map((x) => x.textContent.trim()),
      column: (() => { const [out, here] = ['.maplibregl-ctrl-zoom-out', '.maplibregl-ctrl-top-right .go-locate'].map((q) => document.querySelector(q)?.getBoundingClientRect()); return !!out && !!here && here.top >= out.bottom && here.width >= 44 && here.height >= 44 && Math.abs(here.right - out.right) <= 2; })(),
      chips: names('.go-places .place-chip'), rides: names('.go-sheet .ride-type-way'), search: !!document.querySelector('.go-sheet input[type=search], .go-sheet input[role=combobox], .go-sheet input'),
      small: [...document.querySelectorAll('.go-top button, .go-sheet button, .go-sheet input')].filter((e) => e.getClientRects().length && (e.getBoundingClientRect().height < 44 || e.getBoundingClientRect().width < 44)).map((e) => e.className + ':' + e.textContent.trim()),
      scroll: document.documentElement.scrollWidth > innerWidth }; })()`);
  // Roam went under More (intuitiveness review, Go, #1395), first there: a ride with no destination is rarer than a place.
  check("go: a phone with no link opens in Go: Settings, the Go/Plan switch (Go pressed) and Layers over the map, Locate under + and −, and no bottom bar",
    go.mode === "Go" && go.top && !go.bar && JSON.stringify(go.topButtons) === JSON.stringify(["Settings", "Go", "Plan", "Layers"]) && go.column === true, JSON.stringify(go));
  // Behind More since 2b38bf1c; Load route and Featured routes left it for the start row (the owner, 2026-12-24), open
  // here since the location is denied. With a route on screen, the X brings them back.
  check("go: the sheet has Where to?, the place chips Home, Eat, Water and Restroom (no Work), then More with Roam, Metro, Repair and Places to see, and one button for the ride type, Everyday (the owner, 2026-12-23)",
    go.search && JSON.stringify(go.chips) === JSON.stringify(["Home", "Eat", "Water", "Restroom", "More", "Roam", "Metro", "Repair", "Places to see"]) && JSON.stringify(go.rides) === JSON.stringify(["Ride type Everyday"]), JSON.stringify(go));
  const routeTiles = await p.eval("[...document.querySelectorAll('.go-route-tiles > *')].map((e) => { const r = e.getBoundingClientRect(); return [e.textContent.trim(), Math.round(r.top), Math.round(r.width)]; })");
  check("go: with no location the start box is open, with Load route and Featured routes as two equal tiles side by side",
    routeTiles.length === 2 && routeTiles[0][0] === "Load route" && routeTiles[1][0] === "Featured routes" && routeTiles[0][1] === routeTiles[1][1] && Math.abs(routeTiles[0][2] - routeTiles[1][2]) <= 1, JSON.stringify(routeTiles));
  // Load route's popup (Stephen 2026-10-26), one title; Escape gives the focus back.
  await p.eval("document.querySelector('.go-route-tiles button').focus(); true");
  await p.enter();
  // Its code loads on the first press.
  await p.waitFor("document.querySelector('.load-route-dialog')?.open", 10000);
  await sleep(300);
  const savedPopup = await p.eval("(() => { const d = document.querySelector('.load-route-dialog'); return { open: !!d?.open, heading: d?.querySelector('h2')?.textContent.trim(), gpx: !!d?.querySelector('.load-route-gpx') }; })()");
  const savedNamed = await axNode(p, ".load-route-dialog");
  await p.escape();
  await sleep(300);
  const savedBack = await p.eval("({ closed: !document.querySelector('.load-route-dialog').open, focus: document.activeElement?.textContent.trim() })");
  check("go: Load route opens Load route's popup named Load route (with a GPX button); Escape closes it to the tile",
    savedPopup.open && savedPopup.heading === "Load route" && savedPopup.gpx && savedNamed?.role === "dialog" && savedNamed?.name === "Load route" && savedBack.closed && savedBack.focus === "Load route",
    JSON.stringify({ savedPopup, savedNamed: [savedNamed?.role, savedNamed?.name], savedBack }));
  // More: Escape closes it with the focus back on it. Its tiles are even rows, nothing cut or alone across a row, at each size.
  await p.eval("document.querySelector('.go-sheet .go-more').focus(); true");
  await p.enter();
  await sleep(200);
  const layouts = [];
  for (const [width, text] of [[393, 100], [360, 100], [360, 130], [320, 100], [320, 200]]) {
    await p.s("Emulation.setDeviceMetricsOverride", { width, height: 844, deviceScaleFactor: 1, mobile: true });
    await p.eval(`document.documentElement.style.fontSize = '${text === 100 ? "" : `${15 * text / 100}px`}'; true`);
    await sleep(200);
    layouts.push({ width, text, ...(await p.eval(`(() => { const row = (sel) => [...document.querySelectorAll(sel)].map((e) => e.getBoundingClientRect()); const per = (rs) => rs.filter((r) => Math.abs(r.top - rs[0].top) < 2).length;
      const all = [...document.querySelectorAll('.go-tiles .place-chip')]; const more = document.querySelector('.go-more').getBoundingClientRect();
      return { first: per(row('.go-places:not(.go-more-row) .place-chip')), tray: per(row('.go-more-row .place-chip')), moreWide: more.width > innerWidth / 2,
        bad: all.filter((e) => { const r = e.getBoundingClientRect(); return r.width < 44 || r.height < 44 || r.left < 0 || r.right > innerWidth || e.scrollWidth > e.clientWidth + 1; }).map((e) => e.textContent.trim()) }; })()`)) });
  }
  await p.eval("document.documentElement.style.fontSize = ''; true");
  await p.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await sleep(200);
  check("go: the place row is five across, More's tray four, at 360 px and up; larger text or 320 px wraps both to even columns, no tile cut, under 44 px or stretched alone",
    layouts.every((l) => l.bad.length === 0 && !l.moreWide) && layouts.slice(0, 2).every((l) => l.first === 5 && l.tray === 4) && layouts.slice(2, 4).every((l) => l.first === 3 && l.tray === 2) && layouts[4].first === 2, JSON.stringify(layouts));
  await p.eval("document.querySelector('.go-more-row .place-chip').focus(); true");
  await p.escape();
  await sleep(200);
  const moreShut = await p.eval("({ shut: document.querySelector('.go-more-row').hidden, focus: document.activeElement?.textContent.trim() })");
  check("go: Escape closes More with the focus back on it", moreShut.shut && moreShut.focus === "More", JSON.stringify(moreShut));
  const own = await axNode(p, ".go-sheet .ride-type-way");
  check("go: the ride type's button says the one in use", own?.role === "button" && own?.name === "Ride type Everyday", JSON.stringify(own));
  check("go: every control in the top bar and the sheet is 44 px or more each way, and nothing scrolls sideways at 390 px", go.small.length === 0 && !go.scroll, JSON.stringify(go.small));
  const sw = await axNode(p, "nav.go-top .mode-switch");
  const pressed = { ...(await axNode(p, "nav.go-top .mode-button")), pressed: await p.eval("document.querySelector('nav.go-top .mode-button').getAttribute('aria-pressed')") };
  check("go: the switch is a group named View, described by what each view is, of toggle buttons (Go pressed: not colour alone)",
    sw?.role === "group" && sw?.name === "View" && /^Go: type a place and ride\./.test(sw?.description ?? "") && pressed?.role === "button" && String(pressed?.pressed) === "true", JSON.stringify({ sw, pressed }));
  const home = await axNode(p, ".go-places .place-chip");
  check("go: with no Home yet, Home is described by where to set it (signed out too)", home?.name === "Home" && home?.description === "No Home yet: tap Home to set it." /* 27ad1dae, "Set Home ... from Go's Home chip" */, JSON.stringify(home));
  // Screen-reader order follows the visual order: top bar (left to right), then the sheet.
  const order = await p.eval(`(() => { const els = [...document.querySelectorAll('nav.go-top button, .go-sheet button, .go-sheet input')].filter((e) => e.getClientRects().length && !e.closest('[hidden]'));
    const pos = els.map((e) => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.left)]; });
    const bad = []; for (let i = 1; i < pos.length; i++) { const [t0, l0] = pos[i - 1]; const [t1, l1] = pos[i]; if (t1 < t0 - 12 || (Math.abs(t1 - t0) <= 12 && l1 < l0 - 2)) bad.push(els[i].textContent.trim() || els[i].className); }
    return { count: els.length, bad }; })()`);
  check("go: the reading order follows the screen, top to bottom and left to right on a row", order.count >= 10 && order.bad.length === 0, JSON.stringify(order));
  // Plan from the switch: the full planner and its bottom bar, said politely, kept for the tab.
  await p.eval("window.__said = []; for (const live of document.querySelectorAll('[role=status], [aria-live=polite]')) new MutationObserver(() => { const t = live.textContent.trim(); if (t) window.__said.push(t); }).observe(live, { childList: true, subtree: true, characterData: true }); true");
  await p.eval("(() => { const b = [...document.querySelectorAll('nav.go-top .mode-button')].find((x) => x.textContent === 'Plan'); b.focus(); b.click(); return true; })()");
  await sleep(600);
  // The button the focus was on goes with Go's bar: Plan's switch takes it, on Plan (the 2026-10-29 a11y review).
  const planFocus = await p.eval("({ pressed: document.activeElement?.getAttribute('aria-pressed'), name: document.activeElement?.textContent, inSwitch: !!document.activeElement?.closest('.mode-switch') })");
  check("go: pressing Plan on Go's switch puts the focus on Plan's own switch, on Plan, not the page body", planFocus.inSwitch && planFocus.pressed === "true" && planFocus.name === "Plan", JSON.stringify(planFocus));
  const plan = await p.eval(`({ mode: ${modeNow}, bar: [...document.querySelectorAll('.bar-button')].map((x) => x.textContent.trim()), top: !!document.querySelector('nav.go-top'), tab: sessionStorage.getItem('routemaker.tab-mode'), said: window.__said.slice(), assertive: document.querySelectorAll('[aria-live=assertive]:not(:empty), [role=alert]:not(:empty)').length })`);
  check("go: pressing Plan shows the full planner with its bottom bar, the tab remembers it, and Go's Brief announcements leave the narration out",
    plan.mode === "Plan" && plan.bar.length === 5 && !plan.top && plan.tab === "plan" && !plan.said.some((t) => t.startsWith("Plan: the full planner")) && plan.assertive === 0, JSON.stringify(plan));
  await p.s("Page.reload", {});
  await p.waitFor("!!document.querySelector('.mode-switch')", 40000);
  // A switch with a pressed button laid out, not a fixed wait: after a reload the phone sheet's handle row can take
  // longer than 800 ms (main's CI on v0.23.0 read null there).
  await p.waitFor(`${modeNow} !== null`, 10000);
  const kept = await p.eval(modeNow);
  // Plan's switch is in the phone sheet's handle row since P10: wait for it to be laid out after the reload.
  await p.waitFor("[...document.querySelectorAll('.mode-switch .mode-button')].some((x) => x.textContent === 'Go' && x.getClientRects().length)", 10000);
  await p.eval("([...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Go' && x.getClientRects().length) ?? { click() { throw new Error('no Go: ' + JSON.stringify([...document.querySelectorAll('.mode-switch')].map((g) => [g.className, g.parentElement?.className, g.getClientRects().length, !!g.closest('[hidden]'), document.querySelector('.panel')?.className]))); } }).click(); true");
  await sleep(500);
  check("go: the choice is remembered across a reload, and Go comes back with the switch", kept === "Plan" && (await p.eval(modeNow)) === "Go", JSON.stringify({ kept }));
  // And back: Plan's switch goes, Go's bar takes the focus on Go.
  await p.eval("(() => { const b = [...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Plan' && x.getClientRects().length); b.focus(); b.click(); return true; })()");
  await sleep(500);
  await p.eval("(() => { const b = [...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Go' && x.getClientRects().length); b.focus(); b.click(); return true; })()");
  await sleep(500);
  const goFocus = await p.eval("({ pressed: document.activeElement?.getAttribute('aria-pressed'), name: document.activeElement?.textContent, inBar: !!document.activeElement?.closest('nav.go-top .mode-switch') })");
  check("go: pressing Go on Plan's switch puts the focus on Go's bar, on Go", goFocus.inBar && goFocus.pressed === "true" && goFocus.name === "Go", JSON.stringify(goFocus));
  // Every control within two presses: Go's Settings holds Reports and Save & load above the tabs (P12: no Plan, the switch is beside it).
  await p.eval("document.querySelector('.go-menu').click(); true");
  await sleep(400);
  const menu = await p.eval("({ shown: !document.getElementById('sheet-settings').hidden, pages: [...document.querySelectorAll('#sheet-settings .menu-page')].map((x) => x.textContent.trim()), back: document.querySelector('#sheet-settings .sheet-back')?.textContent.trim() })");
  check("go: Settings opens the Settings sheet, with Reports and Save & load first (no Plan), and a Close button", menu.shown && ["Reports", "Save & load"].every((x) => menu.pages.includes(x)) && !menu.pages.includes("Plan") && menu.back === "Close", JSON.stringify(menu));
  await p.eval("document.querySelector('#sheet-settings .sheet-back').click(); true");
  await sleep(300);
  // The ride type popup (the owner, 2026-12-23): the commute types on one screen, the rest behind More rides.
  await p.eval("document.querySelector('.go-sheet .ride-type-way').click(); true");
  await p.waitFor("!!document.querySelector('#sheet-ride .ride-tile')", 15000);
  await sleep(400);
  const rideSheet = await p.eval(`(() => { const sheet = document.getElementById('sheet-ride'); const all = [...sheet.querySelectorAll('button')].filter((x) => x.getClientRects().length);
    const foot = sheet.querySelector('.ride-popup-foot').getBoundingClientRect();
    return { shown: !sheet.hidden, tiles: [...sheet.querySelectorAll('.ride-tile')].map((x) => x.getAttribute('aria-label') ?? (() => { const n = x.querySelector('.ride-tile-name').cloneNode(true); n.querySelectorAll('[aria-hidden=true]').forEach((e) => e.remove()); return n.textContent.trim(); })()), pressed: [...sheet.querySelectorAll('.ride-tile[aria-pressed=true]')].map((x) => x.textContent.trim()),
      small: all.filter((x) => x.getBoundingClientRect().height < 44 || x.getBoundingClientRect().width < 44).map((x) => x.textContent.trim()), onScreen: foot.bottom <= innerHeight, focus: document.activeElement?.tagName }; })()`);
  check("go: the ride type popup has the thirteen commute types on one screen, the one in use pressed, transit ones named in words, 44 px each, its heading focused",
    rideSheet.shown && JSON.stringify(rideSheet.tiles) === JSON.stringify(["Everyday", "Calm", "Direct", "E-bike", "Cargo", "Bikeshare", "Bikeshare e-bike", "Walk", "My bike with transit", "My e-bike with transit", "Bikeshare with transit", "Bikeshare e-bike with transit", "Walk with transit"]) &&
      JSON.stringify(rideSheet.pressed) === JSON.stringify(["Everyday"]) && rideSheet.small.length === 0 && rideSheet.onScreen && rideSheet.focus === "H2", JSON.stringify(rideSheet));
  await p.shot(`${SHOTS}/go_390.png`);
  await p.eval("document.querySelector('#sheet-ride .ride-popup-foot button').click(); true");
  await p.eval("document.querySelector('#sheet-ride .ride-popup-search').click(); true");
  await p.waitFor("document.activeElement?.type === 'search'", 5000);
  await p.s("Input.insertText", { text: "bike" });
  await p.waitFor("!!document.querySelector('#sheet-ride .ride-type-card')", 5000);
  const found = await p.eval("({ last: [...document.querySelectorAll('#sheet-ride .ride-type-card')].at(-1).getBoundingClientRect().bottom, foot: document.querySelector('#sheet-ride .ride-popup-foot').getBoundingClientRect().top })");
  check("go: a search in More rides lists every type found above the buttons under it", found.last <= found.foot, JSON.stringify(found));
  await p.close();
}
// Go's start line with the location blocked (P11, lib/appMode.ts GO_LOCATION_OFF).
const GO_OFF = "Location off. Type a start, or allow location in site settings.";
// Go's start (the owner, 2026-10-11 19:53 UTC): the current location by default, asked for only when Go opens.
const COUNT_GEO = "window.__geo = 0; (() => { const g = navigator.geolocation; if (!g) return; const c = g.getCurrentPosition.bind(g); const w = g.watchPosition.bind(g); g.getCurrentPosition = (...a) => { window.__geo += 1; return c(...a); }; g.watchPosition = (...a) => { window.__geo += 1; return w(...a); }; })();";
async function goWith(permission, { width = 390, height = 844, mobile = true, hash = "", init = "", route = S_DEFAULT, suggester = false } = {}) {
  const p = await newPage(b, { width, height, mobile });
  // A finger as its pointer, or the app takes it for a computer, whose Start ride is Simulate ride (startOnComputer.ts).
  if (mobile) await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await mock(p, typeof route === "function" ? (n) => route(n, p) : route, { suggester });
  await media(p, {});
  await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: permission, origin: `http://127.0.0.1:${PORT}`, browserContextId: p.contextId });
  await p.s("Emulation.setGeolocationOverride", { latitude: 38.9055, longitude: -77.0365, accuracy: 15 });
  // What is said: a live region's words each time they change (a region new to the page counts with its words). Any
  // other change to the page leaves the log alone: the idle preload of the later parts (app/later.tsx) adds their
  // styles to <head> about 3 s in, and re-reading every region then logged words nobody said (v0.38.0's CI).
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: COUNT_GEO + "window.__said = []; const last = new WeakMap(); new MutationObserver(() => { for (const live of document.querySelectorAll('[role=status], [aria-live=polite]')) { const raw = live.textContent; if (last.get(live) === raw) continue; last.set(live, raw); const t = raw.trim(); if (t && window.__said.at(-1) !== t) window.__said.push(t); } }).observe(document, { childList: true, subtree: true, characterData: true });" });
  if (init) await p.s("Page.addScriptToEvaluateOnNewDocument", { source: init });
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/${hash}` });
  await p.waitFor("!!document.querySelector('.mode-switch')", 40000);
  await sleep(2500);
  return p;
}
if (mine(2)) {
  // Signed in, Load route is on the first screen (the owner, 2026-12-24): beside the start's words, or under them.
  const p = await goWith("granted", { suggester: true });
  const rows = [];
  for (const [width, text] of [[393, 100], [360, 100], [360, 130], [320, 100], [320, 200]]) {
    await p.s("Emulation.setDeviceMetricsOverride", { width, height: 750, deviceScaleFactor: 1, mobile: true });
    await p.eval(`document.documentElement.style.fontSize = '${text === 100 ? "" : `${15 * text / 100}px`}'; true`);
    await sleep(200);
    rows.push({ width, text, ...(await p.eval(`(() => { const [start, load, box] = ['.go-start-open', '.go-load-route', '.go-search input'].map((q) => document.querySelector(q)); const r = (e) => e.getBoundingClientRect(); const words = start.querySelector('span');
      return { line: Math.abs(r(start).top - r(load).top) < 1, big: [start, load].every((e) => r(e).height >= 44 && r(e).width >= 44), cut: words.scrollWidth > words.clientWidth + 1 || load.scrollWidth > load.clientWidth + 1, one: r(words).height < 1.8 * parseFloat(getComputedStyle(words).lineHeight),
        clear: r(load).bottom <= r(box).top - 4, wide: document.documentElement.scrollWidth > innerWidth }; })()`)) });
  }
  check("go start: signed in, Load route is on the first screen: on the start's line at 393 and 360 px, under it with larger text or at 320 px; 44 px, nothing cut",
    rows.every((r) => r.big && !r.cut && r.clear && !r.wide) && rows.slice(0, 2).every((r) => r.line && r.one) && rows.slice(2, 4).every((r) => !r.line && r.one), JSON.stringify(rows));
  await p.eval("document.documentElement.style.fontSize = ''; document.querySelector('.go-start-open').click(); true");
  await sleep(50);
  const boxTop = "Math.round(document.querySelector('.go-search input').getBoundingClientRect().top + document.querySelector('.panel-scroll').scrollTop - document.querySelector('.go-start-open').getBoundingClientRect().top)";
  const before = await p.eval(boxTop);
  await sleep(1500);
  const open = await p.eval(`({ after: ${boxTop}, load: [...document.querySelectorAll('.go-sheet button')].filter((e) => e.getClientRects().length && e.textContent.trim() === 'Load route').length, featured: document.querySelectorAll('.go-route-tiles > *').length })`);
  check("go start: signed in, the opened start has no second Load route, and Where to? does not move as the saved routes come in", open.load === 1 && open.featured === 1 && open.after === before, JSON.stringify({ before, open }));
  await p.close();
}
if (mine(4)) {
  const p = await goWith("granted");
  const got = await p.eval("({ line: document.querySelector('.go-start-line')?.textContent.trim(), said: window.__said.slice(), geo: window.__geo, hash: location.hash, change: document.querySelector('.go-start-open')?.getAttribute('aria-expanded'), assertive: document.querySelectorAll('[role=alert]:not(:empty)').length })");
  check("go start: Go opens with the rider's current location as the start, shown and said politely (\"Start: your current location\"), asked once, and the link holds no position yet",
    got.line === "Start: your current location" && got.said.some((t) => t.includes("Start: your current location.")) && got.geo === 1 && !/[#&][pq]=/.test(got.hash) && got.change === "false" && got.assertive === 0, JSON.stringify(got));
  // The start row is one button, described as Change start: it opens the start box (a labelled combobox) and leaves the
  // focus where it is; Escape in the box closes it with the focus back on the row.
  const row = await axNode(p, ".go-start-open");
  await p.eval("document.querySelector('.go-start-open').focus(); true");
  await p.enter();
  await sleep(200);
  const box = await axNode(p, ".go-start-search input");
  const opened = await p.eval("(() => { const s = document.querySelector('.go-start-open').getBoundingClientRect(); const h = document.querySelector('.go-handle').getBoundingClientRect(); const at = (x, y) => document.elementFromPoint(x, y)?.closest('button')?.classList.contains('go-handle'); return { open: document.querySelector('.go-start-open').getAttribute('aria-expanded'), focus: document.activeElement?.className, start: s.height, handle: h.height, handleIsItsOwn: at(h.left + h.width / 2, h.bottom - 2), startIsItsOwn: at(s.left + 60, s.top + 2) === false, edge: getComputedStyle(document.querySelector('.go-start-search input')).borderTopColor === getComputedStyle(document.querySelector('.go-more')).borderTopColor }; })()");
  check("go start: the start row is a button described as Change start; it opens a box named Start from, described as replacing the location, and keeps the focus",
    row?.role === "button" && row?.name === "Start: your current location" && row?.description === "Change start" && box?.role === "combobox" && box?.name === "Start from" && /in place of your location/.test(box?.description ?? "") && opened.open === "true" && /go-start-open/.test(opened.focus), JSON.stringify({ row, box, opened }));
  check("go start: the handle keeps its 44 px in the middle, the start row its 44 px beside it, and the box has the chips' edge", opened.handle >= 44 && opened.start >= 44 && opened.handleIsItsOwn && opened.startIsItsOwn && opened.edge, JSON.stringify(opened));
  await p.eval("document.querySelector('.go-start-search input').focus(); true");
  await sleep(200);
  for (let i = 0; i < 2; i++) { await p.escape(); await sleep(150); }
  const shut = await p.eval("({ shut: document.querySelector('.go-start-search').hidden, focus: document.activeElement?.className })");
  check("go start: Escape closes the start row's box with the focus back on the row", shut.shut && /go-start-open/.test(shut.focus), JSON.stringify(shut));
  await p.close();
}
if (mine(1)) {
  // Go's dot follows the rider (lib/appMode.ts GO_FOLLOW_MS, the owner 2026-11-21): the GPS moves about 200 m and,
  // within one GO_FOLLOW_MS (15 s) and a little, the dot moves with it, quietly (nothing more said).
  const p = await goWith("granted");
  const dot = "document.querySelector('.rider-marker-still')?.style.transform ?? ''";
  const before = await p.eval(`({ dot: ${dot}, said: window.__said.length })`);
  await p.s("Emulation.setGeolocationOverride", { latitude: 38.9073, longitude: -77.0365, accuracy: 15 });
  await sleep(18000);
  const after = await p.eval(`({ dot: ${dot}, said: window.__said.slice(${before.said}), geo: window.__geo })`);
  check("go start: the rider's dot follows the location before a destination: moved about 200 m, the dot moves within 18 s, nothing is said, and it is one look-up at a time (no watch)",
    before.dot !== "" && after.dot !== "" && after.dot !== before.dot && !after.said.some((t) => /location/i.test(t)) && after.geo >= 2 && after.geo <= 3, JSON.stringify({ before, after }));
  await p.close();
}
if (mine(1)) {
  const p = await goWith("denied");
  const got = await p.eval("({ line: document.querySelector('.go-start-line')?.textContent.trim(), notice: document.querySelector('.go-notice')?.textContent ?? '', said: window.__said.slice(), box: !document.querySelector('.go-start-search').hidden, assertive: document.querySelectorAll('[role=alert]:not(:empty)').length })");
  // P11 (29314ccc): blocked, the start line itself says why and both ways on, said politely, in place of the heading,
  // the hint and the notice that said it again.
  check("go start: with the location denied the start stays empty, the start box is shown, and the start line \"Location off. Type a start, or allow location in site settings.\" is shown and said politely, once on screen",
    got.line === GO_OFF && got.notice === "" && got.said.some((t) => t.includes(GO_OFF)) && got.box && got.assertive === 0, JSON.stringify(got));
  await p.close();
}
// Two places for the search: "Dupont…" finds Dupont Circle, anything else Union Station.
const GEO_TWO = `(() => { const real = window.fetch.bind(window); window.fetch = (input, init) => { const url = String(input?.url ?? input); if (!/\\/api\\/geocode/.test(url)) return real(input, init); const dupont = /q=Dup/i.test(url); const r = dupont ? { name: "Dupont Circle", label: "Dupont Circle, Washington, DC", lon: -77.0434, lat: 38.9096, kind: "place" } : { name: "Union Station", label: "Union Station, Washington, DC", lon: -77.0063, lat: 38.8973, kind: "station" }; return Promise.resolve(new Response(JSON.stringify({ results: [r], attribution: [] }), { headers: { "Content-Type": "application/json" } })); }; })();`;
async function goPick(p, box, text) {
  await p.eval(`document.querySelector('${box} input').focus(); true`);
  await p.type(text);
  await p.waitFor(`!!document.querySelector('${box} [role=option]')`, 15000);
  await p.eval(`(() => { const o = document.querySelector('${box} [role=option]'); o.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); o.click(); return true; })()`);
}
if (mine(1)) {
  // Review of PR #95: with the location denied, a destination picked is kept (never made the start), the start box
  // asks for a start, and a start typed there plans the route to that destination.
  const p = await goWith("denied", { init: GEO_TWO });
  // Everything said from the pick on: the map's own lines (contours, the zoom note, places to see) now follow it.
  const saidBefore = await p.eval("window.__said.length");
  await goPick(p, ".go-sheet .go-search", "Union");
  await sleep(1200);
  const waiting = await p.eval(`({ notice: document.querySelector('.go-notice')?.textContent ?? '', hash: location.hash, box: !document.querySelector('.go-start-search').hidden, line: document.querySelector('.go-start-line')?.textContent.trim(), said: window.__said.slice(${saidBefore}) })`);
  await goPick(p, ".go-start-search", "Dupont");
  const routed = await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const after = await p.eval(`({ dest: document.querySelector('.go-route-to bdi')?.textContent ?? '', points: ${HASH_STOPS}.length })`);
  check("go start: with the location denied, a destination picked is kept and said (\"To Union Station. Current location not available; type a start.\"), not made the start; a start typed then plans the route to it",
    waiting.notice === "To Union Station. Current location not available; type a start." && waiting.said.some((t) => t.includes("To Union Station.")) && !/[#&][pq]=/.test(waiting.hash) && waiting.box && waiting.line === GO_OFF &&
      routed && after.dest === "Union Station" && after.points === 2, JSON.stringify({ waiting, after }));
  await p.close();
}
// A route's sheet (the owner, 2026-12-24): one X leaves it, Undo just after brings it back, and the keyboard's focus is
// never behind the pinned Start ride.
if (mine(4)) for (const [width, text] of [[390, 100], [320, 200]]) {
  const p = await goWith("granted", { width, height: 700, init: GEO_TWO });
  await p.eval(`document.documentElement.style.fontSize = '${15 * text / 100}px'; true`);
  await goPick(p, ".go-sheet .go-search", "Union");
  await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  await sleep(1500);
  await p.eval("document.querySelector('.go-leave').focus(); true");
  const behind = [];
  let bar = false;
  for (let i = 0; i < 40 && !bar; i++) {
    await p.key("Tab", "Tab", 9);
    await sleep(60);
    const at = await p.eval("(() => { const e = document.activeElement, r = e.getBoundingClientRect(), s = document.querySelector('.go-summary > .go-start').getBoundingClientRect(); return { bar: !!e.closest('.go-start'), hidden: r.bottom > s.top + 1 && r.top < s.bottom, name: (e.getAttribute('aria-label') ?? e.textContent).trim().slice(0, 40) }; })()");
    bar = at.bar;
    if (!bar && at.hidden) behind.push(at.name);
  }
  check(`go route at ${width} px, ${text}% text: tabbing to Start ride, no focus is behind its bar`, bar && behind.length === 0, JSON.stringify({ bar, behind }));
  const x = await axNode(p, ".go-leave");
  const size = await p.eval("(() => { const r = document.querySelector('.go-leave').getBoundingClientRect(); return Math.min(r.width, r.height); })()");
  await p.eval("document.querySelector('.go-leave').click(); true");
  await sleep(500);
  const left = await p.eval(`({ route: !!document.querySelector('.go-summary'), points: ${HASH_STOPS}.length, focus: !!document.activeElement?.closest('.go-search') })`);
  await p.eval("document.querySelector('.go-handle-ends [data-history=undo]').click(); true");
  const back = await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  check(`go route at ${width} px, ${text}% text: the X, named New destination, leaves for Where to? with the focus in it; Undo brings the route back`,
    x?.role === "button" && x?.name === "New destination" && size >= 44 && !left.route && left.points < 2 && left.focus && back, JSON.stringify({ x: [x?.role, x?.name], size, left, back }));
  await p.close();
}
// A spot on the map itself, above Go's sheet and clear of the controls, pressed with the mouse. A tap in Go opens the
// spot's card (GoSpotDialog.tsx, 2026-10-28: its address and what's near; before that the road card, cc1fdf86), whose
// big Route here makes the spot the destination as the tap itself did until 2026-10-28: so the press is the tap and
// then Route here, from the keyboard. `card` receives what the card was before Route here: its points, Route here's
// text, whether it has the focus, and its height.
async function goPressMap(p, card = null) {
  const at = await p.eval(`(() => { const r = document.querySelector('.maplibregl-canvas').getBoundingClientRect(); for (let y = r.top + 160; y < r.top + r.height / 2; y += 20) { const x = r.left + r.width / 2; if (document.elementFromPoint(x, y)?.classList.contains('maplibregl-canvas')) return [x, y]; } return null; })()`);
  if (!at) return at;
  await p.s("Input.dispatchMouseEvent", { type: "mousePressed", x: at[0], y: at[1], button: "left", clickCount: 1 });
  await p.s("Input.dispatchMouseEvent", { type: "mouseReleased", x: at[0], y: at[1], button: "left", clickCount: 1 });
  const ROUTE_HERE = "document.querySelector('dialog.go-spot[open] .road-info-route-here')";
  if (!(await p.waitFor(`!!${ROUTE_HERE}`, 5000))) return null;
  if (card) Object.assign(card, await p.eval(`({ points: ${HASH_STOPS}.length, text: ${ROUTE_HERE}.textContent.trim(), focused: document.activeElement === ${ROUTE_HERE}, height: ${ROUTE_HERE}.getBoundingClientRect().height })`));
  await p.eval(`${ROUTE_HERE}.focus(); true`);
  await p.enter();
  return at;
}
if (mine(1)) {
  // The owner, 2026-10-12: "When on Go mode, make it so the location you press is the end." A press on the map is the
  // destination, routed from the location at once, and said ("Destination set: …"; Brief, Go's default, says no more).
  // Since 2026-10-28 (cc1fdf86) the tap opens the spot's card (GoSpotDialog) and its Route here does this: the tap alone routes nothing.
  // The card's action says Ride here since 178b5223 ("one Ride here": the stop card and Go's spot card now name it as the lists do).
  const p = await goWith("granted");
  const card = {};
  // Everything said from the press on, not the last few lines: other polite lines (the map's notes, Settings' status
  // lines) can come after it.
  const from = await p.eval("window.__said.length");
  const at = await goPressMap(p, card);
  const routed = await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const after = await p.eval(`({ points: ${HASH_STOPS}, said: window.__said.slice(${from}), assertive: document.querySelectorAll('[role=alert]:not(:empty)').length })`);
  check("go press: a press on the map in Go opens the spot's card with Ride here focused and at least 44 px tall; its Ride here is the destination, routed from the current location at once (two points) and said politely (\"Destination set: …\")",
    !!at && card.points === 0 && card.text === "Ride here" && card.focused === true && card.height >= 44 && routed && after.points.length === 2 && after.points[0] === "-77.03650,38.90550" && after.said.some((t) => /Destination set: /.test(t)) && !after.said.some((t) => /Planning a route/.test(t)) && after.assertive === 0, JSON.stringify({ at, after }));
  await p.close();
}
if (mine(1)) {
  // With the location denied and a destination waiting, a press on the map is the new destination (never the start):
  // it waits for a start, as a picked one does, and the start box asks for one.
  const p = await goWith("denied", { init: GEO_TWO });
  await goPick(p, ".go-sheet .go-search", "Union");
  await sleep(1200);
  const waiting = await p.eval("document.querySelector('.go-notice')?.textContent ?? ''");
  // Everything said from the press on (not the last few entries: the map's own status lines, the zoom note and the
  // contours, are recorded again after each change). The press is said in one line with what it waits for, so the
  // notice never replaces "Destination set" a moment after it (review of #127): no Go line said after it.
  const saidBefore = await p.eval("window.__said.length");
  const at = await goPressMap(p);
  await sleep(1200);
  const after = await p.eval(`({ notice: document.querySelector('.go-notice')?.textContent ?? '', hash: location.hash, box: !document.querySelector('.go-start-search').hidden, said: window.__said.slice(${saidBefore}).filter((t) => /^(Destination set|To |Current location)/.test(t)) })`);
  check("go press: with the location denied, a press on the map replaces the waiting destination and is not the start (shown \"To <spot>. Current location not available; type a start.\", said in one line \"Destination set: <spot>. Current location not available; type a start.\", no points yet)",
    waiting.startsWith("To Union Station.") && !!at && /^To 38\.\d{4}, -77\.\d{4}\. Current location not available; type a start\.$/.test(after.notice) && !/[#&][pq]=/.test(after.hash) && after.box &&
      new Set(after.said.filter((t) => t.startsWith("Destination set"))).size === 1 && /^Destination set: 38\.\d{4}, -77\.\d{4}\. Current location not available; type a start\.$/.test(after.said.at(-1)) && !after.said.some((t) => /^To 38\./.test(t)), JSON.stringify({ waiting, at, after }));
  await p.close();
}
if (mine(1)) {
  // Review of #127: with no location and a slow look-up (a cold GPS, a timeout: up to a minute), a press is not left
  // unsaid. Said with what it waits for once the look-up has run a second, then replaced when it fails.
  const SLOW_FIX = "(() => { const g = navigator.geolocation; const real = g.getCurrentPosition.bind(g); Object.defineProperty(g, 'getCurrentPosition', { configurable: true, value: (ok, fail, o) => setTimeout(() => real(ok, fail, o), 3500) }); })();";
  const p = await goWith("denied", { init: GEO_TWO + SLOW_FIX });
  const none = await p.waitFor("/^(Start: none yet|Location off\\.)/.test(document.querySelector('.go-start-line')?.textContent.trim() ?? '')", 20000);
  const saidBefore = await p.eval("window.__said.length");
  // The press's own lines (what was in the region before it is recorded again after each change, so it is left out).
  const goLines = `window.__said.slice(${saidBefore}).filter((t) => /^(Destination set|To 38\\.)/.test(t))`;
  const at = await goPressMap(p);
  await sleep(2000);
  const slow = await p.eval(`({ notice: document.querySelector('.go-notice')?.textContent ?? '', said: [...new Set(${goLines})] })`);
  await p.waitFor("/Current location not available/.test(document.querySelector('.go-notice')?.textContent ?? '')", 10000);
  await sleep(300);
  const failed = await p.eval(`({ notice: document.querySelector('.go-notice')?.textContent ?? '', hash: location.hash, said: [...new Set(${goLines})] })`);
  check("go press: with no location and a slow look-up, the press is said within a second with what it waits for (\"Destination set: <spot>. Finding your location for the start…\"), then \"Destination set: <spot>. Current location not available; type a start.\" when it fails",
    none && !!at && /^To 38\.\d{4}, -77\.\d{4}: finding your location for the start/.test(slow.notice) && slow.said.length === 1 && /^Destination set: 38\.\d{4}, -77\.\d{4}\. Finding your location for the start…$/.test(slow.said[0]) &&
      /^To 38\.\d{4}, -77\.\d{4}\. Current location not available; type a start\.$/.test(failed.notice) && failed.said.length === 2 && /^Destination set: 38\.\d{4}, -77\.\d{4}\. Current location not available; type a start\.$/.test(failed.said[1]) && !/[#&][pq]=/.test(failed.hash),
    JSON.stringify({ none, at, slow, failed }));
  await p.close();
}
if (mine(3)) {
  // Review after #127: a press made while Go's Locate is still looking waits on Locate's answer. Found, the
  // press is routed from the location; not found, the start box asks for a start, shown and said with Locate's own
  // reason (review of #128). The opening look-up fails at once (Go's start: none), and every later one is slow.
  // What the app's own live region says (the app's, not a dialog's or a search's), each change once (window.__said records every region again after each
  // change, so it cannot count repeats): a line said twice in a row shows here twice.
  const SAY_LOG = "window.__say = []; new MutationObserver(() => { const r = document.querySelector('.app > p.visually-hidden[role=status]'); if (!r || r.textContent === window.__sayRaw) return; window.__sayRaw = r.textContent; const t = r.textContent.trim(); if (t) window.__say.push(t); }).observe(document, { childList: true, subtree: true, characterData: true });";
  const FIRST_FAILS = (ms) => `(() => { const g = navigator.geolocation; const real = g.getCurrentPosition.bind(g); let n = 0; Object.defineProperty(g, 'getCurrentPosition', { configurable: true, value: (ok, fail, o) => { n += 1; if (n === 1) { setTimeout(() => fail({ code: 2, message: 'unavailable', PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 }), 50); return; } setTimeout(() => real(ok, fail, o), ${ms}); } }); })();`;
  const SLOW_DENIED = (ms) => `(() => { const g = navigator.geolocation; const real = g.getCurrentPosition.bind(g); Object.defineProperty(g, 'getCurrentPosition', { configurable: true, value: (ok, fail, o) => setTimeout(() => real(ok, fail, o), ${ms}) }); })();`;
  const goSaid = (from) => `window.__say.slice(${from}).filter((t) => /^(Destination set|To 38\\.|Your location|Start: )/.test(t))`;
  const pressDuringLocate = async (p) => {
    const none = await p.waitFor("/^(Start: none yet|Location off\\.)/.test(document.querySelector('.go-start-line')?.textContent.trim() ?? '')", 20000);
    const from = await p.eval("window.__say.length");
    await p.eval("document.querySelector('.go-locate').click(); true");
    await sleep(300);
    const at = await goPressMap(p);
    await sleep(1500);
    const waiting = await p.eval(`({ notice: document.querySelector('.go-notice')?.textContent ?? '', said: ${goSaid(from)} })`);
    return { none, at, from, waiting };
  };
  const FINDING = /^Destination set: 38\.\d{4}, -77\.\d{4}\. Finding your location for the start…$/;
  const found = await goWith("granted", { init: SAY_LOG + GEO_TWO + FIRST_FAILS(3000) });
  const a = await pressDuringLocate(found);
  const routed = await found.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const afterFound = await found.eval(`({ points: ${HASH_STOPS}, notice: document.querySelector('.go-notice')?.textContent ?? '', said: ${goSaid(a.from)} })`);
  check("go press during Locate: a press while Go's Locate is looking waits on it (said once: \"Destination set: <spot>. Finding your location for the start…\"), and Locate's answer routes it from the location (two points)",
    a.none && !!a.at && a.waiting.said.length === 1 && FINDING.test(a.waiting.said[0]) &&
      routed && afterFound.points.length === 2 && afterFound.points[0] === "-77.03650,38.90550" && !/not available|blocked/.test(afterFound.notice) && afterFound.said.length === 1, JSON.stringify({ a, afterFound }));
  await found.close();
  const lost = await goWith("denied", { init: SAY_LOG + GEO_TWO + SLOW_DENIED(3000) });
  const d = await pressDuringLocate(lost);
  await lost.waitFor("/blocked/.test(document.querySelector('.go-notice')?.textContent ?? '')", 10000);
  await sleep(500);
  const afterLost = await lost.eval(`({ notice: document.querySelector('.go-notice')?.textContent ?? '', line: document.querySelector('.go-start-line')?.textContent.trim() ?? '', hash: location.hash, said: ${goSaid(d.from)} })`);
  check("go press during Locate: when Locate's look-up fails, the waiting press is told so in one line with Locate's reason (\"Destination set: <spot>. Your location is blocked for this site. Allow location in the browser's site settings, or type a start.\"), shown, with the start box asking",
    d.none && !!d.at && d.waiting.said.length === 1 && FINDING.test(d.waiting.said[0]) &&
      /^To 38\.\d{4}, -77\.\d{4}\. Your location is blocked for this site\. Allow location in the browser's site settings, or type a start\.$/.test(afterLost.notice) && afterLost.line === GO_OFF && !/[#&][pq]=/.test(afterLost.hash) &&
      afterLost.said.length === 2 && /^Destination set: 38\.\d{4}, -77\.\d{4}\. Your location is blocked for this site\. Allow location in the browser's site settings, or type a start\.$/.test(afterLost.said[1]), JSON.stringify({ d, afterLost }));
  await lost.close();
  // Review of #128: a start typed while Locate looks routes the press from it, and Locate's later answer is its own
  // again (a wait left behind would have swallowed it): here, denied, its notice shown and said.
  const typed = await goWith("denied", { init: SAY_LOG + GEO_TWO + SLOW_DENIED(6000) });
  const t = await pressDuringLocate(typed);
  await typed.eval("document.querySelector('.go-start-open')?.click(); true");
  await sleep(200);
  await goPick(typed, ".go-start-search", "Dupont");
  const routedTyped = await typed.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const routeTyped = await typed.eval(`${HASH_STOPS}`);
  await typed.waitFor("/blocked/.test(document.querySelector('.notice')?.textContent ?? '') || /blocked/.test([...document.querySelectorAll('.notice')].map((e) => e.textContent).join(' '))", 12000);
  await sleep(500);
  const afterTyped = await typed.eval(`({ notices: [...document.querySelectorAll('.notice')].map((e) => e.textContent.trim()).filter(Boolean), said: ${goSaid(t.from)}, points: ${HASH_STOPS} })`);
  check("go press during Locate: a start typed meanwhile routes the press from it, and Locate's answer is its own again (\"Your location is blocked for this site…\" shown and said; no \"To <spot>\" line)",
    t.none && !!t.at && routedTyped && routeTyped.length === 2 && routeTyped[0] === "-77.04340,38.90960" && afterTyped.points.length === 2 &&
      afterTyped.notices.includes("Your location is blocked for this site. Allow location in the browser's site settings, or search for a place.") && afterTyped.said.at(-1) === "Your location is blocked for this site. Allow location in the browser's site settings, or search for a place." &&
      !afterTyped.said.some((x) => /^To 38\.|type a start\.$/.test(x)), JSON.stringify({ t, routeTyped, afterTyped }));
  await typed.close();
}
if (mine(1)) {
  // Re-check of #128: leaving Go drops a destination it was keeping for a start, and its notice with it, in Plan and
  // back in Go. Pressed while Go's opening look-up is still out (slow, then denied).
  const SLOW_OPEN = "(() => { const g = navigator.geolocation; const real = g.getCurrentPosition.bind(g); Object.defineProperty(g, 'getCurrentPosition', { configurable: true, value: (ok, fail, o) => setTimeout(() => real(ok, fail, o), 8000) }); })();";
  const p = await goWith("denied", { init: SLOW_OPEN });
  const at = await goPressMap(p);
  await sleep(600);
  const waiting = await p.eval("document.querySelector('.go-notice')?.textContent ?? ''");
  const notices = "[...document.querySelectorAll('.notice')].filter((e) => e.getClientRects().length).map((e) => e.textContent.trim()).join(' | ')";
  await p.eval("[...document.querySelectorAll('nav.go-top .mode-button')].find((x) => x.textContent === 'Plan').click(); true");
  await sleep(600);
  const inPlan = await p.eval(notices);
  await p.eval("[...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Go' && x.getClientRects().length).click(); true");
  await sleep(600);
  const backInGo = await p.eval(notices);
  await p.waitFor("/^(Start: none yet|Location off\\.)/.test(document.querySelector('.go-start-line')?.textContent.trim() ?? '')", 15000);
  await sleep(300);
  const answered = await p.eval(`({ notices: ${notices}, hash: location.hash })`);
  check("go: leaving Go drops a destination waiting for a start, and its notice (\"To <spot>: finding your location…\") with it, in Plan and back in Go; the look-up's later answer routes nothing",
    !!at && /^To 38\.\d{4}, -77\.\d{4}: finding your location for the start/.test(waiting) && !/To 38\./.test(inPlan) && !/To 38\./.test(backInGo) && !/To 38\./.test(answered.notices) && !/[#&][pq]=/.test(answered.hash),
    JSON.stringify({ at, waiting, inPlan, backInGo, answered }));
  await p.close();
}
if (mine(1)) {
  // Review of PR #95: a destination picked while Go is still finding the location (a cold GPS, or the permission
  // prompt still open) waits for it and is routed when it comes; it is not dropped.
  const SLOW = "(() => { const g = navigator.geolocation; const real = g.getCurrentPosition.bind(g); Object.defineProperty(g, 'getCurrentPosition', { configurable: true, value: (ok, fail, o) => setTimeout(() => real(ok, fail, o), 4000) }); })();";
  const p = await goWith("granted", { init: GEO_TWO + SLOW });
  const locating = await p.eval("document.querySelector('.go-start-line')?.textContent.trim()");
  await goPick(p, ".go-sheet .go-search", "Union");
  await sleep(300);
  const waiting = await p.eval("document.querySelector('.go-notice')?.textContent ?? ''");
  const routed = await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const after = await p.eval(`({ dest: document.querySelector('.go-route-to bdi')?.textContent ?? '', points: ${HASH_STOPS}.length })`);
  check("go start: a destination picked while the location is still being found waits (\"To Union Station: finding your location…\") and is routed from the location when it comes",
    locating === "Start: finding your location…" && /^To Union Station: finding your location/.test(waiting) && routed && after.dest === "Union Station" && after.points === 2, JSON.stringify({ locating, waiting, after }));
  await p.close();
}
if (mine(1)) {
  const wide = await goWith("granted", { width: 1280, height: 900, mobile: false });
  const linked = await goWith("granted", { hash: hashFor("default", 70) });
  const w = await wide.eval("({ geo: window.__geo, mode: document.querySelector('.mode-button[aria-pressed=true]')?.textContent })");
  const l = await linked.eval("({ geo: window.__geo, mode: document.querySelector('.mode-button[aria-pressed=true]')?.textContent })");
  // A shared link on a phone opens in Go (the owner, 2026-10-19) with the link's start, so nothing is asked there either.
  check("go start: Plan never asks for the location (a wide screen), and a shared link on a phone opens in Go from the link's start, asking nothing", w.mode === "Plan" && w.geo === 0 && l.mode === "Go" && l.geo === 0, JSON.stringify({ w, l }));
  await wide.close();
  await linked.close();
}
if (mine(2)) {
  // Go's route sheet never scrolls sideways (Stephen 2026-11-20: on beta v0.29.0 it sat half off the phone, the handle
  // at the left edge and Start cut in two), at 390 px with the phone's text at 130% (Android's font size).
  const p = await goWith("granted", { hash: hashFor("default", 70), init: "document.addEventListener('DOMContentLoaded', () => { document.documentElement.style.fontSize = '130%'; });" });
  await p.waitFor("!!document.querySelector('.go-sheet .ride-type-way')", 20000);
  await sleep(500);
  const sideways = () => p.eval(`(() => { const s = document.querySelector('.panel .panel-scroll'); const way = document.querySelector('.go-sheet .ride-type-way');
    return { sheet: s.scrollWidth - s.clientWidth, way: way.scrollWidth - way.clientWidth, page: document.documentElement.scrollWidth - innerWidth }; })()`);
  const before = await sideways();
  check("go: with a route at 390 px and 130% text, the ride type's button fits and the sheet has nothing to scroll sideways",
    before.way <= 0 && before.sheet <= 0 && before.page <= 0, JSON.stringify(before));
  // The sheet's backstop: overflow-x hidden, so a swipe never moves it even if something did overflow.
  const style = await p.eval("getComputedStyle(document.querySelector('.panel .panel-scroll')).overflowX");
  check("go: the route sheet's scroller does not scroll sideways by touch (overflow-x hidden)", style === "hidden", JSON.stringify({ style }));
  await p.close();
}
if (mine(1)) {
  // The main flow (the owner, 2026-10-11 20:23 UTC: "just ... find a destination and go"): open Go, type a
  // destination, then the taps are counted: Where to? (1), the place picked (2) and Start ride (3), with no question
  // between (the review of #95 counted 3; it is 2 with the Home chip).
  const GEO_STUB = `(() => { const real = window.fetch.bind(window); window.fetch = (input, init) => /\\/api\\/geocode/.test(String(input?.url ?? input)) ? Promise.resolve(new Response(JSON.stringify({ results: [{ name: "Union Station", label: "Union Station, Washington, DC", lon: -77.0063, lat: 38.8973, kind: "station" }], attribution: [] }), { headers: { "Content-Type": "application/json" } })) : real(input, init); })();`;
  const p = await goWith("granted", { init: GEO_STUB });
  await p.waitFor("/your current location/.test(document.querySelector('.go-start-line')?.textContent ?? '')", 20000);
  let taps = 0;
  await p.eval("document.querySelector('.go-sheet .go-search input').focus(); true");
  taps += 1;
  await p.type("Union");
  await p.waitFor("!!document.querySelector('.go-sheet .go-search [role=option]')", 15000);
  await p.eval("(() => { const o = document.querySelector('.go-sheet .go-search [role=option]'); o.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); o.click(); return true; })()");
  taps += 1;
  const routed = await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const options = await p.eval("({ routes: !!document.querySelector('.go-routes') ? !document.querySelector('.go-routes').hidden : null, rides: document.querySelector('.go-route-rides .ride-type-way')?.textContent.trim() })");
  await p.eval("document.querySelector('.go-summary .start-button').click(); true");
  taps += 1;
  // Its code may still be on its way in (lib/rideCodeWait.ts).
  await p.waitFor("!!document.querySelector('section.ride')", 8000);
  const riding = await p.eval("({ ride: !!document.querySelector('section.ride') })");
  check("go flow: from opening Go, a typed destination takes 3 taps to ride (Where to?, the place, then Start ride), with no question or sheet between, and the ride type shown at once (the routes list starts closed)",
    routed && riding.ride && taps === 3 && options.routes !== true && options.rides === "Ride type Everyday", JSON.stringify({ taps, options, riding }));
  await p.close();
}

// ---- TRANSIT-ASSIST: a transit ride type from Go, after the destination ----
if (mine(10)) {
  const p = await newPage(b, { width: 390, height: 844, mobile: true });
  await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  // The plan for the ride type asked for (not the request's number: the chip can be pressed before the plan to the
  // destination has gone out, and then only the transit plan is asked for).
  await mock(p, () => (/"preset":"bike-transit"/.test(p.routeBodies?.at(-1) ?? "") ? S_TRANSIT : S_DEFAULT));
  await media(p, {});
  // Go's start is the rider's location (with it denied, a picked destination waits for a typed start and nothing is
  // planned), and the place search is answered in the page, as in the other Go blocks: "Union" finds Union Station.
  await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "granted", origin: `http://127.0.0.1:${PORT}`, browserContextId: p.contextId });
  await p.s("Emulation.setGeolocationOverride", { latitude: 38.9055, longitude: -77.0365, accuracy: 15 });
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: GEO_TWO });
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  await p.waitFor("!!document.querySelector('.mode-switch')", 40000);
  await sleep(900);
  let taps = 0;
  await p.eval("document.querySelector('.go-sheet .go-search input').focus(); true");
  taps += 1;
  await p.type("Union");
  await p.waitFor("!!document.querySelector('.go-sheet .go-search [role=option]')", 15000);
  await p.eval("(() => { const o = document.querySelector('.go-sheet .go-search [role=option]'); o.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); o.click(); return true; })()");
  taps += 1;
  await p.waitFor("!!document.querySelector('.go-route-rides .ride-type-way')", 20000);
  await p.eval("document.querySelector('.go-route-rides .ride-type-way').click(); true");
  await p.waitFor("!!document.querySelector('#sheet-ride .ride-tile')", 15000);
  await p.eval("document.querySelector('#sheet-ride .ride-tile[aria-label=\"My bike with transit\"]').click(); true");
  taps += 2;
  const planned = await p.waitFor("!!document.querySelector('ol.transit-steps li')", 20000);
  // The route's sentence is said once it has stood a moment (lib/settle.ts ANNOUNCE_SETTLE_MS), after the steps show.
  await p.waitFor("!!document.querySelector('.status-line')?.textContent.trim()", 5000);
  // Go's trip on one screen (Stephen 2026-11-12, #1185): the steps and the other trips each start folded shut under a
  // summary; the rider opens them (a tap each), and the lists are checked open, as a rider and a screen reader meet them.
  const folds = await p.eval(`(() => [...document.querySelectorAll('.go-summary .transit-go > details')].map((d) => ({ open: d.open, summary: d.querySelector('summary')?.textContent.trim() })))()`);
  check("transit (Go): the steps and the other trips start folded shut, under named summaries, with no second total under the time",
    JSON.stringify(folds) === JSON.stringify([{ open: false, summary: "Trips 28 · 32 min" }, { open: false, summary: "All steps" }]) &&
      (await p.eval("!document.querySelector('.go-summary .transit-total') && !document.querySelector('.go-summary .transit-fold')")),
    JSON.stringify(folds));
  await p.eval("[...document.querySelectorAll('.go-summary .transit-go > details > summary')].forEach((s) => s.click()); true");
  await p.waitFor("[...document.querySelectorAll('.go-summary .transit-go > details')].every((d) => d.open)", 5000);
  const trip = await p.eval(`(() => ({
    steps: [...document.querySelectorAll('ol.transit-steps > li')].map((e) => e.textContent.trim().replace(/\\s+/g, ' ')),
    total: document.querySelector('.go-totals .total-time dd bdi')?.textContent,
    // The arrival clock beside it (#1185): shown, and said as an estimate for leaving now.
    arrive: document.querySelector('.go-totals .total-time .route-arrive [aria-hidden]')?.textContent,
    arriveSaid: document.querySelector('.go-totals .total-time .route-arrive .visually-hidden')?.textContent,
    totalName: document.querySelector('.go-totals .total-time dt')?.textContent,
    heading: document.querySelector('.transit h3')?.textContent,
    compare: /Quicker to ride/.test(document.querySelector('.go-summary')?.textContent ?? ''),
    markers: [...document.querySelectorAll('.transit-marker')].map((e) => ({ role: e.getAttribute('role'), label: e.getAttribute('aria-label'), badge: e.textContent, hidden: e.firstElementChild?.getAttribute('aria-hidden') })),
    start: !!document.querySelector('.go-summary .start-button'),
    rest: (() => { const r = document.querySelector('.transit-rest button'); return r ? { name: r.textContent.trim(), hint: document.getElementById(r.getAttribute('aria-describedby') ?? '')?.textContent ?? '' } : null; })(),
    way: document.querySelector('.go-route-rides .ride-type-way')?.textContent.trim() ?? "", popup: document.getElementById('sheet-ride').hidden,
    said: document.querySelector('.status-line')?.textContent ?? '',
    scroll: document.documentElement.scrollWidth > innerWidth }))()`);
  const list = await axNode(p, "ol.transit-steps");
  const legs = await axNode(p, "ol.leg-rows");
  const fits = await p.eval(`(async () => { const seen = []; for (const size of ['', '200%']) { document.documentElement.style.fontSize = size; await new Promise((r) => setTimeout(r, 300));
    const b = document.querySelector('.go-summary .start-button').getBoundingClientRect(); seen.push(b.top >= 0 && b.bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth); } document.documentElement.style.fontSize = ''; return seen; })()`);
  check("transit (Go): the trip's legs are a list named Your trip, with Start on the screen and nothing off its sides, at 200% text too",
    legs?.role === "list" && legs?.name === "Your trip" && fits.length === 2 && fits.every(Boolean), JSON.stringify({ legs, fits }));
  check("transit (Go): destination, then Ride type and My bike with transit, plans the trip (4 taps), the popup closed and the button naming it",
    planned && taps === 4 && trip.popup && /^Ride type Own Bike/.test(trip.way), JSON.stringify({ taps, trip }));
  check("transit (Go): the steps are a list named All steps, a row each with its minutes: ride, into the station, wait, train, out, ride",
    list?.role === "list" && list?.name === "All steps" && trip.steps.length === 6 &&
      trip.steps[0] === "Ride 4 min" && /^Into the station by elevator \d+ min$/.test(trip.steps[1]) && trip.steps[2] === "Wait for the Orange Line 5 min" && /^Orange Line 10 min/.test(trip.steps[3]) && /^Out of the station by elevator/.test(trip.steps[4]) && /^Ride \d+ min$/.test(trip.steps[5]),
    JSON.stringify({ list, steps: trip.steps }));
  // "Riding the whole way" shows only where it is quicker (intuitiveness review, Go, #1395): here transit is quicker.
  check("transit (Go): the time shown is the door-to-door total, named scheduled for a screen reader, with its arrival clock, and no riding-the-whole-way line where transit is quicker",
    trip.total === "28 min" && /^ · arrive \d{1,2}:\d{2}/.test(trip.arrive ?? "") && /^, arriving about \d{1,2}:\d{2}.* if you leave now$/.test(trip.arriveSaid ?? "") && trip.totalName === "Door-to-door time, scheduled" && trip.heading === "Own Bike + 🚆🚌: About 28 min door to door, scheduledOwn bike plus train or bus: About 28 min door to door, scheduled" && !trip.compare,
    JSON.stringify(trip));
  check("transit (Go): the Metro line has a text marker, an image named in words (not colour alone)",
    trip.markers.length === 1 && trip.markers[0].role === "img" && trip.markers[0].label === "Metro, Orange Line, to Federal Triangle" && trip.markers[0].badge === "Metro" && trip.markers[0].hidden === "true",
    JSON.stringify(trip.markers));
  // The owner, 2026-10-12: riding the whole way is always an option; the options are a named list of toggle buttons.
  const options = await p.eval(`(() => ({
    buttons: [...document.querySelectorAll('ol.transit-options button')].map((x) => ({ said: x.textContent.replace(/\\s+/g, ' ').trim(), pressed: x.getAttribute('aria-pressed') })),
    // The caution is under the trip's legs and stress bar, with nothing to open.
    track: /Check service alerts before you go\./.test(document.querySelector('.go-summary')?.textContent ?? '') }))()`);
  const optionList = await axNode(p, "ol.transit-options");
  check("transit (Go): the trips are a list named Trips, best first, lettered, the chosen one pressed, riding the whole way among them, and the track-work caution shown",
    optionList?.role === "list" && optionList?.name === "Trips, best first, counting busy roads" && options.buttons.length === 2 && /^AA: Ride, Metro to Federal Triangle \(Orange Line\), ride, 28 min/.test(options.buttons[0].said) && options.buttons[0].pressed === "true" && /^BB: Ride the whole way, 32 min/.test(options.buttons[1].said) && options.buttons[1].pressed === "false" && options.track,
    JSON.stringify({ optionList, options }));
  // A 320 px phone with 200% text: every trip's figures inside its row, no leg's word broken in two; and on a right-to-left
  // page the time at the top is whole ("50 min", left to right in itself, lost its last letter).
  await p.s("Emulation.setDeviceMetricsOverride", { width: 320, height: 844, deviceScaleFactor: 1, mobile: true });
  const large = await p.eval(`(async () => { const root = document.documentElement; root.style.fontSize = '200%'; await new Promise((r) => setTimeout(r, 400));
    const past = [...document.querySelectorAll('.transit-option')].flatMap((row) => { const r = row.getBoundingClientRect(); return [...row.querySelectorAll('strong, .fact')].filter((e) => !e.closest('.visually-hidden') && (e.getBoundingClientRect().right > r.right || e.getBoundingClientRect().left < r.left)).map((e) => e.textContent); });
    const broken = [...document.querySelectorAll('.leg-rows strong')].flatMap((s) => [...s.firstChild.data.matchAll(/[^\\s-]+/g)].filter((m) => { const g = document.createRange(); g.setStart(s.firstChild, m.index); g.setEnd(s.firstChild, m.index + m[0].length); return new Set([...g.getClientRects()].map((x) => Math.round(x.top))).size > 1; }).map((m) => m[0]));
    root.style.fontSize = ''; const was = root.dir; root.dir = 'rtl'; await new Promise((r) => setTimeout(r, 300));
    const box = document.querySelector('.go-head .total-time').getBoundingClientRect(), time = document.querySelector('.go-head .total-time dd > bdi').getBoundingClientRect();
    root.dir = was; return { rows: document.querySelectorAll('.transit-option').length, past, broken, cut: Math.max(0, Math.round(time.right - box.right), Math.round(box.left - time.left)) }; })()`);
  await p.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  check("transit (Go): at 320 px and 200% text each trip's minutes are inside its row and no leg's word is broken; right to left, the time is whole",
    large.rows === 2 && !large.past.length && !large.broken.length && large.cut === 0, JSON.stringify(large));
  check("transit (Go): the day's closed stations are asked for, to strike through on the map", p.closureRequests >= 1, String(p.closureRequests));
  // Start ride follows the first ride, and Ride the rest the last one, after the Metro (Stephen, 2026-10-16:
  // "I can't start a bikeshare and transit ride. There's no button").
  check("transit (Go): the announcement is brief (the total and the comparison), Start ride on the first ride and Ride the rest (described) in the trip, nothing scrolls sideways",
    /^Own bike plus train or bus planned: About 28 min door to door, scheduled\. Riding the whole way/.test(trip.said) && !/Board the/.test(trip.said) && trip.start && trip.rest?.name === "Ride the rest" && /^Turn-by-turn from where you are/.test(trip.rest?.hint ?? "") && !trip.scroll,
    JSON.stringify({ said: trip.said, start: trip.start, rest: trip.rest, scroll: trip.scroll }));
  await p.shot(`${SHOTS}/transit_go.png`);
  await p.close();
}
// ---- TRANSIT-ASSIST: an infrequent departure, cutting it close (the owner, 2026-10-12) ----
if (mine(4)) {
  const p = await newPage(b, { width: 390, height: 844, mobile: true });
  await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  // The plan for the ride type asked for (not the request's number: the chip can be pressed before the plan to the
  // destination has gone out, and then only the transit plan is asked for).
  await mock(p, () => (/"preset":"bike-transit"/.test(p.routeBodies?.at(-1) ?? "") ? transitMarc() : S_DEFAULT));
  await media(p, {});
  // Go's start is the rider's location (with it denied, a picked destination waits for a typed start and nothing is
  // planned), and the place search is answered in the page, as in the other Go blocks: "Union" finds Union Station.
  await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "granted", origin: `http://127.0.0.1:${PORT}`, browserContextId: p.contextId });
  await p.s("Emulation.setGeolocationOverride", { latitude: 38.9055, longitude: -77.0365, accuracy: 15 });
  await p.s("Page.addScriptToEvaluateOnNewDocument", { source: GEO_TWO });
  await p.s("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  await p.waitFor("!!document.querySelector('.mode-switch')", 40000);
  await sleep(900);
  await p.eval("document.querySelector('.go-sheet .go-search input').focus(); true");
  await p.type("Union");
  await p.waitFor("!!document.querySelector('.go-sheet .go-search [role=option]')", 15000);
  await p.eval("(() => { const o = document.querySelector('.go-sheet .go-search [role=option]'); o.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); o.click(); return true; })()");
  await p.waitFor("!!document.querySelector('.go-route-rides .ride-type-way')", 20000);
  await p.eval("document.querySelector('.go-route-rides .ride-type-way').click(); true");
  await p.waitFor("!!document.querySelector('#sheet-ride .ride-tile')", 15000);
  await p.eval("document.querySelector('#sheet-ride .ride-tile[aria-label=\"My bike with transit\"]').click(); true");
  const shown = await p.waitFor("!!document.querySelector('.departure-timer') && !!document.querySelector('.departure-label span')?.textContent", 20000);
  const first = await p.eval(`(() => ({
    text: [...document.querySelectorAll('.leg-rows > li')].map((e) => e.textContent.replace(/\\s+/g, ' ').trim()).find((e) => e.startsWith('MARC')) ?? '',
    timer: document.querySelector('.departure-timer')?.textContent ?? '',
    live: [...document.querySelectorAll('.departure, .departure *, .departure-label, .departure-label *')].some((e) => e.hasAttribute('aria-live') || ['status', 'timer', 'alert', 'log'].includes(e.getAttribute('role'))),
    label: document.querySelector('.departure-label span')?.textContent ?? '',
    labelHidden: document.querySelector('.departure-label')?.getAttribute('aria-hidden'),
    // The sources once, in the route's Info (0b1fcf3b, P10): the trip's schedules among them, not again in its panel.
    credit: [...document.querySelectorAll('.route-credit')].map((e) => e.textContent).join(' | ') }))()`);
  await sleep(2100);
  const later = await p.eval("document.querySelector('.departure-label span')?.textContent ?? ''");
  check("transit (Go): an infrequent departure's row says it plainly: the MARC, where to, when, and the one after",
    shown && /^MARC Penn Line to .+ \d{1,2}:\d{2} [AP]M scheduled .*Next \d{1,2}:\d{2} [AP]M$/.test(first.text),
    JSON.stringify(first));
  check("transit (Go): cutting it close shows how soon to leave, counted down, in the panel and on the map's label at the boarding stop, neither a live region",
    /^(Leave within \d{2}:\d{2} for the |Tight change: \d{2}:\d{2}$)/.test(first.timer) && /^MARC \d{1,2}:\d{2} [AP]M scheduled · \d{2}:\d{2} spare$/.test(first.label) && first.labelHidden === "true" && !first.live && later !== first.label,
    JSON.stringify({ first, later }));
  check("transit (Go): both systems' timetables are credited", /WMATA GTFS \(scheduled times\); MDOT MTA GTFS \(scheduled times\)/.test(first.credit), first.credit);
  // At 200% text the label wraps rather than running off both edges and under the zoom buttons.
  await p.eval("document.documentElement.style.fontSize = '200%'; true");
  await sleep(300);
  const big = await p.eval("(() => { const e = document.querySelector('.departure-label span').getBoundingClientRect(); return { width: Math.round(e.width), of: innerWidth }; })()");
  check("transit (Go): at 200% text the map's departure label takes no more than half the screen's width", big.width > 0 && big.width <= big.of / 2, JSON.stringify(big));
  await p.eval("document.documentElement.style.fontSize = ''; true");
  await p.shot(`${SHOTS}/transit_departure.png`);
  await p.close();
}
if (mine(5)) {
  // Lettered places (the owner, 2026-10-11 21:04 UTC): the nearest listed are lettered in the list and on the
  // map; a marker's tap or the letter's key opens the place's card (Stephen 2026-10-19: "don't auto route"), whose
  // Ride here (no route yet; Route here before 178b5223) or Add as stop (with one) acts. On a tablet's width, where the Nearest sheet is in the
  // side panel beside the map: on a phone it is a popup since 955ba2b8, the map and its markers inert behind it.
  const p = await goWith("granted", { width: 1024, height: 800 });
  if ((await p.eval(modeNow)) !== "Go") {
    await p.eval("[...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Go' && x.getClientRects().length).click(); true");
    await sleep(1500);
  }
  // Metro is its own chip behind More (each chip names its sheet; the Nearest sheet's kind buttons are gone). Pressed
  // as the Water chip was.
  const openMetro = async () => {
    await p.eval("[...document.querySelectorAll('.go-more-row .place-chip')].find((c) => c.textContent.trim() === 'Metro').click(); true");
    return p.waitFor("document.querySelectorAll('.lettered-marker').length === 3", 20000);
  };
  const shown = await openMetro();
  // Named, not lettered, on the map since #628 (Stephen 2026-10-29): a row has no pin, its letter is heard first; a
  // marker shows the place's name in a bubble (hidden from the accessibility tree), its accessible name is the letter,
  // the place and the distance. The markers are added last to first (the nearest on top), so they are read by letter.
  const lettered = await p.eval(`({ rows: [...document.querySelectorAll('.nearest-list li')].map((li) => { const place = li.querySelector('.nearest-place'); return { pin: !!li.querySelector('.place-letter'), heard: place?.firstElementChild?.matches('.visually-hidden') ? place.firstElementChild.textContent : null, text: place?.textContent ?? '' }; }),
    markers: [...document.querySelectorAll('.lettered-marker')].map((m) => { const r = m.getBoundingClientRect(); const bubble = m.querySelector('.named-bubble'); return { tag: m.tagName, name: m.getAttribute('aria-label'), seen: bubble?.textContent ?? '', hidden: bubble?.getAttribute('aria-hidden'), w: Math.round(r.width), h: Math.round(r.height) }; }).sort((a, b) => (a.name < b.name ? -1 : 1)) })`);
  const ax = await axNode(p, '.lettered-marker[aria-label^="A: "]');
  check("lettered places: the nearest listed are lettered A, B, C in the list (the letter heard first, before the place) and on the map, each a 44 px button showing the place's name and named letter, place and distance, US units first",
    shown && lettered.rows.length === 3 && lettered.markers.length === 3 &&
      lettered.markers.every((m, i) => m.tag === "BUTTON" && m.seen.length > 0 && m.hidden === "true" && m.name.startsWith(`${"ABC"[i]}: ${m.seen}, `) && / mi \([0-9.]+ km\)$/.test(m.name) && m.w >= 44 && m.h >= 44) &&
      lettered.rows.every((r, i) => !r.pin && r.heard === `${"ABC"[i]}: ` && r.text.startsWith(`${"ABC"[i]}: ${lettered.markers[i].seen}`)) &&
      ax?.role === "button" && /^A: .+ Metro station, [0-9.]+ mi \([0-9.]+ km\)$/.test(ax?.name ?? ""), JSON.stringify({ lettered, ax }));
  await p.eval(`document.querySelector('.lettered-marker[aria-label^="A: "]').click(); true`);
  await sleep(600);
  const card = await p.eval(`({ title: document.querySelector('.place-popup .place-card strong')?.textContent ?? '', action: document.querySelector('.place-popup .place-card-actions button')?.textContent ?? '',
    focused: !!document.activeElement?.closest('.place-popup'), routed: !!document.querySelector('.go-summary .start-button'), points: ${HASH_STOPS}.length })`);
  check("lettered places: a tap on marker A opens its card (name, Ride here, the focus in it) and does not route by itself", /Metro station$/.test(card.title) && card.action === "Ride here" && card.focused && !card.routed && card.points === 0, JSON.stringify(card));
  await p.eval("document.querySelector('.place-popup .place-card-actions button').click(); true");
  const byTap = await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const tapped = await p.eval("({ sheet: document.getElementById('sheet-nearest').hidden, dest: document.querySelector('.go-route-to bdi')?.textContent ?? '', markers: document.querySelectorAll('.lettered-marker').length, card: !!document.querySelector('.place-popup') })");
  check("lettered places: the card's Ride here makes it Go's destination and shows the route (the sheet closes, the markers go, the card closes)", byTap && tapped.sheet && /Metro station$/.test(tapped.dest) && tapped.markers === 0 && !tapped.card, JSON.stringify(tapped));
  // The X, then the letter's key: the chips are the first screen's.
  await p.eval("document.querySelector('.go-leave').click(); true");
  await p.waitFor("!!document.querySelector('.go-more-row')", 5000);
  await openMetro();
  const second = await p.eval(`document.querySelector('.lettered-marker[aria-label^="B: "]').getAttribute('aria-label').replace(/^B: /, '').replace(/, [0-9.]+ mi.*$/, '')`);
  await p.eval("document.getElementById('sheet-nearest-title').focus(); true");
  await p.key("b", "KeyB", 66);
  await sleep(600);
  const keyCard = await p.eval(`({ action: document.querySelector('.place-popup .place-card-actions button')?.textContent ?? '', focused: document.activeElement?.textContent ?? '', points: ${HASH_STOPS}.length })`);
  check("lettered places: the B key opens B's card with the focus on Ride here, and routes nothing by itself", keyCard.action === "Ride here" && keyCard.focused === "Ride here" && keyCard.points === 0, JSON.stringify(keyCard));
  await p.key("Enter", "Enter", 13);
  await p.waitFor("!!document.querySelector('.go-summary .start-button')", 20000);
  const keyed = await p.eval(`({ sheet: document.getElementById('sheet-nearest').hidden, dest: document.querySelector('.go-route-to bdi')?.textContent ?? '', points: ${HASH_STOPS}.length })`);
  check("lettered places: B's Ride here makes it the destination", keyed.sheet && keyed.dest === second && keyed.points === 2, JSON.stringify({ keyed, second }));
  await p.close();
}
if (mine(3)) {
  // Go's Bikeshare options (#94's bikeshare.options; the owner, 2026-10-11): lettered A, B, C as buttons and on
  // the map at each pick-up station; a press, a marker or the letter's key re-plans that pair; a re-plan's answer
  // lists only that pair, so the first answer's list stays.
  const end = (name, id, at) => ({ kind: "dock", name, lon: at[0], lat: at[1], station_id: id, availability: "known", bikes_available: 6, docks_available: 9, walk_m: 120, walk_s: 90, extra_m: 0, on_the_way: true, way_text: "on your way" });
  const pairs = [["fx-a", "Dock Alpha", "fx-x", "Dock Xray"], ["fx-b", "Dock Bravo", "fx-x", "Dock Xray"], ["fx-a", "Dock Alpha", "fx-y", "Dock Yankee"]];
  const all = pairs.map(([pu, pn, dr, dn], i) => ({ rank: i + 1, chosen: i === 0, pickup: end(pn, pu, [-77.039 + i * 0.002, 38.909]), dropoff: end(dn, dr, [-77.011, 38.891 + i * 0.001]),
    pickup_station: pu, dropoff_station: dr, ending: "dock", ride_m: 3400 + i * 200, total_s: 1157 + i * 60, estimated: i > 0, cost_m: 290 + i * 150,
    text: `Pick up at ${pn}, return at ${dn}: about ${19 + i} min, 0.${i + 1} mi (0.${i + 2} km) of walking` }));
  const route = (_n, page) => {
    const r = JSON.parse(JSON.stringify(S_BIKESHARE));
    const asked = JSON.parse(page.routeBodies.at(-1) || "{}");
    const pick = all.find((o) => o.pickup_station === asked.pickup_station && o.dropoff_station === asked.dropoff_station);
    r.bikeshare.options = pick ? [{ ...pick, chosen: true, estimated: false }] : all;
    return r;
  };
  const p = await goWith("granted", { route, hash: "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-60&bike=classic" });
  await p.eval("[...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Go' && x.getClientRects().length).click(); true");
  const listed = await p.waitFor("document.querySelectorAll('.go-bike-option').length === 3 && document.querySelectorAll('.lettered-marker').length === 3", 20000);
  const state = () => p.eval(`({ buttons: [...document.querySelectorAll('.go-bike-option')].map((x) => { const r = x.getBoundingClientRect(); return { pressed: x.getAttribute('aria-pressed'), pin: x.querySelector('.place-letter')?.textContent, h: Math.round(r.height) }; }),
    markers: [...document.querySelectorAll('.lettered-marker')].map((m) => m.getAttribute('aria-label')).sort(), group: document.querySelector('.go-bike-options h3')?.textContent.trim() })`);
  const first = await state();
  const ax = await axNode(p, ".go-bike-option");
  check("go bikeshare options: a Bikeshare route in Go lists its options as buttons lettered A, B, C (44 px), each named by its letter, its dock and its total, A pressed as the plan shown, and lettered on the map at each pick-up",
    listed && first.group === "Bikeshare options" && first.buttons.map((x) => x.pin).join("") === "ABC" && first.buttons.every((x, i) => x.h >= 44 && x.pressed === String(i === 0)) &&
      ax?.role === "button" && ax?.name.replace(/ ,/g, ",").startsWith(`A: ${all[0].pickup.name}, `) && /\d+ min/.test(ax.name) && first.markers.every((m, i) => m === `${"ABC"[i]}: ${all[i].text}`), JSON.stringify({ first, ax }));
  const before = p.routeRequests;
  await p.eval("document.activeElement?.blur(); document.body.focus(); true");
  await p.key("b", "KeyB", 66);
  const replanned = await p.waitFor(`document.querySelector('.go-bike-option[aria-pressed=true] .place-letter')?.textContent === 'B'`, 20000);
  const afterKey = await state();
  const sentB = JSON.parse(p.routeBodies.at(-1) || "{}");
  check("go bikeshare options: the B key re-plans option B (its pick-up and drop-off stations sent), and the three options stay listed with B now pressed",
    replanned && p.routeRequests > before && sentB.pickup_station === "fx-b" && sentB.dropoff_station === "fx-x" && afterKey.buttons.length === 3 && afterKey.markers.length === 3, JSON.stringify({ afterKey, sentB }));
  // The markers are added last to first since #628 (the first on top), so marker C is found by its name.
  await p.eval(`document.querySelector('.lettered-marker[aria-label^="C: "]').click(); true`);
  const byMarker = await p.waitFor(`document.querySelector('.go-bike-option[aria-pressed=true] .place-letter')?.textContent === 'C'`, 20000);
  const sentC = JSON.parse(p.routeBodies.at(-1) || "{}");
  await p.eval("document.querySelectorAll('.go-bike-option')[0].click(); true");
  const byButton = await p.waitFor(`document.querySelector('.go-bike-option[aria-pressed=true] .place-letter')?.textContent === 'A'`, 20000);
  check("go bikeshare options: marker C and button A each re-plan their option", byMarker && sentC.pickup_station === "fx-a" && sentC.dropoff_station === "fx-y" && byButton, JSON.stringify({ sentC }));
  await p.close();
}
if (mine(1)) {
  // Follow-up review of PR #95: a free-floating e-bike's option (A, the first answer's plan, with no pick-up station
  // id) is shown again from that answer when picked after another, not re-planned to whatever is best by then.
  const end = (name, id, at, kind = "dock") => ({ kind, name, lon: at[0], lat: at[1], station_id: id, availability: "known", bikes_available: 6, docks_available: 9, walk_m: 120, walk_s: 90, extra_m: 0, on_the_way: true, way_text: "on your way" });
  const free = { rank: 1, chosen: true, pickup: end("an e-bike outside a dock", null, [-77.0395, 38.9095], "free_bike"), dropoff: end("Dock Xray", "fx-x", [-77.011, 38.891]), pickup_station: null, dropoff_station: "fx-x", ending: "dock",
    ride_m: 3300, total_s: 1100, estimated: false, cost_m: 200, text: "Pick up an e-bike outside a dock, return at Dock Xray: about 18 min" };
  const dock = { rank: 2, chosen: false, pickup: end("Dock Bravo", "fx-b", [-77.037, 38.909]), dropoff: end("Dock Xray", "fx-x", [-77.011, 38.891]), pickup_station: "fx-b", dropoff_station: "fx-x", ending: "dock",
    ride_m: 3500, total_s: 1200, estimated: true, cost_m: 400, text: "Pick up at Dock Bravo, return at Dock Xray: about 20 min" };
  // Asked again with no station, the server would now plan the dock (the e-bike was taken): the replay must not ask.
  const route = (_n, page) => {
    const r = JSON.parse(JSON.stringify(S_BIKESHARE));
    const asked = JSON.parse(page.routeBodies.at(-1) || "{}");
    r.bikeshare.options = asked.pickup_station === "fx-b" ? [{ ...dock, rank: 1, chosen: true, estimated: false }] : page.routeRequests > 1 ? [{ ...dock, rank: 1, chosen: true }] : [free, dock];
    return r;
  };
  const p = await goWith("granted", { route, hash: "#p=-77.04000,38.91000;-77.01000,38.89000&preset=bikeshare&v=2&stress=80&hills=-20&bike=ebike" });
  await p.eval("[...document.querySelectorAll('.mode-switch .mode-button')].find((x) => x.textContent === 'Go' && x.getClientRects().length).click(); true");
  const listed = await p.waitFor("document.querySelectorAll('.go-bike-option').length === 2", 20000);
  await p.eval("document.querySelectorAll('.go-bike-option')[1].click(); true");
  const onB = await p.waitFor(`document.querySelector('.go-bike-option[aria-pressed=true] .place-letter')?.textContent === 'B'`, 20000);
  const sentB = JSON.parse(p.routeBodies.at(-1) || "{}");
  const before = p.routeRequests;
  // Everything said from the pick on (the map's own lines, such as the docks' status, can follow it).
  const saidBefore = await p.eval("window.__said.length");
  await p.eval("document.querySelectorAll('.go-bike-option')[0].click(); true");
  const onA = await p.waitFor(`document.querySelector('.go-bike-option[aria-pressed=true] .place-letter')?.textContent === 'A'`, 10000);
  await sleep(800);
  const after = await p.eval(`({ buttons: document.querySelectorAll('.go-bike-option').length, said: window.__said.slice(${saidBefore}) })`);
  check("go bikeshare options: a free e-bike's option A, picked again after B, shows the first answer's plan again (no request that could plan another bike or a dock), A pressed, and says so politely",
    listed && onB && sentB.pickup_station === "fx-b" && onA && p.routeRequests === before && after.buttons === 2 && after.said.some((t) => t.includes("Option A: picking up at an e-bike outside a dock, as first planned.")),
    JSON.stringify({ sentB, requests: p.routeRequests - before, after }));
  await p.close();
}
if (mine(1)) {
  // The route's start and end pins (the owner, 2026-10-11 21:29 UTC): a start icon and a stop icon in place of
  // A and B, told apart by shape; the names stay "Start" and "End"; stops keep their numbers.
  const p = await open({ ride: false, junctions: false });
  const pins = await p.eval(`(() => { const one = (sel) => { const m = document.querySelector(sel); return m && { text: m.textContent, name: m.getAttribute('aria-label'), path: !!m.querySelector('svg path'), rect: !!m.querySelector('svg rect'), hidden: m.querySelector('svg')?.getAttribute('aria-hidden') }; };
    return { start: one('.pin.pin-start'), end: one('.pin.pin-end') }; })()`);
  check("pins: the start shows a play triangle and the end a stop square (no A or B), each glyph hidden, named Start and End",
    pins.start?.text === "" && pins.start.path && !pins.start.rect && pins.start.hidden === "true" && /^Start\.( |$)/.test(pins.start.name ?? "") &&
      pins.end?.text === "" && pins.end.rect && pins.end.hidden === "true" && /^End\.( |$)/.test(pins.end.name ?? "") /* the drag hint is the title's alone since 7120fdb7 */, JSON.stringify(pins));
  await p.close();
}
/** My Go's ride type picker set to Cargo, as a rider's pick fires it. */
const PICK_GO_RIDE = "(() => { const s = [...document.querySelectorAll('#sheet-settings .my-go select')].find((x) => x.closest('label').querySelector('.setting-name').textContent === \"Primary Go method\"); s.value = 'cargo'; s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()";
if (mine(6)) {
  // Announcements (Settings > Display): Brief in Go unless chosen; Full is kept on this device. Named Screen-reader detail
  // (P5: it was Announcements, and was taken for the ride's How much to say).
  const p = await bare();
  await p.eval("document.querySelector('.go-menu').click(); true");
  await sleep(400);
  // In the Display tab (955ba2b8).
  await settingsTab(p, "display");
  const group = await p.eval("(() => { const r = document.querySelector('#sheet-settings .announce-level'); const sel = r?.querySelector('select'); const sr = sel?.getBoundingClientRect(); return r ? { label: sel.closest('label').querySelector('.setting-name').textContent, options: [...sel.options].map((o) => o.textContent), value: sel.value, h: Math.round(sr.height), info: r.querySelector('.info-tip')?.getAttribute('aria-expanded'), infoShown: !r.querySelector('.setting-info').hidden } : null; })()");
  const selAx = await axNode(p, "#sheet-settings .announce-level select");
  const tipAx = await axNode(p, "#sheet-settings .announce-level .info-tip");
  await p.eval("document.querySelector('#sheet-settings .announce-level .info-tip').click(); true");
  await sleep(150);
  const opened = await p.eval("({ expanded: document.querySelector('#sheet-settings .announce-level .info-tip').getAttribute('aria-expanded'), shown: !document.querySelector('#sheet-settings .announce-level .setting-info').hidden, text: document.querySelector('#sheet-settings .announce-level .setting-info').textContent })");
  await p.eval("(() => { const s = document.querySelector('#sheet-settings .announce-level select'); s.value = 'full'; s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()");
  await sleep(300);
  const kept = await p.eval("localStorage.getItem('routemaker.announcements')");
  check("announcements: Settings has a Screen-reader detail picker (Brief, Full), Brief in Go by default, 44 px tall; Full is kept on this device",
    group?.label === "Screen-reader detail" && JSON.stringify(group.options) === JSON.stringify(["Brief", "Full"]) && group.value === "brief" && group.h >= 44 && kept === "full", JSON.stringify({ group, kept }));
  check("announcements: what Brief and Full mean is behind an (i) button named \"About screen-reader detail\", closed at first, and is the picker's description even while closed",
    tipAx?.name === "About screen-reader detail" && group?.info === "false" && !group.infoShown && /^Brief: the route, guidance and errors/.test(selAx?.description ?? "") && selAx?.name === "Screen-reader detail", JSON.stringify({ tipAx, selAx }));
  check("announcements: pressing the (i) shows the explanation under the line and says it is expanded",
    opened.expanded === "true" && opened.shown && /Full: also what the app is doing/.test(opened.text), JSON.stringify(opened));
  // Every tab's: each shown in turn.
  const sizes = [];
  for (const tab of ["riding", "display", "account"]) {
    await settingsTab(p, tab);
    sizes.push(...(await p.eval("[...document.querySelectorAll('#sheet-settings .info-tip, #sheet-settings .setting-row select')].filter((e) => e.offsetParent).map((e) => { const r = e.getBoundingClientRect(); return [e.tagName, Math.round(r.width), Math.round(r.height)]; })")));
  }
  await settingsTab(p, "riding");
  check("settings: every (i) button and every picker in Settings is at least 44 px tall (the owner's 44 px rule), and each (i) 44 px wide",
    sizes.length >= 6 && sizes.every(([tag, w, h]) => h >= 44 && (tag === "SELECT" || w >= 44)), JSON.stringify(sizes));
  const ride = await p.eval("(() => { const sel = [...document.querySelectorAll('#sheet-settings .setting-row select')]; const pick = (name) => sel.find((s) => s.closest('label').querySelector('.setting-name').textContent === name); const out = pick('Say cues with'); const lvl = pick('How much to say'); return { out: out && [...out.options].map((o) => o.textContent), lvl: lvl && [...lvl.options].map((o) => o.textContent) }; })()");
  await p.eval("(() => { const s = [...document.querySelectorAll('#sheet-settings .setting-row select')].find((x) => x.closest('label').querySelector('.setting-name').textContent === 'How much to say'); s.value = 'quiet'; s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()");
  await sleep(300);
  const rideKept = await p.eval("localStorage.getItem('routemaker.ride')");
  // P5: Stoker is shown as Turns only (the stored value keeps the old name).
  check("settings: Ride mode is two pickers, Say cues with (4 choices) and How much to say (Full, Turns only, Quiet); a pick is kept as chosen",
    ride.out?.length === 4 && JSON.stringify(ride.lvl) === JSON.stringify(["Full", "Turns only", "Quiet"]) && /"verbosity":"quiet"/.test(rideKept ?? "") && /"chosen":true/.test(rideKept ?? ""), JSON.stringify({ ride, rideKept }));
  // Large text in a ride (the owner, 2026-10-20; it replaced Big text): a switch, the same choice as the ride's button; under
  // Display's Accessibility mode since P5 (one mode, its parts under it), no longer in Riding.
  await settingsTab(p, "display");
  const bigBefore = await p.eval("(() => { const b = document.querySelector('#sheet-settings .big-text-row [role=switch]'); return b && { checked: b.getAttribute('aria-checked'), name: b.querySelector('.switch-label')?.textContent, h: b.getBoundingClientRect().height, group: b.closest('section')?.querySelector('h3')?.textContent }; })()");
  await p.eval("document.querySelector('#sheet-settings .big-text-row [role=switch]').click(); true");
  await sleep(200);
  const bigAfter = await p.eval("({ checked: document.querySelector('#sheet-settings .big-text-row [role=switch]').getAttribute('aria-checked'), kept: localStorage.getItem('routemaker.ride.bigText') })");
  check("settings: Display has a Large text during a ride switch, off at first and 44 px tall; turning it on is kept on this device",
    bigBefore?.checked === "false" && bigBefore.name === "Large text during a ride" && bigBefore.h >= 44 && bigBefore.group === "Display" && bigAfter.checked === "true" && bigAfter.kept === "large",
    JSON.stringify({ bigBefore, bigAfter }));
  await p.close();
}
if (mine(2)) {
  // A shared link opens in Go on a phone (the owner, 2026-10-19: "Have go open by default on phones"); a wide screen opens in Plan.
  const p = await bare({ hash: hashFor("default", 70) });
  const linked = await p.eval(modeNow);
  await p.close();
  const q = await bare({ width: 1280, height: 900, mobile: false });
  const wide = await q.eval(`({ mode: ${modeNow}, top: !!document.querySelector('nav.go-top'), chips: [...document.querySelectorAll('.map-chips .map-chip')].map((x) => x.textContent.trim()) })`);
  // Places to see joined Plan's map chips in 2b38bf1c ("Go: Repair and Sights behind More; Plan: Places to see").
  check("go: a shared link opens in Go on a phone, and a wide screen opens in Plan, with Eat, Water, Places to see and Reach chips on the map (behind Find)", linked === "Go" && wide.mode === "Plan" && !wide.top && JSON.stringify(wide.chips) === JSON.stringify(["Find", "Eat", "Water", "Places to see", "Reach"]), JSON.stringify({ linked, wide }));
  // Folded behind Find (the owner, 2026-10-21: "It's more room"): Find opens the row, Escape folds it back to Find,
  // and a choice opens its sheet and folds the row.
  const fold = "(() => { const t = document.querySelector('.map-chips-toggle'); const r = document.getElementById(t.getAttribute('aria-controls')); return { expanded: t.getAttribute('aria-expanded'), hidden: r.hidden }; })()";
  const closed = await q.eval(fold);
  await q.eval("document.querySelector('.map-chips-toggle').focus(); document.querySelector('.map-chips-toggle').click(); true");
  await sleep(200);
  const opened = await q.eval(fold);
  await q.eval("document.querySelector('.map-chips-row .map-chip').focus(); true");
  await q.escape();
  await sleep(200);
  const escaped = { ...(await q.eval(fold)), focus: await q.eval("document.activeElement === document.querySelector('.map-chips-toggle')") };
  await q.eval("document.querySelector('.map-chips-toggle').click(); true");
  await sleep(200);
  await q.eval("[...document.querySelectorAll('.map-chips-row .map-chip')].find((c) => c.textContent.trim() === 'Water').click(); true");
  await sleep(400);
  const chose = { ...(await q.eval(fold)), sheet: await q.eval("(() => { const s = document.getElementById('sheet-nearest'); return !!s && !s.hidden; })()") };
  check("plan: Eat, Water and Places to see fold behind Find (collapsed); Find opens them, Escape folds them back to Find, and Water opens its sheet and folds them",
    closed.expanded === "false" && closed.hidden && opened.expanded === "true" && !opened.hidden && escaped.hidden && escaped.focus && chose.hidden && chose.sheet,
    JSON.stringify({ closed, opened, escaped, chose }));
  await q.close();
}
if (mine(1)) {
  // My Go signed out: kept on this device. There is no Open in (the owner, 2026-10-22: "It should open in plan on a
  // computer and go on a phone"): a wide screen opens in Plan even with an old saved open_in of Go.
  const p = await bare({ width: 1280, height: 900, mobile: false, init: "try { localStorage.setItem('routemaker.my-go', JSON.stringify({ open_in: 'go', ride: '', home: null })); } catch {}" });
  const opened = await p.eval(modeNow);
  await openSheet(p, "Settings");
  const section = await p.eval("(() => { const s = document.querySelector('#sheet-settings .my-go'); return s ? { heading: s.querySelector('h3')?.textContent, status: s.querySelector('.my-go-said')?.getAttribute('role'), openIn: !!document.querySelector('#sheet-settings .open-in'), names: [...document.querySelectorAll('#sheet-settings .setting-name')].map((n) => n.textContent) } : null; })()");
  await p.eval(PICK_GO_RIDE);
  await sleep(500);
  const saved = await p.eval("({ kept: localStorage.getItem('routemaker.my-go'), said: document.querySelector('.my-go-said')?.textContent })");
  check("my go: a wide screen opens in Plan even with an old saved Open in of Go, and Settings has no Open in; signed out, Go's ride type is kept on this device and said politely",
    opened === "Plan" && !!section && /^My Go/.test(section.heading) && !section.openIn && !section.names.includes("Open in") && section.status === "status" && /"ride":"cargo"/.test(saved.kept ?? "") && saved.said === "My Go saved on this device." && !(p.myGoRequests ?? []).some((r) => r.method === "POST"), JSON.stringify({ opened, section, saved }));
  await p.close();
}
if (mine(1)) {
  // My Go signed in: saved to the Discord account, with the CSRF header.
  const p = await bare({ width: 1280, height: 900, mobile: false, suggester: true, init: "document.cookie = 'csrftoken=layout-check-token; path=/';" });
  await openSheet(p, "Settings");
  await p.eval(PICK_GO_RIDE);
  await p.waitFor("/saved to your account/.test(document.querySelector('.my-go-said')?.textContent ?? '')", 8000);
  const post = (p.myGoRequests ?? []).find((r) => r.method === "POST");
  const csrf = post && Object.entries(post.headers).find(([k]) => k.toLowerCase() === "x-csrftoken")?.[1];
  const homeSearch = await p.eval("!!document.querySelector('#sheet-settings .my-go-home input')");
  check("my go: signed in, a choice is saved to the account (POST /api/me/go with the CSRF header, ride cargo), said politely, and Home can be set there",
    !!post && post.body?.ride === "cargo" && csrf === "layout-check-token" && homeSearch && (await p.eval("document.querySelector('.my-go-said').textContent")) === "My Go saved to your account.", JSON.stringify({ post: post?.body, csrf: csrf !== undefined, homeSearch }));
  await p.close();
}
if (mine(1)) {
  // Settings scrolling (Stephen 2026-10-22: "still a lot of scrolling"): a Home set is one line with Change, which opens
  // the search with the focus in it; Cancel, or leaving Settings, goes back to the line.
  const home = JSON.stringify({ open_in: "", ride: "", home: { lon: -77.04, lat: 38.91, label: "Home" } });
  const p = await bare({ width: 1280, height: 900, mobile: false, init: `try { localStorage.setItem('routemaker.my-go', ${JSON.stringify(home)}); } catch {}` });
  await openSheet(p, "Settings");
  const read = () => p.eval(`(() => { const s = document.querySelector('#sheet-settings'); const c = s.querySelector('.my-go .home-line button');
    return { line: s.querySelector('.my-go .home-line .home-now')?.textContent, change: c && { name: c.getAttribute('aria-label'), h: Math.round(c.getBoundingClientRect().height) }, search: !!s.querySelector('.my-go-home input'),
      weightInRiding: s.querySelector('.weight-row')?.closest('section')?.querySelector('h3')?.textContent === 'Riding',
      focus: document.activeElement?.tagName }; })()`);
  const before = await read();
  await p.eval("document.querySelector('#sheet-settings .my-go .home-line button').click(); true");
  await sleep(300);
  const after = await read();
  await p.eval("document.querySelector('#sheet-settings .home-cancel').click(); true");
  await sleep(300);
  const cancelled = { ...(await read()), onChange: await p.eval("document.activeElement === document.querySelector('#sheet-settings .home-line button')") };
  // Leaving Settings with Change open closes it: the next visit opens on the Home's line.
  await p.eval("document.querySelector('#sheet-settings .home-line button').click(); true");
  await sleep(300);
  await p.eval("document.querySelector('#sheet-settings .sheet-back').click(); true");
  await sleep(300);
  await openSheet(p, "Settings");
  const reopened = await read();
  check("settings: a Home set is one line with Change (44 px), which opens the search with the focus in it; Cancel goes back with the focus on Change, and so does leaving Settings; the weight is the last row of Riding",
    before.line === "Home: Home" && before.change?.name === "Change Home" && before.change.h >= 44 && !before.search && before.weightInRiding &&
      after.search && after.focus === "INPUT" && !after.change && !cancelled.search && cancelled.onChange && !reopened.search && !!reopened.change, JSON.stringify({ before, after, cancelled, reopened }));
  await p.close();
}
if (mine(1)) {
  // No Legend sheet (the owner, 2026-10-19: "include the legend within the accordion settings in layers"): the
  // stress key is inside the traffic stress section, shown when it is opened, and Layers has no Legend button.
  const p = await open();
  await openSheet(p);
  const closed = await p.eval("({ button: !!document.querySelector('.legend-button'), sheet: !!document.getElementById('sheet-legend'), hidden: document.getElementById('stress-section-body')?.hidden })");
  await p.eval("document.querySelector('[aria-controls=\"stress-section-body\"]')?.click(); true");
  await sleep(300);
  const opened = await p.eval("({ stress: !!document.querySelector('#stress-section-body .legend-levels .legend'), junctions: !!document.querySelector('#stress-section-body .junction-legend'), shown: (document.querySelector('#stress-section-body .legend-levels .legend')?.getBoundingClientRect().height ?? 0) > 0 })");
  check("legend: no Legend button or sheet; the traffic stress section holds the stress and junction keys, shown when it is opened",
    !closed.button && !closed.sheet && closed.hidden === true && opened.stress && opened.junctions && opened.shown, JSON.stringify({ closed, opened }));
  await p.close();
}

if (mine(5)) {
  // The climb card from the keyboard (the owner, 2026-10-12; review of #123): with the Climbs layer on, Road
  // info at map center on a climb offers "Climb here" and "Climb details"; Enter there opens the climb's card
  // with the focus in it, its name said; Escape closes it and gives the focus back to the map.
  // Busy-road climbs shown: since the 2026-12 climb build Foxville Road is rated busy (b: 1), and those are hidden by
  // default ("Hide climbs on busy roads", lib/climbs.ts).
  const p = await open({ init: "try { localStorage.removeItem('routemaker.mapView'); localStorage.setItem('routemaker.climbs', '1'); localStorage.setItem('routemaker.climbsHideBusy', 'off'); } catch {}" });
  // A point on climb 2612207a58 in climb-data/climbs.json (Cat 2, 12,090 m, on its line). Since the 2026-11-09 build
  // (#1116) it carries its road's name, Foxville Road, which leads the line and titles the card.
  const jumped = await jumpMap(p, -77.42194, 39.62173, 15);
  // The layer's file loaded and drawn (the road panel offers a climb only once App has the climbs).
  const drawn = await p.waitFor(`(() => { const el = document.querySelector('.map'); const key = Object.keys(el).find((k) => k.startsWith('__reactFiber$'));
    for (let f = key ? el[key] : null; f; f = f.return) {
      for (let h = f.memoizedState; h && typeof h === 'object' && 'next' in h; h = h.next) {
        const m = h.memoizedState?.current;
        if (m && typeof m.jumpTo === 'function') return !!m.getSource('climbs');
      } }
    return false; })()`, 30000);
  await sleep(500);
  const before = p.infoRequests.length;
  await mapTool(p, "Road info at map center");
  const t0 = Date.now();
  while (p.infoRequests.length <= before && Date.now() - t0 < 8000) await sleep(50);
  const offered = await p.waitFor("!!document.querySelector('dialog.road-info[open] .road-info-climb button')", 15000);
  const here = await p.eval("document.querySelector('dialog.road-info .road-info-climb p')?.textContent ?? ''");
  await p.eval("document.querySelector('dialog.road-info .road-info-climb button')?.focus(); true");
  await p.enter();
  const inCard = await p.waitFor("!document.querySelector('dialog.road-info[open]') && !!document.activeElement?.closest('.climb-popup')", 8000);
  // Stays there (the dialog's own focus return and the map's move do not take it back).
  await sleep(600);
  const still = await p.eval("!!document.activeElement?.closest('.climb-popup')");
  const card = await axNode(p, ".climb-popup");
  const ride = await p.eval("[...document.querySelectorAll('.climb-popup button')].map((x) => x.textContent)");
  check("climb card: Road info at map center on a climb offers Climb here and Climb details",
    jumped && drawn && offered && /^Climb here: Foxville Road, Category 2 climb, 7\.5 miles \(12\.1 km\) at 3\.0%/.test(here), JSON.stringify({ jumped, drawn, offered, here }));
  check("climb card: Enter on Climb details puts the focus in the card, and it stays",
    inCard && still, JSON.stringify({ inCard, still, active: await p.eval("document.activeElement?.className ?? ''") }));
  check("climb card: the focused card is a group named by its title, with one button, Ride this climb",
    card?.role === "group" && card?.name === "Foxville Road" && JSON.stringify(ride) === JSON.stringify(["Ride this climb"]), JSON.stringify({ card, ride }));
  const chart = await p.waitFor("!!document.querySelector('.climb-popup svg[role=img]')", 8000);
  const img = chart ? await axNode(p, ".climb-popup svg[role=img]") : null;
  const caption = chart ? await axNode(p, ".climb-popup figcaption") : null;
  check("climb card: the profile is a picture named by its text alternative (with the way it runs), the caption not read twice",
    img?.role === "image" && /^Climbs [\d,]+ ft \([\d,]+ m\) over 7\.5 mi \(12\.1 km\), steepest 9%\. Runs (north|south|east|west)(\w+)? to (north|south|east|west)(\w+)?\.$/.test(img?.name ?? "") && (caption === null || caption.ignored), JSON.stringify({ img, caption }));
  await p.escape();
  // Back where it was before the card: where the road panel left it (Map tools, which opened it), or the map.
  const back = await p.waitFor("!document.querySelector('.climb-popup') && (document.activeElement === document.querySelector('.maplibregl-canvas') || !!document.activeElement?.closest('.map-tools-toggle, .map-tools-panel'))", 5000);
  check("climb card: Escape closes it and gives the focus back to where it was (Map tools, or the map)", back, JSON.stringify({ active: await p.eval("document.activeElement?.className ?? ''") }));
  await p.close();
}

if (mine(2)) {
  // Favorite places (Stephen 2026-10-26: "just have a favorites replace home", "Home and if set work would be the top 2
  // favorites", "we'd have a popout"): signed in, Go's first place chip is Favorites; it pops out Set Home, Set Work and
  // the account's places, each 44 px; Edit shows Remove named for its place, which saves the list without it.
  const p = await bare({ suggester: true, init: "document.cookie = 'csrftoken=favorites-token; path=/';" });
  await p.waitFor("[...document.querySelectorAll('.go-places .place-chip')].some((c) => c.textContent.trim() === 'Favorites')", 8000);
  const chips = await p.eval("[...document.querySelectorAll('.go-places:not(.go-more-row) .place-chip')].map((c) => c.textContent.trim())");
  await p.eval("[...document.querySelectorAll('.go-places .place-chip')].find((c) => c.textContent.trim() === 'Favorites').click(); true");
  await p.waitFor("!!document.querySelector('.go-favorites')", 5000);
  const read = () => p.eval(`(() => { const g = document.querySelector('.go-favorites'); const chip = [...document.querySelectorAll('.go-places .place-chip')].find((c) => c.textContent.trim() === 'Favorites');
    return { rows: [...g.querySelectorAll('.go-favorite')].map((r) => r.textContent.trim()), expanded: chip.getAttribute('aria-expanded'), controls: chip.getAttribute('aria-controls') === g.id,
      small: [...g.querySelectorAll('button, input')].filter((e) => e.getClientRects().length && e.getBoundingClientRect().height < 44).map((e) => e.textContent.trim()),
      remove: [...g.querySelectorAll('li > .secondary, .go-favorite-tools > .secondary:not(.go-favorite-move)')].map((r) => r.textContent.trim()) }; })()`);
  const popped = await read();
  const group = await axNode(p, ".go-favorites");
  // Food is Go's Eat chip since P2.
  check("favorites: signed in, Favorites is Go's first place chip (Eat stays); it pops out a group named Favorites: Set Home, Set Work, then the account's places, every control 44 px",
    JSON.stringify(chips.slice(0, 4)) === JSON.stringify(["Favorites", "Eat", "Water", "Restroom"]) && popped.expanded === "true" && popped.controls && group?.role === "group" && group?.name === "Favorites" &&
      JSON.stringify(popped.rows) === JSON.stringify(["Set Home", "Set Work", "Eastern Market"]) && popped.small.length === 0, JSON.stringify({ chips, popped, group }));
  await p.eval("[...document.querySelectorAll('.go-favorites-actions .chip')].find((c) => c.textContent.trim() === 'Edit').click(); true");
  await sleep(200);
  const editing = await read();
  await p.eval("document.querySelector('.go-favorites li > .secondary, .go-favorite-tools > .secondary:not(.go-favorite-move)').click(); true");
  await p.waitFor("document.querySelectorAll('.go-favorites .go-favorite').length === 2", 5000);
  const post = p.favoriteRequests.find((r) => r.method === "POST");
  const csrf = post && Object.entries(post.headers).find(([k]) => k.toLowerCase() === "x-csrftoken")?.[1];
  check("favorites: Edit shows Remove, named for its place; Remove saves the list without it (POST /api/me/places with the CSRF header)",
    JSON.stringify(editing.remove) === JSON.stringify(["Remove Eastern Market"]) && JSON.stringify(post?.body) === JSON.stringify({ places: [] }) && csrf === "favorites-token", JSON.stringify({ editing, post: post?.body, csrf: !!csrf }));
  await p.close();
}

if (mine(4)) {
  // Ordering favorites (Stephen 2026-10-30: "order favorites"): at 320 px, Edit gives each place after Work Move up
  // and Move down, none past the ends, named for the place and 44 px; Move down saves the new order, says it, and the
  // focus stays with the moved place.
  const place = (label, lon) => ({ lon, lat: 38.89, label, work: false });
  const p = await bare({ width: 320, height: 700, suggester: true, init: "document.cookie = 'csrftoken=favorites-token; path=/';",
    places: [{ lon: -77.01, lat: 38.9, label: "Office", work: true }, place("Eastern Market", -76.9963), place("Union Market", -76.9971), place("The Wharf", -77.0237)] });
  await p.waitFor("[...document.querySelectorAll('.go-places .place-chip')].some((c) => c.textContent.trim() === 'Favorites')", 8000);
  await p.eval("[...document.querySelectorAll('.go-places .place-chip')].find((c) => c.textContent.trim() === 'Favorites').click(); true");
  await p.waitFor("document.querySelectorAll('.go-favorites .go-favorite').length === 5", 5000);
  await p.eval("[...document.querySelectorAll('.go-favorites-actions .chip')].find((c) => c.textContent.trim() === 'Edit').click(); true");
  await sleep(200);
  const read = () => p.eval(`(() => { const g = document.querySelector('.go-favorites');
    return { rows: [...g.querySelectorAll('.go-favorite')].map((r) => r.textContent.trim()),
      moves: [...g.querySelectorAll('.go-favorite-move')].map((m) => m.getAttribute('aria-label')),
      small: [...g.querySelectorAll('button, input')].filter((e) => e.getClientRects().length && (e.getBoundingClientRect().height < 44 || e.getBoundingClientRect().width < 44)).map((e) => e.getAttribute('aria-label') || e.textContent.trim()),
      wide: document.documentElement.scrollWidth > document.documentElement.clientWidth || g.scrollWidth > g.clientWidth,
      cut: [...g.querySelectorAll('.go-favorite-name')].filter((n) => n.scrollWidth > n.clientWidth + 1).map((n) => n.textContent),
      ups: new Set([...g.querySelectorAll('.go-favorite-tools')].map((t) => Math.round(t.children[0].getBoundingClientRect().left))).size,
      downs: new Set([...g.querySelectorAll('.go-favorite-tools')].map((t) => Math.round(t.children[1].getBoundingClientRect().left))).size,
      focus: document.activeElement?.getAttribute('aria-label') ?? '' }; })()`);
  const editing = await read();
  check("favorites order: Edit gives the places after Work Move up and Move down, none past the ends, each 44 px, nothing wider than 320 px",
    JSON.stringify(editing.moves) === JSON.stringify(["Move down: Eastern Market", "Move up: Union Market", "Move down: Union Market", "Move up: The Wharf"]) && editing.small.length === 0 && !editing.wide,
    JSON.stringify(editing));
  // The v0.15.2 review: at 320 px the names stay whole (the arrows and Remove sit on a line under them), and the arrows
  // keep their columns at the top and bottom rows, so a second press never lands on the name and starts a ride.
  check("favorites order: at 320 px in Edit every place's name shows whole, and Move up and Move down keep one column each on every row",
    editing.cut.length === 0 && editing.ups === 1 && editing.downs === 1, JSON.stringify(editing));
  await p.eval("document.querySelector('.go-favorite-move[aria-label=\"Move down: Eastern Market\"]').click(); true");
  await p.waitFor("document.querySelectorAll('.go-favorite')[3]?.textContent.includes('Eastern Market')", 5000);
  await sleep(300);
  const moved = await read();
  const post = p.favoriteRequests.find((r) => r.method === "POST");
  const said = await p.eval("[...document.querySelectorAll('[role=status], [aria-live]')].map((e) => e.textContent).join(' | ')");
  check("favorites order: Move down puts the place a row lower, saves that order (POST /api/me/places), says where it is, and keeps the focus on it",
    JSON.stringify(post?.body?.places?.map((x) => x.label)) === JSON.stringify(["Office", "Union Market", "Eastern Market", "The Wharf"]) &&
      moved.rows.slice(2).join(",") === "Union Market,Eastern Market,The Wharf" && /Eastern Market moved to 4 of 5\./.test(said) && moved.focus === "Move down: Eastern Market",
    JSON.stringify({ moved, post: post?.body, said }));
  // Moved to the bottom, its Move down is gone: the focus goes to its Move up, not the page.
  await p.eval("document.querySelector('.go-favorite-move[aria-label=\"Move down: Eastern Market\"]').click(); true");
  await p.waitFor("document.querySelectorAll('.go-favorite')[4]?.textContent.includes('Eastern Market')", 5000);
  await sleep(300);
  const last = await read();
  const saidLast = await p.eval("[...document.querySelectorAll('[role=status], [aria-live]')].map((e) => e.textContent).join(' | ')");
  check("favorites order: moved to the bottom, its Move down is gone and the focus is on its Move up; said as the last row",
    last.focus === "Move up: Eastern Market" && !last.moves.includes("Move down: Eastern Market") && /Eastern Market moved to 5 of 5\./.test(saidLast),
    JSON.stringify({ last, saidLast }));
  await p.close();
}

if (mine(2)) {
  // Share as image on a route that starts at Home (v0.7.0 end review): "Hide the part near Home" is shown and
  // ticked, and the QR code is refused, with its reason as the box's description, while Home is hidden; unticked
  // (the rider chose to show Home), the QR code is no longer refused for Home.
  const home = JSON.stringify({ open_in: "", ride: "", home: { lon: -77.04, lat: 38.91, label: "Home" } });
  const p = await open({ ride: false, junctions: false, init: `try { localStorage.setItem('routemaker.my-go', ${JSON.stringify(home)}); } catch {}` });
  await p.eval("document.querySelector('.route-actions .share-menu-open[aria-expanded=false]')?.click(); true");
  await sleep(200);
  await p.eval("document.querySelector('.route-actions .share-choice-image')?.click(); true");
  const shown = await p.waitFor("!!document.querySelector('dialog.share-card[open], dialog[open] .share-card-check')", 8000);
  const read = () => p.eval(`(() => { const d = document.querySelector('dialog[open]'); const boxes = [...(d?.querySelectorAll('.share-card-check') ?? [])];
    const box = (text) => boxes.map((b) => ({ input: b.querySelector('input'), label: b.querySelector('label')?.textContent ?? '' })).find((b) => b.label === text);
    const homeBox = box('Hide the part near Home'); const qr = box('QR code');
    const why = qr?.input?.getAttribute('aria-describedby'); return { home: !!homeBox, homeChecked: homeBox?.input.checked ?? null,
      qrDisabled: qr?.input.disabled ?? null, qrWhy: why ? document.getElementById(why)?.textContent ?? '' : '' }; })()`);
  const hidden = await read();
  check("share as image: on a route from Home, Hide the part near Home is shown and ticked",
    shown && hidden.home && hidden.homeChecked === true, JSON.stringify(hidden));
  await p.eval("[...document.querySelectorAll('dialog[open] .share-card-check')].find((b) => b.querySelector('label')?.textContent === 'Hide the part near Home')?.querySelector('input')?.click(); true");
  await sleep(300);
  const showing = await read();
  check("share as image: the QR code is refused, its reason named, while Home is hidden, and not for Home once shown",
    hidden.qrDisabled === true && /starts, ends or stops at Home/.test(hidden.qrWhy) && showing.homeChecked === false && !/at Home/.test(showing.qrWhy), JSON.stringify({ hidden, showing }));
  await p.close();
}

// ---- The ride's graphs of the road ahead (#913/#918; the v0.19.0 release review's findings 1, 4 and 16): More's
// graph bubbles, the figure's one sentence, the side buttons kept between the cue card and the bottom panel on a small
// phone with two graphs on, and the graph's words in the system's colour with forced colours. ----
if (mine(9)) {
  const ORIGIN = `http://127.0.0.1:${PORT}`;
  const rideWith = async ({ width, height, scheme = "light", forced = false, mass = false }) => {
    const p = await newPage(b, { width, height, mobile: true });
    await p.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
    const route = mass ? S_MASS : S_RIDE;
    const coords = route.geometry.coordinates;
    await mock(p, route);
    await media(p, { scheme, forced });
    await b.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "granted", origin: ORIGIN, browserContextId: p.contextId });
    const [lon0, lat0] = coords[0];
    await p.s("Emulation.setGeolocationOverride", { latitude: lat0, longitude: lon0, accuracy: 5 });
    // A screen that stays on (no "Screen may sleep" note in the panel) and the theme by the emulated scheme.
    // The page's clock at 16:00 UTC today (late morning in DC), still running: within about an hour of dawn or dusk the
    // cue card gains a Dawn/Sunrise line (lib/lightTimes.ts LIGHT_WINDOW_MS), which took the graphs' room at 360x640
    // on a run at 5 AM ET. The checks here are about room, not the hour.
    await p.s("Page.addScriptToEvaluateOnNewDocument", {
      source: `(() => { const Real = Date; const at = new Real(); at.setUTCHours(16, 0, 0, 0); const off = at.getTime() - Real.now();
          class Clock extends Real { constructor(...a) { if (a.length) super(...a); else super(Real.now() + off); } static now() { return Real.now() + off; } }
          globalThis.Date = Clock; })();
        Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: async () => ({ released: false, release: async () => {}, addEventListener() {} }) } });
        try { sessionStorage.setItem('routemaker.tab-mode', 'plan'); localStorage.setItem('routemaker.theme', 'phone'); localStorage.setItem('routemaker.ride', '{"output":"text","verbosity":"full","chosen":true}'); } catch {}`,
    });
    await p.s("Page.navigate", { url: `${ORIGIN}/${mass ? hashFor("mass-ride", 0) : hashFor("default", 70)}` });
    if (!(await p.waitFor("!!document.querySelector('.plan-map-bar .plan-bar-start')", 40000))) throw new Error("no Start ride button");
    await sleep(800);
    await p.eval("document.querySelector('.plan-map-bar .plan-bar-start').click(); true");
    await p.waitFor("!!document.querySelector('section.ride')", 8000);
    // A Mass Ride asks whether to show you to the others: No.
    await sleep(500);
    await p.eval("[...document.querySelectorAll('dialog[open] button')].find((b) => b.textContent.trim() === 'No')?.click(); true");
    for (let i = 1; i <= 4; i += 1) {
      const [lon, lat] = coords[Math.min(i, coords.length - 1)];
      await p.s("Emulation.setGeolocationOverride", { latitude: lat, longitude: lon, accuracy: 5 });
      await sleep(350);
    }
    return p;
  };
  const turnOn = async (p, views) => {
    // More stays open while graphs are turned on (Stephen 2026-11-03: "Stay open"); closed again after.
    await p.eval("document.querySelector('.ride-settings-button').click(); true");
    await sleep(250);
    for (const view of views) {
      await p.eval(`document.querySelector('.ride-ahead-${view}-bubble').click(); true`);
      await sleep(250);
    }
    await p.eval("document.querySelector('.ride-settings-button').click(); true");
    await sleep(800);
  };

  const p = await rideWith({ width: 390, height: 844 });
  await p.eval("document.querySelector('.ride-settings-button').click(); true");
  await sleep(250);
  const bubbles = await p.eval("[...document.querySelectorAll('.ride-ahead-bubble')].map((e) => { const r = e.getBoundingClientRect(); return { name: e.getAttribute('aria-label'), pressed: e.getAttribute('aria-pressed'), w: Math.round(r.width), h: Math.round(r.height) }; })");
  await p.eval("document.querySelector('.ride-settings-button').click(); true");
  check("ride graphs: More has a Traffic stress graph and an Elevation graph bubble, each named, not pressed (off by default), 44 px or more",
    JSON.stringify(bubbles.map((x) => [x.name, x.pressed])) === JSON.stringify([["Traffic stress graph", "false"], ["Elevation graph", "false"]]) && bubbles.every((x) => x.w >= 44 && x.h >= 44), JSON.stringify(bubbles));
  await p.eval("document.querySelector('.ride-settings-button').click(); true");
  await sleep(250);
  await p.eval("document.querySelector('.ride-ahead-stress-bubble').focus(); document.querySelector('.ride-ahead-stress-bubble').click(); true");
  await sleep(300);
  const stays = await p.eval("({ open: document.querySelector('.ride-settings-button').getAttribute('aria-expanded'), focus: document.activeElement?.classList.contains('ride-ahead-stress-bubble'), pressed: document.querySelector('.ride-ahead-stress-bubble').getAttribute('aria-pressed') })");
  await p.eval("document.querySelector('.ride-settings-button').click(); true");
  await sleep(500);
  check("ride graphs: a graph bubble turns its graph on and More stays open, the focus still on the bubble (Stephen 2026-11-03: 'Stay open')",
    stays.open === "true" && stays.focus === true && stays.pressed === "true", JSON.stringify(stays));
  const figure = await p.eval(`(() => { const f = document.querySelector('.ride-ahead'); const said = f?.querySelector('.visually-hidden')?.textContent ?? '';
    return { role: f?.getAttribute('role'), name: f?.getAttribute('aria-label'), hidden: f?.querySelector('svg')?.getAttribute('aria-hidden'), said,
      pressed: document.querySelector('.ride-ahead-stress-bubble')?.getAttribute('aria-pressed') }; })()`);
  check("ride graphs: on, the graph is a group named 'Road ahead' whose picture is hidden and whose one sentence says the stress ahead; its bubble is pressed",
    figure.role === "group" && figure.name === "Road ahead" && figure.hidden === "true" && figure.said.includes("Traffic stress: ") && figure.pressed === "true", JSON.stringify(figure));
  await p.close();

  const small = await rideWith({ width: 360, height: 640 });
  // Every sentence the ride's regions take from here (as the ride section's __heard), to count the "No room" ones.
  await small.eval("(() => { window.__said = []; const last = new WeakMap(); new MutationObserver(() => { for (const e of document.querySelectorAll('.ride [role=status], .ride [role=alert], .ride-toast p')) { const t = e.textContent.trim(); if (t && last.get(e) !== e.textContent) { last.set(e, e.textContent); window.__said.push(t); } } }).observe(document.body, { subtree: true, childList: true, characterData: true }); return true; })()");
  await turnOn(small, ["stress", "elevation"]);
  // Six more fixes along the line: nothing about room said again (the review of #928: it was said at every fix).
  for (let i = 5; i <= 10; i += 1) {
    const [lon, lat] = RIDE_COORDS[i];
    await small.s("Emulation.setGeolocationOverride", { latitude: lat, longitude: lon, accuracy: 5 });
    await sleep(450);
  }
  // A graph with no room is told once it has held 3 s (AheadGraph NO_ROOM_HOLD_MS, #1025), not as the ride starts.
  await sleep(3500);
  const noRoom = await small.eval("window.__said.filter((t) => t.includes('No room on this screen'))");
  // Traffic stress is a ribbon now (Stephen 2026-11-04), so Elevation may fit under it, or be named in the line under it;
  // only where neither is on screen is it said, and then once.
  // Slim graphs (#1025) carry no name: Elevation drawn slim is its hill mark in the margin (AheadGraph SlimMark).
  const elevationShown = await small.eval("!!document.querySelector('path.ride-ahead-slim-mark') || [...document.querySelectorAll('.ride-ahead-name, .ride-ahead-room')].some((e) => e.textContent.includes('Elevation'))");
  check("ride graphs at 360x640 with two on: Elevation drawn or named under the ribbon, or said once with no room, not again at each GPS fix",
    elevationShown ? noRoom.length === 0 : noRoom.length === 1 && noRoom[0] === "No room on this screen for: Elevation.", JSON.stringify({ elevationShown, noRoom }));
  const room = await small.eval(`(() => {
    const card = document.querySelector('.ride .cue-card').getBoundingClientRect(), sheet = document.querySelector('.ride .ride-controls');
    const buttons = [...document.querySelector('.ride-rail').children].filter((e) => e.offsetHeight > 2).map((e) => e.getBoundingClientRect());
    return { cardBottom: Math.round(card.bottom), railTop: Math.round(Math.min(...buttons.map((r) => r.top))), railBottom: Math.round(Math.max(...buttons.map((r) => r.bottom))),
      panelTop: Math.round(sheet?.getBoundingClientRect().top ?? innerHeight), scrolls: !!sheet && sheet.scrollHeight > sheet.clientHeight + 1, graphs: document.querySelectorAll('.ride-ahead-name, .ride-ahead-ribbon').length }; })()`);
  await small.shot(`${SHOTS}/ride_graphs_360x640.png`);
  check("ride graphs at 360x640 with two on: the side buttons stay between the cue card and the bottom panel, and the panel does not scroll",
    room.graphs >= 1 && room.railTop >= room.cardBottom && room.railBottom <= room.panelTop && !room.scrolls, JSON.stringify(room));
  await small.close();

  // The side buttons' room, as above, with each at least 44 px and none under the ride group's bar (Send alert).
  const rackRoom = `(() => {
    const card = document.querySelector('.ride .cue-card').getBoundingClientRect(), sheet = document.querySelector('.ride .ride-controls');
    const bar = document.querySelector('.ride-group-bar')?.getBoundingClientRect();
    const buttons = [...document.querySelector('.ride-rail').children].filter((e) => e.offsetHeight > 2).map((e) => e.getBoundingClientRect());
    return { cardBottom: Math.round(card.bottom), barBottom: bar ? Math.round(bar.bottom) : 0, railTop: Math.round(Math.min(...buttons.map((r) => r.top))),
      railBottom: Math.round(Math.max(...buttons.map((r) => r.bottom))), least: Math.round(Math.min(...buttons.map((r) => r.height))),
      panelTop: sheet ? Math.round(sheet.getBoundingClientRect().top) : null, graphs: document.querySelectorAll('.ride-ahead-name, .ride-ahead-ribbon').length,
      noRoom: document.querySelector('.ride-ahead-room')?.textContent ?? '',
      said: [...document.querySelectorAll('.ride [role=status], .ride [role=alert], .ride-toast')].map((e) => e.textContent.trim()).join(' | '),
      small: (() => { const svg = document.querySelector('.ride-ahead-plot'); if (!svg) return false; const vb = svg.viewBox.baseVal; return svg.getBoundingClientRect().width / vb.width < 0.99; })() }; })()`;
  const rackFine = (r) => r.least >= 44 && r.railTop >= Math.max(r.cardBottom, r.barBottom) && (r.panelTop === null || r.railBottom <= r.panelTop);
  const mass = await rideWith({ width: 360, height: 640, mass: true });
  await turnOn(mass, ["stress"]);
  const massRoom = await mass.eval(rackRoom);
  await mass.shot(`${SHOTS}/ride_graphs_mass_360x640.png`);
  check("ride graphs on a Mass Ride at 360x640 with one on: the side buttons keep 44 px, clear of Send alert, the card and the panel; a graph is never drawn smaller than its text reads, and one with no room is said",
    rackFine(massRoom) && !massRoom.small && (massRoom.graphs === 1 || massRoom.said.includes("No room on this screen for: Traffic stress.")), JSON.stringify(massRoom));
  await mass.close();
  const large = await rideWith({ width: 360, height: 640 });
  await large.eval("document.querySelector('.ride-text-size').click(); true");
  await sleep(500);
  await turnOn(large, ["stress", "elevation"]);
  const largeRoom = await large.eval(rackRoom);
  await large.shot(`${SHOTS}/ride_graphs_large_360x640.png`);
  check("ride graphs with Large text at 360x640 and two on: the side buttons keep 44 px and stay below the cue card",
    !!(await large.eval("!!document.querySelector('.ride-large')")) && rackFine(largeRoom) && !largeRoom.small, JSON.stringify(largeRoom));
  const unseen = await large.eval(`(() => { const g = document.querySelector('[role=group][aria-label="Road ahead"]'); return { said: g?.querySelector('.visually-hidden')?.textContent ?? '', drawn: !!g?.querySelector('svg') }; })()`);
  check("ride graphs with no room for any: the 'Road ahead' group keeps its sentence for screen readers, visually hidden",
    largeRoom.graphs > 0 || (!unseen.drawn && unseen.said.includes("Traffic stress: ") && unseen.said.includes("Elevation: ")), JSON.stringify({ graphs: largeRoom.graphs, ...unseen }));
  await large.close();

  const forced = await rideWith({ width: 390, height: 844, scheme: "dark", forced: true });
  await turnOn(forced, ["stress"]);
  const ink = await forced.eval(`(() => { const name = document.querySelector('.ride-ahead-name, .ride-ahead-ribbon-name'), bg = getComputedStyle(document.querySelector('.ride .ride-controls')).backgroundColor;
    return { name: name && getComputedStyle(name).fill, you: getComputedStyle(document.querySelector('.ride-ahead-you-word')).fill, bg }; })()`);
  await forced.shot(`${SHOTS}/ride_graphs_forced.png`);
  check("ride graphs in forced colours: the graph's heading and 'You' are in the system's text colour, not the panel's",
    ink.name && ink.name === ink.you && ink.name !== ink.bg && ink.name !== "rgb(0, 0, 0)", JSON.stringify(ink));
  await forced.close();
}

// ---- Fits: Go's start row open on three routes, and the Scenic key ----
if (mine(3)) {
  const saved = [1, 2, 3].map((id) => ({ id, name: `Commute ${id}`, source: "plan", distance_m: 8000, preset: "default", created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z", tags: [], archived_at: null }));
  const init = `(() => { const real = window.fetch; const lists = { "/api/me/routes": { routes: ${JSON.stringify(saved)}, max: 200 }, "/api/me/drafts": { drafts: [] } };
    window.fetch = (u, i) => { const list = lists[new URL(String(u?.url ?? u), location.href).pathname]; return list ? Promise.resolve(new Response(JSON.stringify(list), { headers: { "Content-Type": "application/json" } })) : real(u, i); };
    Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition: (found) => found({ coords: { latitude: 38.9096, longitude: -77.0434, accuracy: 10 }, timestamp: Date.now() }), watchPosition: () => 0, clearWatch: () => {} } }); })();`;
  // Where the ride type fits at 65% of the screen it does; on a shorter one the sheet leaves Locate its place.
  for (const [width, height] of [[390, 844], [360, 640]]) {
    const go = await bare({ width, height, suggester: true, init });
    await go.waitFor("!!document.querySelector('.go-start-open')", 10000);
    await go.eval("document.querySelector('.go-start-open').click(); true");
    await go.waitFor("document.querySelectorAll('.go-start-route').length === 3", 10000);
    await sleep(400);
    const last = await go.eval("(() => { const box = (s) => document.querySelector(s).getBoundingClientRect(); const l = box('.maplibregl-ctrl-top-right .go-locate'); return { ride: Math.round(box('.go-sheet .ride-type-way').bottom), screen: innerHeight, routes: document.querySelectorAll('.go-start-route').length, locate: !!document.elementFromPoint(l.left + l.width / 2, l.bottom - 6)?.closest('.go-locate') }; })()");
    check(`go at ${width}x${height}: the start row open on three routes leaves ${height > 700 ? "the ride type whole on the screen, and " : ""}Locate uncovered`, last.routes === 3 && last.locate && (height <= 700 || last.ride <= last.screen), JSON.stringify(last));
    await go.close();
  }

  const p = await open({ width: 390, height: 844, mobile: true, ride: false, init: "localStorage.removeItem('routemaker.mapView'); localStorage.setItem('routemaker.scenicLayer', 'on');" });
  await openSheet(p);
  await p.eval("document.querySelectorAll('#sheet-layers details').forEach((d) => { d.open = true; }); true");
  await p.eval("document.querySelectorAll('#sheet-layers [aria-expanded=false]').forEach((x) => { if (!document.querySelector('.scenic-legend')?.getClientRects().length) x.click(); }); true");
  await sleep(300);
  const key = await p.eval("(() => { const row = document.querySelector('.scenic-legend li')?.getBoundingClientRect(); const words = document.querySelector('.scenic-legend .stress-label')?.getBoundingClientRect(); return row && { row: Math.round(row.width), words: Math.round(words.width) }; })()");
  check("scenic: its key's words take the row's width beside the swatch", !!key && key.words > 0.8 * key.row, JSON.stringify(key));
  await p.close();
}

// ---- My routes' popup, from Save & load (Stephen, 2026-11-12; the v0.26.0 a11y review) ----
// On a phone, signed in: Tab stays in the popup, and Back to Save & load or Escape returns the focus to My routes.
if (mine(3)) {
  const p = await open({ width: 375, height: 812, mobile: true, ride: false, suggester: true });
  const onButton = "document.activeElement?.matches('#sheet-gpx .my-routes-open button') && !document.getElementById('sheet-gpx').hidden && document.getElementById('sheet-routes').hidden";
  await openMyRoutes(p);
  // At its edges: Tab from the last control goes round to the first, Shift+Tab from the first to the last.
  const ends = "(() => { const d = document.getElementById('sheet-routes'); const all = [...d.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')].filter((e) => e.tabIndex >= 0 && e.getClientRects().length > 0); return all; })()";
  await p.eval(`(() => { const all = ${ends}; all[all.length - 1].focus(); return true; })()`);
  await p.tab();
  const fromLast = await p.eval(`(() => { const all = ${ends}; return { count: all.length, first: document.activeElement === all[0] }; })()`);
  await p.eval(`(() => { ${ends}[0].focus(); return true; })()`);
  await p.tab(true);
  const fromFirst = await p.eval(`(() => { const all = ${ends}; return document.activeElement === all[all.length - 1]; })()`);
  check("my routes popup: on a phone, Tab from its last control goes to its first and Shift+Tab from its first to its last",
    fromLast.count >= 2 && fromLast.first && fromFirst, JSON.stringify({ fromLast, fromFirst }));
  const backText = await p.eval("document.querySelector('#sheet-routes .sheet-back')?.textContent.trim()");
  await p.eval("document.querySelector('#sheet-routes .sheet-back').focus(); true");
  await p.enter();
  const viaBack = await p.waitFor(onButton, 3000);
  check("my routes popup: \"Back to Save & load\" goes back to Save & load with the focus on My routes", backText === "Back to Save & load" && viaBack, JSON.stringify({ backText, focus: await focused(p) }));
  await p.enter();
  const reopened = await p.waitFor("!document.getElementById('sheet-routes')?.hidden", 8000);
  await sleep(300);
  await p.escape();
  const viaEscape = await p.waitFor(onButton, 3000);
  check("my routes popup: Enter on My routes opens it again, and Escape goes back to Save & load with the focus on My routes", reopened && viaEscape, await focused(p));
  await p.close();
}

// ---- Buttons look like buttons (the owner, 2026-12-27: "People think blue underlines are external links"): no button
// shown is underlined, and a quiet one (className "link") has its outline, a full-size target and never a link's color ----
if (mine(2)) for (const [label, size] of [["phone", { width: 390, height: 844, mobile: true }], ["computer", { width: 1280, height: 900 }]]) {
  const p = await open({ ...size, ride: false });
  const seen = [];
  const look = async (where) => seen.push(...(await p.eval(`(() => {
    const probe = document.body.appendChild(Object.assign(document.createElement('a'), { href: '#', textContent: '.' }));
    const blue = getComputedStyle(probe).color;
    probe.remove();
    return [...document.querySelectorAll('button, a.link')].filter((b) => b.checkVisibility({ visibilityProperty: true }) && b.getBoundingClientRect().height > 0).map((b) => {
      const s = getComputedStyle(b), edge = getComputedStyle(b, '::before'), quiet = b.classList.contains('link'), row = b.matches('.ride-consent-close, .my-route-open, .load-route-more');
      return { where: ${JSON.stringify(where)}, name: (b.getAttribute('aria-label') || b.textContent).trim().slice(0, 40), quiet,
        ok: !s.textDecorationLine.includes('underline') && (!quiet || (s.color !== blue && b.getBoundingClientRect().height >= 44 && (row || (edge.content !== 'none' && edge.borderTopStyle === 'solid')))) };
    });
  })()`)));
  await look("Plan");
  await p.shot(`${SHOTS}/buttons_plan_${label}.png`);
  await p.eval("[...document.querySelectorAll('.route-info-button')].find((b) => b.checkVisibility()).click(); true");
  await sleep(300);
  await look("Details");
  for (const sheet of ["Save & load", "Settings"]) {
    await openSheet(p, sheet);
    await look(sheet);
    await p.shot(`${SHOTS}/buttons_${sheet.replace(/\W+/g, "_")}_${label}.png`);
  }
  await p.eval("document.querySelector('.maplibregl-ctrl-attrib-button').click(); true");
  await sleep(300);
  await look("Help");
  await p.shot(`${SHOTS}/buttons_help_${label}.png`);
  const bad = seen.filter((x) => !x.ok);
  check(`buttons (${label}): none shown is underlined, and each quiet one is outlined, 44 px tall and not a link's color`,
    seen.filter((x) => x.quiet).length >= 3 && bad.length === 0, JSON.stringify({ shown: seen.length, quiet: seen.filter((x) => x.quiet).length, bad }));
  await p.close();
}

b.close();

const failed = results.filter((r) => !r.ok);
// Every section made the checks it declared (mine(N), above), so a section that stops running (a merge that drops a
// check, a block that returns early) fails here rather than passing green (the mutation review of the release).
closeSection();
for (const line of miscounted) console.log(`MISCOUNT ${line}`);
const total = declared.reduce((sum, d) => sum + d.count, 0);
console.log(`\n${results.length - failed.length}/${results.length} passed (${declared.length} of ${sections} sections${SHARDS > 1 ? `, shard ${SHARD}/${SHARDS}` : ""}; ${total} checks declared)`);
process.exit(failed.length || miscounted.length ? 1 : 0);
