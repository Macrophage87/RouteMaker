/**
 * Plan's stop dialog answered (StopNameDialog.tsx): a new stop's name, icon and details, or an existing stop's changed
 * in place (Edit stop, the 2026-12-13 review). App.tsx asks it and acts on the outcome: "add" places the stop, "changed"
 * writes the page's link again (its namesVersion) and says what changed, "too-long" keeps the dialog open with why.
 * Kept here, out of App, so a rendered test can follow the dialog through to the link (StopEditLink.test.tsx).
 */
import type { LonLat } from "./geo.ts";
import { STOP_DETAILS_TOO_LONG, VIA_MARKS, cleanStopDetails, cleanStopName, stopDetails, stopDetailsFit, stopDetailsSaid, stopNamedSaid } from "./pointKinds.ts";
import type { NoteIcon } from "./routeNotes.ts";
import { stopIconSaid } from "./routeNotesPlan.ts";

/** What the dialog was opened for: a stop to add at `point`, or the stop at `index` of the plan's points. */
export interface StopEditAsk {
  mode: "add" | "rename";
  point?: LonLat;
  index?: number;
}

export type StopEdit =
  | { kind: "too-long"; why: string }
  | { kind: "add"; point: LonLat; details: string | undefined }
  | { kind: "changed"; said: string }
  | { kind: "none" };

/**
 * The dialog's answer for `points`: every stop's details must fit the route's link (pointKinds.ts DETAILS_LINK_MAX),
 * a new stop's with the rest. A stop changed in place keeps its pair (VIA_MARKS), so no new route is asked for.
 */
export function editStop(ask: StopEditAsk, points: readonly LonLat[], loop: boolean, name: string, icon: NoteIcon | undefined, details: string): StopEdit {
  const point = ask.mode === "add" ? ask.point : ask.index === undefined ? undefined : points[ask.index];
  const clean = cleanStopDetails(details);
  if (point && clean) {
    const others = stopDetails(points, VIA_MARKS.detailsOf, VIA_MARKS.isVia, loop);
    const at = ask.mode === "add" ? -1 : (ask.index ?? -1);
    if (!stopDetailsFit(new Map([...[...others].filter(([i]) => i !== at), [at === -1 ? points.length : at, clean]]))) return { kind: "too-long", why: STOP_DETAILS_TOO_LONG };
  }
  if (ask.mode === "add") return ask.point ? { kind: "add", point: ask.point, details: clean } : { kind: "none" };
  if (!point) return { kind: "none" };
  const renamed = cleanStopName(name) !== VIA_MARKS.nameOf(point);
  const iconChanged = icon !== VIA_MARKS.iconOf(point);
  const detailsChanged = clean !== VIA_MARKS.detailsOf(point);
  if (!renamed && !iconChanged && !detailsChanged) return { kind: "none" };
  if (renamed) VIA_MARKS.rename(point, name);
  if (iconChanged) VIA_MARKS.setIcon(point, icon);
  if (detailsChanged) VIA_MARKS.setDetails(point, clean);
  const said = [renamed ? stopNamedSaid(cleanStopName(name)) : "", iconChanged ? stopIconSaid(icon) : "", detailsChanged ? stopDetailsSaid(clean) : ""];
  return { kind: "changed", said: said.filter(Boolean).join(" ") };
}
