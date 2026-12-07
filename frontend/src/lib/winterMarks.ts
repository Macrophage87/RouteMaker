/**
 * Riders' snow and ice reports on the map (the owner, 2026-12-06: "The community snow reports should show up on the map
 * too. Have icons of increasing intensity up to 5"). Each current report (core.winter_reports `shown`: a spot, a level,
 * its age in days; no account, no time of day) is a snowflake badge with its number: bigger and deeper in colour the
 * worse it is, so the level reads by size, shade and digit, never by colour alone. A press says the level in words and
 * how old the report is.
 *
 * Shown where the report button is: when ice or snow is possible (App's `winterHeld`), from the ice card before a
 * ride and from Ride. Loaded with those parts, so nothing here is in the first load.
 */
import { t } from "./i18n.ts";
import { hexToRgb, rasterise, type Raster, type Rgb } from "./stationIcons.ts";
import { WINTER_LEVELS } from "./winterLevels.ts";

export interface WinterMark {
  lon: number;
  lat: number;
  level: number;
  days_ago: number;
}

export const WINTER_MARKS_SOURCE = "winter-reports";
export const WINTER_MARKS_LAYER = "winter-reports-marks";
export const winterMarkIconId = (level: number) => `winter-report-${level}`;

/** Each level's fill and its badge's width in CSS pixels: pale and small to dark and large (our default). */
export const WINTER_MARK_LOOK: Record<number, { fill: string; px: number }> = {
  1: { fill: "#7dd3fc", px: 28 },
  2: { fill: "#38bdf8", px: 30 },
  3: { fill: "#2563eb", px: 33 },
  4: { fill: "#7c3aed", px: 36 },
  5: { fill: "#b91c1c", px: 39 },
};
const RIM = "#111827";
/** A thin light ring outside the dark rim, so a badge stands off the dark map too (stationIcons OUTLINE_DARK_MAP). */
const RING = "#e5e7eb";
const PALE_DIGIT = "#111827";
const DIGIT = "#ffffff";

/** The digits 1 to 5, three wide and five tall. */
const DIGITS: Record<number, string[]> = {
  1: ["010", "110", "010", "010", "111"],
  2: ["111", "001", "111", "100", "111"],
  3: ["111", "001", "111", "001", "111"],
  4: ["101", "101", "111", "001", "001"],
  5: ["111", "100", "111", "001", "111"],
};

/** A level's badge: a disc with six short arms (a snowflake's) in the level's colour, dark-rimmed, its digit inside. */
export function winterMarkIcon(level: number, pixelRatio = 2): Raster {
  const look = WINTER_MARK_LOOK[level] ?? WINTER_MARK_LOOK[1];
  const size = Math.round(look.px * pixelRatio);
  const c = size / 2;
  const rim = 1.5 * pixelRatio;
  const disc = size * 0.29;
  const ring = 1 * pixelRatio;
  const arm = size * 0.5 - rim - ring;
  const half = size * 0.042;
  const fill = hexToRgb(look.fill);
  const dark = hexToRgb(RIM);
  const light = hexToRgb(RING);
  // The two paler levels take a dark digit, the rest a white one: each at least 4.5:1 on its fill.
  const ink = hexToRgb(level <= 2 ? PALE_DIGIT : DIGIT);
  const cell = (disc * 1.3) / 5;
  const rows = DIGITS[level] ?? DIGITS[1];
  const inDigit = (x: number, y: number) => {
    const col = Math.floor((x - (c - cell * 1.5)) / cell);
    const row = Math.floor((y - (c - cell * 2.5)) / cell);
    return rows[row]?.[col] === "1";
  };
  const inBadge = (x: number, y: number, grow: number) => {
    const dx = x - c;
    const dy = y - c;
    const r = Math.hypot(dx, dy);
    if (r <= disc + grow) return true;
    if (r > arm + grow) return false;
    // Three lines through the middle, 60 degrees apart: the distance to the nearest; and across each arm a short bar
    // near its tip, a snowflake's branches.
    for (const deg of [90, 30, 150]) {
      const a = (deg * Math.PI) / 180;
      const along = Math.abs(dx * Math.cos(a) + dy * Math.sin(a));
      const across = Math.abs(dx * Math.sin(a) - dy * Math.cos(a));
      if (across <= half + grow) return true;
      if (Math.abs(along - arm * 0.8) <= half + grow && across <= size * 0.11 + grow) return true;
    }
    return false;
  };
  return rasterise(size, pixelRatio, (x, y): Rgb | null => (inBadge(x, y, 0) ? (inDigit(x, y) ? ink : fill) : inBadge(x, y, rim) ? dark : inBadge(x, y, rim + ring) ? light : null));
}

/** The marks as map points; a spot reported more than once shows its worst, newest report (the list comes so ordered). */
export function winterMarksGeoJson(marks: readonly WinterMark[]): { type: "FeatureCollection"; features: object[] } {
  const seen = new Set<string>();
  const features: object[] = [];
  for (const [i, m] of marks.entries()) {
    const key = `${m.lon.toFixed(4)},${m.lat.toFixed(4)}`;
    if (seen.has(key) || !(m.level >= 1 && m.level <= 5)) continue;
    seen.add(key);
    features.push({ type: "Feature", properties: { id: String(i), level: m.level }, geometry: { type: "Point", coordinates: [m.lon, m.lat] } });
  }
  return { type: "FeatureCollection", features };
}

/** One badge a report, the worse drawn over the milder, a little bigger as the map zooms in. */
export function winterMarksLayer(): Record<string, unknown> {
  return {
    id: WINTER_MARKS_LAYER,
    type: "symbol",
    source: WINTER_MARKS_SOURCE,
    layout: {
      "icon-image": ["concat", "winter-report-", ["to-string", ["get", "level"]]],
      "icon-size": ["interpolate", ["linear"], ["zoom"], 9, 0.7, 13, 1, 16, 1.2],
      "symbol-sort-key": ["get", "level"],
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
    },
  };
}

/** What a press on a mark says: its level in the owner's words, then its age. */
export function winterMarkWords(mark: WinterMark): string[] {
  const label = WINTER_LEVELS.find((l) => l.level === mark.level)?.label ?? "";
  const age = mark.days_ago <= 0 ? t("Reported today.") : mark.days_ago === 1 ? t("Reported yesterday.") : t("Reported {n} days ago.", { n: mark.days_ago });
  return [`${mark.level}: ${t(label)}`, age];
}

type Fetch = typeof fetch;

/** The current reports inside a box (a little past the map's view), or null where they cannot be asked. */
export async function loadWinterMarks(origin: string, box: { west: number; south: number; east: number; north: number }, get: Fetch = fetch): Promise<WinterMark[] | null> {
  const q = new URLSearchParams(Object.entries(box).map(([k, v]) => [k, v.toFixed(3)]));
  try {
    const response = await get(`${origin}/api/winter-reports?${q}`, { headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    const body = (await response.json()) as { reports?: WinterMark[] };
    return Array.isArray(body.reports) ? body.reports : null;
  } catch {
    return null;
  }
}
