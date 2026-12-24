/**
 * Load route's name, and a GPX file's two answers (LoadRouteDialog.tsx): what App needs of the popup before it is
 * opened. Its rows, search and words are lib/loadRows.ts, its Add GPX lib/gpxAdd.ts, both loaded with it (the
 * first-load budget).
 */
import type { PresetId } from "./presets.ts";
import { t } from "./i18n.ts";

/** The popup's one name, on Plan's bar and on Go's first screen: beside the start signed in (the owner, 2026-12-24: "if
 * signed in, load route on first screen"), else under the opened start; P12: Go's entry and title said "Saved routes". */
export const LOAD_ROUTE = t("Load route");

/** What the rider chose for a file (the owner, 2026-10-22: "When opening gpx files, ask for ride type as well and if it
 * should be identical or snap to road"): its ride type, and whether it is followed exactly (core/follow.py EXACT). */
export interface GpxChoice {
  preset: PresetId;
  exact: boolean;
}

/**
 * The opened file as the rider chose: on the ride type picked (the file's own sliders kept when it names the same
 * one), and followed exactly or not.
 */
export function withGpxChoice<P extends { preset: PresetId | null; dials?: unknown; exact?: boolean; notes?: readonly { kind: string }[] }>(plan: P, choice: GpxChoice): P {
  const same = plan.preset === choice.preset;
  // The file's own ride type no longer being offered says nothing once the rider picked one.
  const notes = plan.notes?.filter((n) => n.kind !== "preset-gone");
  return { ...plan, preset: choice.preset, dials: same ? plan.dials : undefined, exact: choice.exact, ...(notes ? { notes } : {}) };
}

/** Kept in an added file's plan link (its `inputs.hash`): it has no planned route to say how it was followed. */
const FOLLOW = "follow";

/** The plan link with the rider's answer on it. */
export function withFollow(hash: string, exact: boolean): string {
  return `${hash}&${FOLLOW}=${exact ? "exact" : "roads"}`;
}

/** The answers an added file was saved with, `preset` its link's ride type; null for a file saved any other way. */
export function keptChoice(hash: string, preset: PresetId): GpxChoice | null {
  const follow = new URLSearchParams(hash.replace(/^#/, "")).get(FOLLOW);
  return follow ? { preset, exact: follow === "exact" } : null;
}
