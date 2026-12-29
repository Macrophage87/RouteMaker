/**
 * After the line (Stephen, 2026-11-02: turn by turn on foot and stop by stop on transit): what a Bikeshare or transit
 * trip goes on with once its riding leg ends, followed on the ride screen in order. A walk (from the dock to the
 * destination or a station, from the stop where the transit ends) has its turns said as a ride's are
 * (lib/walkCues.ts); a train or bus has its stops followed and the stop to get off said (lib/onBoard.ts). A riding
 * leg after the transit is Ride the rest's, as before, so the list stops there. The parts themselves; following them
 * is onwardFollow.ts, loaded with Ride mode alone.
 */
import type { TransitDeparture, TransitStep } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import type { RideModel, RideState } from "./navigate.ts";
import { onBoardLeg, type OnBoardLeg, type OnBoardState } from "./onBoard.ts";
import type { OffTrain } from "./offTrain.ts";
import { askOf, type NextVehicleAsk } from "./nextVehicle.ts";
import { drawOf } from "./transit.ts";
import { walkModel, type WalkPath } from "./walkCues.ts";

/**
 * A walk, with its planned seconds (null: unknown), or a train or bus. `said`: the plan's words for a walk, said once as it
 * begins (to a named place, or before the line); absent where the line's end or the walk's start says them.
 * `dock`: the walk is to a bikeshare dock; `into`: the way into the station, on the waiting card till its seconds have passed.
 * `step`: the train or bus's place in the plan's steps (its departure's, `transit.departure.step`); `ask`: where its next one is.
 * `enter`: the way into its station; `departure`: the plan's timed one, where it is this part's; `rule`: its system's rule for
 * a bike. What is said of a train or bus as it comes up is made of these (lib/boardSaid.ts), so no departure gone by is named.
 */
export type OnwardPart =
  | { kind: "walk"; model: RideModel; to: string | null; seconds: number | null; said?: string; dock?: boolean }
  | { kind: "transit"; leg: OnBoardLeg; step?: number; ask?: NextVehicleAsk | null; enter?: string; departure?: TransitDeparture | null; rule?: string; into?: { text: string; seconds: number } };

/** A walk is over with this much of it left, along it: up to WALK_END_M where the fix is rougher than this (indoors). */
export const WALK_DONE_M = 25;

/** A walk as a part to follow; null for one with no line. */
export function walkPart(path: WalkPath, seconds: number | null = null, fromStation = false): (OnwardPart & { kind: "walk" }) | null {
  const model = walkModel(path, "", fromStation);
  return model ? { kind: "walk", model, to: path.to, seconds } : null;
}

/**
 * A transit plan's steps after its line, as parts to follow, up to its next riding leg (Ride the rest's). With `until`
 * (the line's place), the steps before the line instead, a ride too short to be the line left out. `words`: a step's sentence.
 */
export function onwardOf(steps: readonly TransitStep[], after: number, words: (step: TransitStep) => string = (step) => step.text, until?: number): OnwardPart[] {
  const parts: OnwardPart[] = [];
  for (let i = after + 1; i < (until ?? steps.length); i += 1) {
    const step = steps[i];
    const draw = drawOf(step);
    if (draw === "ride") {
      if (until !== undefined) continue;
      break;
    }
    if (step.mode === "walk" || step.mode === "take") {
      // Out of a station after a train: its exit is said in place of the first bend (lib/stationExit.ts).
      const before = parts[parts.length - 1];
      const part = walkPart({ coordinates: step.coordinates, turns: step.turns ?? [], to: step.to }, step.seconds, before?.kind === "transit" && !before.leg.bus && !before.leg.ferry);
      // After the line, its first walk is said as the line ends; a later one is, where it goes somewhere with a name.
      const walk = part && step.mode === "take" ? { ...part, dock: true } : part;
      if (walk) parts.push(until === undefined && !(parts.length > 0 && step.to) ? walk : { ...walk, said: words(step) });
      // A walk to a dock: the share bike's ride after it is Ride the rest's.
      if (step.mode === "take") break;
    } else if (draw === "transit") {
      // The trip's end from the stop to get off: every step after it, its wait too (as the plan's total adds them).
      const onBoard = onBoardLeg(step, steps.slice(i + 1).reduce((sum, later) => sum + later.seconds + later.wait_s, 0));
      // Followed from the station's door, so the way in is time before the train too.
      const enter = steps[i - 1]?.mode === "enter" ? steps[i - 1] : null;
      const enterS = enter?.seconds ?? 0;
      const leg = onBoard && { ...onBoard, waitS: onBoard.waitS + enterS, ...(enterS ? { enterS } : {}) };
      // A train right after another, at the same station: named with the next stop, so the rider knows it before the doors open.
      const last = parts.filter((part) => part.kind === "transit").at(-1);
      if (leg && last?.kind === "transit" && !leg.bus && step.lines.length > 0 && haversineM(last.leg.stops[last.leg.stops.length - 1].point, leg.stops[0].point) <= STATION_QUIET_M) {
        last.leg.change = step.lines.reduce((a, b) => t("{a} or {b}", { a, b }));
      }
      // How long the way in takes, never which way ("Not all stations require an elevator", Stephen, 2026-11-03).
      const into = enter && !leg?.bus && !leg?.ferry ? { into: { text: t("About {m} min into the station.", { m: Math.max(1, Math.round(enter.seconds / 60)) }), seconds: enter.seconds } } : {};
      // (A bike parked on the way in has its own words: rideTrip.ts lockSaid.)
      if (leg) parts.push({ kind: "transit", leg, step: i, ask: askOf(step), ...into, ...(enter && !enter.parks_bike ? { enter: words(enter) } : {}) });
    }
  }
  return parts;
}

/** A stop missed: its train's or bus's place among the parts, its name; `past`: carried past it, else not reached yet. */
export interface MissedStop {
  index: number;
  name: string;
  past: boolean;
}

/** The last fix on the ride followed, and the first after it whose whole circle is off it; `far`: no train goes there in that time; `told`: a stop missed by them. */
export interface Stray {
  on: { point: LonLat; accuracyM: number; at: number };
  off?: { point: LonLat; accuracyM: number; at: number; offM: number; name: string; far: boolean };
  told?: boolean;
}

export interface OnwardState {
  /** The part followed now, by its place; past the last, all done. */
  index: number;
  /** When it began. */
  since: number;
  walk: RideState | null;
  board: OnBoardState | null;
  /** The stop good fixes say the rider missed, since when, and the last one it was said of (onwardFollow.ts `missedStop`). */
  missed?: MissedStop | null;
  missedSince?: number | null;
  missedSaid?: MissedStop;
  /** Since when sure fixes in a row have the rider off the train, bus or walk followed, no faster than a rider. */
  clearSince?: number | null;
  /** Their speed by the ground covered, where the browser gives none: at this good fix, since the one before it (onwardFollow.ts `paceStep`). */
  pace?: { point: LonLat; accuracyM: number; at: number; ms: number };
  /** Kept to resume (lib/rideResume.ts): these are the parts before the line, not those after it. */
  before?: true;
  /** Where and since when they have stood near the last walk's end (WALK_STILL_MS); not kept over a restart. */
  still?: { point: LonLat; at: number } | null;
  /** The stop to get off the train or bus just ridden was said as this part began: where the rider is, or by the timetable. */
  getOff?: "here" | "timetable" | null;
  /** When it was; later while the train is seen still moving. */
  getOffAt?: number;
  /** The stops to get off said by a train the rider may have missed, each with when the next one gets there: said once more then (onwardFollow.ts `offAgain`). */
  again?: { name: string; at: number }[];
  /** The rough fixes on a train: the last on its ride, and the first since that is not (onwardFollow.ts `strayStep`). */
  stray?: Stray;
  /** After a bus, whether its fixes are a rider's, off it (lib/offTrain.ts). */
  off?: OffTrain;
}

/** A last good fix this near a station the trip boards at counts as going down into it. Our default. */
export const STATION_QUIET_M = 250;
