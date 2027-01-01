/**
 * A size budget that fails the build (backlog 2026-11-12, performance 4): the app chunk passed its own 1,200 KB
 * warning without anyone seeing it, because a warning stops nothing. This adds up what a phone downloads before Go
 * shows (the loader, App's chunk and every chunk either imports at once, and their stylesheets), gzipped as the
 * server sends them, and fails `npm run build` when that or the app chunk grows past its limit.
 *
 * Not counted: the language's catalog (English needs none; another language's is one lang-* file) the fonts'
 * files (a stylesheet asks for one only when text uses it), and data files fetched later (the map cells).
 *
 * The limits are our default, set from the build measured when they were added (2026-11-13: 953 KB and 351 KB after Roam, the review tools, the share card and a ride's riders moved to first use) with a little headroom; lower them
 * when a change makes the first load smaller, raise them only on purpose, in the same PR as the change that needs it.
 */
import { gzipSync } from "node:zlib";
import { appPreloads } from "./appPreloadPlugin.mjs";

/** The limits, in KB (1,000 bytes) gzipped. Our default (2026-11-13), see the comment above. */
export const BUDGET_KB = {
  // The loader, React, MapLibre, App and what App imports at once, with their stylesheets.
  // 930 since v0.28.0: Ride mode moved to first use (39 KB less); with v0.28.0's other changes (Plan's chart tools among
  // them) the first load measured 923 KB. 935 since v0.30.0: the Ride settings popup in Go, the Surface picker and the
  // rider's own ride types (#1384, #1386, #1385) brought it to 930.1 KB. 940 since v0.30.1: the junction dots on the map,
  // the list, the chart and the ribbon (#1291) with #1401's accessibility fixes brought it to 935.8 KB.
  // 947 since v0.31.0: survey spots, Southwest Florida area, beach path (944.9 KB). 950 since v0.33.0: one Share,
  // Go's signed-out Save, the request time limits and the new Go phrases (#1510) brought it to 947.3 KB.
  // 956 since v0.34.0: Go with no signal (#1517) brought it to 951.9 KB, the ride weather line and its 20 languages'
  // phrases (the sheet itself loads on first use) to 953.6 KB. 957 since v0.38.0: the release branch measured 956.7 KB,
  // the ice card's Adjust for ice on a saved route (2026-12-11) 956.8 KB. 957.2 since: the ice card's Off bringing a
  // loaded route's line back after Full or Reduced, and its file kept as the file (PR #1668's review) measured 957.11 KB.
  // 955 since 2026-12-12: the junction card as a popup on the screen (#1675) took it to 957.4 KB; the cue sheets' PDF
  // writer loading only when a sheet is made (lib/cueSheetDocument.ts) brought it to 954.4 KB. 956 since 2026-12-14: Go's
  // option Starts ("Start more direct route", app/RoutePanel.tsx NeighbourStarts: the buttons and their styles) took the
  // release branch's 955.0 KB to 955.5 KB; their redesign (one solid colour, short figures, 2026-12-14) to 955.9 KB.
  // 957 since 2026-12-15: the map key as a filter (each level and bike facility row a toggle, Show all, and their
  // styles; stressStyle.js mapLevelFilter) took it to 956.8 KB. 958 since 2026-12-15: show only this (a held or
  // Ctrl-clicked key row, Shift+Enter; lib/stressLegend.ts ToggleRow, its keyboard words in every language) to 957.4 KB.
  // 959 since 2026-12-15: a key row turned off fades on the map instead of hiding (stressStyle.js FADED_OPACITY,
  // fadeOverlayLayer, lib/mapGlue.ts setStressFade) took it to 958.2 KB. 960 since 2026-12-16: the end and stop cards'
  // side with its arrow, never cut (lib/navigate.ts endCard, the .cue-side styles), took the release branch's 959.0 KB to 959.2 KB.
  // The release branch builds at 959.5 KB (v0.43.0). 961 since 2026-12-19: the calmer-route search's later look
  // (lib/calmerLater.ts, its note and Use it) took release/v0.45.0 from 960.3 KB (as built here) to 960.9 KB. 962 since
  // its review: the look stopped on a re-plan, its status line and the focus after Use it took it to 961.05 KB.
  // 963 since 2026-12-20: the mountain-bike trail signs in place of dashes (lib/mtbSigns.ts, the signs' layer and the
  // keys' sign swatches) took release/v0.45.0 from 961.4 KB (as built here) to 962.6 KB.
  // 965 since 2026-12-24: Go's start row with its routes, its even tiles and the X on the route sheet took
  // release/v0.49.0 from 962.6 KB to 964.2 KB. (The Favorites popout on first use made it larger, 965.5 KB.)
  // 966 since 2026-12-24: Ride's cue fixes (a walk's turns in order, a missed turn's card, safety warnings never dropped, a
  // turn said with the stop before it; lib/navigate.ts, rideOutput.ts, walkCues.ts) took 963.8 KB to 965.1 KB.
  // 958 since 2026-12-24: the course files' code after the map (courseFiles.ts) took it from 964.8 to 952.4 KB; the map look work ends at 954.5 KB.
  // 959 since 2026-12-24: ferries (their icon, words and trip steps, #1988) took release/v0.50.0 from 957.8 KB to just over 958.
  // 962 since 2026-12-24: with them, Go's trips as one row per leg and the trip options, alerts and steps a line each
  // (LegRows.tsx, BikeshareOptions.tsx, TransitAlerts.tsx; 960.2 KB before the ferries), and a parked bike's and a ferry's rows,
  // measured 961.0 KB. The Bikeshare and transit plans loaded late did not lower it (961.0 and 961.3 KB): what they share stays.
  // 963 since 2026-12-26: Ride's battery savings (the follow camera's frames, closures and stops asked for less often;
  // lib/followCamera.ts, MapView.tsx) took release/v0.52.0, with its map presets, from about 961.5 KB to 962.1 KB.
  // Copy embed code (lib/embedCode.ts) brought it to 962.7 KB.
  // 964 since 2026-12-26: release/v0.53.0 measured 963.2 KB as built here; the places signs and ghost bikes, which load
  // on first use, added 0.1 KB.
  // 967 since 2026-12-26: an embedded map draws the route and layers with the app's own code (lib/routeLine.ts,
  // post/embedLayers.ts); no new code for the app, but shared with /post.js it splits into more files, which zip larger:
  // 963.2 KB (release/v0.53.0 as built here) to 966.0 KB.
  // 968 since 2026-12-26: release/v0.53.0 measured 967.0 KB as built here; the test map's chip (lib/testMap.ts) and the
  // Account tab's place for the test site's link, whose own code loads later, added 0.4 KB.
  // 969 since 2026-12-27: the map's simpler zoomed-out lines (stressStyle.js farLayers, and the key's swatches for them)
  // took release/v0.53.0 from 967.4 KB to 968.4 KB.
  // 971 since 2026-12-27: every city's bikeshare (each system's row, docks without counts, parking outside a dock;
  // lib/bikeshareDocks.ts, BikeshareSummary.tsx) took release/v0.53.0 from 968.6 KB (as built here) to 970.0 KB.
  // 972 since 2026-12-27: release/v0.54.0 with the ride types' layers and the ferries measured 971.1 KB as built here;
  // actions drawn as buttons added 0.1 KB.
  // 973 since 2026-12-27: release/v0.54.0 was within 0.1 KB of 972; the trolley icon, itself loaded on first use, took it
  // a few bytes over.
  // 974 since 2026-12-28: the phone standing in when the planner is out or stalls, not only with no signal
  // (lib/plannerOut.ts; what plans on the phone still loads on first use) took it from 972.7 KB to 973.2 KB.
  // 975 since 2026-12-28: the map's trail signs, drawn in a ride type's (i) too, with the phone standing in: 974.1 KB.
  // 976 since 2026-12-28: v0.54.0's small fixes (dock checks wait for a tab in view, one tap opens one card): 975.1 KB.
  // 977 since 2026-12-31: six more languages (#2210; their catalogs load on first use) and closures that start later
  // (#2209) took release/v0.56.0 to 976.1 KB together.
  // 984 since 2026-12-31: the planner and the road cards in Spanish (tEs, lib/i18n.ts): the 1,400 phrases load on first use
  // with the Spanish catalog, but marking each in the code took release/v0.56.0 from 976.1 KB to 983.1 KB.
  // 985 since 2027-01-01: the ids of 77 more towns' 311 sites (lib/report311Ids.ts) brought release/v0.56.0
  // to 984.1 KB.
  // 987 since 2027-01-01: Save and share or send in Plan's Save box (SaveRoute.tsx, 0.6 KB) and a ride type's own
  // settings in Plan (#2239) took release/v0.56.0 to 986.3 KB.
  // 988 since 2027-01-01: with them, Plan asking about ice before a long plan starts (the popup and its weather check
  // load on first use) took it to 987.0 KB.
  // Still 988, with Layers, Settings and Suggest (app/PopupSheets.tsx), the route's chart and the ride summary loaded
  // after the first screen since 2027-01-01: 987.6 KB to 968.4 KB.
  firstLoad: 988,
  // App's own chunk. 329 since v0.28.0: 323 KB measured with Ride mode on first use (it was 356 before); 362 in v0.27.1.
  // 332 since v0.30.0: the intuitiveness review's Plan changes (#1398) on top of Ride settings, Surface and own ride
  // types brought it to 329.7 KB. 335 since v0.30.3: Go's route card at a tapped spot (#1420) brought it to 332.7 KB.
  // 341 since v0.31.0: survey spots, Southwest Florida area, beach path (338.5 KB). 347 since v0.34.0: Go with no
  // signal (#1517) brought it to 343.9 KB, the ride weather line to 344.9 KB. 349 since v0.35.0: the storm and gale
  // lines in 20 languages (#1528) brought it to 347.0 KB. 353 since v0.36.0: the snow and ice reports on the map load
  // on first use, and as that part shares the map overlays' glue (app/mapOverlay.ts) the bundler moved the glue from a
  // shared first-load chunk into App's: App measured 351.9 KB while the first load fell from 956.0 to 954.7 KB.
  // 354 since v0.38.0: the ice card's Adjust for ice on a saved route (2026-12-11) brought it from 352.9 to 353.0 KB,
  // just over 353.
  app: 354,
};

/** The chunks and stylesheets a first open downloads: the entry, what it imports at once, and App's (appPreloads). */
export function firstLoadFiles(bundle, entry = "index") {
  const chunks = Object.values(bundle).filter((file) => file.type === "chunk");
  const byName = new Map(chunks.map((chunk) => [chunk.fileName, chunk]));
  const start = chunks.find((chunk) => chunk.isEntry && chunk.name === entry);
  const files = new Set();
  const walk = (chunk) => {
    if (!chunk || files.has(chunk.fileName)) return;
    files.add(chunk.fileName);
    for (const css of chunk.viteMetadata?.importedCss ?? []) files.add(css);
    for (const name of chunk.imports ?? []) walk(byName.get(name));
  };
  walk(start);
  for (const name of appPreloads(bundle)) walk(byName.get(name));
  return [...files].sort();
}

const gzipKb = (source) => gzipSync(typeof source === "string" ? Buffer.from(source) : source).length / 1000;

/** What the budget measures, in KB gzipped: the first load, App's chunk, and the first load's files. */
export function measure(bundle, appModule = /\/src\/App\.tsx$/) {
  const sizeOf = (fileName) => {
    const file = bundle[fileName];
    if (!file) return 0;
    return gzipKb(file.type === "chunk" ? file.code : file.source);
  };
  const files = firstLoadFiles(bundle);
  const app = Object.values(bundle).find((file) => file.type === "chunk" && appModule.test(file.facadeModuleId ?? ""));
  return {
    firstLoad: files.reduce((sum, name) => sum + sizeOf(name), 0),
    app: app ? sizeOf(app.fileName) : 0,
    files,
  };
}

/** The budget's breaches, as sentences; none when everything fits. */
export function overBudget(sizes, budget = BUDGET_KB) {
  return Object.entries(budget)
    .filter(([key, limit]) => sizes[key] > limit)
    .map(([key, limit]) => `${key} is ${sizes[key].toFixed(1)} KB gzipped, over its budget of ${limit} KB (src/lib/sizeBudgetPlugin.mjs)`);
}

/** The Vite plugin: measures the build and fails it when over budget (build only). */
export function sizeBudget() {
  return {
    name: "size-budget",
    apply: "build",
    generateBundle(_options, bundle) {
      // The post page's build has no App; only the app's own build is budgeted.
      if (!Object.values(bundle).some((file) => file.type === "chunk" && file.isEntry && file.name === "index")) return;
      const sizes = measure(bundle);
      this.info?.(`first load ${sizes.firstLoad.toFixed(1)} KB gzipped (budget ${BUDGET_KB.firstLoad}), App ${sizes.app.toFixed(1)} KB (budget ${BUDGET_KB.app})`);
      const breaches = overBudget(sizes);
      if (breaches.length > 0) this.error(breaches.join("; "));
    },
  };
}
