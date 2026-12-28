/**
 * An infrequent departure on a transit plan (the owner, 2026-10-12: "For stations with infrequent
 * departure such as the MARC, when doing GO, make it clear when the next departure would be and if
 * cutting it close, put a timer"; and "Have it on the route").
 *
 * The API says which departure the trip takes (`transit.departure`, core.transit.departure): when it
 * leaves and from where, when the rider gets there as planned, the time to spare and the one after.
 * Here it becomes words, a countdown and the map's label, as plain functions of the time now so they
 * can be tested without a browser or a clock.
 *
 * The spare time counts down from the plan's moment: a rider who has not set off yet spends it
 * waiting. Under `CLOSE_S` to spare is "cutting it close": the countdown shows. Nothing here is a
 * live region; a screen reader hears the milestones only (`MILESTONES_S`), and a miss.
 */
import type { TimeSource, TransitDeparture } from "./api.ts";
import { clockLocale, t } from "./i18n.ts";

/** The region's own clock: a departure is at the station's time, whatever the phone's zone (lib/arrival.ts arrivalClock too). */
export const ZONE = "America/New_York";

/**
 * The word after every transit time, so a rider knows a timetable from a live time (the owner,
 * 2026-10-12: "Make it clear whether it's a schedule or live."): "7:42 AM scheduled". Everything is
 * scheduled until live times arrive (v0.7), when the API says "live". In the language in force; the
 * API's own word is never shown.
 */
export function sourceWord(departure: { source?: TimeSource | null }): string {
  return departure.source === "live" ? t("live") : t("scheduled");
}

/** The places every sentence about a departure fills: its system, its clock and whether that is the timetable's. */
function departs(departure: Pick<TransitDeparture, "system" | "departs_at" | "source">): { system: string; time: string; source: string } {
  return { system: departure.system, time: clockOf(departure.departs_at), source: sourceWord(departure) };
}

/** Less than this to spare is cutting it close: the countdown shows (core.transit.CLOSE_S). */
export const CLOSE_S = 300;
/**
 * On the ride screen, a departure this far past may have left without the rider: as long as the boarding card says "Now"
 * (lib/onBoard.ts timeAndMinutes), and time for a rider on board to be seen moving. Our default, unmeasured.
 */
export const LEFT_AFTER_S = 120;
/** Whether a departure can still be the next one: its time is not yet LEFT_AFTER_S past. */
export function stillAhead(atMs: number, nowMs: number): boolean {
  return nowMs - atMs < LEFT_AFTER_S * 1000;
}
/** Said once each, as the departure comes nearer: 10, 5 and 2 minutes. */
export const MILESTONES_S = [600, 300, 120] as const;

export interface Countdown {
  /** Seconds until the departure. */
  toDepartS: number;
  /** Seconds to spare at the stop, as planned less the time since the plan's moment. */
  spareS: number;
  close: boolean;
  missed: boolean;
}

// When each departure's answer reached this phone, by the phone's own clock (review TB-6).
const arrivedAt = new WeakMap<object, number>();
/** A phone clock this far off the server's, and no more, is a wrong one: less is the answer's own way here. Our defaults, unmeasured. */
const WRONG_CLOCK_MS = [90_000, 3_600_000] as const;
let clockOffMs = 0;

/**
 * Mark when the plan holding `departure` was made by the phone's clock (requestRoute), so its countdown runs from then:
 * between when it was asked for and when it came, which may be long after (a slow plan, or the page asleep meanwhile). Only
 * a clock that has the plan's moment outside the two is wrong.
 */
export function noteArrived(departure: Pick<TransitDeparture, "planned_at">, atMs: number, askedAt = atMs): void {
  const planned = Date.parse(departure.planned_at);
  const madeAt = Math.min(Math.max(planned, askedAt), atMs);
  arrivedAt.set(departure, madeAt);
  const off = madeAt - planned;
  clockOffMs = Math.abs(off) > WRONG_CLOCK_MS[0] && Math.abs(off) < WRONG_CLOCK_MS[1] ? off : 0;
}

/** The time at the station when the phone's clock says `nowMs`, and the phone's when the station's says `atMs`: a wrong phone clock put right by the last plan's. */
export const stationNow = (nowMs: number): number => nowMs - clockOffMs;
export const phoneTime = (atMs: number): number => atMs + clockOffMs;

/**
 * The countdown at `nowMs`. Counted from when the answer arrived, by the phone's clock, so a phone
 * clock that is wrong does not mark a fresh plan missed nor show spare time for a train gone (review
 * TB-6); the departure is that far after the plan's moment, as the server's clock says. A departure
 * with no arrival noted (one kept from before) is counted against the plan's moment, as before.
 *
 * `riding`: on the ride screen the way to the stop has been spent travelling, not waiting, so the spare time is the time
 * to the departure, and it is missed only LEFT_AFTER_S past it.
 */
export function countdown(departure: Pick<TransitDeparture, "departs_at" | "planned_at" | "spare_s">, nowMs: number, riding = false): Countdown {
  const departs = Date.parse(departure.departs_at);
  const planned = Date.parse(departure.planned_at);
  const arrived = arrivedAt.get(departure);
  const elapsed = Math.max(0, (nowMs - (arrived ?? planned)) / 1000);
  const spareS = departure.spare_s - elapsed;
  const toDepartS = arrived === undefined ? (departs - nowMs) / 1000 : (departs - planned) / 1000 - elapsed;
  if (riding) return { toDepartS, spareS: toDepartS, close: toDepartS <= CLOSE_S, missed: toDepartS <= -LEFT_AFTER_S };
  // A trip planned to leave later (Leave at) is not being cut close before its time to leave.
  const ahead = arrived === undefined && nowMs < planned;
  return { toDepartS, spareS, close: !ahead && spareS < CLOSE_S, missed: spareS < 0 };
}

/** A count of seconds as the timer shows it: "04:09", "1:02:03"; never below zero. */
export function mmss(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const two = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${two(m)}:${two(s)}` : `${two(m)}:${two(s)}`;
}

const CLOCKS = new Map<string, Intl.DateTimeFormat>();

/**
 * An ISO time as the station's clock (Washington's time, whatever the phone's zone), in the phone's own 12 or 24
 * hour clock where it reads the app's language (lib/i18n.ts clockLocale, as lib/arrival.ts arrivalClock):
 * "7:36 AM", "19:36".
 */
export function clockOf(iso: string, locale: string | undefined = clockLocale()): string {
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return iso;
  const key = locale ?? "";
  let format = CLOCKS.get(key);
  if (!format) {
    format = new Intl.DateTimeFormat(locale, { timeZone: ZONE, hour: "numeric", minute: "2-digit" });
    CLOCKS.set(key, format);
  }
  return format.format(at);
}

const WALL_CLOCKS = new Map<string, Intl.DateTimeFormat>();

/** The hour (0 to 23) and minute of a time the API wrote in words ("7:42 am"); null for anything else. */
function wallTime(text: string): { hour: number; minute: number } | null {
  const m = /^(\d{1,2}):(\d{2})\s*([ap])\.?m\.?$/i.exec(text.trim());
  if (!m) return null;
  const hour12 = Number(m[1]);
  const minute = Number(m[2]);
  if (hour12 < 1 || hour12 > 12 || minute > 59) return null;
  return { hour: (hour12 % 12) + (m[3].toLowerCase() === "p" ? 12 : 0), minute };
}

/**
 * The time (ms) a clock time in the API's words ("7:42 am", the station's clock) stands for: the one nearest `nowMs`, as
 * the words carry no date. Null for anything else.
 */
export function wallClockAt(text: string, nowMs: number): number | null {
  const wall = wallTime(text);
  if (!wall) return null;
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: ZONE, hour: "numeric", minute: "numeric", hourCycle: "h23" }).formatToParts(nowMs);
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  const day = 24 * 60;
  const ahead = (wall.hour * 60 + wall.minute - part("hour") * 60 - part("minute") + day) % day;
  return nowMs - (nowMs % 60_000) + (ahead > day / 2 ? ahead - day : ahead) * 60_000;
}

/**
 * A time the API wrote in English words ("7:42 am", "12:05 pm": core.transit clock, where a step has no ISO time) on
 * the phone's own clock, as clockOf shows one: "7:42 AM", "19:42". Anything else comes back as it was.
 */
export function wallClockOf(text: string, locale: string | undefined = clockLocale()): string {
  const wall = wallTime(text);
  if (!wall) return text;
  const key = locale ?? "";
  let format = WALL_CLOCKS.get(key);
  if (!format) {
    // The time as written, on no zone's clock: UTC in and out.
    format = new Intl.DateTimeFormat(locale, { timeZone: "UTC", hour: "numeric", minute: "2-digit" });
    WALL_CLOCKS.set(key, format);
  }
  return format.format(Date.UTC(2000, 0, 1, wall.hour, wall.minute));
}

/**
 * The server's vehicle ("the MARC Penn Line", "bus B10", src/core/transitdata/systems.json "words") as the sentence
 * names it: a train by its own name, a bus as "Bus B10" in the language in force.
 */
export function vehicleName(vehicle: string): string {
  const bus = /^bus (.+)$/i.exec(vehicle);
  if (bus) return t("Bus {name}", { name: bus[1] });
  const name = vehicle.replace(/^the /, "");
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/**
 * The departure in words, each sentence whole in the language in force: "MARC Penn Line 7:42 AM scheduled from Union
 * Station. You arrive 7:36 AM (6 min spare). Next after that: 8:15 AM scheduled." Its times are the API's ISO times
 * on the phone's clock, never the API's English ones.
 */
export function departureText(departure: TransitDeparture): string {
  const words = {
    vehicle: vehicleName(departure.vehicle),
    time: clockOf(departure.departs_at),
    source: sourceWord(departure),
    stop: departure.board_at ?? "",
    arrival: clockOf(departure.arrive_at),
    minutes: Math.round(departure.spare_s / 60),
  };
  const first = departure.board_at
    ? t("{vehicle} {time} {source} from {stop}. You arrive {arrival} ({minutes} min spare).", words)
    : t("{vehicle} {time} {source}. You arrive {arrival} ({minutes} min spare).", words);
  return `${first} ${nextAfterText(departure)}`.trimEnd();
}

/** A later train's, while riding or waiting for one before it: "Then MARC Penn Line 7:42 AM scheduled.", and that none follows it soon. */
export function departureAheadText(departure: Pick<TransitDeparture, "vehicle" | "departs_at" | "next_at" | "source">): string {
  return `${t("Then {vehicle} {time} {source}.", { vehicle: vehicleName(departure.vehicle), time: clockOf(departure.departs_at), source: sourceWord(departure) })} ${noLaterText(departure)}`.trimEnd();
}

/** "No later one within the hour."; "" with one, or by live times: WMATA predicts a few trains ahead, and the last of them is not the last train. */
export function noLaterText(departure: Pick<TransitDeparture, "next_at" | "source">): string {
  return departure.next_at || departure.source === "live" ? "" : t("No later one within the hour.");
}

/** "Next after that: 8:15 AM scheduled." */
export function nextAfterText(departure: Pick<TransitDeparture, "next_at" | "next_line" | "source">): string {
  return departure.next_at
    ? t("Next after that: {time} {source}.", { time: clockOf(departure.next_at), source: `${sourceWord(departure)}${departure.next_line ? ` (${departure.next_line})` : ""}` })
    : noLaterText(departure);
}

/** The map's label at the boarding stop: the departure and its time to spare, counted down when cutting it close. */
export function mapLabel(departure: TransitDeparture, nowMs: number, riding = false): string {
  const now = countdown(departure, nowMs, riding);
  // Riding, its time alone: the boarding card counts down to it, and the time to spare was the way there's.
  if (riding) return `${departure.system} ${clockOf(now.missed && departure.next_at ? departure.next_at : departure.departs_at)} ${sourceWord(departure)}`;
  if (now.missed) return t("{system} {time} {source} · missed", departs(departure));
  if (now.close) return t("{system} {time} {source} · {spare} spare", { ...departs(departure), spare: mmss(now.spareS) });
  return t("{system} {time} {source} · {minutes} min spare", { ...departs(departure), minutes: Math.round(departure.spare_s / 60) });
}

/** Within this many pixels of the start or end marker, the label goes to the other side of the stop. */
export const LABEL_CLEAR_PX = 56;

/**
 * Which side of the boarding stop the map's label goes: above it, unless the start or end marker is
 * near and above, then below, so the label never covers them (the owner: "must not collide with the
 * start/stop icons"). Screen pixels, y down.
 */
export function labelSide(board: { x: number; y: number }, ends: ReadonlyArray<{ x: number; y: number }>, clear = LABEL_CLEAR_PX): "above" | "below" {
  let nearest: { x: number; y: number } | null = null;
  let best = clear;
  for (const end of ends) {
    const d = Math.hypot(end.x - board.x, end.y - board.y);
    if (d <= best) {
      best = d;
      nearest = end;
    }
  }
  return nearest && nearest.y <= board.y ? "below" : "above";
}

/** A milestone crossed longer ago than this is no longer true to say: the page slept past it (our default, unmeasured). */
const MILESTONE_LATE_S = 30;

/** The milestone crossed between two readings of the time to the departure, if any. */
export function milestone(beforeS: number, nowS: number): number | null {
  for (const mark of MILESTONES_S) if (beforeS > mark && nowS <= mark && nowS > mark - MILESTONE_LATE_S) return mark;
  return null;
}

export function milestoneSaid(departure: Pick<TransitDeparture, "system" | "departs_at" | "source">, mark: number): string {
  return t("{system} {time} {source} leaves in {minutes} minutes.", { ...departs(departure), minutes: mark / 60 });
}

export function missedSaid(departure: Pick<TransitDeparture, "system" | "departs_at" | "source">): string {
  return t("You may miss the {system} {time} {source}. Planning the next departure.", departs(departure));
}

/** The ride screen's words for a departure gone by (`countdown` with `riding`): nothing is planned there, so none is said to be. */
export function mayHaveLeftText(departure: Pick<TransitDeparture, "system" | "departs_at" | "source">): string {
  return t("The {system} {time} {source} may have left.", departs(departure));
}
