/**
 * Ride mode's engine (WEB-NAV-plan.md sections 2-4; OWNER-DECISIONS 255, 434, 465): where the rider
 * is along the planned route, which cue is next and when to say it, and whether the rider has left
 * the route. Pure: positions come in as plain fixes with a clock, and what to say comes out as
 * events, so every rule here is tested with synthetic fix sequences (navigate.test.ts) and the page
 * only carries the events to the screen, the live regions and the voice (lib/rideOutput.ts).
 *
 * The cue words are the API's: each cue is a `description` entry (src/routemaker/describe.py), the
 * sentence after its "0.4 to 1.2 mi (0.6 to 1.9 km): " position, so there is still one wording of a
 * stretch to keep right (lib/routeDescription.ts). A turn is the exception (v0.7.0, "Go riding
 * fixes" item 2; the owner, 2026-10-15: "Only say the turn and street. LTS is just extra noise, we
 * can see it."): its cue is the turn and the street alone, "Left onto R Street Northwest.", with no
 * stress or junction words; the road panel and Plan keep the detail. A stretch's change (busy, calmer,
 * unpaved) and a walk are Ride's own words too (routing audit D14, approved by the owner 2026-10-27):
 * "Busy road on R Street Northwest.", "Walk your bike for 120 feet.". What is added here is the timing
 * ("In 500 feet, ..."), "now" at a turn, arrival and the side the destination is on (item 5), and the
 * off-route sentences.
 *
 * Distances: the line is measured along its own vertices (trackMatch.ts `cumulative`), and the
 * description's metres (the route's traced length, scaled by describe.py to the route's distance) are
 * mapped onto it piecewise between the stops, whose vertices `leg_ends` gives exactly (the plan's N0:
 * each stop's cue lands on its own vertex however the two measures drift on a long leg).
 *
 * Privacy (plan section 7): nothing here stores or sends a position. The state holds the last fix in
 * memory for the ride only; the one place a position leaves the page is the re-plan's start point
 * (`replanPoints`), in a POST body, as planning with "Use my location" already sends (395).
 */
import { METRES_PER_MILE, formatDistance, formatRoughDistance, spokenDistance, unitsFirst } from "./format.ts";
import { fullStop, language, t } from "./i18n.ts";
import { steepDownhills } from "./steepAhead.ts";
import { metricFirst } from "./units.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { AVOID_PLEA } from "./avoidJunctions.ts";
import { descriptionEntries } from "./routeDescription.ts";
import { cueParts, shortStreets } from "./cueShown.ts";
import type { DescriptionEntry, RouteResponse } from "./api.ts";
import type { JunctionShape } from "./junctionShape.ts";
import { NOTE_NEAR_M, noteRideText, type NoteKind, type RouteNote } from "./routeNotes.ts";

// ---- Settings ---------------------------------------------------------------------------------

/**
 * How much Ride mode says unprompted (plan section 3): Full for a captain or a solo rider, Stoker for
 * the rider behind who is not steering but follows along, Quiet for nothing but arrival.
 */
export type Verbosity = "full" | "stoker" | "quiet";

export const VERBOSITY_LABELS: Record<Verbosity, string> = {
  full: t("Full: every turn, early and again close to it"),
  // Shown as Turns only (it was Stoker; the stored value keeps the old name), so a first-time rider can tell it apart.
  stoker: t("Turns only: each turn once ahead and as it happens, busy crossings, stops"),
  quiet: t("Quiet: only arrival; ask Where am I? any time"),
};

/**
 * In a browser, rides at most this long get Start ride: a browser ride needs the screen on and the page
 * in front, so a longer one goes to a bike computer (OD 255, plan Q1). The phone app rides with the
 * screen locked and has no limit (lib/rideTrip.ts `rideMaxM`; Stephen, 2026-10-18, a 37 mi saved route
 * with no Start ride).
 */
export const RIDE_MAX_M = 30 * METRES_PER_MILE;
export const RIDE_TOO_LONG = t("Start ride in a browser is for rides up to {distance}. Use the phone app, or Download GPX for a bike computer.", {
  distance: formatRoughDistance(RIDE_MAX_M),
});
/**
 * The same on an iPhone or iPad, which has no RouteMaker app yet (backlog 2026-11-12, ride item 14; Stephen 2026-11-13:
 * an app comes after Android): no "Use the phone app", and the lock-screen cue images offered with GPX.
 */
export const RIDE_TOO_LONG_IPHONE = t("On iPhone, Start ride is for rides up to {distance}. For a longer ride, save the lock-screen cue images or Download GPX for a bike computer.", {
  distance: formatRoughDistance(RIDE_MAX_M),
});
/** Shown on an iPhone or iPad, under Start ride in Go and the route in Plan, whose Start is on the map bar: what a ride there needs, said before it goes quiet in a pocket. */
export const IPHONE_RIDE_LINE = t("iPhone rides: keep the screen on, up to {distance}. Longer or locked: cue images or GPX.", {
  distance: formatRoughDistance(RIDE_MAX_M),
});
/** The too-long line for this device: `ios` from lib/installOffer.ts installState(). */
export function rideTooLong(ios: boolean): string {
  return ios ? RIDE_TOO_LONG_IPHONE : RIDE_TOO_LONG;
}

// ---- Thresholds (plan sections 2 and 4) ---------------------------------------------------------

/** A fix less accurate than this moves the marker but is not used for cues or off route (about 165 ft). */
export const POOR_FIX_M = 50;
/**
 * Only poor fixes for this long: the cues are paused without a word otherwise (a poor fix still counts
 * as GPS alive, so the GPS-lost note never comes), so the rider is told once (review RIDE-3).
 */
export const GPS_WEAK_MS = 12_000;
export const GPS_WEAK_SAID = t("GPS is weak: turn cues paused.");

/** The last good fix's time, and whether the weak-GPS note is up. */
export interface GpsWeakness {
  goodAt: number;
  weak: boolean;
}

/** A fix of `accuracyM` at `now`: the next state, and `sayNow` the once the note goes up. A good fix takes it down. */
export function weighFix(before: GpsWeakness, accuracyM: number, now: number, afterMs = GPS_WEAK_MS): GpsWeakness & { sayNow: boolean } {
  if (!(accuracyM > POOR_FIX_M)) return { goodAt: now, weak: false, sayNow: false };
  // `afterMs`: later while the turns are being estimated (weakNoteAfterMs), so the note never says "paused" over them.
  if (before.weak || now - before.goodAt < afterMs) return { ...before, sayNow: false };
  return { goodAt: before.goodAt, weak: true, sayNow: true };
}

/**
 * Weak GPS for longer than this, or than the ride would take to reach its next turn from the last good
 * fix, whichever is longer: the card shows the turns ahead as an ordered list (the owner, 2026-10-16,
 * review RIDE-3), since the turn-by-turn card cannot know where the rider is.
 */
export const CUE_SHEET_MIN_MS = 60_000;
export const CUE_SHEET_SAID = t("GPS is still weak. The next turns are shown in a list.");
/** The list's length: the turns of a dead spot, not the whole ride. */
export const CUE_SHEET_ROWS = 10;

/** How long only poor fixes since the last good one (at `progressM`, riding at `speedMs`) before the list shows. */
export function cueSheetAfterMs(model: RideModel, progressM: number, speedMs: number): number {
  const next = model.cues.find((c) => c.kind === "turn" && c.atM > progressM + 1);
  // The ride's own speed; stopped (or not yet measured), the route's pace.
  const speed = speedMs > MIN_SPEED_MS ? speedMs : model.paceMs;
  if (!next || !speed) return CUE_SHEET_MIN_MS;
  return Math.max(CUE_SHEET_MIN_MS, ((next.atM - progressM) / speed) * 1000);
}

/**
 * Whether the list shows at `now`: no good fix since `goodAt` for `afterMs`, whether poor fixes came or
 * none at all (RideMode asks on each fix and on a timer); a good fix (a new `goodAt`) ends it.
 */
export function cueSheetShown(weakness: GpsWeakness, now: number, afterMs: number): boolean {
  return now - weakness.goodAt >= afterMs;
}
/** How often RideMode asks, so the list comes when the fixes stop altogether too. */
export const CUE_SHEET_CHECK_MS = 3000;

/** One row of the list: how far on from the row before (the first from `progressM`), and the cue. */
export interface CueSheetRow {
  index: number;
  distance: string;
  text: string;
  /** The row as shown, short (the UI review, 2026-10-28): "0.2 mi (0.3 km) · Left · Church St NW"; screen readers get the rest. */
  shown: string;
}

/** How many of the list's rows show on the card; the rest are there for screen readers only. */
export const CUE_SHEET_SHOWN = 3;

/**
 * A cue's words cut to the turn and the street it ends on: "Left onto Church Street Northwest." as "Left · Church St NW",
 * a jog's "Bear left onto the path, then left onto Corregidor St NW" as "Bear left · Corregidor St NW".
 */
export function cueShort(text: string): string {
  const head = cueParts(text).head.replace(/\.$/, "");
  const first = head.search(/ (?:onto|hacia) /);
  if (first < 0) return head;
  const turn = head.slice(0, first).split(", ")[0];
  const last = head.match(/.* (?:onto|hacia) (.+)$/);
  return `${turn} · ${last ? last[1] : head.slice(first + 1)}`;
}

/**
 * The turns, stops and end ahead of `progressM`, in order, each with the distance from the one before. A jog's
 * second turn has no row: the first's says it. A crossing after a jog too long to say it (joinCrossings) keeps its own.
 */
export function cueSheet(model: RideModel, progressM: number): CueSheetRow[] {
  let from = progressM;
  let lead = "";
  const said = model.cues.map((c) => {
    if (!c.joined) lead = c.text;
    return c.joined && !(c.cross && !lead.endsWith(lowerFirst(c.text)));
  });
  return model.cues
    .filter((c, i) => c.atM > progressM + 1 && !said[i] && (c.kind === "turn" || c.kind === "onto" || c.kind === "stop" || c.kind === "end"))
    .slice(0, CUE_SHEET_ROWS)
    .map((c, i) => {
      const distance = formatDistance(c.atM - from);
      // An end or stop whose side is known: the Ride card's few words and arrow (sideLine), a stop's name after them.
      const side = sideLine(c);
      const words = side ? (c.kind === "stop" && c.stopName ? `${side} · ${c.stopName}` : side) : cueShort(c.rideText ?? c.text);
      const row = {
        index: c.index,
        distance: i === 0 ? t("In {distance}", { distance }) : t("Then in {distance}", { distance }),
        text: c.text,
        shown: `${distance} · ${words}`,
      };
      from = c.atM;
      return row;
    });
}
/** Seconds ahead, at the current speed, of a turn's first cue; never closer than ADVANCE_MIN_M (500 ft). */
export const ADVANCE_S = 27;
export const ADVANCE_MIN_M = 150;
/**
 * A hard left (Stephen's v0.28.0 pick, "Earlier cues for hard lefts"): a left or bear left off a road rated 3 or higher
 * means looking back and moving across traffic, so its first cue comes about 40 s out, never closer than about 800 ft.
 * Our defaults, not measured; the 10 s and "now" cues are unchanged.
 */
export const HARD_LEFT_ADVANCE_S = 40;
export const HARD_LEFT_MIN_M = 250;
export const HARD_LEFT_FROM_TIER = 3;
/** Stretches shorter than this before a turn (a junction's stub, a crossing) are not the road the rider turns off. */
export const HARD_LEFT_STUB_M = 40;
/** The second cue: about 10 s ahead, never closer than 150 ft. */
export const PREPARE_S = 10;
export const PREPARE_MIN_M = 45;
/** "Left now": about 50 ft before the turn, or 2 s at speed, so a fix a second at 20 mph still lands in it. */
export const NOW_M = 15;
export const NOW_S = 2;
/** The stoker's one warning ahead: about 15-20 s, never closer than 300 ft. */
export const STOKER_S = 17;
export const STOKER_MIN_M = 90;
/**
 * On foot (Stephen, 2026-11-08: walking's "turn left now seems timed for bike speeds, not walking speeds"): the same
 * three cues, closer in. At about 3 mph (1.4 m/s) the first is about 45 s out (200 ft), the second about 15 s (65 ft) and
 * "now" a few steps before the corner (20 ft), where the bike's floors (500, 150 and 50 ft) are made for 10-15 mph.
 * Our defaults, not measured on walks.
 */
export const WALK_ADVANCE_MIN_M = 60;
export const WALK_PREPARE_MIN_M = 20;
export const WALK_NOW_M = 6;
/** A walk's second cue goes by no faster pace than this (a run): a walk begun off a ride has the ride's speed at first, and
 * its first turn was warned of twice, 4 s apart (2026-12-24). Our default, unmeasured. */
export const WALK_PACE_MAX_MS = 3;
/**
 * A turn due (its "now") within this of reaching a stop, at the rider's speed, is said in the stop's own sentence: after
 * it, only "Left now" was left time for (the cue bench: 75 ft after a stop, at 12 mph). The stop's side, on the card on
 * the way there, gives way to it; with longer, both are said. Our default, unmeasured.
 */
export const STOP_THEN_TURN_S = 6;
/** ...and this much later where the stop's sentence says a U-turn too, the time that takes to say. Our default, unmeasured. */
const UTURN_SAID_S = 2;
/** Characters the voice says in a second, about. Our default, unmeasured. */
const SPOKEN_PER_S = 14;
/**
 * A safety warning this little past a turn is said with the turn's "now": on its own it would wait for that sentence to
 * end, and be passed by then (the cue bench: Elgin Road, 13 ft past a left). Our default, unmeasured.
 */
export const WARNING_WITH_TURN_M = 30;
/**
 * A turn's warning this little before its "now", which would cut it off, is not begun: one held back is dropped, and a
 * turn not yet spoken of (a re-route's first, 4 s ahead) gets its "now" at once, heard whole. Our default, unmeasured.
 */
const SAID_LATE_S = 2;
/** A cue passed by more than this before it was said is dropped, not said late. */
export const PASSED_M = 10;
/** With a turn or a busy road still ahead within ARRIVE_M of the end, the arrival waits for it, at most this long. Our default, unmeasured. */
export const END_HELD_MS = 45_000;
/** ...but not for one this near the end, which a fix cannot tell from it. Our default, unmeasured. */
const END_TURN_M = 5;
/** ...and a road crossed is behind the rider this far past its near side. Our default, unmeasured. */
const CROSSED_M = 10;
/** ...a turn, this far past it: short of the corner, a fix may be placed on it. Our default, unmeasured. */
const TURNED_M = 3;
/** ...a road just before the end, till this near it. Our default, unmeasured. */
const END_CROSSED_M = 2;
/** Arrival at a stop or the end: within this of it along the line (and the fix close to it). */
export const ARRIVE_M = 20;
/**
 * A destination across a busy road (round-2 audit D26) is said early only this far past the cue before it (the last
 * turn), so the two never run together, and not at all closer to the end than FAR_SIDE_LAST_M (about 150 ft).
 */
export const FAR_SIDE_GAP_M = 60;
export const FAR_SIDE_LAST_M = 45;
/** A first fix this close to the route's start starts at the start (a loop's start is its end too). */
export const START_M = 50;
/**
 * Starting a ride this far (about 650 ft, two short blocks) or more from the route's start, and off its line, the start
 * becomes the ride's first stop (Stephen, 2026-11-06: "If you start a route and aren't near the starting point, the
 * starting point will be the first stop"): a route from here to the start, then on along the plan (startsAway).
 */
export const START_NEAR_M = 200;
/**
 * A first fix away from the start that lies on more than one pass of the line (an out-and-back's way out and way back)
 * is placed by the direction of travel (review 2026-11-04 P2): the browser's heading at this speed or more...
 */
export const PLACE_HEADING_MIN_MS = 2;
/** ...else the way the rider has moved since the first fix, once this far (or the fix's accuracy, if more). */
export const PLACE_MOVED_M = 20;
/**
 * A browser speed under this is standing still (2026-11-05 review): GPS drift is no direction of travel, and the
 * movement is measured afresh from where the rider stood.
 */
export const PLACE_STILL_MS = 1;
/** Two near points of the line closer along it than this are one pass, not two. */
export const PASS_GAP_M = 50;
/** Passes whose bearing is within this of the best match are equally good: the first along is taken. */
export const PLACE_SAME_DEG = 30;
/** A direction of travel this far or more off every pass crosses the line (riding out to it from a cafe): no pick. */
export const PLACE_ACROSS_DEG = 60;
/** A held ride off the line beside more than one pass waits for the line within this; farther, placed as before. */
export const PLACE_HOLD_OFF_M = 200;
/** A ride first placed this near its end arrives only after riding this far along the line (never on a first fix). */
export const ARRIVE_RIDDEN_M = 40;
/**
 * A ride first placed off the line (`away`) is on it once this far along it: until then, off it again, the whole line is
 * looked at. A rider on the way to the start may only cross the line. Our default, unmeasured.
 */
export const JOINED_M = 100;
/** Progress never moves back by more than this while on route (GPS jitter at a light). */
export const BACK_TOLERANCE_M = 30;
/**
 * Riding the line backwards this far behind the farthest point reached is the wrong way (review 2026-11-04 P3): it
 * counts as off route, so the app re-plans. Far more than GPS jitter (BACK_TOLERANCE_M a fix) or a U-turn to take a
 * missed turn; back on route takes REJOIN_FIXES fixes in a row going forward along the line.
 */
export const WRONG_WAY_M = 200;
/**
 * The later pass taken on riding the line backwards lies at most this much farther on than the rider came back: an
 * out-and-back turned round short of its far end (a few hundred metres at most), never a loop's length away.
 */
export const LATER_PASS_SLACK_M = 2 * WRONG_WAY_M;
/** The search for the rider's place on the line looks this far behind the last progress... */
export const WINDOW_BEHIND_M = 60;
/** ...and this far ahead, plus FAST_MS a second since the last good fix (a tunnel gap). */
export const WINDOW_AHEAD_M = 250;
export const FAST_MS = 15;
/**
 * Off route: farther than max(100 ft, 1.5 x accuracy), capped at 330 ft. With OFF_SURE_M below, a fix that counts
 * toward off route always gets the 100 ft floor; the scaling still sets how near a rougher fix must be to stay on the line.
 */
export const OFF_MIN_M = 30;
export const OFF_MAX_M = 100;
export const OFF_ACCURACY_FACTOR = 1.5;
/**
 * ...and only from fixes at least this sure (about 65 ft): a rougher one still places the rider and gives the cues,
 * and one near the line still clears the count, but one far from it neither counts toward off route nor clears it, so a GPS settling at the start or bouncing between
 * tall buildings never re-routes the rider (the owner, 2026-11-01: "If the GPS fix is bad an auto reroute shouldn't happen").
 */
export const OFF_SURE_M = 20;
/**
 * Rejoining the line beyond WINDOW_AHEAD_M of where the rider left it takes this many near fixes in a
 * row, each farther along: a detour that only crosses the route does not skip the stops between.
 */
export const REJOIN_FIXES = 3;
/**
 * Riding a parallel way (the owner, 2026-11-11, of the Mall's gravel path and Madison Drive: "I would take either
 * depending on my mood and the conditions. I just don't want it keep forcing me onto the road when I take gravel and vice
 * versa"): within this far of the line (about 500 ft; our default, not measured), going its way (ALONGSIDE_DEG) and
 * on along it, the rider is followed alongside, not taken off route, so no re-route pulls them back. Said once
 * ("Off the planned route."), cues held until back on the line, where the ways meet.
 */
export const ALONGSIDE_M = 150;
/** ...going within this many degrees of the line's own bearing there (our default, not measured). */
export const ALONGSIDE_DEG = 30;
/** ...for at least 3 good fixes in a row over at least 8 s. */
export const OFF_FIXES = 3;
export const OFF_MS = 8_000;
/**
 * Far from the line for this long with only fixes too rough to tell (OFF_SURE_M): `unsure`, so Ride mode shows the
 * weak-GPS note and Reroute, never an automatic re-plan (the rough-fix rule). Our default, unmeasured.
 */
export const UNSURE_MS = 15_000;
/** Speed is smoothed over fixes; below this a rider counts as stopped (no time-based thresholds). */
const SPEED_SMOOTHING = 0.35;
const MIN_SPEED_MS = 1;
/** A rider's speed is believed up to this (about 45 mph): above it a fix is a jump, not a ride. */
const MAX_SPEED_MS = 20;

// ---- The ride's model ---------------------------------------------------------------------------

export type CueKind = "turn" | "onto" | "hazard" | "crossing" | "walk" | "busy" | "calmer" | "unpaved" | "laneEnds" | "stop" | "end" | "note";

/** A turn's movement: a bear is a change of street a little off straight (the API's describe.SLIGHT_MIN_DEG). */
export type TurnMovement = "left" | "right" | "bear_left" | "bear_right" | "uturn";

function isTurnMovement(movement: string | null | undefined): movement is TurnMovement {
  // A U-turn the directions say (at a dead end, round-3 audit D31) is a turn like any other.
  return movement === "left" || movement === "right" || movement === "bear_left" || movement === "bear_right" || movement === "uturn";
}

/** A re-route's U-turn (`withUTurn`): at the line's start, behind the rider, so said at once and shown with no distance. */
export function isStartUTurn(cue: Pick<Cue, "movement" | "atM" | "index"> | null | undefined): boolean {
  return cue?.movement === "uturn" && cue.atM === 0 && cue.index === 0;
}

/**
 * A jog (the owner, 2026-10-16, on Q Street NW: "complex turns which aren't announced"): a turn this
 * close after another is said with it, "Right onto 6th Street, then immediately bear left onto Rhode
 * Island Avenue.", early enough for both.
 */
export const JOG_M = 100;
/** ...and "immediately" only this close: at 12 mph, about 7 s. Our default, unmeasured. */
export const JOG_AT_ONCE_M = 40;
/**
 * The most turns one jog joins (the owner, 2026-10-26: "a series of manuvers in short succession, make an arrow that
 * includes all of them"; voice "a prep command with all three, then go step by step at the intersection").
 */
export const JOG_TURNS = 3;

/** One of a jog's later turns, as the turn before it says it. */
export interface JogTurn {
  movement: TurnMovement;
  street: string | null;
  exit?: CircleExit;
  /** A fork that keeps to the same street or trail: said "bear right to stay on ..." (Cue.stay). */
  stay?: boolean;
  /** The named path an unnamed one leads to (Cue.toward). */
  toward?: string;
  /** JOG_AT_ONCE_M or more after the turn before it: said ", then left", not ", then immediately left". */
  apart?: boolean;
  /** Cue.sharp. */
  sharp?: boolean;
}

export interface Cue {
  /** Its place in the list, also its key. */
  index: number;
  kind: CueKind;
  /** Metres along the line (the geometry's own length). */
  atM: number;
  /**
   * What the cue says, without a position: a turn's is the turn and the street only ("Left onto R
   * Street Northwest."); any other cue's is the API's sentence ("R Street Northwest, busy road (LTS 3).").
   */
  text: string;
  /**
   * What Ride says and shows in place of `text`, where it differs: a flagged crossing's short line ("Busy crossing at C
   * Street, no signal."); a stretch's change or a walk in the app's own words ("Busy road on R Street Northwest.", D14).
   */
  rideText?: string;
  /** A flagged junction's words alone, said with the "now" of the turn just before it: "Busy junction, no signal." */
  junctionText?: string;
  /** At a stop the line leaves back the way it came: its words end with "Make a U-turn." */
  turnsBack?: boolean;
  /**
   * Ride's card for a run of signalized crossings, in place of its first-comma split (lib/cueShown.ts cueParts, which
   * cut the API's sentence inside its list of streets): the big line, "4 signals ahead" ("Corkers: 4 signals ahead" on
   * a Mass Ride), the small one, "Scott Cir, M St, K St +1 · 2 busy", and the sentence a screen reader is given,
   * the API's with its two brackets as one (the 2026-10-28 audit, P6). The voice keeps the API's sentence.
   * A named stop has one too (stopCardParts): its name large, "Stop 2." small; so does an end or stop whose side is
   * known (endCard), with `side`: the arrow drawn beside the line (`on`) that says the side, which is never cut.
   */
  card?: { head: string; rest: string; said: string; side?: { to: "left" | "right"; on: "head" | "rest" } };
  movement: TurnMovement | null;
  /** The street the cue turns onto or is on, as the API names it; null where unnamed. */
  street: string | null;
  /** On a turn or a change onto a stretch on a blazed trail: its blaze (the API's DescriptionEntry.blaze), shown by `street`, never said. */
  blaze?: string;
  severity: "orange" | "red" | "avoid" | null;
  /** The raters' level for the move made at a flagged junction (3 to 5): the card's border and the ribbon's dot. */
  ratedLevel?: number;
  /** The stretch's tier after the cue, 1-5, or null. */
  tier: number | null;
  /** A stop's number (from 1); null on any other cue. */
  stop: number | null;
  /** A stop's own name (2026-10-24: the rider's, or a file's), said and shown with its number; absent with none. */
  stopName?: string;
  /** A route note's kind and the rider's own words (lib/routeNotes.ts; 2026-11-10), on a "note" cue only. */
  note?: { kind: NoteKind; text: string };
  /**
   * A jog's turns after this one (each within JOG_M of the one before, at most JOG_TURNS in all), in order: said
   * with it early, drawn with it as one arrow; at "now" each turn is said on its own.
   */
  then?: JogTurn[];
  /**
   * A jog's later turn: said early with the jog's first (its `then`); on its own at "now", once the rider is past
   * the turn before. Still on the card (with the turns after it) and in the courses; not a row of the cue sheets.
   */
  joined?: boolean;
  /** A turn at an unusual junction (v0.10.0): its ways, which the card draws in place of the plain arrow; never said. */
  junction?: JunctionShape;
  /** The way off a circle (v0.10.0): its exit, said ("take the 3rd exit") and drawn as a ring. */
  exit?: CircleExit;
  /** A fork that keeps to the same street or trail (the API's turn.stay): "Bear right to stay on ...", and at "now" "Keep right now." (D22(d)) */
  stay?: boolean;
  /** A short path across a road between two turns: the road, said in place of the turn ("Cross Redland Road."), drawn straight on. */
  cross?: string;
  /** A turn onto a path just across a road (describe._far_side_turns): the road, said first ("Cross Saint Paul Street, then right onto ..."), drawn across it. */
  across?: string;
  /** With `across`: the turn off a way alongside that road to cross it (the API's turn.across_from), drawn so. */
  acrossFrom?: "left" | "right";
  /** A turn off a path beside a road over that road (the API's turn.over): said as the plain turn, drawn over the road alongside. */
  over?: string;
  /**
   * A turn onto an unnamed path that leads to a named one (describe._toward, round-2 D21): that one's name, said with
   * the path ("Right onto the path to Rock Creek Trail."). `street` stays "path", so the map, a report and "Where am
   * I?" never name the path by it.
   */
  toward?: string;
  /**
   * A walk cue's length (description metres): its words are built for the screen ("120 ft (37 m)") and for the voice
   * ("120 feet") from it (cueWords).
   */
  walkM?: number;
  /** Where the route leaves the ordinary way to go round a closure (a work zone with no length): told with the turn there. */
  parts?: boolean;
  /** A leg drawn by hand starts here, this long (metres): no turns are known on it, and the words are built from it. */
  drawnM?: number;
  /** A closure's source and until when (v0.8.2): shown in small print on the card, never said. */
  citation?: string;
  /** The description entry's kind it came from (a course export keeps Avoid and work-zone hazards); absent on the end. */
  source?: DescriptionEntry["kind"];
  /**
   * A stop's place in the plan's points, when it differs from its number (v0.7.0: via points between are not
   * numbered); the re-plan matches on it.
   */
  point?: number;
  /** A stop's or the end's side of the street, where the router gives it (round-2 audit D17): said after its arrival. */
  side?: "left" | "right";
  /**
   * The end's road to cross, where the destination is on the left of a busy two-way road with no bike facility
   * (round-2 audit D26, `farSideAtEnd`): the API's street, or CROSS_UNNAMED; said early, "In 500 feet, the destination
   * is across Georgia Avenue, on your left."
   */
  farSide?: string;
  /** The end is a dock (`text`, "Dock at Eastern Market Metro."): said early too, "In 500 feet, dock at ...". */
  dock?: boolean;
  /** What the way a turn takes, or the road it crosses, warns of, said after its first warning: "Heavy traffic.", "Unpaved surface.", "Busy crossing." */
  flag?: string;
  /** A turn back on itself (SHARP_DEG). */
  sharp?: boolean;
  /** With `cross`: the line bends this way as it starts across (CROSS_BEND_DEG): "Right, then cross Light Street." */
  crossTurn?: "left" | "right";
  /** A steep downhill (steepAhead.ts): said, and on the card's small line, never in a turn's place. */
  steep?: true;
  /** The road crossed just after the turn, in the turn's own sentence (joinCrossings): "Cross Light Street." */
  thenCross?: string;
  /** What joinCrossings adds to the turn's reminder, streets left out as in a jog's (jogShortWords). */
  crossShort?: string;
  /** Coming onto a named circle: said and shown with its `exit`; the exit itself is `joined`, "Exit now onto ..." */
  ring?: boolean;
  /** The last stop of a ride that ends where it began: the metres left from it (homeSaid). */
  homeM?: number;
  /** The end of a ride that ends where it began. */
  home?: boolean;
  /** A left or bear left off a stretch rated HARD_LEFT_FROM_TIER or higher: its first cue comes earlier (HARD_LEFT_ADVANCE_S). */
  hardLeft?: boolean;
}

export interface RideModel {
  coordinates: LonLat[];
  /** Metres along the line to each vertex. */
  along: Float64Array;
  /** The line's length in metres. */
  lengthM: number;
  cues: Cue[];
  /** The stretches, to name the street the rider is on: [from, to) along the line, with the API's street and tier. */
  stretches: { fromM: number; toM: number; street: string | null; tier: number | null; facility: DescriptionEntry["facility"] }[];
  /**
   * The route's half-step sections (the API's `stress_spans` with `half: true`), [from, to) along the line with their
   * lower level, so the ride summary's stress bar shows a 3.5 as the route line draws it. Absent where there are none.
   */
  halves?: { fromM: number; toM: number; tier: number }[];
  /** Metres per second at the route's own pace (distance over moving time), for time to go. */
  paceMs: number | null;
  /**
   * The route's time along the line (the API's time_marks scaled to its duration): metres and the seconds from the
   * start there, hills and junction waits in place. Absent where the API sent none; the time is then spread evenly.
   */
  timeline?: { m: Float64Array; s: Float64Array };
  /**
   * The via points (v0.7.0, "Via points vs stops"): where the line passes each, by its place in the plan's
   * points. Never a cue: a via point is not announced; the re-plan drops the ones passed.
   */
  passes?: { point: number; atM: number }[];
  /** The legs drawn by hand (the API's `drawn_legs`), [from, to] along the line: straight, so the rider is beside them. */
  drawn?: { fromM: number; toM: number }[];
  /** A walk's line (lib/walkCues.ts walkModel): its turns are said at walking distances (WALK_ADVANCE_MIN_M...). */
  onFoot?: boolean;
}

/**
 * A turn's cue (v0.7.0, "Go riding fixes" item 2): the turn and the street, nothing else. "Left onto R
 * Street Northwest."; "Right onto the path." for a path with no name; "Left." where the street has none;
 * "Bear right onto ..." for a bear; "Bear right to stay on Paint Branch Trail." at a fork along one way
 * (`stay`, describe.fork_movement). "Right onto the path to Rock Creek Trail." for a path with no name that leads to a
 * named one (`toward`, describe._toward), and "Right onto Unnamed Trail to Rock Creek Trail." for a blazed one.
 */
export function turnWords(movement: TurnMovement, street: string | null, stay = false, exit: CircleExit | null = null, toward: string | null = null, sharp = false): string {
  if (movement === "uturn") return t(UTURN_SAID);
  if (exit) return `${exitWords(exit, street)}.`;
  const sentences = { ...TURN_SENTENCES[movement], ...(sharp && !stay ? SHARP_SENTENCES[movement as "left"] : {}) };
  const named = street && !saysNothing(street) ? wayWords(street) : null;
  const way = street && leadsOn(street) ? pathWords(street, toward) : named;
  return way ? t(stay ? sentences.stay : sentences.onto, { street: way }) : t(sentences.alone);
}

/** The API's street for a path with no name (describe.UNNAMED_PATH), in its lower case: "Unnamed Path" is SHOWN_UNNAMED. */
const UNNAMED_PATH_STREET = /^(?:unnamed )?path$/;

/** Whether a way has no name of its own ("path", a blazed "Unnamed Trail"), so its turn says the named path it leads to. */
function leadsOn(street: string): boolean {
  return UNNAMED_PATH_STREET.test(street.trim()) || SHOWN_UNNAMED.test(street);
}

/** "the path" or "Unnamed Trail", with "to Rock Creek Trail" where it leads to a named path (describe._toward). */
function pathWords(street: string | null, toward: string | null | undefined): string {
  const way = wayWords(street && SHOWN_UNNAMED.test(street) ? street : "path");
  return toward ? t("{way} to {trail}", { way, trail: wayWords(toward) }) : way;
}

/** A turn's whole sentences, one per movement, so a language can word each its own way (lib/i18n.ts). */
const TURN_SENTENCES = {
  left: { onto: "Left onto {street}.", stay: "Left to stay on {street}.", alone: "Left.", now: "Left now onto {street}.", nowAlone: "Left now." },
  right: { onto: "Right onto {street}.", stay: "Right to stay on {street}.", alone: "Right.", now: "Right now onto {street}.", nowAlone: "Right now." },
  bear_left: {
    onto: "Bear left onto {street}.",
    stay: "Bear left to stay on {street}.",
    alone: "Bear left.",
    now: "Bear left now onto {street}.",
    nowAlone: "Bear left now.",
    stayNow: "Keep left now.",
  },
  bear_right: {
    onto: "Bear right onto {street}.",
    stay: "Bear right to stay on {street}.",
    alone: "Bear right.",
    now: "Bear right now onto {street}.",
    nowAlone: "Bear right now.",
    stayNow: "Keep right now.",
  },
} as const satisfies Record<Exclude<TurnMovement, "uturn">, Record<string, string>>;

/** A turn that goes back on itself (SHARP_DEG): its warnings say so; at "now" it is the plain turn. */
const SHARP_SENTENCES = {
  left: { onto: "Sharp left onto {street}.", alone: "Sharp left." },
  right: { onto: "Sharp right onto {street}.", alone: "Sharp right." },
} as const;

/** The way off a circle (describe.circle_exit): its exit, counting the streets off the ring the route passes. */
export interface CircleExit {
  number: number;
  circle: string | null;
}

/** "1st", "2nd", "3rd", "4th", "11th", "21st" (describe.ordinal). */
export function ordinal(n: number): string {
  // Spanish: "3.ª" (la salida, feminine).
  if (language() === "es") return `${n}.ª`;
  // The other languages put the number in their own sentence ("Prenez la sortie {nth}", "{nth}番目の出口").
  if (language() !== "en") return String(n);
  return ordinalEn(n);
}

/** English whatever the language: the cue sheet's short words are. */
export function ordinalEn(n: number): string {
  if ([11, 12, 13].includes(n % 100)) return `${n}th`;
  return `${n}${({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th"}`;
}

/**
 * "Take the 3rd exit onto P Street Northwest at Dupont Circle Northwest" (describe.exit_words; the owner, 2026-10-20,
 * "Ring picture + exit number"): the exit first, so the card shows it whole.
 */
export function exitWords(exit: CircleExit, street: string | null): string {
  const at = exit.circle ?? t("the roundabout");
  return street && !saysNothing(street) && street !== exit.circle
    ? t("Take the {nth} exit onto {street} at {circle}", { nth: ordinal(exit.number), street: wayWords(street), circle: at })
    : t("Take the {nth} exit at {circle}", { nth: ordinal(exit.number), circle: at });
}

/**
 * The ways the API names by what they are (src/routemaker/describe.py SERVICE_WORDS and beside_words; the
 * owner, 2026-10-20: "When going on a service road, especially next to a major road, say so"): "service
 * road", "service road beside East-West Highway", "sidewalk beside ...", "path beside ...", "alley". On foot also "stairs"
 * (src/core/walk_pricing.py way_word).
 */
export const COMMON_WAY = /^(?:path|sidewalk|service road|alley|parking aisle|stairs)\b/;
/** A service way: going onto one is always said, straight on too, so the rider leaves the main road for it. */
const SERVICE_WAY = /^(?:service road|alley|parking aisle)\b/;

/** A way as a sentence names it: "the service road beside East-West Highway", a street's own name as it is. */
export function wayWords(street: string): string {
  if (language() === "es") return wayWordsEs(street);
  if (language() !== "en") return wayWordsOther(street);
  return COMMON_WAY.test(street) ? `the ${street}` : street;
}

/** The API's ways by what they are, as each language's catalog words them (the Spanish has its own rules above). */
function wayWordsOther(street: string): string {
  if (street === CROSS_UNNAMED) return t("the road");
  if (street === "unnamed road") return t("an unnamed road");
  const lane = /^(.+) (protected )?bike lane$/.exec(street);
  if (lane) return t(lane[2] ? "the protected bike lane on {street}" : "the bike lane on {street}", { street: lane[1] });
  const kind = /^(path|sidewalk|service road|alley|parking aisle|stairs)\b(?: beside (.+))?/.exec(street);
  if (!kind) return SHOWN_UNNAMED.test(street) ? t(street) : street;
  const words = {
    path: t("the path"),
    sidewalk: t("the sidewalk"),
    "service road": t("the service road"),
    alley: t("the alley"),
    "parking aisle": t("the parking aisle"),
    stairs: t("the stairs"),
  }[kind[1] as "path"];
  return kind[2] ? t("{way} beside {road}", { way: words, road: kind[2] }) : words;
}

/** The API's names for a way by what it is, in Spanish: "the service road beside X" as "la vía de servicio junto a X". */
const WAY_ES: readonly [RegExp, string][] = [
  [/^path\b/, "el sendero"],
  [/^sidewalk\b/, "la acera"],
  [/^service road\b/, "la vía de servicio"],
  [/^alley\b/, "el callejón"],
  [/^parking aisle\b/, "el pasillo del estacionamiento"],
  [/^stairs\b/, "las escaleras"],
  [/^unnamed road\b/, "una calle sin nombre"],
  [/^Unnamed Trail$/, "el sendero sin nombre"],
  [/^Unnamed Path$/, "el camino sin nombre"],
  [/^Unnamed Road$/, "la calle sin nombre"],
  // An unnamed lane named after its street ("9th Street Northwest protected bike lane"), the protected one first
  // (round-2 audit D16); the same rules as the API's (src/routemaker/lang.py _WAY_ES; a test holds them equal).
  [/^(.+) protected bike lane$/, "el carril bici protegido de $1"],
  [/^(.+) bike lane$/, "el carril bici de $1"],
];

function wayWordsEs(street: string): string {
  // The road crossed where it has no name (describe.CROSS_UNNAMED, the API's own English).
  if (street === CROSS_UNNAMED) return "la calle";
  const found = WAY_ES.find(([head]) => head.test(street));
  return found ? street.replace(found[0], found[1]).replace(" beside ", " junto a ") : street;
}

const CROSSING_CONTROL_WORDS: Partial<Record<NonNullable<NonNullable<DescriptionEntry["turn"]>["control"]>, string>> = {
  signal: "Busy crossing at {street}, signal.",
  stop: "Busy crossing at {street}, stop sign.",
  all_stop: "Busy crossing at {street}, stop sign.",
  none: "Busy crossing at {street}, no signal.",
};
const CROSSING_CONTROL_ALONE: Partial<Record<NonNullable<NonNullable<DescriptionEntry["turn"]>["control"]>, string>> = {
  signal: "Busy crossing, signal.",
  stop: "Busy crossing, stop sign.",
  all_stop: "Busy crossing, stop sign.",
  none: "Busy crossing, no signal.",
};

/**
 * A flagged crossing's line in Ride (the owner, 2026-10-17: "a notice or warning when approaching a busy
 * intersection"): "Busy crossing at C Street, no signal.", no LTS and no stress words; the control left out
 * where unknown.
 */
export function crossingWords(street: string | null, control: NonNullable<DescriptionEntry["turn"]>["control"] | undefined): string {
  // In Spanish the API's way names ("service road beside ...") are said in Spanish too; English as it was.
  const named = street && !saysNothing(street) ? (language() !== "en" ? wayWords(street) : street) : null;
  const sentence = control ? (named ? CROSSING_CONTROL_WORDS : CROSSING_CONTROL_ALONE)[control] : undefined;
  if (sentence) return t(sentence, named ? { street: named } : undefined);
  return named ? t("Busy crossing at {street}.", { street: named }) : t("Busy crossing.");
}

/**
 * An Avoid-rated junction's line in Ride and on its card (OWNER-DECISIONS 307, 309: "Avoid-rated junction" plus the
 * reason; the owner, 2026-10-10: "this is a really bad idea, please reconsider"): "Avoid-rated junction ahead.
 * Colesville Road and Georgia Avenue, no safe crossing. Riding through it ...". Built from the entry's own fields, never
 * cut out of the API's sentence (round-2 audit R2: that dropped the warning word, lowered the name's capital and read
 * "0.3 mi" aloud, "mi" as the Spanish word; a name such as "St. Paul" holds ". "). The name and reason keep their words.
 */
export function avoidWords(entry: Pick<DescriptionEntry, "street"> & Pick<Partial<DescriptionEntry>, "reason" | "text">): string {
  const ahead = t("Avoid-rated junction ahead.");
  // A saved or shared answer from before the reason field (no `reason` at all; the API now sends null for none) keeps
  // its reason only in the sentence: say the part after the first ": " (not ". ", so "St. Paul" holds), which keeps the
  // name's capital, never the "0.3 mi" before it. Its English plea is said in the rider's language.
  if (entry.reason === undefined && entry.text && entry.text.includes(": ")) {
    const rest = sentenceOf({ text: entry.text })
      .replace(/^Avoid-rated junction ahead[^:]*:\s*/, "")
      .trim();
    const named = (rest.endsWith(AVOID_PLEA) ? rest.slice(0, -AVOID_PLEA.length) : rest).trim().replace(/\.+$/, "");
    if (named) return `${ahead} ${named}. ${t(AVOID_PLEA)}`;
  }
  const said = [entry.street, entry.reason]
    .map((part) => (part ?? "").trim().replace(/\.+$/, ""))
    .filter(Boolean)
    .join(", ");
  return said ? `${ahead} ${said}. ${t(AVOID_PLEA)}` : `${ahead} ${t(AVOID_PLEA)}`;
}

/**
 * A stretch's change as Ride says and shows it, built here from the entry's own fields rather than read from the API's
 * English sentence (routing audit D14; the owner approved the wording, 2026-10-27): "Busy road on Massachusetts Avenue
 * Northwest.", "Heavy traffic on ...", "Calmer riding on ...", "Unpaved surface on ...", with the surface after where it
 * is unpaved ("Busy road on ..., unpaved."). No "(LTS 3)": the rider sees the colour (the owner, 2026-10-15, of turns:
 * "LTS is just extra noise"). Each is the app's own sentence, so it is whole in Spanish too; Plan keeps the API's.
 */
export function stretchWords(kind: "busy" | "calmer" | "unpaved", entry: Pick<DescriptionEntry, "street" | "tier" | "surface">): string {
  const street = entry.street && !saysNothing(entry.street) ? wayWords(entry.street) : null;
  const partly = entry.surface === "partly unpaved";
  if (kind === "unpaved") {
    if (partly) return street ? t("Partly unpaved surface on {street}.", { street }) : t("Partly unpaved surface.");
    return street ? t("Unpaved surface on {street}.", { street }) : t("Unpaved surface.");
  }
  const tier = entry.tier ?? 0;
  const lead =
    kind === "calmer"
      ? street ? t("Calmer riding on {street}.", { street }) : t("Calmer riding.")
      : tier >= 5
        ? street ? t("Avoid-rated road on {street}.", { street }) : t("Avoid-rated road.")
        : tier === 4
          ? street ? t("Heavy traffic on {street}.", { street }) : t("Heavy traffic.")
          : street ? t("Busy road on {street}.", { street }) : t("Busy road.");
  if (!entry.surface) return lead;
  return t("{cue}, {surface}.", { cue: withoutFullStop(lead), surface: partly ? t("partly unpaved") : t("unpaved") });
}

/**
 * A walk cue's words (D14): "Walk your bike for 120 ft (37 m)." on the screen, "Walk your bike for 120 feet." said, in
 * place of the API's "walk your bike here", which was said "here" 500 ft early.
 */
export function walkWords(metres: number, spoken = false): string {
  if (!(metres > 0)) return t("Walk your bike.");
  return t("Walk your bike for {distance}.", { distance: spoken ? spokenDistance(metres) : formatDistance(metres) });
}

/** Which side the destination is on (item 5), from the router's destination maneuver; null when unknown. */
export type ArrivalSide = "left" | "right" | null | undefined;

/** "Destination on your right." for a known side, else nothing. */
export function arrivalSideWords(side: ArrivalSide): string {
  if (side === "left") return t("Destination on your left.");
  return side === "right" ? t("Destination on your right.") : "";
}

/**
 * The side alone, for the card (Stephen, 2026-12-16: "Use fewer words and don't truncate"): "On your right", beside
 * an arrow; the flag already says it is the end or a stop. Nothing for an unknown side.
 */
export function sideShort(side: ArrivalSide): string {
  if (side === "left") return t("On your left");
  return side === "right" ? t("On your right") : "";
}

/**
 * The side an end or a stop is on, in the Ride card's few words with an arrow pointing that way (Stephen, 2026-12-16:
 * "Use fewer words and don't truncate. Also add an arrow to the destination"): "On your right →", "← Stop 2 · on your
 * left". For one-line text (the lock-screen card's title, the weak-GPS list's rows). Plain arrows (U+2190, U+2192),
 * not emoji. Null where the side is unknown, and for any other cue.
 */
export function sideLine(cue: Pick<Cue, "kind" | "stop" | "side">): string | null {
  if (cue.side !== "left" && cue.side !== "right") return null;
  let words: string;
  if (cue.kind === "end") words = sideShort(cue.side);
  else if (cue.kind === "stop" && cue.stop !== null)
    words = cue.side === "left" ? t("Stop {number} · on your left", { number: cue.stop }) : t("Stop {number} · on your right", { number: cue.stop });
  else return null;
  // The whole unit set left-to-right (LRI ... PDI) with the words isolated inside it (FSI ... PDI), so in Arabic,
  // Persian or Pashto pages the arrow still sits on the outer side and points away from the words.
  return cue.side === "left"
    ? `\u2066\u2190 \u2068${words}\u2069\u2069`
    : `\u2066\u2068${words}\u2069 \u2192\u2069`;
}

/**
 * The end cue's card where the side is known: the side alone, large, with its arrow; the whole sentence for screen
 * readers. Undefined for an unknown side: the card shows "The end of the route." as before.
 */
export function endCard(side: ArrivalSide): Cue["card"] | undefined {
  if (side !== "left" && side !== "right") return undefined;
  return { head: sideShort(side), rest: "", said: endWords(side), side: { to: side, on: "head" } };
}

/** The end cue's words: "The end of the route.", with the destination's side where the router knows it. */
export function endWords(side: ArrivalSide): string {
  const where = arrivalSideWords(side);
  return where ? `${t("The end of the route.")} ${where}` : t("The end of the route.");
}

/** "0.4 to 1.2 mi (0.6 to 1.9 km): Left onto ..." without its position: the part after the first ": ". */
/** A street as the signals card lists it: the street word short and no quadrant, "Scott Circle Northwest" as "Scott Cir". */
export function cardStreet(name: string): string {
  return shortStreets(name.trim()).replace(/ (?:NW|NE|SW|SE)$/, "");
}

/** Two brackets in a row as one: "(LTS 4) (Very high stress junctions)" as "(LTS 4; very high stress junctions)". */
export function oneBracket(text: string): string {
  return text.replace(/\) \((\p{L})/gu, (_, first: string) => `; ${first.toLowerCase()}`);
}

/** Ride's card for a run of signalized crossings (Cue.card): its count, the first streets and how many are busy roads. */
export function signalsCard(group: NonNullable<DescriptionEntry["group"]>, sentence: string, mass: boolean): { head: string; rest: string; said: string } {
  const head = mass ? t("Corkers: {count} signals ahead", { count: group.count }) : t("{count} signals ahead", { count: group.count });
  const names = group.streets.map(cardStreet).filter((n) => n !== "").join(", ");
  const more = group.more > 0 ? `${names ? " " : ""}+${group.more}` : "";
  const busy = group.lts4 > 0 ? t("{count} busy", { count: group.lts4 }) : "";
  return { head, rest: [`${names}${more}`, busy].filter((p) => p !== "").join(" · "), said: oneBracket(sentence) };
}

export function sentenceOf(entry: Pick<DescriptionEntry, "text">): string {
  const text = entry.text.trim();
  const at = text.indexOf(": ");
  return at >= 0 ? text.slice(at + 2) : text;
}

/** Metres along the geometry's own vertices. */
export function lineAlong(coordinates: readonly LonLat[]): Float64Array {
  const out = new Float64Array(coordinates.length);
  for (let i = 1; i < coordinates.length; i += 1) out[i] = out[i - 1] + haversineM(coordinates[i - 1], coordinates[i]);
  return out;
}

/** The route's length in the description's metres: its last entry's end, else the API's total, else the line's (`lineM`). */
export function routeLengthM(route: Pick<RouteResponse, "distance_m" | "description">, lineM: number): number {
  const entries = route.description ?? [];
  const lastTo = entries.length ? Math.max(...entries.map((e) => (Number.isFinite(e.to_m) ? e.to_m : 0))) : 0;
  return lastTo > 0 ? lastTo : route.distance_m > 0 ? route.distance_m : lineM;
}

/**
 * The map from the description's metres to the line's (plan N0): piecewise linear between anchors,
 * the start (0, 0), each stop (its entry's metres, its vertex's), and the end (the route's length,
 * the line's). Where the stops and `leg_ends` disagree (an older API, a long plan), one scale for
 * the whole route, as the route chart's marker does (profileChart.ts lonLatAt).
 */
export function measureMap(route: Pick<RouteResponse, "distance_m" | "leg_ends" | "description">, along: Float64Array): (m: number) => number {
  const lineM = along.length ? along[along.length - 1] : 0;
  const entries = route.description ?? [];
  const routeM = routeLengthM(route, lineM);
  const anchors: [number, number][] = [[0, 0]];
  const ends = route.leg_ends ?? [];
  const vias = entries.filter((e) => e.kind === "via");
  const usable =
    vias.length > 0 &&
    vias.length === ends.length - 1 &&
    vias.every((v, i) => (v.via ?? i + 1) === i + 1 && ends[i] >= 0 && ends[i] < along.length);
  if (usable) {
    vias.forEach((v, i) => {
      const prev = anchors[anchors.length - 1];
      const point: [number, number] = [v.from_m, along[ends[i]]];
      if (point[0] > prev[0] && point[1] >= prev[1]) anchors.push(point);
    });
  }
  anchors.push([Math.max(routeM, anchors[anchors.length - 1][0] + 1e-6), lineM]);
  return (m: number) => {
    if (!(m > 0)) return 0;
    for (let i = 1; i < anchors.length; i += 1) {
      const [m0, l0] = anchors[i - 1];
      const [m1, l1] = anchors[i];
      if (m <= m1 || i === anchors.length - 1) {
        const t = m1 > m0 ? (m - m0) / (m1 - m0) : 0;
        return Math.min(Math.max(l0 + t * (l1 - l0), 0), lineM);
      }
    }
    return lineM;
  };
}

/** A road's new name straight on is said only when it lasts longer than this (a quarter mile). */
export const ONTO_ROAD_MIN_M = METRES_PER_MILE / 4;
/**
 * A new trail's name straight on is said only when it lasts at least this (about 1,000 ft); only a named
 * way this long is the one ridden, and one that resumes within this of where it was left (after a
 * connector or a short other name) is not said again.
 */
export const ONTO_TRAIL_MIN_M = 300;

/** "Continue onto Mount Vernon Trail.": a new name straight on. */
export function ontoWords(street: string): string {
  return t("Continue onto {street}.", { street: wayWords(street) });
}

/** The last named way ridden, and where (description metres) it ended. */
type LastNamed = { street: string; blaze?: string | null; toM: number } | null;

/** A DC quadrant at the end of a name, as the server's `streets.street_key` strips it. */
const QUADRANT_SUFFIX = / (?:northwest|northeast|southwest|southeast|nw|ne|sw|se)$/;
/** A direction prefix and its opposite: "West Pratt Street" and "East Pratt Street". */
const OPPOSITE_SIDE: Record<string, string> = { north: "south", south: "north", east: "west", west: "east" };
/**
 * What follows such a prefix where the two are different streets (North and South Capitol Street, North
 * and South Carolina Avenue, North and South Dakota Avenue): the server's describe `_NEVER_ONE_STEM`.
 */
const NEVER_ONE_STEM = new Set(["capitol street", "carolina avenue", "dakota avenue"]);

/**
 * Whether two lower-case names are one street's two sides (the server's describe `_side_change`): the
 * same but for the quadrant ("C Street Northwest", "C Street Northeast"), or for opposite direction
 * prefixes before at least two more words ("West Pratt Street", "East Pratt Street"). Never North and
 * South Avenue, nor North and South Capitol Street.
 */
function sameSides(x: string, y: string): boolean {
  const kx = x.replace(/\s+/g, " ").replace(QUADRANT_SUFFIX, "");
  const ky = y.replace(/\s+/g, " ").replace(QUADRANT_SUFFIX, "");
  if (!kx || !ky) return false;
  if (kx === ky) return true;
  const [sx, ...restX] = kx.split(" ");
  const [sy, ...restY] = ky.split(" ");
  const rx = restX.join(" ");
  return OPPOSITE_SIDE[sx] === sy && rx === restY.join(" ") && restX.length >= 2 && !NEVER_ONE_STEM.has(rx);
}

/**
 * Whether one name is the other with more after it ("X Street NW" and "X Street NW protected bike lane"),
 * or the two are one street's two sides (`sameSides`: "West Pratt Street" and "East Pratt Street").
 */
function sameStem(a: string | null, b: string): boolean {
  if (!a) return false;
  const x = a.trim().toLowerCase();
  const y = b.trim().toLowerCase();
  // A road and the trail named after it ("MacArthur Boulevard Trail") are two ways.
  const more = x.startsWith(y) ? x.slice(y.length) : y.startsWith(x) ? y.slice(x.length) : null;
  return more !== null ? more !== " trail" : sameSides(x, y);
}

/**
 * Whether a stretch entered straight on is a new named way worth a cue (the owner, 2026-10-16: "the
 * Custus trail switches to the Mt vernon trail but somehow doesn't state that"): its name is real, is
 * the way's own (not only its trail relation's, `relation_name`), is not the one ridden nor that name
 * with more after it, and a path is on either side and the new name lasts at least ONTO_TRAIL_MIN_M; a
 * road that only changes its name, when the new one lasts more than ONTO_ROAD_MIN_M. A named way that
 * resumes within ONTO_TRAIL_MIN_M of where it was left (a connector, or a short other name) is not
 * said again.
 */
function isOnto(entry: DescriptionEntry, before: DescriptionEntry, lastNamed: LastNamed): boolean {
  if (entry.kind !== "stretch" || before.kind !== "stretch" || entry.relation_name) return false;
  const street = entry.street;
  if (!street || saysNothing(street)) return false;
  // Two blazed trails with no name share the one shown: another color is another trail.
  const recolored = SHOWN_UNNAMED.test(street) && (entry.blaze ?? null) !== (before.blaze ?? null);
  if (!recolored && sameStem(before.street, street)) return false;
  const last = lastNamed?.street === street && (!SHOWN_UNNAMED.test(street) || lastNamed.blaze === entry.blaze);
  if (lastNamed && last && entry.from_m - lastNamed.toM <= ONTO_TRAIL_MIN_M) return false;
  if (SERVICE_WAY.test(street)) return true;
  const length = entry.to_m - entry.from_m;
  if (entry.facility === "path" || before.facility === "path") return length >= ONTO_TRAIL_MIN_M;
  return length > ONTO_ROAD_MIN_M;
}

/**
 * Which cue a description entry is, or null for one that says nothing on the move (a stretch carried
 * straight on, plan section 2: "Straight-on entries get no turn cue unless the junction is flagged"),
 * except a new named trail or a lasting new road name (`isOnto`).
 */
function cueKindOf(entry: DescriptionEntry, before: DescriptionEntry | null, lastNamed: LastNamed = null): CueKind | null {
  if (entry.kind === "via") return "stop";
  if (entry.kind === "walk") return "walk";
  // An Avoid-rated junction ahead (OWNER-DECISIONS 307): a hazard, said at every level but Quiet.
  if (entry.kind === "avoid") return "hazard";
  // A work zone on the route (FOLLOWUP-WORKZONES): a hazard; the disclaimer line says nothing on the move.
  if (entry.kind === "workzone") return entry.severity ? "hazard" : null;
  // A categorised climb (FOLLOWUP-HILL-SEEK) is in the list to read, not a cue on the move.
  if (entry.kind === "climb") return null;
  // A known road hazard on the route (v0.10.0: cobblestones, rails in the road): said ahead, as a hazard.
  if (entry.kind === "hazard") return "hazard";
  if (entry.kind === "junction") return entry.severity || entry.group ? "hazard" : null;
  // The way off a circle is one to say, straight on too.
  if (isTurnMovement(entry.turn?.movement) || entry.turn?.exit) return "turn";
  if (entry.turn?.severity) return "hazard";
  // The first stretch is where the ride starts: nothing to warn of ahead of it.
  if (before === null) return null;
  const change = stretchChange(entry, before);
  if (change) return change;
  if (isOnto(entry, before, lastNamed)) return "onto";
  return null;
}

/**
 * A stretch's change from the one before, as a cue says it: onto a busy road (LTS 3 or more, and busier than
 * before), onto an unpaved surface, or back to calmer riding (LTS 1-2 after 3 or more); null for none.
 */
function stretchChange(entry: DescriptionEntry, before: DescriptionEntry | null): "busy" | "unpaved" | "calmer" | null {
  if (before === null) return null;
  const tier = entry.tier ?? 0;
  const was = before.kind === "stretch" ? (before.tier ?? 0) : 0;
  if (tier >= 3 && tier > was) return "busy";
  if (entry.surface && !(before.kind === "stretch" && before.surface)) return "unpaved";
  if (was >= 3 && tier > 0 && tier <= 2) return "calmer";
  return null;
}

/** A busy stretch (LTS 3) shorter than this is over about when it is heard: neither it nor its end is said. Our default, unmeasured. */
export const BUSY_MIN_M = 50;

/** Whether the busy stretches running on from `entries[i]` (`by` 1) or up to it (-1) are LTS 3 at most and under BUSY_MIN_M in all. */
function briefBusy(entries: readonly DescriptionEntry[], i: number, by: 1 | -1): boolean {
  let metres = 0;
  for (let e; (e = entries[i]) && e.kind !== "via" && !(e.kind === "stretch" && (e.tier ?? 0) < 3); i += by) {
    if (e.kind === "stretch") metres += e.tier! > 3 ? Infinity : e.to_m - e.from_m;
  }
  return metres < BUSY_MIN_M;
}

/** A short piece of a road the route only crosses: a crossing's own, or a nameless one under BUSY_MIN_M between two paths. */
function crossesAt(entries: readonly DescriptionEntry[], i: number, before: DescriptionEntry | null): boolean {
  const entry = entries[i];
  if (entry.kind !== "stretch" || (entry.tier ?? 0) < 3 || entry.to_m - entry.from_m >= BUSY_MIN_M) return false;
  if (entry.turn?.cross) return true;
  const after = entries.slice(i + 1).find((e) => e.kind === "stretch");
  return isUnnamed(entry.street) && before?.facility === "path" && after?.facility === "path" && !isTurnMovement(entry.turn?.movement);
}

/** What a turn's first warning adds of the way it takes or the road it crosses (Cue.flag); a flagged junction's own "Busy junction." stands for "Busy road." */
function turnFlag(entries: readonly DescriptionEntry[], i: number, before: DescriptionEntry | null): string | null {
  const entry = entries[i];
  if (entry.turn?.cross) return entry.turn.severity || (entry.tier ?? 0) >= 4 ? t("Busy crossing.") : null;
  const change = stretchChange(entry, before);
  if (change === "unpaved") return stretchWords("unpaved", { ...entry, street: null });
  // A path is rated as the road beside it, or as one to walk: no traffic on it.
  if (change !== "busy" || briefBusy(entries, i, 1) || /^(?:unnamed )?(?:path|sidewalk)\b/.test(entry.turn?.onto ?? entry.street ?? "")) return null;
  return entry.turn?.severity && entry.tier === 3 && !entry.surface ? null : stretchWords("busy", { ...entry, street: null });
}

/**
 * A bike lane that ends is said only where no lane comes back within this of where it ended (round-2 audit D28):
 * OSM lane tags often break for a block end or a junction's width, and "ends" then "starts" again is noise.
 */
export const LANE_RETURN_M = 150;

/**
 * Whether the stretch at `entries[i]` is where a painted or protected bike lane ends on the same street (round-2 audit
 * D28; the owner approved the banked changes 2026-10-27 7:52 PM ET, "make the banked changes"). Only on a known no
 * lane (the API's facility "none", never null, which is not known); only where the street then goes on with no lane
 * for LANE_RETURN_M (no lane back, no turn, no other street, no stop before); never on LTS 4 or Avoid, before or after,
 * where Plan hides painted lanes (OWNER-DECISIONS 275). A lane that starts is not said.
 */
function laneEnds(entries: readonly DescriptionEntry[], i: number, before: DescriptionEntry | null): boolean {
  const entry = entries[i];
  if (entry.kind !== "stretch" || before?.kind !== "stretch") return false;
  if ((before.facility !== "lane" && before.facility !== "protected") || entry.facility !== "none") return false;
  if (isTurnMovement(entry.turn?.movement) || entry.turn?.cross || entry.turn?.across) return false;
  const calm = (tier: number | null) => tier !== null && tier >= 1 && tier <= 3;
  if (!calm(before.tier) || !calm(entry.tier)) return false;
  const street = entry.street;
  if (!street || isUnnamed(street) || !sameStem(before.street, street)) return false;
  let reach = entry.to_m;
  for (let k = i + 1; k < entries.length && reach - entry.from_m < LANE_RETURN_M; k++) {
    const next = entries[k];
    if (next.kind === "via") return false;
    if (next.kind !== "stretch") continue;
    if (next.facility !== "none" || isTurnMovement(next.turn?.movement) || !next.street || !sameStem(street, next.street)) return false;
    reach = next.to_m;
  }
  return reach - entry.from_m >= LANE_RETURN_M;
}

/** "Bike lane ends on Connecticut Avenue Northwest." (D28); "Bike lane ends." where the street has no name. */
export function laneEndsWords(street: string | null): string {
  return street && !saysNothing(street) ? t("Bike lane ends on {street}.", { street: wayWords(street) }) : t("Bike lane ends.");
}

/**
 * The junction a flagged straight-on stretch is entered at, in Ride's words, with its control where the
 * rider uses it ("at a signal", "no signal"): never the API's "(Higher stress junction)".
 */
function flaggedJunctionWords(control: NonNullable<DescriptionEntry["turn"]>["control"] | undefined): string {
  if (control === "signal") return t("Busy junction at a signal.");
  if (control === "stop" || control === "all_stop") return t("Busy junction at a stop sign.");
  if (control === "none") return t("Busy junction, no signal.");
  return t("Busy junction.");
}

/**
 * A stretch entered straight on at a flagged junction, as Ride says and shows it (round-2 audit D25; the owner
 * approved the banked changes 2026-10-27 7:52 PM ET, "make the banked changes"): "Continue onto Georgia Avenue.
 * Busy junction, no signal. Heavy traffic.", in the app's own words as D14's turns and changes are; the control
 * kept (riders use "at a signal" and "no signal"), the stretch's change after it only where there is one (the
 * busy, unpaved and calmer rules), and "Continue onto" only for a named way. Plan keeps the API's sentence.
 */
export function flaggedOntoWords(entry: DescriptionEntry, before: DescriptionEntry | null): string {
  const street = entry.turn?.onto ?? entry.street;
  const change = stretchChange(entry, before);
  return [
    street && !saysNothing(street) ? ontoWords(street) : null,
    flaggedJunctionWords(entry.turn?.control),
    change ? stretchWords(change, { ...entry, street: null }) : null,
  ]
    .filter(Boolean)
    .join(" ");
}

/**
 * The named path a turn's unnamed path leads to (describe._toward), where the turn is said with it: not a crossing, a
 * far-side crossing, a circle's exit or a fork along one way, which the server never sends it with either.
 */
function toward(entry: DescriptionEntry): string | null {
  const turn = entry.turn;
  if (!turn?.toward || turn.cross || turn.across || turn.exit || turn.stay) return null;
  return leadsOn(turn.onto ?? entry.street ?? "") ? turn.toward : null;
}

/**
 * The road the rider crosses to reach a destination on its left (round-2 audit D26; the owner approved the banked
 * changes 2026-10-27 7:52 PM ET, "make the banked changes"): the last stretch's street (CROSS_UNNAMED where it has no
 * name), where the router puts the destination on the left and that stretch is a busy road (LTS 3 or more) the map
 * says is two-way (`oneway` false) with no bike facility (`facility` "none"). Null elsewhere, and wherever any of it
 * is not known: on a one-way road, a left-side lane or a two-way cycletrack the rider may already be on the
 * destination's side, so "across" could be false.
 */
function farSideAtEnd(side: ArrivalSide, entries: readonly DescriptionEntry[]): string | null {
  if (side !== "left") return null;
  const last = [...entries].reverse().find((e) => e.kind === "stretch");
  if (!last || (last.tier ?? 0) < 3 || last.facility !== "none" || last.oneway !== false) return null;
  return last.street && !isUnnamed(last.street) ? last.street : CROSS_UNNAMED;
}

/** The ride's model: the line, its measure and its cues, from the route as the API answered it. */
/** A stop cue's words: "Stop 2." or, named, "Stop 2, Union Market." */
export function stopText(number: number, name: string | undefined): string {
  return name ? t("Stop {number}, {name}.", { number, name }) : t("Stop {number}.", { number });
}

/**
 * The side of the street the leg ending at the plan's point `point` ends on (round-2 audit D17; the API's
 * `leg_arrival_sides`, one per leg): null where unknown, absent, or not one per leg as `leg_ends` says.
 */
export function stopSide(route: Pick<RouteResponse, "leg_arrival_sides" | "leg_ends">, point: number | null | undefined): "left" | "right" | null {
  const sides = route.leg_arrival_sides;
  if (!Array.isArray(sides) || point == null || point < 1) return null;
  if (route.leg_ends && route.leg_ends.length !== sides.length) return null;
  const side = sides[point - 1];
  return side === "left" || side === "right" ? side : null;
}

/**
 * A stop's card (Stephen 2026-11-19: "state the stop name ... where the arrow and directions go"): a named stop's name
 * large, "Stop 2 · on your left" (or "Stop 2.") in the small print; an unnamed stop with a known side, "On your left"
 * large and "Stop 2" small (Stephen 2026-12-16: "Use fewer words and don't truncate"). `side` puts the arrow by the
 * side's words. Null for any other cue, and for an unnamed stop with no side (its own "Stop 2." is short).
 */
export function stopCardParts(
  cue: Pick<Cue, "kind" | "stop" | "stopName" | "side"> | null | undefined,
): { head: string; rest: string; side?: { to: "left" | "right"; on: "head" | "rest" } } | null {
  if (!cue || cue.kind !== "stop" || cue.stop === null) return null;
  const number = stopText(cue.stop, undefined);
  const side = cue.side === "left" || cue.side === "right" ? cue.side : null;
  // "Stop 2" with no full stop, as the named stop's "Stop 2 · on your left" has none.
  if (!cue.stopName) return side ? { head: sideShort(side), rest: withoutFullStop(number), side: { to: side, on: "head" } } : null;
  if (!side) return { head: cue.stopName, rest: number };
  const rest = side === "left" ? t("Stop {number} · on your left", { number: cue.stop }) : t("Stop {number} · on your right", { number: cue.stop });
  return { head: cue.stopName, rest, side: { to: side, on: "rest" } };
}

/** A stop's words on the card: "Stop 2, Union Market.", then its side where known ("Destination on your left."). */
function stopCueText(number: number, name: string | undefined, side: "left" | "right" | null): string {
  return side ? `${stopText(number, name)} ${arrivalSideWords(side)}` : stopText(number, name);
}

/**
 * Whether the line goes back at `m` over the points it came in on, 20 m either side. The API says a U-turn within a leg
 * (describe.UTURN_DEG), but not where one leg ends and the next begins, at a stop (an out-and-back's far end).
 */
function turnsBack(line: Pick<RideModel, "coordinates" | "along">, m: number): boolean {
  const lengthM = line.along[line.along.length - 1] ?? 0;
  return m >= 20 && lengthM - m >= 20 && [10, 20].every((d) => haversineM(pointAt(line, m - d), pointAt(line, m + d)) <= RETRACE_M);
}
/** Our default, unmeasured. */
const RETRACE_M = 3;

/**
 * `numbers`: a stop's number by its place in the request, where it is not that place's own (a re-route asks for
 * [here, ...the points left], so the plan's stop 3 is its point 1 then): the plan's numbers are kept (pointKinds.ts
 * plannedStopNumbers), so "stop 3" stays stop 3 on the card, the map and the cue sheet. `loop`: the ride ends where it
 * began though this line does not (a loop's re-route).
 */
export function rideModel(
  route: RouteResponse,
  vias: readonly number[] = [],
  names: ReadonlyMap<number, string> = new Map(),
  numbers: ReadonlyMap<number, number> = new Map(),
  notes: readonly RouteNote[] = [],
  loop = false,
): RideModel {
  const coordinates = route.geometry.coordinates;
  const along = lineAlong(coordinates);
  const lengthM = along.length ? along[along.length - 1] : 0;
  const toLine = measureMap(route, along);
  // The full description, every turn (the overview merges short stretches), worded as the
  // panel words it (painted lanes on busy roads as the lanes switch says, OWNER-DECISIONS 275).
  const entries = descriptionEntries(route, "full") ?? [];
  const cues: Cue[] = [];
  const stretches: RideModel["stretches"] = [];
  const passes: { point: number; atM: number }[] = [];
  let before: DescriptionEntry | null = null;
  let lastNamed: LastNamed = null;
  for (const [i, entry] of entries.entries()) {
    const fromM = toLine(entry.from_m);
    // The road the rider is on before this entry, for a hard left (HARD_LEFT_FROM_TIER): the last stretch at least
    // HARD_LEFT_STUB_M long, past a junction's short stubs.
    let offTier: number | null = null;
    for (let k = stretches.length - 1; k >= 0; k--) {
      if (stretches[k].toM - stretches[k].fromM >= HARD_LEFT_STUB_M) {
        offTier = stretches[k].tier;
        break;
      }
    }
    if (entry.kind === "stretch") stretches.push({ fromM, toM: toLine(entry.to_m), street: entry.street, tier: entry.tier, facility: entry.facility });
    // A via point (v0.7.0): its place is kept for the re-plan, but it is no cue and has no number. The rider rides on
    // through it, so the stretch after it is read against the one before, a busy road or a new trail said as anywhere
    // else (round-3 audit D29); only a stop starts afresh.
    if (entry.kind === "via" && entry.via != null && vias.includes(entry.via)) {
      passes.push({ point: entry.via, atM: fromM });
      continue;
    }
    let kind = cueKindOf(entry, before, lastNamed);
    // A road only crossed: a busy crossing where it is LTS 4, and no change of the way ridden.
    const crossed = crossesAt(entries, i, before);
    const flag = kind === "turn" ? turnFlag(entries, i, before) : null;
    if ((kind === "busy" && briefBusy(entries, i, 1)) || (kind === "calmer" && briefBusy(entries, i - 1, -1))) kind = null;
    // A bike lane that ends on the same street (D28): its own cue, or said first in a busy road's.
    const ends = (kind === null || kind === "busy") && laneEnds(entries, i, before);
    if (ends && kind === null) kind = "laneEnds";
    // With no via points a stop's number is its place in the request, or the plan's number kept through a re-route.
    const placeNumber = entry.via != null ? (numbers.get(entry.via) ?? entry.via) : undefined;
    if (kind === "stop" && vias.length && entry.via != null) {
      // Stops are numbered among themselves: the via points before this one are left out of its number.
      const point = entry.via;
      const number = numbers.get(point) ?? point - vias.filter((v) => v < point).length;
      const stopName = names.get(point);
      const side = stopSide(route, point);
      cues.push({ index: cues.length, kind, atM: fromM, text: stopCueText(number, stopName, side), ...(side ? { side } : {}), movement: null, street: entry.turn?.onto ?? entry.street ?? null, severity: entry.severity ?? entry.turn?.severity ?? null, tier: entry.tier, stop: number, point, source: entry.kind, ...(stopName ? { stopName } : {}) });
    } else if (kind !== null) {
      cues.push({
        index: cues.length,
        kind,
        atM: fromM,
        text:
          kind === "stop"
            ? stopCueText(placeNumber ?? cues.filter((c) => c.kind === "stop").length + 1, entry.via != null ? names.get(entry.via) : undefined, stopSide(route, entry.via))
            : kind === "turn" && entry.turn?.cross
              ? crossWords(entry.turn.cross)
              : kind === "turn" && entry.turn?.across
              ? acrossWords(entry.turn.across, entry.turn.movement as TurnMovement, entry.turn.onto ?? entry.street ?? null)
              : kind === "turn"
              ? turnWords((entry.turn?.movement ?? "bear_right") as TurnMovement, entry.turn?.onto ?? entry.street ?? null, entry.turn?.stay === true, entry.turn?.exit ?? null, toward(entry))
              : kind === "onto"
                ? ontoWords(entry.street as string)
                : sentenceOf(entry),
        // A flagged junction the route turns at is no crossing.
        ...(kind === "hazard" && entry.kind === "junction" && !entry.group
          ? { rideText: isTurnMovement(entry.turn?.movement) ? flaggedJunctionWords(entry.turn?.control) : crossingWords(entry.street, entry.turn?.control) }
          : {}),
        ...(flag ? { flag } : {}),
        ...(kind === "hazard" && entry.kind === "junction" && entry.group && entry.group.count > 0 ? { card: signalsCard(entry.group, sentenceOf(entry), route.preset === "mass-ride") } : {}),
        ...(entry.kind === "hazard" ? { rideText: hazardWords(entry) } : {}),
        // A stretch entered straight on at a flagged junction (D25): Ride's words, not the API's sentence.
        ...(kind === "hazard" && entry.kind === "stretch" ? { rideText: flaggedOntoWords(entry, before), junctionText: flaggedJunctionWords(entry.turn?.control) } : {}),
        ...(entry.kind === "avoid" ? { rideText: avoidWords(entry) } : {}),
        // A stretch's change and a walk in the app's own words (D14), not the API's sentence, which Plan keeps.
        ...(kind === "busy" || kind === "calmer" || kind === "unpaved"
          ? { rideText: crossed && kind === "busy" ? t("Busy crossing.") : ends ? `${laneEndsWords(null)} ${stretchWords(kind, entry)}` : stretchWords(kind, entry) }
          : {}),
        ...(kind === "laneEnds" ? { rideText: laneEndsWords(entry.street) } : {}),
        ...(kind === "walk" ? { rideText: walkWords(entry.to_m - entry.from_m), walkM: Math.max(0, entry.to_m - entry.from_m) } : {}),
        ...(entry.citation ? { citation: entry.citation } : {}),
        ...(entry.kind === "workzone" && entry.to_m === entry.from_m ? { parts: true } : {}),
        ...(kind === "turn" && entry.turn?.shape && !entry.turn.cross ? { junction: entry.turn.shape } : {}),
        ...(kind === "turn" && entry.turn?.cross ? { cross: entry.turn.cross } : {}),
        ...(kind === "turn" && entry.turn?.across && !entry.turn.cross ? { across: entry.turn.across } : {}),
        ...(kind === "turn" && entry.turn?.across && !entry.turn.cross && entry.turn.across_from
          ? { acrossFrom: entry.turn.across_from }
          : {}),
        ...(kind === "turn" && entry.turn?.over && !entry.turn.cross && !entry.turn.across ? { over: entry.turn.over } : {}),
        ...(kind === "turn" && entry.turn?.exit ? { exit: entry.turn.exit } : {}),
        ...(kind === "turn" && toward(entry) ? { toward: toward(entry) as string } : {}),
        ...(kind === "turn" && entry.turn?.stay === true && !entry.turn.cross && !entry.turn.across ? { stay: true } : {}),
        ...(kind === "turn" && !entry.turn?.cross && (entry.turn?.movement === "left" || entry.turn?.movement === "bear_left") && (offTier ?? 0) >= HARD_LEFT_FROM_TIER
          ? { hardLeft: true }
          : {}),
        // Straight on off a circle: the exit's number is what is said and drawn.
        movement: kind === "turn" ? (isTurnMovement(entry.turn?.movement) ? entry.turn.movement : "bear_right") : null,
        street: entry.turn?.onto ?? entry.street ?? null,
        ...((kind === "turn" || kind === "onto") && entry.kind === "stretch" && entry.blaze ? { blaze: entry.blaze } : {}),
        severity: entry.severity ?? entry.turn?.severity ?? null,
        ...(entry.turn?.rated_level != null ? { ratedLevel: entry.turn.rated_level } : {}),
        tier: entry.tier,
        stop: kind === "stop" ? (placeNumber ?? cues.filter((c) => c.kind === "stop").length + 1) : null,
        // Its place in the request where its number is the plan's (stopsAhead and Already done? find the point by it).
        ...(kind === "stop" && entry.via != null && placeNumber !== entry.via ? { point: entry.via } : {}),
        ...(kind === "stop" && entry.via != null && names.get(entry.via) ? { stopName: names.get(entry.via) } : {}),
        ...(kind === "stop" && stopSide(route, entry.via) ? { side: stopSide(route, entry.via) as "left" | "right" } : {}),
        source: entry.kind,
      });
    }
    // Sent onto another name at a flagged junction: the way resumed after it is said again.
    if (kind === "hazard" && entry.kind === "stretch" && !saysNothing(entry.street) && !sameStem(lastNamed?.street ?? null, entry.street!)) lastNamed = null;
    // The busy roads a path crosses straight over (the owner, 2026-11-03): "Cross Layhill Road.", drawn across it.
    for (const crossing of entry.kind === "stretch" ? (entry.crossings ?? []) : []) {
      cues.push({ index: cues.length, kind: "crossing", atM: toLine(crossing.at_m), text: crossWords(crossing.road), cross: crossing.road, movement: null, street: crossing.road, severity: null, tier: null, stop: null, source: "stretch" });
    }
    if (entry.kind === "stretch") {
      if (!crossed) before = entry;
      if (!saysNothing(entry.street) && entry.to_m - entry.from_m >= ONTO_TRAIL_MIN_M) {
        lastNamed = { street: entry.street as string, blaze: entry.blaze, toM: entry.to_m };
      }
    } else if (entry.kind === "via") {
      before = null;
      lastNamed = null;
    }
  }
  const bare = { movement: null, stop: null, tier: null } as const;
  // Each leg drawn by hand, as it starts: there are no turns to say on it.
  const drawn = drawnStretches(route, along);
  for (const { fromM, toM } of drawn) {
    const card = { head: withoutFullStop(FOLLOW_MAP), rest: noDirections(formatDistance(toM - fromM)) };
    cues.push({ ...bare, index: 0, kind: "onto", atM: Math.max(fromM, Math.min(2, lengthM)), text: `${card.rest} ${FOLLOW_MAP}`, card: { ...card, said: `${card.rest} ${FOLLOW_MAP}` }, drawnM: toM - fromM, street: null, severity: null });
  }
  // The hazards riders marked on the Mass Ride map (`mass_hazards`), said ahead as the road's own are, without the riders' reason.
  for (const span of route.mass_hazards ?? []) {
    const text = /^an unnamed road$/i.test(span.road) ? t("Rider-marked hazard.") : t("Rider-marked hazard on {road}.", { road: span.road });
    cues.push({ ...bare, index: 0, kind: "hazard", atM: toLine(span.from_m), text, street: span.road, severity: span.level === "warning" ? "red" : "orange", source: "hazard" });
  }
  // A file followed exactly against one-way traffic: the API names the streets, not where on each, so at the first of it.
  for (const { name } of route.follows_exactly ? (route.against_traffic ?? []) : []) {
    const atM = stretches.find((s) => name && s.street === name)?.fromM ?? 0;
    cues.push({ ...bare, index: 0, kind: "hazard", atM: Math.max(atM, Math.min(2, lengthM)), text: t("Part of {street} is one-way against you.", { street: name ?? t("the route") }), street: name, severity: "red", source: "hazard" });
  }
  // A crossing is inside its stretch, so an entry after the stretch (a junction, a walk) can come before it: the cues
  // in order along the line, which `step` reads them in.
  cues.sort((a, b) => a.atM - b.atM);
  // A crossing within CROSSING_NEAR_CUE_M of another cue that already names the road ("Cross Sligo Creek Parkway, then
  // ...", a busy crossing at it) is left to that cue; one that does not keeps its own (the PC check, 2026-11-03: New
  // Hampshire Avenue and Georgia Avenue went unsaid beside a "Left to stay on ...").
  const saysRoad = (other: Cue, road: string) => other.cross === road || other.across === road || other.street === road || other.text.includes(road);
  const kept = cues.filter((cue, i) => cue.kind !== "crossing" || !cues.some((other, j) => j !== i && other.kind !== "crossing" && Math.abs(other.atM - cue.atM) <= CROSSING_NEAR_CUE_M && saysRoad(other, cue.cross as string)));
  cues.length = 0;
  cues.push(...kept);
  bends(cues, { coordinates, along });
  circleEntries(cues);
  cues.forEach((cue, i) => (cue.index = i));
  joinJogs(cues);
  joinCrossings(cues);
  for (const cue of cues) {
    if (cue.kind !== "stop" || !turnsBack({ coordinates, along }, cue.atM)) continue;
    cue.turnsBack = true;
    cue.text = `${cue.text} ${t(UTURN_SAID)}`;
  }
  // A named stop's card: its name large where the arrow and directions go, its number under it (stopCardParts).
  for (const cue of cues) {
    const parts = stopCardParts(cue);
    if (parts) cue.card = { ...parts, said: cue.text };
  }
  // The route's notes (lib/routeNotes.ts; Stephen 2026-11-10, "Yes, in Ride too"): each within NOTE_NEAR_M of the line
  // is a cue where the line passes nearest it, said once early as a hazard is; one further off is on the map only.
  const noted = noteCues(notes, { coordinates, along }, lengthM);
  // A note at a turn or a stop (a dangerous junction) is put just before it, so it is said first and never left
  // behind once the rider has turned (the review, 2026-11-10).
  for (const note of noted) {
    const at = cues.find((c) => (c.kind === "turn" || c.kind === "stop") && Math.abs(c.atM - note.atM) <= NOTE_AT_TURN_M);
    if (at) note.atM = Math.max(Math.min(2, lengthM), at.atM - 1);
  }
  // After the jogs and crossings are joined. One that starts between two moves said together goes just past the
  // second: said with its "now", never holding it back.
  const steep = steepDownhills(route).map((m): Cue => ({ ...bare, index: 0, kind: "hazard", atM: Math.max(toLine(m), Math.min(2, lengthM)), text: t("Steep downhill."), street: null, severity: null, source: "hazard", steep: true }));
  for (const hill of steep) {
    const move = cues.find((c) => c.atM >= hill.atM);
    if (move?.joined) hill.atM = Math.min(move.atM + 1, lengthM);
  }
  if (noted.length || steep.length) {
    cues.push(...noted, ...steep);
    cues.sort((a, b) => a.atM - b.atM);
    cues.forEach((cue, i) => (cue.index = i));
  }
  const farSide = farSideAtEnd(route.arrival_side, entries);
  // A ride that ends where it began: its last stop turns the rider home.
  const home = lengthM > 0 && (loop || (lengthM >= LOOP_SHAPE_MIN_M && haversineM(coordinates[0], coordinates[coordinates.length - 1]) <= START_M));
  const last = home ? cues.filter((c) => c.kind === "stop").pop() : undefined;
  if (last) last.homeM = lengthM - last.atM;
  const endSide = route.arrival_side === "left" || route.arrival_side === "right" ? route.arrival_side : null;
  const endShown = endCard(endSide);
  cues.push({ index: cues.length, kind: "end", atM: lengthM, text: endWords(endSide), movement: null, street: null, severity: null, tier: null, stop: null, ...(endSide ? { side: endSide } : {}), ...(endShown ? { card: endShown } : {}), ...(farSide ? { farSide } : {}), ...(home ? { home } : {}) });
  const paceMs = route.distance_m > 0 && route.duration_s > 0 ? route.distance_m / route.duration_s : null;
  const timeline = timelineOf(route.time_marks, lengthM, route.duration_s);
  // The half steps on the line, the spans' traced metres scaled by their own end to the line, as the map and every other
  // span reader scales them (routeColours.ts, rejoin.ts): not by the description's map, whose metres are the router's
  // total, so a half step was said early or late by however much the two lengths differ (the hunt, 2026-11-08, X4).
  const spans = route.stress_spans ?? [];
  const spansEnd = spans.length ? spans[spans.length - 1].to_m : 0;
  const spanScale = spansEnd > 0 ? lengthM / spansEnd : 0;
  const halves = spans
    .filter((s) => spanScale > 0 && s.half === true && s.tier !== null && s.tier < 5)
    .map((s) => ({ fromM: s.from_m * spanScale, toM: s.to_m * spanScale, tier: s.tier as number }));
  return { coordinates, along, lengthM, cues, stretches, paceMs, ...(timeline ? { timeline } : {}), ...(vias.length ? { passes } : {}), ...(halves.length ? { halves } : {}), ...(drawn.length ? { drawn } : {}) };
}

/**
 * A note this close to a turn or a stop (metres, either side) is the turn's: put just before it (rideModel), and the
 * card leads with the turn (nextAction). Our default, unmeasured: a junction's width and a little.
 */
export const NOTE_AT_TURN_M = 40;

const FOLLOW_MAP = t("Follow the line on the map.");
const noDirections = (distance: string) => t("No directions for the next {distance}.", { distance });

/** The legs of a route drawn by hand (`drawn_legs`), from their ends in its line (`leg_ends`, the index of each). */
function drawnStretches(route: RouteResponse, along: Float64Array): { fromM: number; toM: number }[] {
  const ends = route.leg_ends ?? [];
  return (route.drawn_legs ?? []).flatMap((leg) => {
    const fromM = leg === 0 ? 0 : along[ends[leg - 1]];
    const toM = along[ends[leg]];
    return toM > fromM ? [{ fromM, toM }] : [];
  });
}

/** Beside a leg drawn by hand, off route only this far from its straight line. Our default, unmeasured. */
export const DRAWN_OFF_M = 300;

/** A closure on the route this soon after a turn is told with the turn's first warning. Our default, unmeasured. */
export const CLOSED_AFTER_TURN_M = 150;

/**
 * The turn a closure is told with: for one the route goes round (`parts`), the nearest from NOTE_AT_TURN_M before it to
 * CLOSED_AFTER_TURN_M after; for one on the route, the last at most CLOSED_AFTER_TURN_M before; null for any other cue.
 */
function closureTurn(model: Pick<RideModel, "cues">, cue: Cue): Cue | null {
  if (cue.source !== "workzone" || cue.severity !== "red") return null;
  let best: Cue | null = null;
  for (const c of model.cues) {
    if (c.kind !== "turn" || !c.movement || c.joined) continue;
    const gapM = cue.atM - c.atM;
    if (cue.parts ? gapM >= -CLOSED_AFTER_TURN_M && gapM <= NOTE_AT_TURN_M : gapM >= 0 && gapM <= CLOSED_AFTER_TURN_M) {
      if (!best || Math.abs(gapM) < Math.abs(cue.atM - best.atM)) best = c;
    }
  }
  return best;
}

/** The closure told with this turn (closureTurn), where there is one. */
export function closureAt(model: Pick<RideModel, "cues">, turn: Cue): Cue | null {
  return turn.kind === "turn" ? (model.cues.find((c) => c.source === "workzone" && closureTurn(model, c) === turn) ?? null) : null;
}

/** The cues of the notes near the line, at the line's nearest point to each (the first pass of a loop's). */
export function noteCues(notes: readonly RouteNote[], line: Pick<RideModel, "coordinates" | "along">, lengthM: number): Cue[] {
  const out: Cue[] = [];
  for (const note of notes) {
    // The nearest point itself (a tie of 1 m: a loop's two passes alike, the first).
    const at = snap(line, note.at, -Infinity, Infinity, 1);
    if (!at || at.offM > NOTE_NEAR_M) continue;
    // Never at the very start or past the end, where no cue ahead is said.
    const atM = Math.min(Math.max(at.alongM, Math.min(2, lengthM)), Math.max(0, lengthM - 1));
    out.push({ index: 0, kind: "note", atM, text: noteRideText(note), movement: null, street: null, severity: null, tier: null, stop: null, note: { kind: note.kind, text: note.text } });
  }
  return out;
}

/** Whether `progressM` is on a half step above `tier` (the model's `halves`). */
export function onHalfStep(model: RideModel, progressM: number, tier: number): boolean {
  return !!model.halves?.some((h) => h.tier === tier && progressM >= h.fromM && progressM < h.toM);
}

/**
 * The API's time marks ([fraction, seconds], routemaker.time_marks) as metres and seconds along a line of `lengthM`,
 * scaled so the end is `durationS` (the route's time also holds a walked stretch, or Mountain bike's singletrack
 * pace, which the marks leave out). Null where they are missing, out of order or carry no time.
 */
export function timelineOf(marks: readonly (readonly number[])[] | null | undefined, lengthM: number, durationS: number): { m: Float64Array; s: Float64Array } | null {
  if (!marks || marks.length < 2 || !(lengthM > 0) || !(durationS > 0)) return null;
  const last = marks[marks.length - 1][1];
  if (!(last > 0)) return null;
  const m = new Float64Array(marks.length);
  const s = new Float64Array(marks.length);
  for (let i = 0; i < marks.length; i++) {
    const [f, t] = marks[i];
    if (!Number.isFinite(f) || !Number.isFinite(t) || (i && (f < marks[i - 1][0] || t < marks[i - 1][1]))) return null;
    m[i] = Math.min(1, Math.max(0, f)) * lengthM;
    s[i] = (t / last) * durationS;
  }
  return { m, s };
}

/**
 * The route's seconds from its start to `atM` along the line: from its timeline (hills and junction waits where they
 * are, the owner 2026-10-26: "make sure intersection waits are considered too"), else at its own even pace; null
 * with neither. A junction's wait counts once the place is reached.
 */
export function secondsAt(model: RideModel, atM: number): number | null {
  const line = model.timeline;
  if (!line) return model.paceMs ? Math.max(0, atM) / model.paceMs : null;
  const { m, s } = line;
  if (atM <= m[0]) return s[0];
  if (atM >= m[m.length - 1]) return s[s.length - 1];
  // The last mark at or before atM (a wait's two marks share a place: the later one, past the wait).
  let lo = 0;
  let hi = m.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (m[mid] <= atM) lo = mid;
    else hi = mid;
  }
  const span = m[hi] - m[lo];
  return span > 0 ? s[lo] + ((s[hi] - s[lo]) * (atM - m[lo])) / span : s[lo];
}

/** The route's seconds from `fromM` to `toM` along the line (secondsAt), or null. */
export function secondsBetween(model: RideModel, fromM: number, toM: number): number | null {
  const a = secondsAt(model, fromM);
  const b = secondsAt(model, toM);
  return a === null || b === null ? null : Math.max(0, b - a);
}

/** The road crossed where it has no name (describe.CROSS_UNNAMED). */
export const CROSS_UNNAMED = "the road";

/** "Cross Redland Road.": a short path across a road between two turns (describe._crossing). */
export function crossWords(road: string): string {
  return t("Cross {road}.", { road: wayWords(road) });
}

/**
 * The ride card's arrow across a road, then the turn on its far side (the owner, 2026-10-24: "make it clear both from
 * the arrow and directions to cross the road then turn right"): for a crossing between two turns (crossWords) with the
 * turn after it, or a turn onto a path just across a road (acrossWords). A crossing on its own is "cross", straight
 * over the road; null for any other cue.
 */
export type CrossShape =
  | "cross"
  | "cross_left"
  | "cross_right"
  | "along_left"
  | "along_left_left"
  | "along_left_right"
  | "along_right"
  | "along_right_left"
  | "along_right_right";

export function crossArrow(cue: Pick<Cue, "cross" | "across" | "acrossFrom" | "over" | "then" | "movement">): CrossShape | null {
  // One turn off a path beside the road, over it (the owner, 2026-11-11, off Kenyon Street's left-side track right onto
  // Warder Street): the road drawn alongside, the turn over it, nothing after.
  if (cue.over && !cue.cross && !cue.across && (cue.movement === "left" || cue.movement === "right")) return `along_${cue.movement}`;
  const after = cue.cross ? cue.then?.[0]?.movement : cue.across ? cue.movement : undefined;
  const side = after === "left" || after === "bear_left" ? "left" : after === "right" || after === "bear_right" ? "right" : null;
  // A full turn off a way alongside the road to cross it (the owner, at West Basin Drive: "Left across
  // road then right"): the road drawn alongside, the turn over it, then the turn after it on the far side.
  const from = cue.cross ? (cue.movement === "left" || cue.movement === "right" ? cue.movement : null) : cue.across ? cue.acrossFrom ?? null : null;
  if (from) return side ? `along_${from}_${side}` : `along_${from}`;
  if (side) return `cross_${side}`;
  return cue.cross ? "cross" : null;
}

/** "Cross Saint Paul Street, then right onto Saint Paul Street bike lane.": a turn onto a path just across a road (describe._far_side_turns). */
export function acrossWords(road: string, movement: TurnMovement, street: string | null): string {
  return t("Cross {road}, then {turn}", { road: wayWords(road), turn: lowerFirst(turnWords(movement, street)) });
}

/**
 * ", then immediately bear left onto Rhode Island Avenue.": a jog's second turn, after the first; after a crossing
 * or JOG_AT_ONCE_M only ", then left onto ..." (the owner, 2026-10-20: "cross the street and turn left").
 */
function thenWords(then: JogTurn, crossing = false): string {
  const turn = lowerFirst(turnWords(then.movement, then.street, then.stay === true, then.exit ?? null, then.toward ?? null, then.sharp));
  return crossing || then.apart ? t(", then {turn}", { turn }) : t(", then immediately {turn}", { turn });
}

/** A jog's turns without their streets: "Right, then immediately bear left, then immediately left."; "Cross Redland Road, then left." after a crossing. */
export function jogShortWords(cue: Cue): string {
  const lead = cue.cross ? crossingText(cue) : turnWords(cue.movement!, null, false, cue.exit ?? null, null, cue.sharp);
  const then = (cue.then ?? []).map((turn, n) => withoutFullStop(thenWords({ ...turn, street: null, stay: false }, n === 0 && cue.cross !== undefined)));
  const short = withoutFullStop(lead) + then.join("") + fullStop();
  return cue.crossShort ? andThen(short, cue.crossShort) : short;
}

/** Whether a reminder is said in its short words (jogShortWords): more than one move, or a circle's exit. */
export function saysShort(cue: Cue): boolean {
  return !!cue.movement && (!!cue.then?.length || !!cue.crossShort || !!cue.ring);
}

/** "Cross Light Street.", or "Right, then cross Light Street." where the line bends onto the crossing (Cue.crossTurn). */
function crossingText(cue: Pick<Cue, "cross" | "crossTurn">): string {
  const cross = crossWords(cue.cross!);
  return cue.crossTurn ? andThen(turnWords(cue.crossTurn, null), cross) : cross;
}

/** One sentence of two: "Right onto A Street, then cross B Street." */
function andThen(first: string, then: string): string {
  return withoutFullStop(first) + t(", then {turn}", { turn: lowerFirst(then) });
}

/** A turn bending this far or more goes back on itself. Our default, unmeasured. */
export const SHARP_DEG = 120;
/** A crossing the line bends this far or more to start is said with the bend. Our default, unmeasured. */
export const CROSS_BEND_DEG = 60;

/**
 * The bends the words name, from the line: a turn back on itself (`sharp`), where the server's picture of the junction
 * says so or the line does over 8, 15 and 25 m each side; and a turn to start across a road (`crossTurn`), over 10 m
 * each side or half the way from the turn before or all of it to the turn after, and only the way the server turns it.
 */
function bends(cues: Cue[], line: Pick<RideModel, "coordinates" | "along">): void {
  const at = (m: number, d: number) => ((bearingDeg(pointAt(line, m), pointAt(line, m + d)) - bearingDeg(pointAt(line, m - d), pointAt(line, m)) + 540) % 360) - 180;
  let last = 0;
  const turns = cues.filter((cue) => cue.kind === "turn" && cue.movement);
  for (const [i, cue] of turns.entries()) {
    const way = cue.movement === "left" || cue.movement === "bear_left" ? -1 : 1;
    const nearM = Math.min(10, (cue.atM - last) / 2, (turns[i + 1]?.atM ?? Infinity) - cue.atM);
    last = cue.atM;
    if (cue.cross) {
      if (cue.movement === "uturn" || nearM < 4 || way * at(cue.atM, nearM) < CROSS_BEND_DEG) continue;
      cue.crossTurn = way < 0 ? "left" : "right";
      cue.text = crossingText(cue);
    } else if ((cue.movement === "left" || cue.movement === "right") && !cue.across && !cue.exit && !cue.stay) {
      const out = cue.junction?.out;
      if (out !== undefined ? way * out < SHARP_DEG : [8, 15, 25].some((d) => way * at(cue.atM, d) < SHARP_DEG)) continue;
      cue.sharp = true;
      cue.text = turnWords(cue.movement, cue.street, false, null, cue.toward ?? null, true);
    }
  }
}

/** A circle's first cue is at most this far before its exit. Our default, unmeasured. */
const RING_M = 400;

/**
 * Coming onto a named circle is said with the exit to take, "Take the 3rd exit onto Kansas Avenue Northwest at Sherman
 * Circle Northwest", in place of "Right onto Sherman Circle Northwest"; the forks that keep to the circle are not said,
 * and at the exit only "Exit now onto Kansas Avenue Northwest."
 */
function circleEntries(cues: Cue[]): void {
  const dropped = new Set<Cue>();
  cues.forEach((off, i) => {
    if (!off.exit?.circle) return;
    const ring: Cue[] = [];
    for (let k = i - 1; k >= 0 && off.atM - cues[k].atM <= RING_M; k--) {
      const cue = cues[k];
      if (cue.kind === "stop" || ((cue.kind === "turn" || cue.kind === "onto") && cue.street !== off.exit.circle)) break;
      if (cue.kind === "turn" || cue.kind === "onto") ring.push(cue);
    }
    const on = ring.pop();
    if (!on || on.cross || on.across) return;
    ring.forEach((cue) => dropped.add(cue));
    Object.assign(on, { kind: "turn", movement: on.movement ?? "bear_right", text: off.text, street: off.street, exit: off.exit, ring: true });
    delete on.stay;
    delete on.sharp;
    if (off.flag) on.flag ??= off.flag;
    off.joined = true;
  });
  if (dropped.size) cues.splice(0, cues.length, ...cues.filter((cue) => !dropped.has(cue)));
}

/**
 * A road crossed within CROSSING_NEAR_CUE_M after a turn is said in the turn's own sentence, "Right onto A Street, then
 * cross B Street.": on its own it came as the rider was on it, or not at all. At most JOG_TURNS moves in all.
 */
function joinCrossings(cues: Cue[]): void {
  for (let i = cues.length - 2; i >= 0; i--) {
    const turn = cues[i];
    const crossing = cues[i + 1];
    if (turn.kind !== "turn" || !turn.movement || turn.across || turn.then?.length || !crossing.cross || crossing.thenCross) continue;
    const bend = (cue: Cue) => (cue.crossTurn ? 1 : 0);
    const moves = 2 + bend(turn) + bend(crossing) + (crossing.then?.length ?? 0);
    if (moves > JOG_TURNS || crossing.atM - turn.atM > CROSSING_NEAR_CUE_M) continue;
    turn.thenCross = crossingText(crossing);
    const short = jogShortWords(crossing);
    crossing.joined = true;
    // Told with the turns before it that lead to this one, while there is room.
    for (let k = i, more = moves; k >= 0 && more <= JOG_TURNS; k--, more += 1 + (cues[k] ? bend(cues[k]) : 0)) {
      const lead = cues[k];
      if (k < i && !lead.then?.length) break;
      lead.text = andThen(lead.text, crossing.text);
      lead.crossShort = short;
      if (crossing.flag) lead.flag ??= crossing.flag;
      if (!lead.joined) break;
    }
  }
}

/**
 * A jog: each turn within JOG_M after the one before (up to JOG_TURNS in all) is said with the first, its text
 * "Right onto 6th Street, then immediately bear left onto ...". The later turns are kept (`joined`) for the card and
 * the courses, each with the turns still after it (`phasesFor`, `step`).
 */
function joinJogs(cues: Cue[]): void {
  for (let i = 0; i + 1 < cues.length; i++) {
    const first = cues[i];
    if (first.kind !== "turn" || first.joined || first.ring || !first.movement || first.across) continue;
    const jog = [first];
    for (let k = i + 1; k < cues.length && jog.length < JOG_TURNS - (first.crossTurn ? 1 : 0); k++) {
      const next = cues[k];
      // A crossing is never said as a turn after another: it leads its own cue, with the turn after it. A turn across a
      // road already says two things: the turn after it keeps its own cue.
      if (next.kind !== "turn" || !next.movement || next.cross || next.across) break;
      if (next.atM - jog[jog.length - 1].atM > JOG_M) break;
      jog.push(next);
      if (next.ring) break;
    }
    if (jog.length < 2) continue;
    const plain = jog.map((cue) => withoutFullStop(cue.text));
    jog.forEach((cue, j) => {
      if (j > 0) cue.joined = true;
      const after = jog.slice(j + 1);
      if (!after.length) return;
      // A compound move takes its hardest part's level (the owner, 2026-11-15).
      const worst = Math.max(...[cue, ...after].map((c) => c.ratedLevel ?? 0));
      if (worst) cue.ratedLevel = worst;
      cue.then = after.map((t, n) => ({ movement: t.movement!, street: t.street, ...(t.atM - (after[n - 1] ?? cue).atM >= JOG_AT_ONCE_M ? { apart: true } : {}), ...(t.sharp ? { sharp: true } : {}), ...(t.exit ? { exit: t.exit } : {}), ...(t.stay ? { stay: true } : {}), ...(t.toward ? { toward: t.toward } : {}) }));
      cue.flag ??= after.find((c) => c.flag)?.flag;
      if (!cue.flag) delete cue.flag;
      cue.text = plain[j] + cue.then.map((t, n) => withoutFullStop(thenWords(t, n === 0 && cue.cross !== undefined))).join("") + fullStop();
    });
    i += jog.length - 1;
  }
}

/** Each known hazard's name and what to do, for Ride (hazardWords). */
function hazardWhat(kind: string): string {
  if (kind === "rails") return t("rails in the road");
  if (kind === "atv") return t("shared with ATVs and dirt bikes");
  if (kind === "ferry") return t("ferry");
  return t("cobblestones");
}

function hazardAdvice(kind: string): string {
  if (kind === "rails") return t("Cross them square on, a wheel can drop into the groove.");
  if (kind === "atv") return t("A trail permit may be required.");
  if (kind === "ferry") return t("Check times, fare and bike rules.");
  return t("Bumpy, and slippery when wet.");
}

/**
 * Ride's line for a known road hazard, from its kinds: what and where, then what to do, with no miles along the route.
 * An older server sends no kinds: its sentence is cut instead (roadHazardWords).
 */
function hazardWords(entry: DescriptionEntry): string {
  if (!entry.kinds?.length) return roadHazardWords(entry.text);
  const street = entry.street ?? "an unnamed road";
  const what = entry.kinds.map(hazardWhat).join(t(" and "));
  const head = t("{what} on {road}", { what, road: street === "an unnamed road" ? t("an unnamed road") : street });
  const advice = entry.kinds.map(hazardAdvice);
  return [head.charAt(0).toUpperCase() + head.slice(1) + fullStop(), ...advice].join(" ");
}

/**
 * Ride's short line for a known road hazard (v0.10.0), from the directions' sentence ("Rails in the road on H
 * Street Northeast, 0.4 to 1.2 mi (...): cross them square on, ..."): "Rails in the road on H Street Northeast.
 * Cross them square on, a wheel can drop into the groove.", said "In 500 feet, rails in the road on ...".
 */
export function roadHazardWords(text: string): string {
  // The server words it in the rider's language (routemaker.lang): "Rieles en la calle en ..., 0.4 a 1.2 mi".
  const m = /^(.*?) (on|en) (.*?), (?:(?:at|en) [\d.]+|[\d.]+ (?:to|a) [\d.]+) (?:mi|km) \([^)]*\): (.*)$/.exec(text);
  if (!m) return text;
  return `${m[1]} ${m[2]} ${m[3]}. ${m[4].charAt(0).toUpperCase()}${m[4].slice(1)}`;
}

/** Which cues a verbosity level says unprompted (plan section 3's table; Quiet: arrival only). */
export function says(level: Verbosity, cue: Pick<Cue, "kind" | "tier" | "severity"> & Pick<Partial<Cue>, "source" | "note">): boolean {
  if (cue.kind === "stop" || cue.kind === "end") return true;
  if (level === "quiet") return false;
  if (level === "full") return true;
  // A route note: the stoker hears its cautions, as the flagged junctions.
  if (cue.kind === "note") return cue.note?.kind === "caution";
  // Stoker: turns, red and orange junctions, walking, and the start of LTS 4 and Avoid stretches; not a bike lane's end
  // (D28), which is the captain's to act on.
  if (cue.kind === "turn" || cue.kind === "walk") return true;
  if (cue.kind === "hazard") return cue.source === "hazard" || cue.severity === "orange" || cue.severity === "red" || cue.severity === "avoid";
  if (cue.kind === "busy") return (cue.tier ?? 0) >= 4;
  return false;
}

/** A cue that warns of danger, which nothing may drop unsaid: a flagged junction or road, a walk, a bike lane's end, a caution. */
export function isWarning(cue: Pick<Cue, "kind"> & Pick<Partial<Cue>, "note">): boolean {
  return cue.kind === "hazard" || cue.kind === "busy" || cue.kind === "walk" || cue.kind === "laneEnds" || (cue.kind === "note" && cue.note?.kind === "caution");
}

// ---- The rider's place on the line ---------------------------------------------------------------

const M_PER_DEG_LAT = 111_195;

export interface Snap {
  /** Metres along the line. */
  alongM: number;
  /** Metres from the fix to the line there. */
  offM: number;
  point: LonLat;
}

/**
 * The nearest point of the line to `p` among the segments that overlap [fromM, toM] along it; among
 * points within `tieM` of the nearest (a loop's start and finish, an out-and-back's two passes), the one
 * nearest `preferM` along: by default the first along, the one a ride reaches first; during a ride, where
 * the rider is expected to be, so the way back of an out-and-back is not taken for the way out. Null on a
 * line of fewer than two vertices.
 */
export function snap(
  model: Pick<RideModel, "coordinates" | "along">,
  p: LonLat,
  fromM = -Infinity,
  toM = Infinity,
  tieM = 15,
  preferM = -Infinity,
): Snap | null {
  const { found, best } = nearPoints(model, p, fromM, toM);
  if (!found.length) return null;
  const tied = found.filter((s) => s.offM <= best + tieM);
  if (preferM === -Infinity) return tied.sort((a, b) => a.alongM - b.alongM)[0];
  return tied.sort((a, b) => Math.abs(a.alongM - preferM) - Math.abs(b.alongM - preferM) || a.alongM - b.alongM)[0];
}

/** The nearest point of each segment of the line overlapping [fromM, toM] to `p`, and the nearest distance of all. */
export function nearPoints(model: Pick<RideModel, "coordinates" | "along">, p: LonLat, fromM: number, toM: number): { found: Snap[]; best: number } {
  const { coordinates: c, along } = model;
  const found: Snap[] = [];
  let best = Infinity;
  if (c.length < 2) return { found, best };
  const kx = M_PER_DEG_LAT * Math.cos((p[1] * Math.PI) / 180);
  const ky = M_PER_DEG_LAT;
  for (let i = 1; i < c.length; i += 1) {
    if (along[i] < fromM || along[i - 1] > toM) continue;
    const ax = (c[i - 1][0] - p[0]) * kx;
    const ay = (c[i - 1][1] - p[1]) * ky;
    const bx = (c[i][0] - p[0]) * kx;
    const by = (c[i][1] - p[1]) * ky;
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    // The part of the segment inside the window: a segment that straddles its edge is cut there.
    const span = along[i] - along[i - 1];
    const tLo = span > 0 ? Math.max(0, (fromM - along[i - 1]) / span) : 0;
    const tHi = span > 0 ? Math.min(1, (toM - along[i - 1]) / span) : 1;
    let t = len2 > 0 ? -(ax * dx + ay * dy) / len2 : 0;
    t = Math.max(tLo, Math.min(tHi, t));
    const ex = ax + t * dx;
    const ey = ay + t * dy;
    const off = Math.sqrt(ex * ex + ey * ey);
    const alongM = along[i - 1] + t * span;
    if (off < best) best = off;
    found.push({ alongM, offM: off, point: [c[i - 1][0] + t * (c[i][0] - c[i - 1][0]), c[i - 1][1] + t * (c[i][1] - c[i - 1][1])] });
  }
  return { found, best };
}

/**
 * The passes of the line (up to `toM` along it) near `p`, first along first: the nearest point of each, among the points within `tieM`
 * of the nearest of all (an out-and-back's way out and way back, a loop's start and finish). Points closer along the
 * line than PASS_GAP_M are one pass.
 */
export function passesNear(model: Pick<RideModel, "coordinates" | "along">, p: LonLat, tieM = 15, toM = Infinity): Snap[] {
  const { found, best } = nearPoints(model, p, -Infinity, toM);
  const tied = found.filter((s) => s.offM <= best + tieM).sort((a, b) => a.alongM - b.alongM);
  const passes: Snap[] = [];
  let lastM = -Infinity;
  for (const s of tied) {
    const last = passes[passes.length - 1];
    if (last && s.alongM - lastM < PASS_GAP_M) {
      if (s.offM < last.offM) passes[passes.length - 1] = s;
    } else passes.push(s);
    lastM = s.alongM;
  }
  return passes;
}

/** Degrees clockwise from north from `a` to `b` (flat). */
export function bearingDeg(a: LonLat, b: LonLat): number {
  const kx = M_PER_DEG_LAT * Math.cos((a[1] * Math.PI) / 180);
  const deg = (Math.atan2((b[0] - a[0]) * kx, (b[1] - a[1]) * M_PER_DEG_LAT) * 180) / Math.PI;
  return (deg + 360) % 360;
}

/** The difference between two bearings, 0 to 180 degrees. */
export function bearingGap(a: number, b: number): number {
  return Math.abs(((((a - b) % 360) + 540) % 360) - 180);
}

/** The line's bearing at `m` along it, over 10 m either side. */
function lineBearing(model: Pick<RideModel, "coordinates" | "along">, m: number): number {
  return bearingDeg(pointAt(model, m - 10), pointAt(model, m + 10));
}

/** The point `m` metres along the line. */
export function pointAt(model: Pick<RideModel, "coordinates" | "along">, m: number): LonLat {
  const { coordinates: c, along } = model;
  if (c.length === 0) return [0, 0];
  if (m <= 0 || c.length === 1) return c[0];
  const last = c.length - 1;
  if (m >= along[last]) return c[last];
  let lo = 0;
  let hi = last;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (along[mid] <= m) lo = mid;
    else hi = mid;
  }
  const span = along[hi] - along[lo];
  const t = span > 0 ? (m - along[lo]) / span : 0;
  return [c[lo][0] + t * (c[hi][0] - c[lo][0]), c[lo][1] + t * (c[hi][1] - c[lo][1])];
}

// ---- The ride's state and its step ---------------------------------------------------------------

export interface RideFix {
  point: LonLat;
  /** The browser's 68% radius, metres; 0 or less where it gave none. */
  accuracyM: number;
  /** Metres a second from the browser, or null. */
  speedMs: number | null;
  /** Degrees clockwise from north, or null. */
  headingDeg: number | null;
  /** The clock, ms. */
  at: number;
}

export type Phase = "advance" | "prepare" | "ahead" | "now" | "arrive";

export interface RideEvent {
  /** "way": which way to walk (lib/walkCues.ts footStep). */
  kind: "cue" | "off-route" | "back-on-route" | "replan" | "alongside" | "way";
  /** What is said: US units only (plan Q4), no metric. */
  spoken: string;
  /** "now" cues and leaving the route interrupt (an assertive region; the voice drops what was queued). */
  urgent: boolean;
  /** A jog's later turn at "now": urgent, but after the turn before is said, not over it (lib/rideOutput.ts). */
  after?: boolean;
  cue?: Cue;
  phase?: Phase;
  /** A safety warning just past the turn, said with its "now" (WARNING_WITH_TURN_M). */
  warned?: Cue;
  /** The turn said in a stop's sentence (STOP_THEN_TURN_S): its own warning, for a stop passed by because marked done. */
  turn?: RideEvent;
  /**
   * The same cue said again from `progressM` (review RIDE-4): a polite cue the throttle holds back up to POLITE_GAP_MS
   * is built when it is said, with the distance then, not when it was made; null once the rider is at or past the turn
   * (its "now" says it). Only on cues that give a distance.
   */
  respoken?: (progressM: number) => string | null;
}

export interface RideState {
  /** Metres along the line, or null before the first good fix. */
  progressM: number | null;
  /** The last fix, any quality: the marker. */
  fix: RideFix | null;
  /** The last fix good enough for cues (POOR_FIX_M): where a re-plan starts from. */
  goodFix: RideFix | null;
  /** The last good fix's time, for the window's growth over a gap. */
  goodAt: number | null;
  speedMs: number;
  /** Metres from the line at the last good fix. */
  offM: number;
  /** Phases said, per cue index. */
  said: Record<number, Phase[]>;
  /** Off route, and since when. */
  off: boolean;
  offSince: number | null;
  offCount: number;
  /** Off route and near the line far ahead: the fixes so far, and the last one's place along it. */
  rejoin: { count: number; alongM: number } | null;
  /** Arrived at the end. */
  arrived: boolean;
  /** Near the end with a turn or a busy road still ahead (END_HELD_MS): since when. */
  endHeldAt?: number;
  /** The turn cue (its index) whose "Continue on ... for ..." was said last (D27); absent before any. */
  reassured?: number;
  /** Not yet placed while the direction of travel is unknown (firstPlace): the first such fix, to measure movement from. */
  placing?: { point: LonLat; at: number };
  /**
   * First placed off the line, part way along, and not yet ridden JOINED_M along it: `progressM` is only the line's
   * nearest point then, so while off it the whole line is looked at, the start included (a ride joined from elsewhere).
   */
  away?: boolean;
  /** Where along the line the ride was first placed: one placed near its end arrives only after riding on. */
  fromM?: number;
  /** The farthest progress since the ride was placed or came back on route (WRONG_WAY_M). */
  furthestM?: number;
  /** Off route because the rider rode the line backwards: where along it they are now. */
  backAtM?: number;
  /** Off route but on its line, and how many fixes in a row have gone back along it (wrongWay). */
  backing?: { alongM: number; count: number };
  /** Riding a parallel way beside the line (ALONGSIDE_M): followed along it, not off route, no cues until back on. */
  alongside?: boolean;
  /**
   * Before the line's start and riding to it (a re-route's U-turn made): metres to it. Neither off route nor alongside;
   * `turned` stays, so the U-turn is not shown again on the way over the start.
   */
  toStartM?: number;
  turned?: boolean;
  /**
   * Off the line before its start (`towardStart`): `on`, riding to it. `markM`, the farthest from it so far (once `on`, the
   * nearest); `count`, the fixes in a row coming back; `fromM`, how far from it the rider was at first.
   */
  back?: { on: boolean; markM: number; count: number; fromM: number };
  /** The turn (its index) the rider seems to have ridden past without making (missedTurn): no later turn is shown or warned of. */
  missed?: number;
  /** Far from the line with only rough fixes (OFF_SURE_M): since when, and `unsure` once that has lasted UNSURE_MS. */
  unsureSince?: number;
  unsure?: boolean;
  /** The last good fix's place along the line, wherever it was (the way moved, for `alongside` without a heading). */
  alongAtM?: number;
  /**
   * Weak GPS: where the ride is reckoned to be now, carried on along the line at the last speed (estimateStep). Never
   * progress itself: a good fix places the rider afresh and clears it.
   */
  estM?: number;
  /** On foot (lib/walkCues.ts footStep): the way to set off was said; and off the line, the nearest to it and when, then `said`. */
  headed?: boolean;
  strayed?: { metres: number; at: number; said?: boolean };
  /** Weak GPS: the phases said as estimates (estimateStep), kept apart from `said` until a good fix. */
  estSaid?: Record<number, Phase[]>;
}

export function startState(): RideState {
  return { progressM: null, fix: null, goodFix: null, goodAt: null, speedMs: 0, offM: 0, said: {}, off: false, offSince: null, offCount: 0, rejoin: null, arrived: false };
}

/** How far off the line counts as off route for a fix of this accuracy (plan section 4). */
export function offThreshold(accuracyM: number): number {
  return Math.min(OFF_MAX_M, Math.max(OFF_MIN_M, OFF_ACCURACY_FACTOR * Math.max(accuracyM, 0)));
}

/** A sentence without its full stop, as each script writes it: ".", the Chinese and Japanese "。", "।", "።". */
export function withoutFullStop(text: string): string {
  return text.replace(/[.。।።]$/u, "");
}

export function lowerFirst(text: string): string {
  return text ? text[0].toLowerCase() + text.slice(1) : text;
}

/**
 * Whether a cue's words lead with the app's own template ("Left onto ...", "Busy road on ...", "Walk your bike ...",
 * "Busy crossing at ..."), so "In 500 feet, {cue}" may lower its first letter: decided by the cue's kind, never by
 * matching its text (D14: a street-led sentence came out "massachusetts Avenue", "uS 29"). A work zone's sentence can
 * lead with the road's own name ("Connecticut Avenue marked closed ahead."), so it keeps its capital where it starts with
 * it ("Going around a closure on Oak Street." does not).
 */
function leadsWithTemplate(cue: Pick<Cue, "kind"> & Pick<Partial<Cue>, "source" | "street">, text: string): boolean {
  if (cue.kind === "hazard") return cue.source !== "workzone" || !cue.street || !text.startsWith(cue.street);
  return cue.kind === "turn" || cue.kind === "onto" || cue.kind === "crossing" || cue.kind === "busy" || cue.kind === "calmer" || cue.kind === "unpaved" || cue.kind === "laneEnds" || cue.kind === "walk" || cue.kind === "note";
}

/** A cue's words placed after "In 500 feet, ": the first letter lowered only where it is the app's template. */
export function inSentence(cue: Pick<Cue, "kind"> & Pick<Partial<Cue>, "source" | "street">, text: string): string {
  return leadsWithTemplate(cue, text) ? lowerFirst(text) : text;
}

const METRIC_BRACKET = /\s\((?:about |unos )?[\d.,]+(?: (?:to|a) [\d.,]+)? (?:km|m|km\/h)\)/g;
const US_BRACKET = /\s\((?:about |unos )?[\d.,]+(?: (?:to|a) [\d.,]+)? (?:mi|ft|mph|miles?|millas?|feet|pies)\)/g;
/** A speed `unitsFirst` leaves as written, "10 mph (about 16 km/h)": said in metric mode as "about 16 km/h". */
const MPH_ABOUT_KMH = /(?<![\w.,])[\d.,]+ mph \(((?:about|unos) [\d.,]+ km\/h)\)/g;

/**
 * Speech says one unit, the rider's first, and drops the twin the screen keeps in brackets: " (90 m)" and
 * " (0.6 to 1.9 km)" in US mode, " (300 ft)" and " (1.1 mi)" in metric mode (the words are in metric order by then,
 * `unitsFirst`). "(LTS 1)" kept.
 */
export function withoutMetric(text: string): string {
  // Turned first here too, so words kept from before a switch back to US during a ride are said in US units.
  if (!metricFirst()) return unitsFirst(text).replace(METRIC_BRACKET, "");
  // Turned first, so words kept from before the rider chose metric are said in metric too.
  return unitsFirst(text).replace(MPH_ABOUT_KMH, "$1").replace(US_BRACKET, "");
}

/**
 * A cue's words as said: no metric, and no "(LTS 3)" (D14; the owner, 2026-10-15: "LTS is just extra noise, we can
 * see it"), which an API sentence a hazard is still read from can carry. Nor a group of crossings' severity,
 * "(Very high stress junctions)", where its count of heavy-traffic roads already says so (audit D33; the owner,
 * 2026-10-28: yes). A group with no heavy-traffic road (red from LTS 3.5) and a "(Higher stress junctions)" group
 * keep it: nothing else in them says so. The screen keeps all of them.
 */
export function spokenText(text: string): string {
  const said = withoutMetric(text).replace(/\s\(LTS \d(?: or Avoid)?\)/g, "");
  return /heavy-traffic road|tráfico pesado/.test(said)
    ? said.replace(/\s\(Very high stress junctions\)|\s\(intersecciones de estrés muy alto\)/g, "")
    : said;
}

/** A cue's words, as shown (`spoken` false: the card's, with the metric) or as said; a walk's distance in the voice's own words. */
export function cueWords(cue: Pick<Cue, "kind" | "text"> & Pick<Partial<Cue>, "rideText" | "walkM" | "drawnM">, spoken: boolean): string {
  if (cue.drawnM !== undefined && spoken) return `${noDirections(spokenDistance(cue.drawnM))} ${FOLLOW_MAP}`;
  if (cue.kind === "walk" && cue.walkM !== undefined) return walkWords(cue.walkM, spoken);
  const text = cue.rideText ?? cue.text;
  return spoken ? spokenText(text) : text;
}

/**
 * What is said for a cue at a phase, `distanceM` before it (US units only). `first`: nothing was said for this cue
 * yet (a ride that starts, or a GPS gap that ends, inside the prepare distance has no advance warning).
 */
export function cueSpoken(cue: Cue, phase: Phase, distanceM: number, first = phase === "advance" || phase === "ahead"): string {
  if (cue.kind === "end") {
    // Lowered but where the language leads with the dock's name.
    if (phase === "advance" && cue.dock) {
      const text = t("Dock at {place}.", { place: "~" }).startsWith("~") ? cue.text : lowerFirst(cue.text);
      return t("In {distance}, {cue}", { distance: spokenDistance(distanceM), cue: text });
    }
    // A destination across a busy road, said early (D26).
    if (phase === "advance" && cue.farSide) {
      return t("In {distance}, the destination is across {street}, on your left.", { distance: spokenDistance(distanceM), street: wayWords(cue.farSide) });
    }
    if (cue.home) return HOME_REACHED_SAID;
    // The side, where known: the cue's own, else its text's last sentence ("Destination on your right.").
    const side = cue.side ? arrivalSideWords(cue.side) : (["left", "right"] as const).map(arrivalSideWords).find((words) => cue.text.endsWith(words));
    return side ? `${t(ARRIVED_SAID)} ${side}` : t(ARRIVED_SAID);
  }
  if (cue.kind === "stop") {
    // Turned back at the stop: said ahead too, "In 500 feet, stop 1, then make a U-turn."
    if (phase === "advance") return t("In {distance}, {cue}", { distance: spokenDistance(distanceM), cue: lowerFirst(andThen(stopText(cue.stop ?? 0, cue.stopName), t(UTURN_SAID))) });
    // Short where more comes after it.
    const reached = cue.turnsBack || cue.homeM !== undefined ? stopText(cue.stop ?? 0, cue.stopName) : cue.stopName ? t("You have reached stop {stop}, {name}.", { stop: cue.stop ?? "", name: cue.stopName }) : t("You have reached stop {stop}.", { stop: cue.stop ?? "" });
    // Its side, where the router gives it (round-2 audit D17), in the end cue's words.
    return [reached, cue.side ? arrivalSideWords(cue.side) : "", cue.turnsBack ? t(UTURN_SAID) : "", cue.homeM !== undefined ? homeSaid(cue.homeM) : ""].filter(Boolean).join(" ");
  }
  // A walk's crossing (lib/walkCues.ts walkCrossingWords, a turn cue with no movement): its own words at "now".
  if (phase === "now" && cue.kind === "turn" && !cue.movement) return cueWords(cue, true);
  if (phase === "now" && cue.kind === "crossing" && cue.cross) return t("Cross {road} now.", { road: wayWords(cue.cross) });
  // A walk begun: what is left of it.
  if (cue.kind === "walk" && cue.walkM !== undefined && distanceM <= 0) return walkWords(Math.max(0, cue.walkM + distanceM), true);
  // A drawn leg the ride starts on, or nearly: no "In 10 feet".
  if (cue.drawnM !== undefined && distanceM < NOW_M) return cueWords(cue, true);
  // Held until what comes before it is passed (step): there by then.
  if ((cue.kind === "calmer" || cue.kind === "onto") && distanceM < NOW_M) return cueWords(cue, true);
  if (phase === "now" && cue.thenCross) return andThen(cueSpoken({ ...cue, thenCross: undefined }, phase, distanceM, first), cue.thenCross);
  if (phase === "now" && cue.movement) {
    if (cue.ring) return jogShortWords(cue);
    if (cue.cross && cue.crossTurn) return andThen(t(TURN_SENTENCES[cue.crossTurn].nowAlone), crossWords(cue.cross));
    // A jog's turns are said one at a time at "now" (the owner, 2026-10-26: "go step by step at the intersection").
    if (cue.cross) return t("Cross {road} now.", { road: wayWords(cue.cross) });
    if (cue.across && cue.movement !== "uturn")
      return t("Cross {road} now, then {turn}", { road: wayWords(cue.across), turn: lowerFirst(turnWords(cue.movement, cue.street)) });
    if (cue.movement === "uturn") return t("Make a U-turn now.");
    if (cue.exit) return cue.street && !saysNothing(cue.street) ? t("Exit now onto {street}.", { street: wayWords(cue.street) }) : t("Exit now.");
    const sentences = TURN_SENTENCES[cue.movement];
    // A fork on the same trail: not "now onto" the trail the rider is already on (its name was said before). A bear
    // there is "Keep right now.", the verb its advance cue used in Spanish too ("Manténgase a la derecha"; round-2
    // audit D22(d), the owner approved the banked changes 2026-10-27 7:52 PM ET: "make the banked changes").
    if (cue.stay && "stayNow" in sentences) return t(sentences.stayNow);
    if (cue.toward) return t(sentences.now, { street: pathWords(cue.street, cue.toward) });
    const named = cue.street && !cue.stay && (leadsOn(cue.street) || !saysNothing(cue.street));
    return named ? t(sentences.now, { street: wayWords(cue.street!) }) : t(sentences.nowAlone);
  }
  // A turn at a flagged junction says so in its first warning only, unless it leads into heavy traffic, the one warning then; "now" is the turn alone.
  const busy = cue.kind === "turn" && cue.flag !== t("Heavy traffic.") && (cue.severity === "orange" || cue.severity === "red") && first;
  // A jog's reminder about 10 s out is its turns without the streets, said at the advance cue and on the card, so the
  // urgent "now" does not cut off its last turns; in full when it is the first thing said for the cue.
  const text = phase === "prepare" && !first && saysShort(cue) ? jogShortWords(cue) : cueWords(cue, true);
  const flags = [busy ? t(cue.cross ? "Busy crossing." : "Busy junction.") : "", first ? cue.flag : ""].filter((f, i, all) => f && all.indexOf(f) === i);
  const said = t("In {distance}, {cue}", { distance: spokenDistance(distanceM), cue: inSentence(cue, text) });
  return [said, ...flags].join(" ");
}

/**
 * The phases a cue is said at, at a level, farthest first, with their thresholds at a speed. A jog's later turn
 * has "now" only, which `step` says once the rider is past the turn before.
 */
export function phasesFor(level: Verbosity, cue: Cue, speedMs: number, onFoot = false): { phase: Phase; withinM: number }[] {
  if (!says(level, cue)) return [];
  const v = Math.max(speedMs, MIN_SPEED_MS);
  const advance =
    cue.hardLeft && !onFoot
      ? Math.max(HARD_LEFT_MIN_M, HARD_LEFT_ADVANCE_S * v)
      : Math.max(onFoot ? WALK_ADVANCE_MIN_M : ADVANCE_MIN_M, ADVANCE_S * v);
  // A destination across a busy road (D26), or a dock: said early too, at every level that says more than arrival.
  if (cue.kind === "end" && (cue.farSide || cue.dock) && level !== "quiet") return [{ phase: "advance", withinM: advance }, { phase: "arrive", withinM: ARRIVE_M }];
  if (cue.kind === "stop" && cue.turnsBack && level !== "quiet") return [{ phase: "advance", withinM: advance }, { phase: "arrive", withinM: ARRIVE_M }];
  if (cue.kind === "stop" || cue.kind === "end") return [{ phase: "arrive", withinM: ARRIVE_M }];
  // A road crossed just after a turn: the turn's sentence says it (joinCrossings).
  if (cue.joined && cue.cross) return [];
  const prepare = onFoot ? Math.max(WALK_PREPARE_MIN_M, PREPARE_S * Math.min(v, WALK_PACE_MAX_MS)) : Math.max(PREPARE_MIN_M, PREPARE_S * v);
  const ahead = Math.max(STOKER_MIN_M, STOKER_S * v);
  const now = Math.max(onFoot ? WALK_NOW_M : NOW_M, NOW_S * v);
  if (cue.joined) return [{ phase: "now", withinM: now }];
  if (level === "stoker") {
    // One warning ahead, and "now" at a turn (plan Q6: the stoker braces for the lean).
    return cue.kind === "turn" ? [{ phase: "ahead", withinM: ahead }, { phase: "now", withinM: now }] : [{ phase: "ahead", withinM: ahead }];
  }
  if (cue.kind === "turn") {
    return [
      { phase: "advance", withinM: advance },
      { phase: "prepare", withinM: prepare },
      { phase: "now", withinM: now },
    ];
  }
  // A road a path crosses (2026-11-03): said once, about 10 s out, close enough to act on and never stacked on a turn's.
  if (cue.kind === "crossing") return [{ phase: "prepare", withinM: prepare }];
  // A hazard, a walk, a stretch's change: said once, early.
  return [{ phase: "advance", withinM: advance }];
}

/**
 * Off route, a parallel way is taken up only this far along the line past where the rider left it: the window an on-route
 * fix is looked for in, so no stop is jumped (farther on takes REJOIN_FIXES fixes, as rejoining does).
 */
export const ALONGSIDE_AHEAD_M = WINDOW_AHEAD_M;

/**
 * Whether this fix is riding a parallel way (ALONGSIDE_M): within that of the line, going its way (the browser's heading,
 * else the way moved since the last good fix) and not behind where the rider was on it (off route, nor more than
 * ALONGSIDE_AHEAD_M past it). Stopped alongside (a red light), no direction: still alongside. Never from a rough fix.
 */
function alongsideOf(model: RideModel, state: RideState, fix: RideFix, found: Snap, accuracy: number): boolean {
  if (found.offM > ALONGSIDE_M || accuracy > OFF_SURE_M || state.progressM === null) return false;
  if (found.alongM < state.progressM - BACK_TOLERANCE_M) return false;
  if (state.off && found.alongM > state.progressM + ALONGSIDE_AHEAD_M) return false;
  const heading = browserHeading(fix);
  if (heading !== null) return bearingGap(heading, lineBearing(model, found.alongM)) <= ALONGSIDE_DEG;
  // No heading from the browser: the way moved since the last good fix, along the line and away from it.
  const was = state.alongAtM;
  const alongM = was === undefined ? 0 : found.alongM - was;
  if (standingStill(fix) || was === undefined || Math.hypot(alongM, found.offM - state.offM) < 1) return !!state.alongside;
  return alongM > 0 && Math.abs(found.offM - state.offM) <= alongM * Math.tan((ALONGSIDE_DEG * Math.PI) / 180);
}

/** Riding to the line's start: going within this many degrees of the way to it (our default, unmeasured). */
export const TO_START_DEG = 60;
/** ...and this much nearer to it than the farthest the rider got, or 1.5 x the fix's accuracy; half that where the heading says so too (our default, unmeasured). */
export const TO_START_M = 10;

/**
 * Whether the rider, not yet on the line, is riding to its start: turned round as a re-route asked, from up to
 * ALONGSIDE_M past where it was planned from (an answer takes 4-15 s). Going the line's way too, but no parallel way.
 * Sure (`on`) only after two fixes in a row and TO_START_M: slowly ridden away, GPS noise alone brings one fix nearer.
 */
function towardStart(state: RideState, fix: RideFix, found: Snap, accuracyM: number): RideState["back"] {
  const offM = found.offM;
  if (state.progressM === null || state.progressM > 1 || found.alongM > START_M || offM > ALONGSIDE_M || offM <= offThreshold(accuracyM)) return undefined;
  const was = state.back ?? { on: false, markM: Math.max(offM, state.offM), count: 0, fromM: offM };
  const { on, markM, count } = was;
  if (standingStill(fix) || accuracyM > OFF_SURE_M) return was;
  const heading = browserHeading(fix);
  const headed = heading === null ? null : bearingGap(heading, bearingDeg(fix.point, found.point)) <= TO_START_DEG;
  const sureM = Math.max(TO_START_M, OFF_ACCURACY_FACTOR * accuracyM);
  // Turned away again: as sure of that as of coming back.
  if (on) return offM - markM >= (headed === false ? sureM / 2 : sureM) ? { on: false, markM: offM, count: 0, fromM: offM } : { ...was, markM: Math.min(markM, offM) };
  const nearerM = markM - offM;
  const coming = (headed ?? nearerM >= sureM / 2) ? count + 1 : 0;
  if (coming >= 2 && nearerM >= (headed ? sureM / 2 : sureM)) return { ...was, on: true, markM: offM, count: coming };
  return { ...was, markM: Math.max(markM, offM), count: coming };
}

/**
 * The turn the rider seems to have ridden straight past: half the off-route distance from the line on a sure fix, and no
 * farther along it past the turn than twice that. The place on the line stays at a missed turn's corner, so the card
 * went on to the next turn as if this one had been made, for the 15-19 s before off route is sure. Only the card and the
 * warnings wait on it: off route is not taken sooner, which a parallel way, a wide junction or drifting GPS would set off.
 * Not where the rider goes the way the line does after the turn (a wide road or a path beside it, drawn 16-26 m off).
 */
function missedTurn(model: RideModel, progressM: number, offM: number, accuracyM: number, fix: RideFix): number | undefined {
  if (model.onFoot || offM <= offThreshold(accuracyM) / 2) return undefined;
  let last: Cue | undefined;
  for (const cue of model.cues) {
    if (cue.atM > progressM + MISSED_BEFORE_M) break;
    if (cue.kind === "turn" && cue.movement && !isStartUTurn(cue)) last = cue;
  }
  if (!last || progressM - last.atM > 2 * offM) return undefined;
  const heading = browserHeading(fix);
  if (heading === null) return last.index;
  const [before, after] = [last.atM - 11, Math.max(progressM, last.atM + 11)].map((m) => bearingGap(heading, lineBearing(model, m)));
  return after <= ALONGSIDE_DEG && after < before ? undefined : last.index;
}
/** A turn this little ahead of the rider's place on the line may be the one missed (GPS noise at the corner). */
const MISSED_BEFORE_M = 5;

/** The sentences for leaving and rejoining the route (plan section 3: said once, gently). */
export const OFF_ROUTE_SAID = t("Off the planned route. Finding a new way.");
export const OFF_ROUTE_KEPT_SAID = t("Off the planned route.");
export const BACK_ON_ROUTE_SAID = t("Back on the planned route.");
/** Riding back along the route: said as such, with what to do where no new way is looked for. */
export const WRONG_WAY_SAID = t("Wrong way on this route.");
export const TURN_BACK = `${WRONG_WAY_SAID} ${t("Make a U-turn.")}`;

/** Off the route by riding back along it, and still on its line. */
export function wrongWay(state: Pick<RideState, "off" | "offM" | "backAtM" | "backing">): boolean {
  return state.off && ((state.backAtM !== undefined && state.offM <= OFF_MIN_M) || (state.backing?.count ?? 0) >= REJOIN_FIXES);
}

/** Near fixes in a row along the line far ahead, counting this one (each at least 2 m farther on). */
function rejoinCount(state: RideState, found: Snap): number {
  return state.rejoin === null || found.alongM <= state.rejoin.alongM + 2 ? 1 : state.rejoin.count + 1;
}

/** The browser says the rider is standing still (PLACE_STILL_MS). */
function standingStill(fix: RideFix): boolean {
  return fix.speedMs !== null && Number.isFinite(fix.speedMs) && fix.speedMs < PLACE_STILL_MS;
}

/** The browser's heading, where the rider goes fast enough for it to be one (PLACE_HEADING_MIN_MS); else null. */
function browserHeading({ headingDeg, speedMs }: RideFix): number | null {
  return headingDeg !== null && speedMs !== null && Number.isFinite(headingDeg + speedMs) && speedMs >= PLACE_HEADING_MIN_MS ? headingDeg : null;
}

/**
 * The rider's direction of travel: the browser's heading when moving, else the way moved since `from`; null if unknown,
 * or standing still (GPS drift at rest is no direction; 2026-11-05 review).
 */
function travelHeading(from: { point: LonLat } | undefined, fix: RideFix, accuracyM: number): number | null {
  if (standingStill(fix)) return null;
  const heading = browserHeading(fix);
  if (heading !== null) return heading;
  if (from && haversineM(from.point, fix.point) >= Math.max(PLACE_MOVED_M, accuracyM)) return bearingDeg(from.point, fix.point);
  return null;
}

/**
 * Where a ride not yet placed starts on the line (review 2026-11-04 P2), or "hold" to wait for the direction of travel
 * ("wait": the same, with the movement measured afresh from this fix). Near the start, the start (a loop's return leg
 * passes it too), unless another pass goes through it too (a figure-eight from home, a second loop): then as below.
 * Away from it (Resume, Undo after End ride, Start pressed part way) on one pass of the line, that pass; on more than
 * one (an out-and-back's way out and way back), the one whose bearing matches the way the rider is going, held until
 * that is known. A loop's last stretch ridden toward its start is held until the start (a ride started part way round,
 * not one about to arrive). Off the line beside more than one pass (a cafe set back from the street), held until on the
 * line; else the nearest point of all, as before.
 */
function firstPlace(model: RideModel, state: RideState, fix: RideFix, accuracyM: number): Snap | "hold" | "wait" | null {
  const threshold = offThreshold(accuracyM);
  const start = model.coordinates[0];
  const end = model.coordinates[model.coordinates.length - 1];
  const loop = !!start && !!end && haversineM(start, end) <= START_M;
  const nearLoopEnd = (s: Snap) => loop && model.lengthM - s.alongM < END_PART_WAY_M;
  const heading = travelHeading(state.placing, fix, accuracyM);
  // The pass whose bearing matches the way the rider is going; "wait" when that crosses them all (riding out to the line;
  // joined from off the line, `away`, even the only one: the rider may be crossing it on the way to the start).
  const byHeading = (passes: Snap[], h: number): { pick: Snap; gap: number } | "wait" => {
    const gaps = passes.map((s) => bearingGap(lineBearing(model, s.alongM), h));
    const gap = Math.min(...gaps);
    if ((passes.length > 1 || state.away) && gap >= PLACE_ACROSS_DEG) return "wait";
    return { pick: passes.find((_, i) => gaps[i] <= gap + PLACE_SAME_DEG)!, gap };
  };
  if (start && haversineM(fix.point, start) <= START_M) {
    // The first pass's own nearest point: a re-route's answer that took a while finds the rider some way along it already.
    const atStart = passesNear(model, fix.point, 15, WINDOW_AHEAD_M)[0];
    // A held ride takes the start once on the line there; a first fix takes it at once (Start at the start)...
    if (atStart && (!state.placing || atStart.offM <= threshold)) {
      // ...unless the line passes the start again, other than as a loop's finish: then by the way the rider goes.
      const others = passesNear(model, fix.point).filter((s) => s.alongM > WINDOW_AHEAD_M && !nearLoopEnd(s) && s.offM <= threshold);
      if (!others.length) return atStart;
      if (heading === null) return "hold";
      const by = byHeading([atStart, ...others], heading);
      return by === "wait" ? by : by.pick;
    }
  }
  const passes = passesNear(model, fix.point);
  if (!passes.length) return null;
  const nearest = Math.min(...passes.map((s) => s.offM));
  if (nearest > threshold) return passes.length > 1 && nearest <= PLACE_HOLD_OFF_M ? "wait" : snap(model, fix.point);
  if (heading === null) return passes.length > 1 || passes.some(nearLoopEnd) ? "hold" : passes[0];
  const by = byHeading(passes, heading);
  if (by === "wait") return by;
  return nearLoopEnd(by.pick) && by.gap < 90 ? "hold" : by.pick;
}

/**
 * Whether the automatic re-plan under way (`autoTicket`, while it is the latest `ticket`) is dropped at this ride state:
 * once back on the planned route, its late answer never replaces the route the rider is riding (2026-11-04 review).
 * One asked on the line to replace a rough route found on the phone (`upgrade`) still counts until arrival.
 */
export function voidsAutoReplan(state: RideState, autoTicket: number | null, ticket: number, upgrade = false): boolean {
  return !state.off && (!upgrade || state.arrived) && autoTicket !== null && autoTicket === ticket;
}

/**
 * The progress a re-plan counts from (Detour, Re-plan from here, Road closed): the ride's, or, not yet placed (held for
 * the direction of travel), the first pass of the line near `here`. Never the start: the stops before the rider are done.
 */
export function heldProgressM(model: RideModel, state: RideState, here: LonLat): number {
  if (state.progressM !== null) return state.progressM;
  return passesNear(model, here)[0]?.alongM ?? 0;
}

/**
 * Whether the ride's first fix is away from its start (START_NEAR_M) and off its line, so the start becomes the first
 * stop. On the line part way along is no such start: that rider has joined the route, and the stops behind them are
 * asked about (lib/rideStops.ts restartStops). A poor fix (POOR_FIX_M) or a line with no length decides nothing.
 */
export function startsAway(model: Pick<RideModel, "coordinates" | "along">, fix: RideFix): boolean {
  const accuracy = fix.accuracyM > 0 ? fix.accuracyM : 0;
  const start = model.coordinates[0];
  if (accuracy > POOR_FIX_M || model.coordinates.length < 2 || !start) return false;
  if (haversineM(fix.point, start) < START_NEAR_M) return false;
  const on = snap(model, fix.point);
  return on === null || on.offM > offThreshold(accuracy);
}

/** Said when a ride starts away from its start: the way there comes first. */
export const START_FIRST_SAID = t("Not near the start: going there first.");
/** Back within START_NEAR_M of the start on the way there (any entrance of a big place): the planned route from here. */
export const START_REACHED_SAID = t("You are at the start of the ride.");
/**
 * The question asked then (Stephen, 2026-11-06: "they should be given the option of going to the start or to reroute
 * from there, such as if they are already on the route"): StartFirstDialog's words, said as it opens.
 */
export const START_ASK_HEADING = t("Not near the start");
export const START_ASK_LEAD = t("Go to the start first, or join the route from here?");
export const START_ASK_START = t("Go to the start");
export const START_ASK_JOIN = t("Join from here");
/** ...and where they are on the way of the trip's first train or bus, past its first stop (onBoardStep.ts maybeAboard). */
export type AboardKind = "bus" | "train" | "ferry";
const ABOARD_ASK: Record<AboardKind, string> = { bus: t("Are you on the bus?"), train: t("Are you on the train?"), ferry: t("Are you on the ferry?") };
/** The question's title and words. With no start to ride to (`start` false), only whether they are aboard is asked. */
export function startAsk(aboard: AboardKind | null, start: boolean): { heading: string; lead: string } {
  const board = aboard ? ABOARD_ASK[aboard] : "";
  return start || !board ? { heading: START_ASK_HEADING, lead: board ? `${START_ASK_LEAD} ${board}` : START_ASK_LEAD } : { heading: board, lead: "" };
}

/**
 * One fix into the ride: the new state and what to say. `replan` says whether a new way is looked for
 * automatically when the rider leaves the route (plan Q5: yes, after the gate), which only changes the
 * sentence. A poor fix (worse than POOR_FIX_M) moves the marker only.
 */
export function step(
  model: RideModel,
  state: RideState,
  fix: RideFix,
  level: Verbosity,
  replan = true,
): { state: RideState; events: RideEvent[] } {
  const next: RideState = { ...state, fix, said: state.said };
  const events: RideEvent[] = [];
  const accuracy = fix.accuracyM > 0 ? fix.accuracyM : 0;
  if (accuracy > POOR_FIX_M || state.arrived) {
    // Held near the end, then only rough fixes (indoors): arrived all the same.
    const end = model.cues[model.cues.length - 1];
    if (!state.arrived && !state.off && end?.kind === "end" && state.endHeldAt !== undefined && fix.at - state.endHeldAt >= END_HELD_MS) {
      next.arrived = true;
      events.push({ kind: "cue", spoken: cueSpoken(end, "arrive", 0), urgent: true, after: true, cue: end, phase: "arrive" });
    }
    return { state: next, events };
  }

  next.goodFix = fix;
  delete next.estM;
  delete next.toStartM;
  // What was said as an estimate counts as said, but a turn's "now": the real one comes at the turn (estimateStep).
  if (state.estSaid) {
    const merged: Record<number, Phase[]> = { ...state.said };
    for (const [index, phases] of Object.entries(state.estSaid)) {
      const kept = phases.filter((p) => p !== "now");
      merged[Number(index)] = [...new Set([...(merged[Number(index)] ?? []), ...kept])];
    }
    state = { ...state, said: merged };
    next.said = merged;
    delete next.estSaid;
  }

  // Where on the line: a window round the last progress, growing over a gap in the fixes; among two
  // passes of the same street, the one nearest where the rider is expected to be by now.
  let found: Snap | null;
  // Not on the line yet (`away`): placed afresh at each fix, by the first fix's rules.
  const placing = !!state.away && state.backAtM === undefined && (state.off || state.offCount > 0 || state.unsureSince !== undefined);
  if (state.progressM === null || placing) {
    // The first fix (firstPlace): held, with nothing said, while the direction of travel is needed and not yet known.
    let placed = firstPlace(model, state, fix, accuracy);
    if (placed === "hold" || placed === "wait") {
      const near = state.progressM === null ? null : snap(model, fix.point);
      if (!near || near.offM <= offThreshold(accuracy)) {
        // Standing still, or off the line or crossing it: the way the rider goes is measured from here on.
        next.placing = placed === "wait" || standingStill(fix) || !state.placing ? { point: fix.point, at: fix.at } : state.placing;
        next.goodAt = fix.at;
        // On the line at last, on which pass not yet known: held as a first fix there is, no longer off route.
        if (near && placed === "hold") {
          if (state.off && level === "full") events.push({ kind: "back-on-route", spoken: BACK_ON_ROUTE_SAID, urgent: false });
          return { state: { ...startState(), fix, goodFix: fix, goodAt: fix.at, speedMs: state.speedMs, placing: next.placing, away: true }, events };
        }
        return { state: next, events };
      }
      placed = near;
    }
    found = placed;
  } else if (state.off && state.backAtM !== undefined) {
    // Off for riding the line backwards: followed along it from where the rider now is.
    const gapS = state.goodAt === null ? 0 : Math.max(0, (fix.at - state.goodAt) / 1000);
    found = snap(model, fix.point, state.backAtM - WINDOW_BEHIND_M - FAST_MS * gapS, Infinity, 15, state.backAtM);
  } else if (state.off) {
    // Off route: back on anywhere ahead (or just behind), however far the detour went.
    found = snap(model, fix.point, state.progressM - WINDOW_BEHIND_M, Infinity, 15, state.progressM);
  } else {
    const gapS = state.goodAt === null ? 0 : Math.max(0, (fix.at - state.goodAt) / 1000);
    const expected = state.progressM + Math.max(state.speedMs, MIN_SPEED_MS) * gapS;
    found = snap(model, fix.point, state.progressM - WINDOW_BEHIND_M, state.progressM + WINDOW_AHEAD_M + FAST_MS * gapS, 15, expected);
  }
  // Off the window entirely (a long gap) or a first fix away from the start: the whole line.
  if (found === null) found = snap(model, fix.point);
  if (found === null) return { state: next, events };

  // Speed: the browser's where it gives one, else from progress over time, smoothed.
  let measured: number | null = fix.speedMs !== null && Number.isFinite(fix.speedMs) && fix.speedMs >= 0 ? fix.speedMs : null;
  if (measured === null && state.progressM !== null && state.goodAt !== null && fix.at > state.goodAt) {
    measured = Math.abs(found.alongM - state.progressM) / ((fix.at - state.goodAt) / 1000);
  }
  if (measured !== null) next.speedMs = Math.min(MAX_SPEED_MS, state.speedMs + SPEED_SMOOTHING * (Math.min(measured, MAX_SPEED_MS) - state.speedMs));
  next.goodAt = fix.at;
  next.offM = found.offM;
  next.alongAtM = found.alongM;

  // Off route: far from the line for OFF_FIXES good fixes over OFF_MS; back within half the threshold clears it.
  // Beside a leg drawn by hand, a straight line over the streets the rider is on: off route only well away from it.
  const threshold = model.drawn?.some((d) => found.alongM >= d.fromM && found.alongM <= d.toM) ? DRAWN_OFF_M : offThreshold(accuracy);
  // A sure fix, one near the line, or off route already: no longer unsure (set again below while it lasts).
  delete next.unsureSince;
  delete next.unsure;
  const back = towardStart(state, fix, found, accuracy);
  if (back) next.back = back;
  else delete next.back;
  // Ridden away again without reaching the start: its U-turn is still to make.
  if (state.back?.on && back && !back.on) delete next.turned;
  if (!state.off) {
    if (found.offM > threshold && accuracy > OFF_SURE_M) {
      // Too rough to tell: the count stands as it was. Lasting UNSURE_MS, the rider is told so (unsure), not re-routed.
      next.unsureSince = state.unsureSince ?? fix.at;
      if (fix.at - next.unsureSince >= UNSURE_MS) next.unsure = true;
    } else if (back?.on) {
      next.offCount = 0;
      next.offSince = null;
      delete next.alongside;
      next.toStartM = found.offM;
      next.turned = true;
    } else if (found.offM > threshold && !back?.count && state.progressM !== null && alongsideOf(model, state, fix, found, accuracy)) {
      // A parallel way, going the line's way: followed, never off route (ALONGSIDE_M), said once.
      next.offCount = 0;
      next.offSince = null;
      if (!state.alongside && level !== "quiet") events.push({ kind: "alongside", spoken: OFF_ROUTE_KEPT_SAID, urgent: false });
      next.alongside = true;
      next.progressM = Math.max(state.progressM, found.alongM);
      next.furthestM = Math.max(state.furthestM ?? state.progressM, next.progressM);
    } else if (found.offM > threshold) {
      delete next.alongside;
      next.offCount = state.offCount + 1;
      next.offSince = state.offSince ?? fix.at;
      // Coming back to the start, it seems (`towardStart`): given as long again to be sure of it.
      const waitMs = back && (back.count > 0 || found.offM < back.fromM) ? 2 * OFF_MS : OFF_MS;
      if (next.offCount >= OFF_FIXES && fix.at - next.offSince >= waitMs) {
        next.off = true;
        if (level !== "quiet") events.push({ kind: "off-route", spoken: replan ? OFF_ROUTE_SAID : OFF_ROUTE_KEPT_SAID, urgent: true });
      }
    } else {
      next.offCount = 0;
      next.offSince = null;
      // Back on the line only within half the threshold, as off route clears: GPS jitter at its edge never says it again.
      if (found.offM <= threshold / 2) delete next.alongside;
    }
    // Progress moves only while on the line: an excursion does not drag it along a parallel street.
    if (state.progressM === null || (placing && found.offM <= threshold)) {
      next.progressM = found.alongM;
      next.fromM = found.alongM;
      next.furthestM = found.alongM;
      delete next.placing;
      if (found.offM > threshold && found.alongM > WINDOW_BEHIND_M) next.away = true;
    } else if (found.offM <= threshold) {
      const progress = Math.max(found.alongM, state.progressM - BACK_TOLERANCE_M);
      const furthest = Math.max(state.furthestM ?? state.progressM, progress);
      next.furthestM = furthest;
      // Backwards along one pass of the line that a later pass runs the other way (an out-and-back's way out, after a
      // stop at its far end, or turned back a little short of it): forward along that later pass, from here. Only as far
      // on as the rider has come back plus LATER_PASS_SLACK_M, so the turn is near that pass's own far end: turning back
      // on a lollipop's stem is the wrong way, never a jump past the whole loop to the way home (2026-11-05 review).
      const later =
        furthest - progress >= WRONG_WAY_M
          ? passesNear(model, fix.point).find(
              (s) =>
                s.alongM > furthest &&
                s.alongM - furthest <= furthest - found.alongM + LATER_PASS_SLACK_M &&
                s.offM <= threshold &&
                bearingGap(lineBearing(model, s.alongM), lineBearing(model, found.alongM)) > 90,
            )
          : undefined;
      if (later) {
        next.progressM = later.alongM;
        next.furthestM = later.alongM;
      } else if (!next.off && furthest - progress >= WRONG_WAY_M) {
        // Ridden back along the line a block or more: the wrong way. Off route, with progress kept where they turned
        // (wayBack and a re-plan count from there); back on once riding forward along the line again.
        next.off = true;
        next.offSince ??= fix.at;
        next.offCount = Math.max(next.offCount, OFF_FIXES);
        next.progressM = furthest;
        next.backAtM = found.alongM;
        next.rejoin = null;
        if (level !== "quiet") events.push({ kind: "off-route", spoken: replan ? `${WRONG_WAY_SAID} ${REPLAN_FINDING}` : TURN_BACK, urgent: true });
      } else next.progressM = progress;
    }
  } else if (back?.on && state.backAtM === undefined) {
    // Turned round late, already taken as off route: followed to the start, so no new re-route is needed.
    next.rejoin = null;
    next.off = false;
    next.offCount = 0;
    next.offSince = null;
    next.toStartM = found.offM;
    next.turned = true;
  } else if (found.offM > threshold && state.backAtM === undefined && alongsideOf(model, state, fix, found, accuracy)) {
    // Off on the way over to a parallel way, now riding it the line's way: followed alongside, no longer off, so a
    // re-route under way is dropped (voidsAutoReplan) and none pulls the rider back.
    next.rejoin = null;
    next.off = false;
    next.offCount = 0;
    next.offSince = null;
    next.alongside = true;
    next.progressM = Math.max(state.progressM ?? found.alongM, found.alongM);
    next.furthestM = Math.max(state.furthestM ?? next.progressM, next.progressM);
  } else if (found.offM > threshold / 2) {
    next.rejoin = null;
    // Off the line it was ridden backwards on, never joined: the whole line again.
    if (state.away && found.offM > threshold) delete next.backAtM;
  } else if (state.backAtM !== undefined && rejoinCount(state, found) < REJOIN_FIXES) {
    // The wrong way: back on only after REJOIN_FIXES fixes in a row riding forward along the line.
    next.rejoin = { count: rejoinCount(state, found), alongM: found.alongM };
    next.backAtM = found.alongM;
  } else if (
    state.progressM !== null &&
    (found.alongM - state.progressM > WINDOW_AHEAD_M || (placing && found.alongM > START_M && state.progressM - found.alongM > WINDOW_AHEAD_M)) &&
    rejoinCount(state, found) < REJOIN_FIXES
  ) {
    // Near the line far ahead: back on only after REJOIN_FIXES fixes in a row riding along it. Not yet joined, far behind the
    // nearest point first taken too, but at the start at once.
    next.rejoin = { count: rejoinCount(state, found), alongM: found.alongM };
  } else {
    next.rejoin = null;
    next.off = false;
    next.offCount = 0;
    next.offSince = null;
    next.progressM = found.alongM;
    next.furthestM = found.alongM;
    if (state.away) {
      next.fromM = found.alongM;
      delete next.placing;
    }
    delete next.backAtM;
    // Full only: the stoker hears leaving the route once (plan section 3), quiet nothing.
    if (level === "full") events.push({ kind: "back-on-route", spoken: BACK_ON_ROUTE_SAID, urgent: false });
  }
  // Off it, but riding back along it: the wrong way (wrongWay).
  delete next.backing;
  if (next.off && found.offM <= threshold / 2) {
    const was = state.backing;
    const movedM = was ? found.alongM - was.alongM : 0;
    next.backing = { alongM: found.alongM, count: !was || movedM > 2 ? 0 : movedM < -2 ? was.count + 1 : was.count };
  }
  if (next.away && !next.off && next.progressM !== null) {
    // On it behind the nearest point first taken: the turns from here on are all still to be said.
    if (state.progressM !== null && state.progressM - next.progressM > BACK_TOLERANCE_M) state = { ...state, said: {} };
    if ((next.furthestM ?? 0) - (next.fromM ?? 0) >= JOINED_M) delete next.away;
  }
  // A rough fix neither finds a missed turn nor clears one.
  if (next.off || next.alongside || next.toStartM !== undefined || next.progressM === null) delete next.missed;
  else if (accuracy <= OFF_SURE_M) {
    const missed = missedTurn(model, next.progressM, found.offM, accuracy, fix);
    // A later turn's "now" was said: the card goes on with the voice.
    if (missed === undefined || model.cues.some((c) => c.index > missed && c.kind === "turn" && state.said[c.index]?.includes("now"))) delete next.missed;
    else next.missed = missed;
  }
  if (next.off || next.progressM === null) return { state: next, events };

  // The cues: the first not yet done, at most one sentence per fix.
  const progress = next.progressM;
  const said: Record<number, Phase[]> = { ...state.said };
  for (const cue of model.cues) {
    let phases = phasesFor(level, cue, next.speedMs, model.onFoot);
    // Told in its turn's sentence, unless the turn's "now" was never said (a gap in GPS): then on its own.
    if (cue.joined && cue.cross && !said[cue.index] && says(level, cue)) phases = phasesFor(level, { ...cue, cross: undefined }, next.speedMs, model.onFoot);
    const done = said[cue.index] ?? [];
    if (phases.every((p) => done.includes(p.phase))) continue;
    if (isStartUTurn(cue) && next.turned) {
      said[cue.index] = phases.map((p) => p.phase);
      continue;
    }
    // Before the line's start, only its U-turn: every other distance would be counted from the start, not the rider.
    if (progress <= 1 && found.offM > threshold && !next.alongside && !isStartUTurn(cue)) break;
    // Told with its turn, which is still ahead or just made.
    if (cue.source === "workzone") {
      const turn = closureTurn(model, cue);
      if (turn && cue.atM - progress > -PASSED_M && turn.atM - progress > -PASSED_M && !phasesFor(level, turn, next.speedMs, model.onFoot).every((p) => said[turn.index]?.includes(p.phase))) continue;
    }
    const distance = cue.atM - progress;
    // Alongside (a parallel way): only stops and the end are said; a turn on the line is held, then dropped once passed.
    if (next.alongside && cue.kind !== "stop" && cue.kind !== "end") {
      if (distance < -PASSED_M) said[cue.index] = phases.map((p) => p.phase);
      continue;
    }
    // Beside a drawn leg, its end is reached at the place itself, not level with it; one passed holds nothing back.
    if ((cue.kind === "stop" || cue.kind === "end") && distance >= -PASSED_M && found.offM > offThreshold(accuracy) && model.drawn?.some((d) => cue.atM > d.fromM + 1 && cue.atM <= d.toM + 1)) break;
    if (cue.kind === "end") {
      // The end: along the line within ARRIVE_M of it, and the fix itself near it (a loop's
      // start is its end too, so the line's measure decides, not the distance to the point).
      const left = model.lengthM - progress;
      // Never on a first fix near the end (review 2026-11-04 P2): a ride placed that near it arrives only after riding on,
      // ARRIVE_RIDDEN_M or half the way left, whichever is less. A whole line within ARRIVE_M is its own end.
      const from = next.fromM;
      const arrivable =
        from === undefined || model.lengthM <= ARRIVE_M || model.lengthM - from >= END_PART_WAY_M || (progress > from && progress - from >= Math.min(ARRIVE_RIDDEN_M, (model.lengthM - from) / 2));
      // A turn or a busy road still to cross first: not there yet, unless off the line or END_HELD_MS on.
      const endM = model.lengthM - END_TURN_M;
      const toMake = left <= ARRIVE_M && found.offM <= threshold && model.cues.some((c) => (c.kind === "turn" || c.kind === "crossing") && c.atM < endM && (c.cross || c.across ? Math.min(c.atM + CROSSED_M, model.lengthM - END_CROSSED_M) : Math.min(c.atM + TURNED_M, endM)) > progress);
      if (toMake) next.endHeldAt = state.endHeldAt ?? fix.at;
      else delete next.endHeldAt;
      if (toMake && fix.at - next.endHeldAt! < END_HELD_MS) break;
      if (left <= ARRIVE_M && arrivable) {
        said[cue.index] = phases.map((p) => p.phase);
        next.arrived = true;
        // After the turn's "now" being said, not over it (the cue bench: arrival cut "Right now onto Balfour Court" off).
        events.push({ kind: "cue", spoken: cueSpoken(cue, "arrive", 0), urgent: true, after: true, cue, phase: "arrive" });
      } else if ((cue.farSide || cue.dock) && !done.includes("advance")) {
        // A destination across a busy road (D26), or a dock: said once within its advance distance, but never stacked on the
        // cue before (the last turn's "now"): only FAR_SIDE_GAP_M past it, and dropped within FAR_SIDE_LAST_M.
        const early = phases.find((p) => p.phase === "advance");
        const before = model.cues[cue.index - 1];
        if (early && left <= early.withinM) {
          if (left < FAR_SIDE_LAST_M) said[cue.index] = ["advance"];
          else if (!before || progress - before.atM >= FAR_SIDE_GAP_M) {
            said[cue.index] = ["advance"];
            const lengthM = model.lengthM;
            const respoken = (at: number) => (lengthM - at > ARRIVE_M ? cueSpoken(cue, "advance", lengthM - at) : null);
            events.push({ kind: "cue", spoken: cueSpoken(cue, "advance", left), urgent: false, cue, phase: "advance", respoken });
          }
        }
      }
      break;
    }
    // A walk is not passed until its end nears: started in it, or its words lost, it is said with what is left.
    if (distance < -Math.max(PASSED_M, (cue.walkM ?? 0) - PASSED_M)) {
      // Passed before it was said (a gap, or the ride started past it): dropped, never said late.
      said[cue.index] = phases.map((p) => p.phase);
      continue;
    }
    // A road a path crosses is said only about 10 s out: one not yet near holds back no cue after it (a turn's or a
    // hazard's earlier warning).
    if (cue.kind === "crossing" && distance > phases[0].withinM) continue;
    // Calmer riding is not said before a crossing or a junction on the way to it: held until the rider is past it.
    if (cue.kind === "calmer" && model.cues.some((c) => c.atM > progress && c.atM <= cue.atM + 1 && (c.kind === "hazard" || c.kind === "crossing" || !!c.cross))) continue;
    // A jog's later turn waits until the rider is past the turn before: step by step at the junction.
    // The turn before is the nearest earlier cue that is not a route note: a note put between the jog's turns (or just
    // before the second) must not hold its "now" back to the junction itself (the v0.25.0 review).
    if (cue.joined) {
      let before = cue.index - 1;
      while (before > 0 && model.cues[before].kind === "note") before -= 1;
      if (progress < model.cues[before].atM) break;
    }
    // The nearest phase whose threshold is reached; any farther one is then skipped, not said late.
    const reached = phases.filter((p) => distance <= p.withinM);
    if (!reached.length) break;
    const nowPhase = cue.kind === "turn" ? phases.find((p) => p.phase === "now") : undefined;
    const lateM = nowPhase ? nowPhase.withinM + SAID_LATE_S * next.speedMs : cue.kind === "crossing" ? NOW_M : 0;
    const early = !!nowPhase && !done.length && distance <= lateM && distance > nowPhase.withinM;
    const phase = early ? nowPhase : reached[reached.length - 1];
    const urgent = phase.phase === "now" || phase.phase === "arrive";
    // The turn before seems missed: this one's warning waits until the rider is seen to have made it.
    if (!urgent && next.missed !== undefined && cue.index > next.missed) break;
    if (phase.phase === "now" && next.missed !== undefined && cue.index > next.missed) delete next.missed;
    if (!done.includes(phase.phase)) {
      const first = done.length === 0;
      const after = model.cues[cue.index + 1];
      const warned =
        cue.kind === "turn" && phase.phase === "now" && after && isWarning(after) && says(level, after) && !said[after.index]?.length && after.atM - cue.atM <= WARNING_WITH_TURN_M
          ? after
          : first
            ? closureSaidWith(model, cue, level, said)
            : undefined;
      const crossed = cue.thenCross && phase.phase === "now" ? model.cues.find((c) => c.index > cue.index && c.joined && c.cross) : undefined;
      if (crossed) said[crossed.index] = ["now"];
      if (warned) said[warned.index] = phasesFor(level, warned, next.speedMs, model.onFoot).map((p) => p.phase);
      events.push({
        kind: "cue",
        spoken: warned ? `${cueSpoken(cue, phase.phase, distance, first)} ${warned.junctionText ?? cueWords(warned, true)}` : cueSpoken(cue, phase.phase, distance, first),
        urgent,
        ...(warned ? { warned } : {}),
        // A jog's later turn, a "now" given early at the turn before, and reaching a stop wait for the turn being said
        // instead of cutting it off.
        ...(cue.joined || phase.phase === "arrive" || (early && model.cues.some((c) => c.kind === "turn" && c.index < cue.index && c.atM > progress - PASSED_M)) ? { after: true } : {}),
        // A turn's or a hazard's "In 500 feet, ..." (a stop's own is said on reaching it, with no distance).
        ...(phase.phase === "arrive" && cue.kind === "stop" ? { respoken: (at: number) => stopRespoken(cue, at) } : {}),
        ...(!urgent && !(phase.phase === "arrive" && cue.kind === "stop") ? { respoken: (at: number) => (cue.atM - at > lateM ? `${cueSpoken(cue, phase.phase, cue.atM - at, first)}${warned ? ` ${cueWords(warned, true)}` : ""}` : warned && warned.atM > at ? cueWords(warned, true) : cue.steep && at - cue.atM < PASSED_M ? cueWords(cue, true) : cue.walkM !== undefined && walkLeftM(cue, at) >= PASSED_M ? walkWords(walkLeftM(cue, at), true) : null) } : {}),
        cue,
        phase: phase.phase,
      });
    }
    said[cue.index] = phases.slice(0, phases.indexOf(phase) + 1).map((p) => p.phase);
    // A turn straight after the stop, the stop's sentence taking the time its own warning would.
    const onward = cue.kind === "stop" ? cueAfter(model, cue) : undefined;
    const event = events[events.length - 1];
    if (onward?.kind === "turn" && onward.movement && event?.cue === cue && event.phase === "arrive") {
      const steps = phasesFor(level, onward, next.speedMs, model.onFoot).filter((p) => p.phase !== "now");
      const nowM = phasesFor(level, onward, next.speedMs, model.onFoot).find((p) => p.phase === "now")?.withinM ?? 0;
      const metres = onward.atM - progress;
      const step = steps[steps.length - 1];
      if (step && !said[onward.index]?.length && metres > nowM && metres - nowM <= (STOP_THEN_TURN_S + (cue.turnsBack ? UTURN_SAID_S : 0)) * next.speedMs) {
        said[onward.index] = steps.map((p) => p.phase);
        // "Stop 2, Union Market, then left onto ...", without the name, then without the turn, where the turn's "now" would
        // come before its end and cut it off. Turned back at the stop: "Stop 1, then make a U-turn, then left."
        const alone = stopText(cue.stop ?? 0, undefined);
        const then = (said: string, turns: readonly string[]) => turns.reduce((all, turn) => withoutFullStop(all) + t(", then {turn}", { turn: lowerFirst(turn) }), said);
        const back = cue.turnsBack ? [t(UTURN_SAID)] : [];
        const turns = cue.turnsBack ? [...back, jogShortWords(onward)] : [cueWords(onward, true)];
        const fits = (text: string) => text.length / SPOKEN_PER_S <= (metres - nowM) / next.speedMs;
        event.spoken = [then(stopText(cue.stop ?? 0, cue.stopName), turns), then(alone, turns)].find(fits) ?? then(alone, back);
        // Said late, behind another sentence: with its turn only while that is still to come.
        const whole = event.spoken;
        event.respoken = (at) => (onward.atM - at > nowM ? whole : stopRespoken(cue, at));
        event.turn = {
          kind: "cue",
          spoken: cueSpoken(onward, step.phase, metres, true),
          urgent: false,
          respoken: (at) => (onward.atM - at > nowM ? cueSpoken(onward, step.phase, onward.atM - at, true) : null),
          cue: onward,
          phase: step.phase,
        };
      }
    }
    // A stop is passed once reached; the next cue waits for the next fix.
    break;
  }
  next.said = said;
  const reassure = level === "full" && !events.length && !next.arrived && !next.alongside ? reassurance(model, progress, state.reassured) : null;
  if (reassure) {
    next.reassured = reassure.cue.index;
    events.push({ kind: "cue", spoken: reassure.spoken, urgent: false, cue: reassure.cue });
  }
  return { state: next, events };
}

/** What is left of a walk cue's stretch at `progressM`; all of it before its start. */
export function walkLeftM(cue: Pick<Cue, "atM" | "walkM">, progressM: number): number {
  return Math.max(0, Math.min(cue.walkM ?? 0, cue.atM + (cue.walkM ?? 0) - progressM));
}

/** "You have reached stop 5." said late: without its U-turn once the rider has moved on from it. */
function stopRespoken(cue: Cue, progressM: number): string {
  return cueSpoken(cue.turnsBack && progressM > cue.atM + PASSED_M ? { ...cue, turnsBack: false } : cue, "arrive", 0);
}

/** The closure told with a turn (closureAt), where the level says it and it has not been said. */
function closureSaidWith(model: RideModel, turn: Cue, level: Verbosity, said: Readonly<Record<number, Phase[]>>): Cue | undefined {
  const closure = closureAt(model, turn);
  return closure && says(level, closure) && !said[closure.index]?.length ? closure : undefined;
}

/** A polite cue held back, as it is said at last (RideEvent.respoken): null once passed, off route, or while the turn before it seems missed. */
export function saidLater(event: RideEvent, state: Pick<RideState, "progressM" | "missed" | "off">): string | null {
  if (state.off) return null;
  if (!event.respoken || state.progressM === null) return event.spoken;
  if (event.cue && state.missed !== undefined && event.cue.index > state.missed) return null;
  return event.respoken(state.progressM);
}

/** A turn's reassurance (D27) is said once the rider is this far past the turn... */
export const REASSURE_AFTER_M = 60;
/** ...and no farther past it than this (a ride started, or a GPS gap ended, beyond it: none). */
export const REASSURE_WITHIN_M = 300;
/** ...where the next turn or change of name is at least this far ahead (a mile). */
export const REASSURE_MIN_M = METRES_PER_MILE;

/**
 * Where the way a turn goes onto next turns or changes its name, along the line: the next turn, new name ("onto"), stop
 * or end cue, or the next stretch with another street name (an unnamed piece counts), whichever is first. A change of
 * stress or surface on the same street is not one (round-2 audit D27's risk 1).
 */
export function nextChangeM(model: RideModel, cue: Cue): number {
  const after = model.cues.find((c) => c.atM > cue.atM + 1 && (c.kind === "turn" || c.kind === "onto" || c.kind === "stop" || c.kind === "end"));
  const renamed = model.stretches.find((s) => s.fromM > cue.atM + 1 && !(s.street && cue.street && !isUnnamed(s.street) && sameStem(cue.street, s.street)));
  return Math.min(after?.atM ?? model.lengthM, renamed?.fromM ?? model.lengthM);
}

/**
 * "Continue on Washington and Old Dominion Trail for 2 miles." (round-2 audit D27; the owner approved the banked
 * changes 2026-10-27 7:52 PM ET, "make the banked changes", which ends the Full level's silence on long straight-on
 * stretches): once, REASSURE_AFTER_M past a turn, at the Full level only, where the way it went onto runs on for at
 * least REASSURE_MIN_M before its next turn or change of name. Never with another sentence on the same fix, never
 * for a crossing, and once per turn (`RideState.reassured`; a re-route's new cues may say it again after a turn).
 */
function reassurance(model: RideModel, progressM: number, said: number | undefined): { cue: Cue; spoken: string } | null {
  let turn: Cue | null = null;
  for (const c of model.cues) {
    if (c.atM > progressM - REASSURE_AFTER_M) break;
    // A turn, a new name straight on, a flagged junction ridden through, a stop turned back at.
    if (c.kind === "turn" || (c.kind === "onto" && c.drawnM === undefined) || (c.kind === "hazard" && c.junctionText) || (c.kind === "stop" && c.turnsBack)) turn = c;
  }
  if (!turn || turn.index === said || turn.cross || progressM - turn.atM > REASSURE_WITHIN_M) return null;
  const left = nextChangeM(model, turn) - progressM;
  if (left < REASSURE_MIN_M) return null;
  const distance = spokenDistance(left);
  const way = turn.kind === "stop" ? (stretchAt(model, progressM)?.street ?? null) : turn.street;
  const street = way && !saysNothing(way) ? wayWords(way) : null;
  return { cue: turn, spoken: street ? t("Continue on {street} for {distance}.", { street, distance }) : t("Continue for {distance}.", { distance }) };
}

// ---- What the screen shows and "Where am I?" says ---------------------------------------------------

/** The next cue to act on: a steep downhill takes no turn's place. */
function cueAfter(model: RideModel, cue: Cue): Cue | undefined {
  return model.cues.find((c) => c.index > cue.index && !c.steep);
}

/**
 * Whether a cue is still ahead of the rider: past its point by less than a metre, or a re-route's U-turn (at the
 * line's start, so never ahead) until the rider is PASSED_M along the new way, turned round (the owner, 2026-10-20:
 * "There's no U turn symbol."). A U-turn further along (a dead end, D31) is ahead as any turn is.
 */
export function ahead(model: RideModel, cue: Cue, progressM: number): boolean {
  if (cue.atM > progressM + 1) return true;
  // A next cue close to the start takes over halfway to it, as the voice turns to it.
  const then = cueAfter(model, cue)?.atM ?? Infinity;
  return isStartUTurn(cue) && progressM < Math.min(PASSED_M, then / 2);
}

/** A road a path crosses is not said on its own this near another cue that names it. */
export const CROSSING_NEAR_CUE_M = 30;

/** A turn stays on the card until the rider is this far past it along the route. Our default, unmeasured. */
const TURN_HELD_M = 5;

/** A road a path crosses leads the card only this near (about when it is said); before that the next turn does. */
export const CROSSING_SHOWN_M = 100;

/**
 * The next turn, new named way, flagged junction or walk: what the cue card leads with. A stop `reached` (one the rider
 * marked done, Stephen 2026-12-13) is not led with: the card goes on to what follows it. The ride's `state`: a turn
 * that seems missed stays up, and a U-turn made goes.
 */
export function nextAction(model: RideModel, progressM: number, reached?: (cue: Cue) => boolean, state: Pick<RideState, "missed" | "turned"> = {}): Cue | null {
  if (state.missed !== undefined) return model.cues.find((c) => c.index === state.missed) ?? null;
  // A route caution, or a walk, leads unless a turn or a stop is right after it (NOTE_AT_TURN_M): then the turn does, the note said
  // with it, the walk on its small line (rideCues.ts walkBeside). A point of interest is said, never shown in a turn's place.
  // A turn just passed stays up until the rider has moved on from it: one ridden straight past is seen as missed only
  // some seconds later, and the card would show the turn after it meanwhile.
  const at = model.cues.filter((c) => c.kind === "turn" && !!c.movement && c.atM <= progressM + 1 && !isStartUTurn(c)).pop();
  if (at && !model.onFoot && progressM - at.atM <= TURN_HELD_M && (cueAfter(model, at)?.atM ?? Infinity) - at.atM > 2 * TURN_HELD_M) return at;
  const turnAfter = (c: Cue) => model.cues.some((o) => (o.kind === "turn" || o.kind === "stop" || o.kind === "end") && o.atM >= c.atM && o.atM - c.atM <= NOTE_AT_TURN_M);
  return model.cues.find((c) => ahead(model, c, progressM) && !(state.turned && isStartUTurn(c)) && (c.kind === "turn" || c.kind === "onto" || (c.kind === "hazard" && !c.steep && !(c.parts && closureTurn(model, c))) || (c.kind === "note" && c.note?.kind === "caution" && !turnAfter(c)) || (c.kind === "crossing" && c.atM - progressM <= CROSSING_SHOWN_M) || (c.kind === "walk" && !turnAfter(c)) || (c.kind === "stop" && !reached?.(c)) || c.kind === "end")) ?? null;
}

/** The stretch the rider is on: its street as the API names it, or null. */
export function stretchAt(model: RideModel, progressM: number): RideModel["stretches"][number] | null {
  return model.stretches.find((s) => progressM >= s.fromM && progressM < s.toM) ?? model.stretches[model.stretches.length - 1] ?? null;
}

/** The next stop ahead, or null where none is left. */
export function nextStop(model: RideModel, progressM: number, reached: (cue: Cue) => boolean = () => false): Cue | null {
  return model.cues.find((c) => c.kind === "stop" && c.atM > progressM + ARRIVE_M && !reached(c)) ?? null;
}

export interface ToGo {
  /** To the next stop, or null. */
  stop: { number: number; metres: number; seconds: number | null; point?: number | null } | null;
  end: { metres: number; seconds: number | null };
}

/** Distance and time to the next stop and to the end, at the route's own time along the line (secondsBetween). */
export function toGo(model: RideModel, progressM: number, reached?: (cue: Cue) => boolean): ToGo {
  const stop = nextStop(model, progressM, reached);
  const endM = Math.max(0, model.lengthM - progressM);
  return {
    stop: stop ? { number: stop.stop ?? 0, metres: stop.atM - progressM, seconds: secondsBetween(model, progressM, stop.atM), point: stopPointIndex(stop) } : null,
    end: { metres: endM, seconds: secondsBetween(model, progressM, model.lengthM) },
  };
}

/** `togo` with the walk on from the share bike's drop-off dock counted in its end: the trip ends there, not at the dock. */
export function withWalkOn(togo: ToGo, onward: readonly { kind: string; model?: RideModel; seconds?: number | null }[]): ToGo {
  const walk = onward.length === 1 && onward[0].kind === "walk" ? onward[0] : null;
  if (!walk?.model) return togo;
  const { metres, seconds } = togo.end;
  return { ...togo, end: { metres: metres + walk.model.lengthM, seconds: seconds === null || walk.seconds == null ? null : seconds + walk.seconds } };
}

/** "Next: Union Market", or "Next: Stop 2 of 5" for a stop with no name (Stephen: "The next point should be named"). */
export function nextStopShown(number: number, name: string | undefined, count: number): string {
  return name ? t("Next: {name}", { name }) : t("Next: Stop {number} of {count}", { number, count: Math.max(count, number) });
}

const COMPASS = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"];
/** The compass words in the language in force, written out so the phrase lists find them (lib/i18n.test.ts). */
const compassSaid = () => [t("north"), t("northeast"), t("east"), t("southeast"), t("south"), t("southwest"), t("west"), t("northwest")];
const COMPASS_ES = ["norte", "noreste", "este", "sureste", "sur", "suroeste", "oeste", "noroeste"];

/** The compass word for the bearing from a to b: "northeast". */
export function compassWord(a: LonLat, b: LonLat): string {
  const at = Math.round(bearingDeg(a, b) / 45) % 8;
  if (language() === "es") return COMPASS_ES[at];
  return language() === "en" ? COMPASS[at] : compassSaid()[at];
}

/**
 * Back to the planned route ("Keep the planned route", plan section 4): the nearest point of the
 * line at or ahead of the last progress (of all of it, not yet joined: `away`), its distance and its direction from the rider.
 */
export function wayBack(model: RideModel, state: RideState): { metres: number; direction: string; point: LonLat; street: string | null } | null {
  if (!state.fix) return null;
  const found = snap(model, state.fix.point, state.away && state.backAtM === undefined ? 0 : (state.progressM ?? 0), Infinity);
  if (!found) return null;
  // The street the line is on there, by name only (backlog 2026-11-12, area 08 item 1: "on Beach Drive"): an unnamed
  // way says nothing a rider could look for.
  const street = stretchAt(model, found.alongM)?.street ?? null;
  return {
    metres: haversineM(state.fix.point, found.point),
    direction: compassWord(state.fix.point, found.point),
    point: found.point,
    street: isUnnamed(street) ? null : wayWords(street as string),
  };
}

/**
 * Whether a street name says nothing: the API's stand-ins for a way with no name ("unnamed path",
 * "unnamed road", "this part of the route"; src/routemaker/describe.py, lib/federalStops.ts). Such a
 * name is never a place to measure from or a trail to name.
 */
export function isUnnamed(street: string | null | undefined): boolean {
  return !street || /\bunnamed\b/i.test(street) || /^(?:path|this part of the route)$/i.test(street.trim());
}

/** The name shown for a blazed way with none (src/routemaker/unnamed.py; Stephen, 2026-12-22), as the API writes it. */
const SHOWN_UNNAMED = /^Unnamed (?:Trail|Path|Road)$/;

/**
 * Whether a cue has no name to say: `isUnnamed`, but for "Unnamed Trail" and the like, which a turn is said and shown
 * onto with its blaze. Those are still no place to measure from (there are many), so `isUnnamed` keeps them.
 */
export function saysNothing(street: string | null | undefined): boolean {
  return isUnnamed(street) && !SHOWN_UNNAMED.test(street ?? "");
}

/**
 * The way ridden as said, for "Where am I?" and the 311 report: its name ("R Street Northwest"), else
 * what it is ("a path", the owner's word since v0.7.0, or "an unnamed road"), else null (not traced, or
 * "this part of the route").
 */
export function wayRidden(stretch: RideModel["stretches"][number] | null): string | null {
  if (!stretch) return null;
  if (!saysNothing(stretch.street)) return wayWords(stretch.street as string);
  if (stretch.street && /^this part of the route$/i.test(stretch.street.trim())) return null;
  // The API's own word first ("unnamed road"), else the facility.
  if (/\bpath\b/i.test(stretch.street ?? "")) return t("a path");
  if (/\broad\b/i.test(stretch.street ?? "")) return t("an unnamed road");
  return stretch.facility === "path" || stretch.facility === "protected" ? t("a path") : t("an unnamed road");
}

// ---- The rider's place in street names ("Where am I?", OWNER-DECISIONS 369, 465) -----------------------

/** On a trail, a named junction farther than this (a quarter mile) gives way to the trail marker (465). */
export const TRAIL_MARKER_M = METRES_PER_MILE / 4;

export interface RouteJunction {
  /** Metres along the line. */
  atM: number;
  /** The two streets, as the API names them: the one ridden, then the one met. */
  streets: [string, string];
}

/**
 * The junctions of the route with a named street, from its own data only: each change of street between
 * two stretches, and each flagged crossing (a junction entry names the street crossed). At least one of
 * the two streets has a real name (isUnnamed: "unnamed path" is the API's stand-in, not a name); the
 * other may be unnamed (a trail leaving an unnamed path). Never a lookup: the position does not leave
 * the page (plan section 7, owner question 7).
 */
export function routeJunctions(model: RideModel): RouteJunction[] {
  const out: RouteJunction[] = [];
  const seen = new Set<string>();
  const add = (atM: number, a: string | null, b: string | null) => {
    if (!a || !b || a === b || (isUnnamed(a) && isUnnamed(b))) return;
    const key = `${Math.round(atM)}|${a}|${b}`;
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ atM, streets: [a, b] });
  };
  model.stretches.forEach((s, i) => {
    if (i > 0) add(s.fromM, model.stretches[i - 1].street, s.street);
  });
  for (const cue of model.cues) {
    if (cue.kind === "hazard" && cue.movement === null) add(cue.atM, stretchAt(model, cue.atM)?.street ?? null, cue.street);
  }
  return out.sort((a, b) => a.atM - b.atM);
}

/** Whether a stretch is a named trail: a path with a name of its own (the MBT, the CCT), not "unnamed path". */
export function isTrail(stretch: RideModel["stretches"][number] | null): stretch is RideModel["stretches"][number] & { street: string } {
  return !!stretch && stretch.facility === "path" && !isUnnamed(stretch.street);
}

// ---- Re-planning (plan section 4) ----------------------------------------------------------------------

/**
 * The points a re-plan sends: the rider's position, the stops not yet passed, and the end. A loop
 * re-plans back onto the loop: its end is its start, sent as the last point (the request is then not
 * a loop). `points` are the plan's (the route's own stops in order); the stops' places on the line come
 * from the model's stop cues.
 */
export function replanPoints(model: RideModel, progressM: number, here: LonLat, points: readonly LonLat[], loop: boolean): LonLat[] {
  return [here, ...replanKept(model, progressM, points, loop).map((i) => points[i])];
}

/**
 * Which of the plan's points a re-plan keeps, by their index in `points`: the stops not yet passed, the via points
 * still ahead of `viasFromM` (a re-route's replanning.ts replanFromM, else `progressM`), then the end (a loop's is its start, index
 * 0). `replanPoints` sends these after the rider's position. A re-route's via points are guides and its stops
 * mandatory (Stephen 2026-10-24), but every via point ahead is kept: only the next one may be left out, and only where
 * keeping it costs more than VIA_SKIP_EXTRA_S (2026-10-27: "Sometimes people plan very indirect routes for fun, so it
 * shouldn't skip all of the vias").
 */
export function replanKept(model: RideModel, progressM: number, points: readonly LonLat[], loop: boolean, viasFromM = progressM): number[] {
  const last = loop ? points.length : points.length - 1;
  const left: number[] = [];
  for (let i = 1; i < last; i += 1) {
    // A via point passed is dropped as a stop passed is (v0.7.0); the line's own place for it. One the rider rode past
    // beside the line (`viasFromM`) is passed too, so they are never sent back to touch it; a stop never is.
    const pass = model.passes?.find((p) => p.point === i);
    if (pass) {
      if (pass.atM > Math.max(progressM, viasFromM) + ARRIVE_M) left.push(i);
      continue;
    }
    const cue = model.cues.find((c) => c.kind === "stop" && (c.point ?? c.stop) === i);
    // A stop the description does not place (an older API) is kept: better one extra point than one lost.
    if (cue === undefined || cue.atM > progressM + ARRIVE_M) left.push(i);
  }
  left.push(loop ? 0 : points.length - 1);
  return left;
}

/**
 * Whether a ride's points end where they start, a place between (lib/loop.ts isRoundTrip, within its LOOP_SAME_M of
 * 50 m): the same test, here so that Ride mode need not load loop.ts and its Plan words.
 */
export function endsOnStart(points: readonly LonLat[]): boolean {
  return points.length >= 3 && haversineM(points[0], points[points.length - 1]) <= 50;
}

/** A loop's way home this long or longer keeps its shape through a re-route (`loopShapePoint`); about a mile. */
export const LOOP_SHAPE_MIN_M = 1600;

/** A stop cue's place in the request the model was planned from (its `point`, else its number); null on any other cue. */
export function stopPointIndex(cue: Pick<Cue, "kind" | "point" | "stop">): number | null {
  return cue.kind === "stop" && cue.stop !== null ? (cue.point ?? cue.stop) : null;
}

/**
 * The stops still ahead, for the ride's map (2026-10-24: "Stops should appear on the map when riding"): each stop
 * cue not yet reached, with its place in `points` and its number. Via points are no cues, so none is drawn.
 */

export function stopsAhead(model: RideModel, progressM: number, points: readonly LonLat[]): Array<{ point: LonLat; index: number; number: number }> {
  const out: Array<{ point: LonLat; index: number; number: number }> = [];
  for (const cue of model.cues) {
    if (cue.kind !== "stop" || cue.atM <= progressM + ARRIVE_M || cue.stop === null) continue;
    const index = stopPointIndex(cue) as number;
    const point = points[index];
    if (point) out.push({ point, index, number: cue.stop });
  }
  return out;
}

/** End ride this far along the line or more is part way: the plan left behind starts where the rider is. */
export const END_PART_WAY_M = 100;
export const REPLAN_FOUND = t("New route found.");
/** A re-route that sets off back the way the rider came (the owner, 2026-10-18: "clearly announce make a u turn"). */
export const REPLAN_UTURN = t("New route found. Make a U-turn.");
/** The English key: turnWords and the U-turn cue translate it where they say it. */
export const UTURN_SAID = "Make a U-turn.";
/** A re-route that keeps the rider's way after they rode on past UTURNS_BEFORE_AHEAD U-turns. */
export const REPLAN_AHEAD = t("New route found. Keep going ahead.");
/** The end said on arrival (cueSpoken, whereAmI). */
export const ARRIVED_SAID = "You have arrived at the end of the route.";
/** The same where the ride ends where it began, and what its last stop adds. */
const HOME_REACHED_SAID = t("You are back at the start.");
const homeSaid = (metres: number) => t("Now back to the start, {distance}.", { distance: spokenDistance(metres) });
/**
 * The end as the card shows it (the UI review, 2026-10-28): "Arrived: Union Station", the destination's name where the
 * map has one, with Done under it; still said as ARRIVED_SAID.
 */
export function arrivedShown(place: string | null | undefined): string {
  return place ? t("Arrived: {place}", { place }) : t("Arrived");
}
/**
 * That third re-route still turns round: there is no way ahead (or the map is wrong there). Said plainly, once; the
 * route is left up and not re-planned again until the rider turns round or asks (the owner, 2026-10-20: "There is no
 * route found ahead, make a U Turn. It could also be a mapping error, so just leave it up and don't keep annoying the user").
 */
export const REPLAN_NO_AHEAD = t("No route found ahead. Make a U-turn.");
export const REPLAN_NO_SIGNAL = t("No connection: the planned route is still shown.");
export const REPLAN_FAILED = t("No new route found. The planned route is still shown.");
/** No new route to the end, but one back to the planned route (lib/rejoin.ts), which goes on from there. */
export const REPLAN_REJOIN = t("No new route found. Go back to the planned route.");
/**
 * A re-route on a route the rider chose over the first that rejoins it ahead, tried before a new plan (routing audit D15,
 * lib/rejoin.ts rejoinsFirst). Not REPLAN_REJOIN: here no new route was looked for, and none failed.
 */
export const REPLAN_REJOIN_AHEAD = t("New route found. It rejoins your route ahead.");
/**
 * No signal, and a way back to the planned route found on the phone over the road network kept with it (off-grid
 * riding, the owner, 2026-11-12; lib/offlineWayBack.ts): rougher than the server's, so said as such.
 */
export const REPLAN_OFFLINE = t("Fallback mode: a rough way back to your route.");
/** On screen for as long as the route is the phone's own, in a ride and in Go. */
export const FALLBACK_MODE = t("Fallback mode");
/** The planner's route again, after the phone's own. */
export const FALLBACK_OFF = t("Fallback mode is off.");
/** Said before a re-route's own note where it left out the next via point (VIA_SKIP_EXTRA_S): "Skipping via point. New route found." */
export const VIA_SKIPPED_SAID = t("Skipping via point.");

/** A re-route's note with VIA_SKIPPED_SAID before it, where it found a route; any other note as it is. */
export function viaSkippedNote(note: string): string {
  return note === REPLAN_FOUND || note === REPLAN_UTURN || note === REPLAN_AHEAD ? `${VIA_SKIPPED_SAID} ${note}` : note;
}

/** A note without FALLBACK_OFF or VIA_SKIPPED_SAID before it: what it says of the new route, for replanTold. */
function replanBase(note: string): string {
  const rest = note.startsWith(`${FALLBACK_OFF} `) ? note.slice(FALLBACK_OFF.length + 1) : note;
  return rest.startsWith(`${VIA_SKIPPED_SAID} `) ? rest.slice(VIA_SKIPPED_SAID.length + 1) : rest;
}
export const REPLAN_FINDING = t("Finding a new way from here.");
export const REPLAN_STILL_WAITING = t("Still waiting for the last re-plan.");

/**
 * How a re-plan's outcome reaches the rider: one the rider asked for (Re-plan from here) is answered
 * whatever the level, as a detour's is (review RIDE-5); an automatic one is said at the full level, and
 * at the stoker's only when a new route (one that keeps going ahead, or a way back to the planned one) was found; the quiet level
 * hears it on screen only.
 */
export function replanTold(asked: boolean, level: Verbosity, note: string): "answer" | "say" | "quiet" {
  if (asked) return "answer";
  const base = replanBase(note);
  const found = base === REPLAN_FOUND || base === REPLAN_AHEAD || base === REPLAN_NO_AHEAD || base === REPLAN_REJOIN || base === REPLAN_REJOIN_AHEAD || base === REPLAN_OFFLINE;
  if (level === "full" || (level === "stoker" && found)) return "say";
  return "quiet";
}
