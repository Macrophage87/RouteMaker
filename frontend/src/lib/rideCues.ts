/** What Ride's voice and card do with a cue beyond its words (navigate.ts). Loaded with Ride mode alone, not with the page. */
import { formatDistanceOneUnit } from "./format.ts";
import { t } from "./i18n.ts";
import { inSentence, isWarning, NOTE_AT_TURN_M, PASSED_M, walkLeftM, walkWords, type Cue, type RideEvent, type RideModel } from "./navigate.ts";
import { STEEP_DOWN_M } from "./steepAhead.ts";

/** Whether the voice keeps an event until it is said (rideOutput.ts Said.keep): a warning, a busy road crossed, a stop or the end reached. */
export function keptUntilSaid(event: Pick<RideEvent, "cue" | "urgent" | "phase" | "warned">): boolean {
  const cue = event.cue;
  if (!cue) return false;
  return event.urgent ? event.phase === "arrive" : isWarning(cue) || cue.kind === "crossing" || !!event.warned;
}

/** The card's small line for a steep downhill, from its warning till STEEP_DOWN_M into it. */
export function steepBeside(model: RideModel, progressM: number, withinM: number): string | null {
  const cue = model.cues.find((c) => c.steep && progressM - c.atM < STEEP_DOWN_M);
  if (!cue || cue.atM - progressM > withinM) return null;
  const distance = formatDistanceOneUnit(cue.atM - progressM);
  return cue.atM > progressM ? t("In {distance}, {cue}", { distance, cue: inSentence(cue, cue.text) }) : cue.text;
}

/** The walk the card's small line tells of beside `cue`: the one the rider is in, till its end, or one that starts by `cue` (NOTE_AT_TURN_M). */
export function walkBeside(model: RideModel, progressM: number, cue: Cue): { cue: Cue; inside: boolean; text: string } | null {
  const walks = model.cues.filter((c) => c.kind === "walk" && c !== cue && walkLeftM(c, progressM) >= PASSED_M);
  const inside = walks.find((c) => c.atM <= progressM + 1);
  const walk = inside ?? walks.find((c) => Math.abs(c.atM - cue.atM) <= NOTE_AT_TURN_M);
  return walk ? { cue: walk, inside: walk === inside, text: walkWords(walkLeftM(walk, progressM)) } : null;
}
