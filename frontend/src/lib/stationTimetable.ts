/**
 * A station card's timetable (the owner, 2026-12-19: "Add the timetables and next train for the commuter rail stops"):
 * the Timetable button under a commuter line's next trains (MARC, VRE: mode "rail") opens the rest of today's trains,
 * one row per line and last stop, in the API's order (each way, the next first): "🚆Penn to Union Station: 6:10, 6:45,
 * 7:20 am, 12:05 pm". Said once per run, am or pm; the mark aria-hidden, its words said instead.
 *
 * Loaded on the button's first press (railInteraction.ts, RoadInfoDialog.tsx), so the first load does not grow; asked
 * then too (GET /api/transit/station-times?all=1, core.transit.station_times' `departures`), never on the card's open.
 */
import type { StationTimes } from "./api.ts";
import type { LonLat } from "./geo.ts";
import type { RailVisibility } from "./railStations.ts";
import { place, shownLines, stationTimesUrl, type TimesRow } from "./stationTimes.ts";
import { lineMark } from "./transitMarks.ts";
import "./stationTimetable.css";

/** The opened list's name for a screen reader. */
export const TIMETABLE_LABEL = "Today's trains";
/** Said when no train is left today, or none could be read. */
export const NO_TRAINS = "No more trains today.";
export const NO_TIMETABLE = "No timetable to hand.";

/** "6:10 am", "6:45 am", "1:30 pm" as "6:10, 6:45 am, 1:30 pm": am or pm once, at each run's end. */
export function compactTimes(times: readonly string[]): string {
  const parts = times.map((time) => {
    const match = /^(.*\S)\s+(am|pm)$/i.exec(time);
    return match ? { clock: match[1], half: match[2] } : { clock: time, half: "" };
  });
  return parts.map((part, i) => (part.half && parts[i + 1]?.half === part.half ? part.clock : `${part.clock}${part.half ? ` ${part.half}` : ""}`)).join(", ");
}

/** The timetable's rows: each commuter line shown, by way and then by last stop, its trains left today. */
export function timetableRows(times: StationTimes | null, visibility: RailVisibility): TimesRow[] {
  if (!times) return [];
  const groups = new Map<string, { system: string; line: string; mode?: string; toward: string; times: string[] }>();
  for (const line of shownLines(times.lines, visibility)) {
    if (line.kind !== "next" || !Array.isArray(line.departures)) continue;
    for (const departure of line.departures) {
      const key = `${line.system}|${line.line}|${departure.toward}`;
      const group = groups.get(key) ?? { system: line.system, line: line.line, mode: line.mode, toward: departure.toward, times: [] };
      group.times.push(departure.time);
      groups.set(key, group);
    }
  }
  return [...groups].map(([key, group]) => {
    const mark = lineMark(group.system, group.line, group.mode);
    const toward = place(group.toward, group.system);
    const body = `to ${toward}: ${compactTimes(group.times)}`;
    // "🚆Penn" names its line in the mark; a mark that does not is followed by the line's name.
    const shown = /[A-Za-z0-9]/.test(mark.mark) ? `${mark.mark} ${body}` : `${mark.mark} ${mark.spoken} ${body}`;
    return { key, shown, spoken: `${mark.spoken} ${body}` };
  });
}

function looksLikeTimetable(body: unknown): body is StationTimes {
  return Boolean(body && typeof body === "object" && Array.isArray((body as { lines?: unknown }).lines));
}

/** The station's times with each commuter line's trains left today, or null where the server has none. */
export async function requestTimetable(point: LonLat, signal?: AbortSignal): Promise<StationTimes | null> {
  try {
    const response = await fetch(`${stationTimesUrl(point)}&all=1`, { headers: { Accept: "application/json" }, signal });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    return looksLikeTimetable(body) ? body : null;
  } catch {
    return null;
  }
}

/** The opened timetable in a map card: its rows (emoji hidden, words said), or a line saying there are none. */
export function fillTimetable(list: HTMLElement, rows: readonly TimesRow[] | null) {
  const items = (rows ?? []).map((row) => {
    const item = document.createElement("li");
    const shown = document.createElement("span");
    shown.setAttribute("aria-hidden", "true");
    shown.textContent = row.shown;
    const spoken = document.createElement("span");
    spoken.className = "visually-hidden";
    spoken.textContent = row.spoken;
    item.append(shown, spoken);
    return item;
  });
  if (items.length === 0) {
    const item = document.createElement("li");
    item.textContent = rows === null ? NO_TIMETABLE : NO_TRAINS;
    items.push(item);
  }
  list.replaceChildren(...items);
}

const opened = new WeakMap<HTMLButtonElement, HTMLUListElement>();

/**
 * The map card's Timetable button pressed (railInteraction.ts timetableButton): opens the list under it, asking for
 * the trains on the first press, or closes it. `refit` pans the card into view again once it has grown.
 */
export async function toggleTimetable(button: HTMLButtonElement, point: LonLat, visibility: RailVisibility, refit: () => void) {
  let list = opened.get(button);
  const open = button.getAttribute("aria-expanded") !== "true";
  button.setAttribute("aria-expanded", String(open));
  if (list) {
    list.hidden = !open;
    refit();
    return;
  }
  list = document.createElement("ul");
  list.className = "station-timetable";
  list.setAttribute("aria-label", TIMETABLE_LABEL);
  list.id = `station-timetable-${Math.random().toString(36).slice(2)}`;
  button.setAttribute("aria-controls", list.id);
  list.hidden = !open;
  opened.set(button, list);
  button.after(list);
  button.setAttribute("aria-busy", "true");
  const times = await requestTimetable(point);
  button.removeAttribute("aria-busy");
  fillTimetable(list, times ? timetableRows(times, visibility) : null);
  refit();
}
