/**
 * The ride-type dialog's decisions, kept out of the component so they can be
 * tested without a browser (the lane has no DOM harness).
 *
 * The owner, 2026-09-27: "Have the ability to change route modes in a modal
 * dialog instead of a radio button. Selecting a preset will change the
 * sliders."
 */
import { partsOf, runs, type PresetId, type RideId } from "./presets.ts";
import { offersStartTime } from "./startTime.ts";
import { carries, fitParty, fitSharpTurnWeight, fitTrailLevel, fitBendWeight, fitWaitWeight, offersEasyMtb, offersAvoidFerries, offersPaved, offersStopsAndTurns, ownTurnSeconds, startDials, type Carrying, type Dials } from "./dials.ts";

/** A focusable element as the Tab trap sees it: a radio has a type, a group name and a state. */
export type TabCandidate = { type?: string; name?: string; checked?: boolean };

/**
 * The Tab stops among a dialog's focusable elements, as the browser's own Tab order has them: a
 * group of radios (one name) is one stop, its checked radio (or its first, when none is checked);
 * the arrow keys move within the group. A trap that walked every radio would make each a stop.
 */
export function tabStops<T extends TabCandidate>(items: T[]): T[] {
  const checked = new Set(items.filter((i) => i.type === "radio" && i.name && i.checked).map((i) => i.name));
  const seen = new Set<string>();
  return items.filter((i) => {
    if (i.type !== "radio" || !i.name) return true;
    if (checked.has(i.name)) return i.checked === true;
    if (seen.has(i.name)) return false;
    seen.add(i.name);
    return true;
  });
}

/** Tab and Shift+Tab inside the dialog wrap around; focus never leaves it. */
export function nextFocus(index: number, count: number, backwards: boolean): number {
  if (count <= 0) return -1;
  if (index < 0 || index >= count) return backwards ? count - 1 : 0;
  return (index + (backwards ? count - 1 : 1)) % count;
}

/** The key that closes the dialog without choosing. */
export function closesDialog(key: string): boolean {
  return key === "Escape" || key === "Esc";
}

/**
 * What a ride type change keeps of the trip, the rider's own ride types included: the loop, Out and back and Leave at
 * where the new one takes them, and the party between the share-bike ride types.
 */
export function tripKept(preset: PresetId, current: Dials): Partial<Dials> {
  const party = fitParty(preset, current.party);
  return {
    ...(current.loop === true ? { loop: true } : {}),
    ...(current.outAndBack === true && !runs(preset) ? { outAndBack: true } : {}),
    ...(current.startAt && offersStartTime(preset) ? { startAt: current.startAt } : {}),
    ...(party !== undefined ? { party } : {}),
  };
}

/**
 * Choosing a ride type: its sliders move to where it starts them; the ride
 * time the rider picked stays, since it is about the ride and not the bike.
 * Keep to roads stays, and so does Make it a loop (OWNER-DECISIONS 374): every
 * point after the start was placed as a loop's stop. Mass Ride has no loop
 * (loop.loopStops), so there the flag is kept unused, and the next ride type
 * brings the loop back. An e-bike type starts with its motor on, its regular one with it off; Cargo's Electric assist
 * stays between its two loads. `from` is the ride type left.
 */
export function choose(id: RideId, carrying: Carrying | null, current: Dials, from: PresetId | null): Dials {
  const { preset, ebike } = partsOf(id);
  const assist = ebike || (carries(preset) && current.carrying !== null && current.assist);
  const start = startDials(preset, carrying, current.when, assist, ebike ? "ebike" : null);
  return {
    ...start,
    ...tripKept(preset, current),
    ...(current.trailsOff ? { trailsOff: true } : {}),
    // Easy MTB trails stays between the ride types that offer it (Default, Trailmaxxing).
    ...(current.easyMtb === true && offersEasyMtb(preset) ? { easyMtb: true } : {}),
    // The trail level with Easy MTB trails (the Surface setting), kept where the new ride type takes it.
    ...(current.easyMtb === true && offersEasyMtb(preset) && fitTrailLevel(preset, { ...current, paved: undefined }) !== undefined ? { mtbLevel: current.mtbLevel } : {}),
    // Paved only (the Surface setting) is the rider's too: kept where the new ride type takes it.
    ...(current.paved === true && offersPaved(preset) ? { paved: true } : {}),
    ...(current.avoidFerries === true && offersAvoidFerries(preset) ? { avoidFerries: true } : {}),
    // Fewer turns and the rider's wait weight are the rider's, as Keep to roads is (2026-11-20): kept where the new
    // ride type takes them, the weight only where it is still above that ride type's own.
    ...(current.fewerTurns === true && offersStopsAndTurns(preset) ? { fewerTurns: true } : {}),
    // The rider's seconds a turn, kept also where they are the new ride type's own, for the ride type after it. Where
    // they are only the own of the ride type left (`from`), so not seen as a change, never fewer than the new one's own.
    ...(offersStopsAndTurns(preset) && current.turnSeconds !== undefined && !(from && current.turnSeconds === ownTurnSeconds(from) && current.turnSeconds < ownTurnSeconds(preset))
      ? { turnSeconds: current.turnSeconds }
      : {}),
    ...(fitBendWeight(preset, current.bendWeight) !== undefined ? { bendWeight: fitBendWeight(preset, current.bendWeight) } : {}),
    ...(fitWaitWeight(preset, current.waitWeight) !== undefined ? { waitWeight: fitWaitWeight(preset, current.waitWeight) } : {}),
    // The rider's sharp-turn weight, kept where it still differs from the new ride type's own.
    ...(fitSharpTurnWeight(preset, current.sharpTurnWeight) !== undefined ? { sharpTurnWeight: fitSharpTurnWeight(preset, current.sharpTurnWeight) } : {}),
  };
}

/** Whether the rider has moved a slider away from the ride type's start. */
export function isCustom(preset: PresetId, dials: Dials): boolean {
  const start = startDials(preset, dials.carrying, dials.when, dials.assist, dials.bike ?? null);
  return start.stress !== dials.stress || start.hills !== dials.hills;
}
