/** The 311 log's websites (lib/report311Sites.ts) put to its entries: the checklist's groups and the report's words. Loaded
 * with the checklist and with a ride, not with App (the first-load budget); the log itself is lib/report311Log.ts. */
import { gpsWords } from "./report311.ts";
import { WHERE_NONE, WHERE_PENDING, entryPoint, isStale, kindLabel, whenWords, type LogEntry } from "./report311Log.ts";
import { JURISDICTIONS, STATE_SITES, type Jurisdiction, type WhereId } from "./report311Sites.ts";

/** The site's name for an entry's heading and its "Open" button, or null when none is known yet. */
export function jurisdictionOf(entry: LogEntry): Jurisdiction | null {
  return entry.where && entry.where !== "none" ? JURISDICTIONS[entry.where] : null;
}

/**
 * The report to paste into the site: what, where (the words, the area, the GPS position), the day, and the
 * note. "Pothole. Location: on Georgia Avenue Northwest, Washington, DC. GPS 38.95660, -77.02750. Seen Oct 20."
 */
export function entryText(entry: LogEntry): string {
  const area = jurisdictionOf(entry);
  const areaName = entry.where === "dc" ? "Washington, DC" : area && !STATE_SITES.has(entry.where ?? "") ? area.name : null;
  const where = [entry.place, areaName].filter(Boolean).join(", ");
  const note = entry.note.replace(/\s+/g, " ").trim();
  const seen = `Seen ${whenWords(entry.at)}.`;
  return `${kindLabel(entry.kind)}. Location: ${where ? `${where}. ` : ""}${gpsWords(entryPoint(entry))}. ${seen}${note ? ` ${/[.!?]$/.test(note) ? note : `${note}.`}` : ""}`;
}

/** The checklist's groups: the open entries by website (in the JURISDICTIONS order, then not looked up, then none), newest first in each. */
export interface LogGroup {
  where: WhereId | null;
  heading: string;
  site: Jurisdiction | null;
  entries: LogEntry[];
}

export function openGroups(entries: LogEntry[], now = new Date()): LogGroup[] {
  const order: (WhereId | null)[] = [...(Object.keys(JURISDICTIONS) as WhereId[]), null, "none"];
  const groups: LogGroup[] = [];
  for (const where of order) {
    const these = entries.filter((e) => e.reported === null && !isStale(e, now) && e.where === where).sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
    if (these.length === 0) continue;
    const site = where && where !== "none" ? JURISDICTIONS[where] : null;
    groups.push({ where, heading: site ? site.name : where === null ? WHERE_PENDING : WHERE_NONE, site, entries: these });
  }
  return groups;
}
