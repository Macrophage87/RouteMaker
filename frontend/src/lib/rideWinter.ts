/**
 * Ride mode's snow and ice report (the owner, 2026-12-06): "put a winter weather reporting tool on the route", "It's
 * going to be a snowflake icon in the upper left corner that should be easy to [hit] while riding", on his scale:
 * 1 "Some snow or ice visible on route, but easily avoidable with limited need to manuver", 2 "snow or ice present and
 * focus/maneuvering required", 3 "Not rideable without specific winter equipment (studs/spikes/fat tires)",
 * 4 "passable only with a hike-a-bike", 5 "impassable"; and "0 is only to correct another report", so 0 is offered
 * only where a report is near, and clears it.
 *
 * One tap opens the menu, one more sends: the spot and the level, nothing about the rider (core.winter_reports keeps the
 * day, never the time). The words are short, for a glance while riding; the number is the owner's.
 *
 * A createElement module, so a test renders it (node's runner reads .ts, not .tsx), as lib/ride311.ts is.
 */
import { createElement as h, type ReactElement, type Ref } from "react";
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import "../rideWinter.css";

import type { WinterLevel } from "./winterLevels.ts";
export type { WinterLevel };

/** The button's name, and the menu's heading. */
export const RIDE_WINTER_NAME = t("Report snow or ice");

/**
 * The button's snowflake (the owner, 2026-12-06: "Make a better snowflake"): six arms, each with a pair of branches, 40 px
 * in the 64 px button. Its own drawing, loaded with Ride: the small `ice` icon (lib/iconPaths.ts) stays the plainer one,
 * which reads better at 18 px, and stays out of the first load's budget.
 */
export function Snowflake(): ReactElement {
  return h(
    "svg",
    { className: "icon", width: 40, height: 40, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": "true", focusable: "false" },
    h("path", { d: "M12 2.5v19M20.2 7.2 3.8 16.8M20.2 16.8 3.8 7.2M9.4 5 12 6.8 14.6 5M9.4 19l2.6-1.8 2.6 1.8M7.2 6.2l.3 3.2-2.9 1.4M4.6 13.2l2.9 1.4-.3 3.2M16.8 6.2l-.3 3.2 2.9 1.4M19.4 13.2l-2.9 1.4.3 3.2" }),
  );
}

export { WINTER_LEVELS } from "./winterLevels.ts";
import { WINTER_LEVELS } from "./winterLevels.ts";
/** 0, offered only where a report is near: it clears that report. */
export const WINTER_CLEAR_LABEL = "No snow or ice now (clears the report here)";

export function winterWords(level: WinterLevel): string {
  return t(level === 0 ? WINTER_CLEAR_LABEL : (WINTER_LEVELS.find((l) => l.level === level)?.label ?? ""));
}

/** What a pick did, shown and said. */
export function winterSaid(level: WinterLevel, sent: boolean): string {
  if (!sent) return t("It could not be sent. Try again.");
  return level === 0 ? t("The report here was cleared.") : t("Reported: {what}.", { what: winterWords(level) });
}

type Fetch = typeof fetch;
const place = (n: number) => Number(n.toFixed(5));

/**
 * This page's mark for its reports (the owner, 2026-12-09: "a once per session anonymized token to mark a device,
 * similar to shared rides"): 32 random hex digits, made at the first report and kept in memory only, so a new one
 * each time the app opens. The server keeps a digest of it per report, never the token, and counts one page's
 * reports of one spot in a day once.
 */
let pageToken: string | null = null;
function reportToken(): string | null {
  if (pageToken) return pageToken;
  if (typeof crypto === "undefined" || !crypto.getRandomValues) return null;
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  pageToken = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return pageToken;
}

/** Sends a report (level 0 clears the reports near the spot). True once the server has it. */
export async function sendWinterReport(origin: string, level: WinterLevel, at: LonLat, post: Fetch = fetch): Promise<boolean> {
  const token = reportToken();
  try {
    const response = await post(`${origin}/api/winter-reports`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ lon: place(at[0]), lat: place(at[1]), level, ...(token ? { token } : {}) }),
    });
    return response.ok;
  } catch {
    return false;
  }
}

/** The worst current report near a spot, which a 0 would clear; null with none, or where it cannot be asked. */
export async function winterReportNear(origin: string, at: LonLat, get: Fetch = fetch): Promise<number | null> {
  try {
    const response = await get(`${origin}/api/winter-reports/near?lon=${place(at[0])}&lat=${place(at[1])}`, { headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    const { level } = (await response.json()) as { level?: unknown };
    return typeof level === "number" ? level : null;
  } catch {
    return null;
  }
}

/**
 * The menu: a heading that takes the focus when it opens, Close, and the levels as large buttons, each with the owner's
 * number; 0 last where a report is near (`near`). Escape closes it (RideMode).
 */
export function RideWinterMenu({
  id,
  open,
  near,
  headingRef,
  onPick,
  onClose,
}: {
  id: string;
  open: boolean;
  near: boolean;
  headingRef?: Ref<HTMLHeadingElement>;
  onPick: (level: WinterLevel) => void;
  onClose: () => void;
}): ReactElement {
  const row = (level: WinterLevel, label: string) =>
    h(
      "li",
      { key: level },
      h("button", { type: "button", className: "ride-311-kind ride-winter-level", onClick: () => onPick(level) }, h("span", { className: "ride-winter-n", "aria-hidden": "true" }, String(level)), t(label)),
    );
  return h(
    "div",
    { id, className: "ride-311-menu ride-winter-menu", role: "group", "aria-labelledby": `${id}-heading`, "aria-describedby": `${id}-hint`, hidden: !open },
    h(
      "div",
      { className: "ride-311-head" },
      h("h3", { id: `${id}-heading`, ref: headingRef, tabIndex: -1 }, RIDE_WINTER_NAME),
      h("button", { type: "button", className: "secondary ride-311-close", onClick: onClose }, t("Close")),
    ),
    // 0 last: it arrives a moment after the menu opens (RideMode asks the server), and must not move the levels under a finger.
    // The owner, 2026-12-06: "state that it's on path or road, nearby snow on the grass won't affect things".
    h("p", { id: `${id}-hint`, className: "hint ride-311-place" }, t("On the path or road itself. Snow on the grass beside it does not count.")),
    h("ul", { className: "ride-311-kinds", role: "list" }, WINTER_LEVELS.map((l) => row(l.level, l.label)), near ? row(0, WINTER_CLEAR_LABEL) : null),
  );
}
