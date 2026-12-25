/** The boarding's next trains live, for the ride's boarding card and the lock screen's: with Ride mode's code, not the first load's. */
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";

/** A Metro station's live trains (core.transit_live.station): each line and way's next minutes, and where it ends. */
export interface LiveTrain {
  line: string;
  toward: string;
  /** WMATA's place for the train's last station; null where WMATA gave no code. */
  end?: LonLat | null;
  /** The platform track it leaves from ("B01:1", core.transit_live.station): one way per track. Absent from an older API. */
  track?: string | null;
  minutes: number[];
}

/** A live reading this old says nothing (core.transit_live.LIVE_FRESH_S). */
export const LIVE_FRESH_MS = 180_000;
/** Each Metro line's ends, as nameKey gives them (a WMATA sign starts with one: "viennafairfaxgmu"). */
const METRO_ENDS: Record<string, string[]> = {
  red: ["shadygrove", "glenmont"],
  orange: ["vienna", "newcarrollton"],
  silver: ["ashburn", "largo"],
  blue: ["franconia", "largo"],
  yellow: ["huntington", "mtvernon"],
  green: ["branchav", "greenbelt"],
};
/** A train's end station this much nearer the boarding than the rider's stop still counts as going there. */
const SHORT_TURN_SLACK_M = 400;

function colour(line: string): string {
  return line.toLowerCase().replace(/ line$/, "").trim();
}

/** A station's name to compare: "Vienna/Fairfax-GMU", "vienna fairfax gmu" alike, and Largo and Mount Vernon Square by any of their names. */
function nameKey(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9]/g, "").replace(/^(?:downtown)?largo.*/, "largo").replace(/^(?:mt|mount)vernon.*/, "mtvernon");
}

/** Whether a train ending at `end` takes the rider from `board` to `alight`: it heads that way and goes at least that far. */
function goesTo(end: LonLat, board: LonLat, alight: LonLat): boolean {
  return haversineM(end, alight) < haversineM(end, board) && haversineM(board, end) >= haversineM(board, alight) - SHORT_TURN_SLACK_M;
}

/**
 * The boarding's live next trains, soonest first (Stephen, 2026-11-03: "Show the next train though", "If the next
 * train is orange show that one. If the one after is silver show that", "Skip the ones that don't go to the right
 * place"): only trains of the ride's lines that take the rider to the stop to get off, never one the other way, one
 * that turns back short of it, nor a line that does not make the ride. Where WMATA gave the train's end station, its
 * place decides; else its name must be one of that line's ends, or the stop to get off. Minutes count down from the
 * reading's time (`asOf`); a reading over LIVE_FRESH_MS old says nothing.
 */
export function liveForBoarding(
  live: readonly LiveTrain[],
  groups: readonly { lines: string[]; toward: string | null }[],
  stops: readonly { name: string; point?: LonLat | null }[],
  clock: { asOf?: string | null; nowMs?: number } = {},
): { line: string; toward: string; minutes: number }[] {
  if (stops.length === 0) return [];
  const board = stops[0].point ?? null;
  const last = stops[stops.length - 1];
  const off = nameKey(last.name);
  const asOf = clock.asOf ? Date.parse(clock.asOf) : NaN;
  const gone = Number.isFinite(asOf) && clock.nowMs != null ? Math.max(0, clock.nowMs - asOf) : 0;
  if (gone > LIVE_FRESH_MS) return [];
  const ends = new Map<string, Set<string>>();
  for (const group of groups) {
    for (const line of group.lines) {
      const set = ends.get(colour(line)) ?? new Set<string>();
      if (group.toward) set.add(nameKey(group.toward));
      ends.set(colour(line), set);
    }
  }
  // A train of the ride's lines signed to one of the ride's own ends (or the stop to get off) goes the ride's way.
  const named = (train: LiveTrain): boolean => {
    const lineEnds = ends.get(colour(train.line));
    const end = nameKey(train.toward);
    return !!lineEnds && (lineEnds.has(end) || end === off);
  };
  // Where the ride heads for one of its line's ends, a train signed to the line's other end goes the other way.
  const other = (train: LiveTrain): boolean => {
    const lineEnds = [...(ends.get(colour(train.line)) ?? [])];
    const terms = METRO_ENDS[colour(train.line)] ?? [];
    const mine = terms.filter((e) => lineEnds.some((m) => m.startsWith(e)));
    if (mine.length === 0 || named(train)) return false;
    const end = nameKey(train.toward);
    return terms.some((e) => end.startsWith(e) && !mine.includes(e));
  };
  // The tracks each way leaves from (the owner: at Gallery Place a Red Line train to Glenmont showed as
  // "After that" for a trip toward Tenleytown; on a U-shaped line where a train ends cannot tell its way, its track can).
  const ours = new Set(live.filter((train) => train.track && named(train)).map((train) => train.track as string));
  const theirs = new Set(live.filter((train) => train.track && other(train)).map((train) => train.track as string));
  const takes = (train: LiveTrain): boolean => {
    // Signed to the line's other end: not the ride's way, even on its track (both ways share one while single tracking).
    if (!ends.has(colour(train.line)) || other(train)) return false;
    if (train.track && (ours.size > 0 || theirs.size > 0)) {
      if (ours.size > 0 ? !ours.has(train.track) : theirs.has(train.track)) return false;
      if (named(train)) return true;
      // The ride's way, with a known end: all but one that turns back short of the stop to get off.
      if (!train.end) return false;
      return !board || !last.point || haversineM(board, train.end) >= haversineM(board, last.point) - SHORT_TURN_SLACK_M;
    }
    if (train.end && board && last.point) return goesTo(train.end, board, last.point);
    return named(train);
  };
  return live
    .filter(takes)
    .flatMap((train) => train.minutes.map((minutes) => ({ line: train.line, toward: train.toward, minutes: Math.round(minutes - gone / 60_000) })))
    .filter((train) => train.minutes >= 0)
    .sort((a, b) => a.minutes - b.minutes);
}

/** A live train's minutes on the card: "3 min", "Arriving". */
export function liveNextText(minutes: number): string {
  return minutes <= 0 ? t("Arriving") : t("{min} min", { min: String(minutes) });
}
