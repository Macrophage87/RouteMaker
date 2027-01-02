/**
 * A station card's timetable (the owner, 2026-12-19: "Add the timetables and next train for the commuter rail stops"):
 * the Timetable button under a commuter line's next trains (MARC, VRE: mode "rail") or a dock's next ferries opens the rest of today's trains,
 * one row per line and way, in order, named by the way's usual last stop: "🚆Penn to Union Station: 6:10, 6:45, 7:20 am
 * (Martin Airport), 12:05 pm". Said once per run, am or pm; the mark aria-hidden, its words said instead.
 *
 * Loaded on the button's first press (railInteraction.ts, RoadInfoDialog.tsx), so the first load does not grow; asked
 * then too (GET /api/transit/station-times?all=1, core.transit.station_times' `departures`), never on the card's open.
 */
import type { StationTimes } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { tEs } from "./i18n.ts";
import type { RailVisibility, Station } from "./railStations.ts";
import { markWords, place, shownLines, stationTimesUrl, type TimesRow } from "./stationTimes.ts";
import { zoneNamed } from "./zones.ts";
import { lineMark } from "./transitMarks.ts";
import "./stationTimetable.css";

/** Whether the times are a ferry dock's. */
export function ferriesOnly(times: StationTimes | null): boolean {
  return Boolean(times?.lines.length && times.lines.every((line) => line.mode === "ferry"));
}
/** The opened list's name for a screen reader. */
export const timetableLabel = (ferries: boolean) => (ferries ? tEs("Today's ferries") : tEs("Today's trains"));
/** Said when no train or ferry is left today. */
export const noneLeft = (ferries: boolean) => (ferries ? tEs("No more ferries today.") : tEs("No more trains today."));
export const NO_TIMETABLE = tEs("No timetable.");

/** "6:10 am", "6:45 am", "1:30 pm" as "6:10, 6:45 am, 1:30 pm": am or pm once, at each run's end. */
export function compactTimes(times: readonly string[]): string {
  const parts = times.map((time) => {
    const match = /^(.*\S)\s+(am|pm)$/i.exec(time);
    return match ? { clock: match[1], half: match[2] } : { clock: time, half: "" };
  });
  return parts.map((part, i) => (part.half && parts[i + 1]?.half === part.half ? part.clock : `${part.clock}${part.half ? ` ${part.half}` : ""}`)).join(", ");
}

/**
 * The timetable's rows: one per commuter line shown and way, its trains left today in order, named by the way's usual
 * last stop; a train that ends elsewhere says where: "6:05 pm (Perryville)".
 */
export function timetableRows(times: StationTimes | null, visibility: RailVisibility): TimesRow[] {
  if (!times) return [];
  const rows: TimesRow[] = [];
  for (const [index, line] of shownLines(times.lines, visibility).entries()) {
    if (line.kind !== "next" || !Array.isArray(line.departures) || line.departures.length === 0) continue;
    const counts = new Map<string, number>();
    for (const { toward } of line.departures) counts.set(toward, (counts.get(toward) ?? 0) + 1);
    const usual = [...counts].reduce((best, next) => (next[1] > best[1] ? next : best))[0];
    // am or pm once a run; a train to elsewhere ends its run, its stop said after it.
    const parts: string[] = [];
    let run: string[] = [];
    for (const departure of line.departures) {
      run.push(departure.time);
      if (departure.toward === usual) continue;
      parts.push(`${compactTimes(run)} (${place(departure.toward, line.system)})`);
      run = [];
    }
    if (run.length) parts.push(compactTimes(run));
    const mark = lineMark(line.system, line.line, line.mode, markWords());
    const body = `${tEs("to {place}", { place: place(usual, line.system) })}: ${parts.join(", ")}${zoneNamed(line.at)}`;
    // "🚆Penn" names its line in the mark; a mark that does not is followed by the line's name.
    const shown = /[A-Za-z0-9]/.test(mark.mark) ? `${mark.mark} ${body}` : `${mark.mark} ${mark.spoken} ${body}`;
    rows.push({ key: `${line.system}|${line.line}|${index}`, shown, spoken: `${mark.spoken} ${body}` });
  }
  return rows;
}

function looksLikeTimetable(body: unknown): body is StationTimes {
  return Boolean(body && typeof body === "object" && Array.isArray((body as { lines?: unknown }).lines));
}

/** The station's times with each commuter line's trains left today (a dock's ferries with `ferry`), or null where the server has none. */
export async function requestTimetable(point: LonLat, ferry = false, signal?: AbortSignal): Promise<StationTimes | null> {
  try {
    const response = await fetch(`${stationTimesUrl(point, false, ferry)}&all=1`, { headers: { Accept: "application/json" }, signal });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    return looksLikeTimetable(body) ? body : null;
  } catch {
    return null;
  }
}

/** The opened timetable in a map card: its rows (emoji hidden, words said), or a line saying there are none. */
export function fillTimetable(list: HTMLElement, rows: readonly TimesRow[] | null, ferries = false) {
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
    item.textContent = rows === null ? NO_TIMETABLE : noneLeft(ferries);
    items.push(item);
  }
  list.replaceChildren(...items);
}

const opened = new WeakMap<HTMLButtonElement, HTMLUListElement>();

/**
 * The map card's Timetable button pressed (railInteraction.ts timetableButton): opens the list under it, asking for
 * the trains on the first press, or closes it. `refit` pans the card into view again once it has grown.
 */
export async function toggleTimetable(button: HTMLButtonElement, station: Pick<Station, "point" | "ferry">, visibility: RailVisibility, refit: () => void) {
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
  list.setAttribute("aria-label", timetableLabel(station.ferry === true));
  // It scrolls: a keyboard reaches it.
  list.tabIndex = 0;
  list.id = `station-timetable-${Math.random().toString(36).slice(2)}`;
  button.setAttribute("aria-controls", list.id);
  list.hidden = !open;
  opened.set(button, list);
  button.after(list);
  list.setAttribute("aria-busy", "true");
  const times = await requestTimetable(station.point, station.ferry);
  list.removeAttribute("aria-busy");
  const ferries = ferriesOnly(times);
  list.setAttribute("aria-label", timetableLabel(ferries));
  fillTimetable(list, times ? timetableRows(times, visibility) : null, ferries);
  refit();
}
