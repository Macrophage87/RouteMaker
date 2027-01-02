/**
 * Stop by stop on transit (Stephen, 2026-11-02: "stop by stop directions for transit"). Once the ride to a boarding
 * ends, the ride screen follows the train or bus: the stops left, the next one, and "Next stop: Union Station. Get off
 * there." once the train has left the stop before the rider's, then "Get off here". A bus says to press the stop button.
 *
 * Where the rider is comes from the phone's location, rough fixes too: underground the phone often finds itself by
 * Wi-Fi (Stephen, 2026-11-02: "I often see the location, I believe through wifi"), a few hundred feet out, and Metro
 * stations are half a mile and more apart, so a fix up to ROUGH_FIX_M counts here (turn-by-turn wants POOR_FIX_M).
 * With no fix for STALE_MS, the timetable says where the train should be: the step's scheduled seconds between stops,
 * from when the rider boarded (or, never seen boarding, from the planned wait after reaching the stop). The stops
 * only ever move on, never back, but where the timetable alone had moved them and the fixes then show a later train.
 */
import type { TimeSource, TransitStep, TransitStop } from "./api.ts";
import { formatDuration } from "./format.ts";
import { formatDurationSpoken } from "./spokenFigures.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { METRO_LINES, PENN_COLOUR } from "./railStations.ts";
import { boardZone, clockOf, stillAhead, wallClockAt, wallClockOf } from "./departure.ts";
import { zoneAt, type Zone } from "./zones.ts";
import { TRANSIT_COLOUR } from "./transit.ts";

/** The roughest fix that places the rider among the stops: a Wi-Fi fix underground. */
export const ROUGH_FIX_M = 500;
/** No usable fix for this long: the timetable places the train. */
export const STALE_MS = 90_000;
/** Farther than this (or the fix's own accuracy) from the boarding stop and on the line: on board. */
export const BOARDED_M = 400;
/** A stop is reached within this of it along the line (or half the fix's accuracy, if more). */
export const AT_STOP_M = 150;
/** Farther than this (or twice the fix's accuracy) from the line: the fix is not on this ride. */
export const OFF_LINE_M = 600;
/**
 * By the timetable, a stop is left this long after its scheduled time (the doors open and close). Our default, unmeasured.
 * "Next stop" waits for the stop before the rider's to be left (Stephen, 2026-11-14: "It also says next stop early ... one
 * stop early"): said on the way into that stop, it sounded like the stop coming up, and a bus's stop button pressed then
 * stops the bus there.
 */
export const DWELL_S = 20;
/** A bus's stop is left once a fix is this far past it: farther than its length or a fix may be out by. A train is longer: AT_STOP_M. Our default, unmeasured. */
export const LEFT_BUS_M = 40;

/** A transit step to follow: its stops (boarding first, the stop to get off last), its line and way. */
export interface OnBoardLeg {
  stops: TransitStop[];
  /** "Red Line", "bus B10": as the card's badge. */
  line: string;
  /** The trains that make the ride, any of them: each line and where it is signed to (one, the planned way, from an older API). */
  trains?: { line: string; toward: string | null }[];
  /** The step's own departure ("7:42 am"), where the plan names one: shown when the plan's countdown is another step's. */
  departs?: string | null;
  /** A bus taking the bike: it goes on the front rack. */
  rack?: boolean;
  toward: string | null;
  bus: boolean;
  /** The step's system, by name ("Metro", "Metrobus"): whose live arrivals at the stop are this leg's (lib/stationTimes.ts). */
  system?: string | null;
  /** A commuter train (MARC, VRE): only some take a bike, so the plan's own departure is shown, never the next one live. */
  commuter?: boolean;
  /** A ferry: its docks are no stations with exits to name. */
  ferry?: boolean;
  /** From reaching the stop to the planned departure (seconds): the way into the station (`onwardOf`) and the wait, for the timetable's guess at when the rider boarded. */
  waitS: number;
  /** The way into the station (seconds), already in `waitS`: on the platform, the line and its way are said again (onBoardStep). */
  enterS?: number;
  /** Where the step's own departure is from: "live" or the timetable. */
  source?: TimeSource | null;
  /** A frequent service's minutes between departures; null for a timed one (its departure says when). */
  everyMin?: number | null;
  /** The line's track from the stop boarded to the one to get off (the feed's shapes.txt), where the API sent one; else none. */
  track?: LonLat[] | null;
  /** The plan's seconds from the stop to get off to the trip's end (the walks, waits and rides after it); null: not known. */
  afterS?: number | null;
  /** The train to change to at the stop to get off ("Red Line", lib/onward.ts); absent where no other follows there. */
  change?: string;
}

/** A live train of the ride at a stop of it, and when it is due there, by the phone's clock. */
export interface TrainDue {
  line: string;
  at: number;
}

export interface OnBoardState {
  /** When following began (the rider reached the boarding stop, or the walk to it ended). */
  since: number;
  /**
   * When the train left the boarding stop: counted back by the timetable from the stop where the rider was first seen
   * on board (boarding is often first seen a stop or two on), or the timetable's guess; null while waiting. The stops'
   * `after_s` count from it.
   */
  boardedAt: number | null;
  /** The last stop reached, by its place in `stops` (0: the boarding stop). */
  at: number;
  /** The last stop left behind (the train is past it, on the way to the next), by its place; absent or -1: none yet. */
  left?: number;
  /** When `at` last moved on: a stop reached DWELL_S ago is taken as left, as no fix may come between stops underground. */
  atSince?: number | null;
  /** On board at the stop before the rider's or later: the watch is at high accuracy again (`lowPowerOnBoard`). */
  warm?: boolean;
  /** The last usable fix's time. */
  fixAt: number | null;
  /** When a fix last put the rider off this ride altogether (`offLeg`): the timetable moves nothing on meanwhile. */
  awayAt?: number | null;
  /** When the ride was resumed: the timetable waits STALE_MS from then for a fix, as none came while the page was gone. */
  resumedAt?: number;
  saidNext: boolean;
  saidOff: boolean;
  /** The line, its way and the stop to get off, said on the platform. */
  saidWay?: boolean;
  /** The stop to get off at is reached: the leg is done. */
  done: boolean;
  /** The last rough fix's place, which the next must agree with (byFix's `sure`). */
  pending?: { at: number; left?: number; boarded: boolean; alongM?: number; fixAt?: number } | null;
  /** The furthest place along the line a fix has shown, and that fix's time: where the next fix is looked for from (byFix). */
  seen?: { alongM: number; at: number } | null;
  /** Where the fixes had the rider when the timetable took over; null or absent: the stops are the fixes' own. */
  guessed?: { at: number; left: number; boarded: boolean } | null;
  /** The live trains at the boarding stop as last read, those since gone too (lib/liveRide.ts). */
  trains?: TrainDue[];
  /** The line of the live train the rider is taken to be on: `boardedAt` is by it, not by the timetable. */
  live?: string;
  /** Or on the train after it: when that one left the boarding stop. Till a fix says which. */
  later?: number;
  /** The latest they can have come to this stop, `since` the soonest: off a train that was one of two (`later`). */
  by?: number;
  /** `since` is only the timetable's word (the train before this one, with no fix): no live train is picked by it. */
  unsure?: boolean;
  /** The last fix placed found the train behind the timetable: with the next one saying so too, the timetable is put back. */
  late?: boolean;
}

/**
 * Whether the ride's watch may be low power (lib/rideWatch.ts ON_BOARD_WATCH_OPTIONS): on a train or bus, until the
 * stop before the rider's is reached (`warm`) or "Next stop" is said. From then the GPS is at high accuracy: fixes come
 * often enough to tell that stop left (bus stops a block apart leave a short gap for "Next stop" before the rider's own),
 * and it is warm for the walk or ride after, whose first turns come soon after getting off (2026-11-05 review).
 */
export function lowPowerOnBoard(onTransit: boolean, board: Pick<OnBoardState, "saidNext" | "done" | "warm"> | null | undefined): boolean {
  return onTransit && !board?.saidNext && !board?.done && !board?.warm;
}

/** A transit step as one to follow; null without at least two stops (an older API). `afterS`: the plan's seconds after it to the trip's end. */
export function onBoardLeg(step: TransitStep, afterS: number | null = null): OnBoardLeg | null {
  // A feed's stop with no name of its own.
  const stops = (step.stops ?? []).map((stop, i, all) => (stop.name.trim() ? stop : { ...stop, name: i === all.length - 1 ? t("your stop") : t("Bus stop") }));
  if (stops.length < 2) return null;
  const line = step.lines.length > 0 ? step.lines.join(" / ") : (step.system ?? "");
  const trains = step.towards?.length
    ? step.towards.map((w) => ({ line: w.line, toward: w.toward }))
    : [{ line, toward: step.toward ?? null }];
  return { stops, line, trains, departs: step.departs ?? null, source: step.source, rack: step.mode === "bus" && step.with_bike, toward: step.toward ?? null, bus: step.mode === "bus", ferry: step.mode === "ferry", system: step.system ?? null, commuter: step.mode === "rail", waitS: step.wait_s, everyMin: step.every_min ?? null, afterS, track: (step.coordinates?.length ?? 0) > stops.length ? step.coordinates : null };
}

/** The card's lines: the stops still ahead, the next one marked; and how many are left. */
export function onBoardRows(leg: OnBoardLeg, state: OnBoardState): { name: string; passed: boolean; next: boolean; off: boolean }[] {
  const last = leg.stops.length - 1;
  const boarded = state.boardedAt !== null;
  return leg.stops.map((stop, i) => ({
    name: stop.name,
    passed: boarded ? i <= state.at && i < last : false,
    next: boarded && i === state.at + 1,
    off: i === last,
  }));
}

/** The on-board card's stops ahead before the stop to get off; the rest are one "…" row (the UI review, 2026-11-05: 320 px). */
export const CARD_STOPS_AHEAD = 3;

/**
 * The on-board card's rows, each with its stop's place in the leg: the next CARD_STOPS_AHEAD stops ahead, then the stop
 * to get off; `hidden` is how many stops between them the card leaves out (shown as one "…" row).
 */
export function onBoardCardRows(leg: OnBoardLeg, state: OnBoardState, ahead: number = CARD_STOPS_AHEAD): { rows: (ReturnType<typeof onBoardRows>[number] & { index: number })[]; hidden: number } {
  const all = onBoardRows(leg, state).map((row, index) => ({ ...row, index }));
  const last = all.length - 1;
  const between = all.filter((row) => row.index > state.at && row.index < last);
  const shown = between.slice(0, ahead);
  return { rows: [...shown, all[last]], hidden: between.length - shown.length };
}

/** "3 more stops" for the card's "…" row, said to a screen reader. */
export function moreStopsText(count: number): string {
  return count === 1 ? t("1 more stop") : t("{count} more stops", { count });
}

/** "3 stops left" from where the rider is (from the boarding stop while waiting). */
export function stopsLeftText(leg: OnBoardLeg, state: Pick<OnBoardState, "at">): string {
  const left = leg.stops.length - 1 - state.at;
  return left === 1 ? t("1 stop left") : t("{count} stops left", { count: left });
}

/**
 * The seconds to the stop to get off, on board (Stephen, 2026-11-04: "When on transit, put the approximate time left
 * to arrival"): the timetable's run from the last stop reached, less the time the train has been going since by the
 * clock, but never past the next stop, which is not reached yet (a late train holds there, an early one is taken
 * from the stop the fix says). Null while waiting to board.
 */
export function onBoardSecondsLeft(leg: Pick<OnBoardLeg, "stops">, state: Pick<OnBoardState, "at" | "boardedAt">, nowMs: number): number | null {
  return onBoardSecondsTo(leg, state, nowMs, leg.stops.length - 1);
}

/**
 * The seconds to the stop at `index` (Stephen, 2026-11-04: "see if you can find the etas for each intermediate
 * station"), worked out as onBoardSecondsLeft's; 0 for one passed, null while waiting.
 */
export function onBoardSecondsTo(leg: Pick<OnBoardLeg, "stops">, state: Pick<OnBoardState, "at" | "boardedAt">, nowMs: number, index: number): number | null {
  if (state.boardedAt === null) return null;
  const last = leg.stops.length - 1;
  const at = Math.min(Math.max(0, state.at), last);
  const reached = leg.stops[at].after_s;
  const next = leg.stops[Math.min(at + 1, last)].after_s;
  const ridden = Math.min(Math.max((nowMs - state.boardedAt) / 1000, reached), next);
  return Math.max(0, leg.stops[Math.min(Math.max(0, index), last)].after_s - ridden);
}

/**
 * Where am I? on transit (Stephen, 2026-11-04: it said "You have arrived at the end of the route" on the train): the
 * line and its way, the stop to get off and, on board, the stops and time left. `shown` as short lines, `spoken` whole.
 */
export function onBoardWhere(leg: OnBoardLeg, state: Pick<OnBoardState, "at" | "boardedAt">, nowMs: number, clock: (nowMs: number, seconds: number, locale?: string, zone?: Zone) => string): { shown: string[]; spoken: string } {
  const off = leg.stops[leg.stops.length - 1].name;
  const way = leg.toward && leg.toward !== off ? t("{line} toward {place}", { line: leg.line, place: leg.toward }) : leg.line;
  const getOff = t("Get off at {name}", { name: off });
  // Spoken as whole sentences, each in the language's own words and full stop, so a phone with no voice for it can
  // read them back in English (lib/i18n.ts englishOf); the time in words ("12 minutes"), not the screen's "12 min".
  const heading =
    leg.toward && leg.toward !== off
      ? `${t("{line} toward {place}.", { line: leg.line, place: leg.toward })} ${t("Get off at {name}.", { name: off })}`
      : t("{line}, get off at {name}.", { line: leg.line, name: off });
  const left = onBoardSecondsLeft(leg, state, nowMs);
  if (left === null) return { shown: [way, getOff], spoken: heading };
  const stops = stopsLeftText(leg, state);
  const arrives = clock(nowMs, left, undefined, zoneAt(leg.stops[leg.stops.length - 1].point));
  const time = `${formatDuration(left)} · ${arrives}`;
  const said = t("{stops}, about {time}, arriving about {clock}.", { stops, time: formatDurationSpoken(left), clock: arrives });
  return { shown: [`${getOff}`, `${stops} · ${time}`], spoken: `${heading} ${said}` };
}

/** The line's colour on the map: its badge's (a Metro line's, the Penn Line's), else null for the map's transit colour. */
export function lineColour(lines: readonly string[]): string | null {
  for (const line of lines) {
    const badge = lineBadge(line);
    if (badge) return badge.background;
  }
  return null;
}

/** The train or bus's way on the ride's map: the stops still ahead joined in order, the one to get off marked. */
export interface OnBoardPath {
  coordinates: LonLat[];
  /** The line's colour (lineColour); null: the map's transit colour. */
  colour: string | null;
  stops: { point: LonLat; name: string; off: boolean }[];
  /** A bus's stops are not on the base map: the stop to get off is named on the line. */
  bus: boolean;
}

/** The track from its point nearest `from` (the stop reached) on; null without a track. */
function trackFrom(track: readonly LonLat[] | null, from: LonLat): LonLat[] | null {
  if (!track || track.length < 2) return null;
  let best = 0;
  let bestM = Infinity;
  track.forEach((point, i) => {
    const m = haversineM(point, from);
    if (m < bestM) {
      bestM = m;
      best = i;
    }
  });
  const rest = track.slice(Math.min(best, track.length - 2));
  return rest.length >= 2 ? rest : null;
}

/**
 * The path drawn while waiting for the train or bus and on it (Stephen, 2026-11-04: "if you can show the path too"):
 * from the last stop reached (the boarding stop while waiting) to the stop to get off, through every stop between, so
 * a Metro line goes station to station: along the line's track where the timetable has it (Stephen, 2026-11-04: "Can't
 * you find the shape files for the routes?"), else straight from stop to stop.
 */
export function onBoardPath(leg: Pick<OnBoardLeg, "stops" | "line" | "trains" | "bus" | "track">, at: number): OnBoardPath | null {
  const last = leg.stops.length - 1;
  const from = Math.min(Math.max(0, at), Math.max(0, last - 1));
  const ahead = leg.stops.slice(from);
  if (ahead.length < 2) return null;
  return {
    coordinates: trackFrom(leg.track ?? null, ahead[0].point) ?? ahead.map((stop) => stop.point),
    colour: lineColour([...(leg.trains ?? []).map((train) => train.line), leg.line]),
    stops: ahead.map((stop, i) => ({ point: stop.point, name: stop.name, off: i === ahead.length - 1 })),
    bus: leg.bus,
  };
}

/** The train or bus's path as the map's features: its line, then a point at each stop ahead. */
export function onBoardFeatures(path: OnBoardPath | null): { type: "FeatureCollection"; features: unknown[] } {
  if (!path) return { type: "FeatureCollection", features: [] };
  const colour = path.colour ?? TRANSIT_COLOUR;
  return {
    type: "FeatureCollection",
    features: [
      { type: "Feature", properties: { colour }, geometry: { type: "LineString", coordinates: path.coordinates } },
      ...path.stops.map((stop) => ({ type: "Feature", properties: { colour, off: stop.off, bus: path.bus, name: stop.name }, geometry: { type: "Point", coordinates: stop.point } })),
    ],
  };
}

/** What a step's own time is read from; its stops, for the clock where it boards. */
type Timed = Pick<OnBoardLeg, "everyMin" | "departs"> & Partial<Pick<OnBoardLeg, "stops">>;

/**
 * The boarding card's "Next train" (Stephen, 2026-11-03: "Line, final destination, actual destination, next train"): a
 * timed departure as the minutes to it ("7 min"; Stephen, 2026-11-03: "7 min works fine too instead of being verbose"),
 * its time when an hour or more off, "Now" once due; a frequent service as how
 * often it runs ("every 5 min"); null where the plan says neither.
 */
export function nextDepartureText(leg: Timed, departure: { departs: string; departs_at: string } | null, nowMs: number): string | null {
  if (departure) return timeAndMinutes(departure.departs, departure.departs_at, nowMs);
  if (leg.everyMin) return t("every {min} min", { min: String(leg.everyMin) });
  // The plan's countdown is another step's: the step's own time, counted down the same way.
  if (!leg.departs) return null;
  const at = stepDepartsAt(leg, nowMs);
  return at === null ? leg.departs : minutesOrTime(at, wallClockOf(leg.departs, undefined, boardZone(leg)), nowMs);
}

/** Said and shown with the stop to get off a bus whose front rack has the rider's bike. */
export const takeBikeOffRack = (): string => t("Take your bike off the rack.");

/** A step's own time, which carries no date: hours past, it is the next day's (our default, unmeasured). */
function stepDepartsAt(leg: Timed, nowMs: number): number | null {
  const at = wallClockAt(leg.departs!, nowMs, boardZone(leg));
  return at !== null && nowMs - at > 6 * 3_600_000 ? at + 24 * 3_600_000 : at;
}

/** The time of the planned departure that may have left by now (it is never shown as the next one); null while it is ahead. */
export function leftText(leg: Timed, departure: { departs: string; departs_at: string } | null, nowMs: number): string | null {
  const at = departure ? Date.parse(departure.departs_at) : leg.departs && !leg.everyMin ? stepDepartsAt(leg, nowMs) : null;
  if (at === null || !Number.isFinite(at) || stillAhead(at, nowMs)) return null;
  return departure ? clockOf(departure.departs_at) : wallClockOf(leg.departs!, undefined, boardZone(leg));
}

/** The one after it, in case the rider can't make it (Stephen, 2026-11-03: "put the train after too"); null with none. */
export function laterDepartureText(departure: { next?: string | null; next_at?: string | null } | null, nowMs: number): string | null {
  if (!departure?.next) return null;
  return departure.next_at ? timeAndMinutes(departure.next, departure.next_at, nowMs) : wallClockOf(departure.next);
}

/** The minutes to a departure, or its time on the phone's clock (lib/departure.ts clockOf), never the API's English "8:15 am". */
function timeAndMinutes(words: string, iso: string, nowMs: number): string | null {
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return wallClockOf(words);
  return minutesOrTime(at, clockOf(iso), nowMs);
}

function minutesOrTime(at: number, time: string, nowMs: number): string | null {
  const min = Math.ceil((at - nowMs) / 60_000);
  // Due: "Now" for two minutes; then it may have left (`leftText`), so it is no next one.
  if (min <= 0) return stillAhead(at, nowMs) ? t("Now") : null;
  return min < 60 ? t("{min} min", { min: String(min) }) : time;
}


/** A line's colour for its badge (WMATA's, the Penn Line's gold), and the text colour that reads on it; null for others. */
export function lineBadge(line: string): { background: string; color: string } | null {
  const name = line.toLowerCase();
  if (/\bpenn line$/.test(name)) return { background: PENN_COLOUR, color: "#ffffff" };
  for (const style of Object.values(METRO_LINES)) {
    if (name === `${style.label.toLowerCase()} line`) {
      // White reads at 4.5:1 only on Red (6.3:1); every other line's colour takes dark text (5.7:1 and up).
      return { background: style.color, color: style.key === "red" ? "#ffffff" : "#111827" };
    }
  }
  return null;
}

/**
 * The trains grouped by where they are signed to, in first-seen order, each with its lines in order: Orange and Silver
 * to New Carrollton, Blue and Silver to Downtown Largo. A train signed to the stop the rider gets off at shows no end.
 */
export function boardingGroups(trains: readonly { line: string; toward: string | null }[], off: string): { lines: string[]; toward: string | null }[] {
  const groups: { lines: string[]; toward: string | null }[] = [];
  for (const { line, toward } of trains) {
    const end = toward && toward !== off ? toward : null;
    const group = groups.find((g) => g.toward === end);
    if (!group) groups.push({ lines: [line], toward: end });
    else if (!group.lines.includes(line)) group.lines.push(line);
  }
  return groups;
}
