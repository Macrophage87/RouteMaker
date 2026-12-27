/**
 * A bikeshare's card, on a tap on its name when zoomed out (Stephen, 2026-12-27: "clicking on it should let you
 * download the app"): its counts, its app, and its docks. Loaded on the first tap.
 */
import { appLinkFor, BIKESHARE_APPS, type BikeshareApp } from "../lib/bikeshareApps.ts";
import { t } from "../lib/i18n.ts";
import type { StopCardWords } from "../lib/stopCard.ts";

/** The app's own store page where the list's link opens something else: Capital Bikeshare's is its unlock scanner. */
const STORE: Readonly<Record<string, BikeshareApp>> = {
  // Both from https://capitalbikeshare.com/how-it-works (read 2026-12-27).
  cabi: {
    name: "Capital Bikeshare",
    web: "https://capitalbikeshare.com/how-it-works",
    android: "https://play.google.com/store/apps/details?id=com.motivateco.capitalbikeshare",
    ios: "https://apps.apple.com/us/app/capital-bikeshare/id1233403073",
  },
};

export function bikeshareCard(system: { operator: string; name: string; counts: string; closed: boolean }, seeDocks: () => void): StopCardWords {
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
    row.appendChild(get);
  }
  // Closed for the winter, its docks are off the map.
  if (system.closed) return { title: system.name, lines: [system.counts], more: row };
  const docks = document.createElement("button");
  docks.type = "button";
  docks.className = "secondary";
  docks.textContent = t("See docks");
  docks.addEventListener("click", seeDocks);
  row.appendChild(docks);
  return { title: system.name, lines: [system.counts], more: row };
}
