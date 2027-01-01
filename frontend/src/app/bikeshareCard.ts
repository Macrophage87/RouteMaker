/**
 * A bikeshare's card, on a tap on its name when zoomed out (Stephen, 2026-12-27: "clicking on it should let you
 * download the app"): its counts, its app, and its docks. Loaded on the first tap.
 */
import { appLinkFor, BIKESHARE_APPS, type BikeshareApp } from "../lib/bikeshareApps.ts";
import type { SystemInfo } from "../lib/bikeshareDocks.ts";
import { t } from "../lib/i18n.ts";
import type { StopCardWords } from "../lib/stopCard.ts";

/** The app's own store page where the list's link opens something else: Lyft's open the unlock scanner. */
const STORE: Readonly<Record<string, BikeshareApp>> = {
  // Both from https://capitalbikeshare.com/how-it-works (read 2026-12-27).
  cabi: {
    name: "Capital Bikeshare",
    web: "https://capitalbikeshare.com/how-it-works",
    android: "com.motivateco.capitalbikeshare",
    ios: "https://apps.apple.com/us/app/capital-bikeshare/id1233403073",
  },
  // Read 2027-01-01.
  citibike: { name: "Citi Bike", web: "https://citibikenyc.com/how-it-works", android: "com.citibikenyc.citibike", ios: "https://apps.apple.com/us/app/citi-bike/id641194843" },
  bluebikes: { name: "Bluebikes", web: "https://bluebikes.com/how-it-works", android: "com.motivateco.hubway", ios: "https://apps.apple.com/us/app/bluebikes/id1250203009" },
};

/** Whether its counts are live (Stephen, 2026-12-27: "whether there's a live feed or if only stations are shown"). */
const FEED: Readonly<Record<string, string>> = {
  live: t("Live bike counts"),
  stale: t("Counts may be out of date"),
  none: t("No live counts, stations only"),
  out: t("Bike and dock counts unknown"),
};

/** `counts` is handed in: importing its maker here would split a file off the first load, which grew it by 1 KB. */
export function bikeshareCard(system: SystemInfo, counts: string, seeDocks: () => void): StopCardWords {
  const row = document.createElement("div");
  row.className = "station-actions place-card-actions";
  const app = STORE[system.operator] ?? BIKESHARE_APPS[system.operator];
  if (app) {
    const get = document.createElement("a");
    get.className = "card-button";
    get.href = appLinkFor(app);
    get.target = "_blank";
    get.rel = "noopener noreferrer";
    get.textContent = t("Get the {service} app", { service: app.name });
    const tab = document.createElement("span");
    tab.className = "visually-hidden";
    tab.textContent = ` ${t("(opens in a new tab)")}`;
    get.appendChild(tab);
    row.appendChild(get);
  }
  // Closed for the winter, its docks are off the map.
  if (system.closed) return { title: system.name, lines: [counts], more: row };
  const docks = document.createElement("button");
  docks.type = "button";
  docks.className = "secondary";
  docks.textContent = t("See docks");
  docks.addEventListener("click", seeDocks);
  row.appendChild(docks);
  return { title: system.name, lines: [counts, FEED[system.counts]].filter(Boolean), more: row };
}
