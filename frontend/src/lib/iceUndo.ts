/**
 * The ice card's Off on a loaded route it planned again (#1667, #1668): a saved route, a fixed route or an opened file
 * shown as loaded, planned again by Full or Reduced with its own points at that mode's level. Off brings the loaded
 * route back as it was shown: its line standing in, its fixed line and the file's follow (App.tsx adjustForIce and
 * iceOff keep and restore those), and the plan asked with the ice it was shown with. The rest of the plan's dials are
 * today's: a slider or a weight changed after Full or Reduced is kept (the v0.38.0 review).
 */
import type { Dials } from "./dials.ts";
import type { IceMode } from "./winterRoute.ts";

/** What Full or Reduced kept of the loaded route, to bring back on Off. `S` and `F`: App's stand-in and fixed line. */
export interface IceUndo<P, I, S, F> {
  points: P;
  preset: string;
  /** The opened file, if it was one. */
  imported: I | null;
  /** The card's mode as the loaded route was shown. */
  mode: IceMode;
  /** The ice level the loaded route was asked with (none: not priced for ice). */
  ice: Dials["ice"];
  stand: S | null;
  fixed: F | null;
  unfollowed?: boolean;
  exact?: boolean;
}

/**
 * Whether the undo still stands for the plan now: the same ride type, and the same points, or the same opened file not
 * edited since (a fitting round moves a file's points without editing it).
 */
export function iceUndoHolds<P, I>(was: Pick<IceUndo<P, I, unknown, unknown>, "points" | "preset" | "imported">, now: { points: P; preset: string; imported: I | null; importEdited: boolean }): boolean {
  if (was.preset !== now.preset) return false;
  return was.points === now.points || (was.imported === now.imported && !now.importEdited);
}

/** The card's choice: Off with an undo kept brings the loaded route back; any other choice is the mode alone. */
export function iceOffRestores<U>(to: IceMode, was: U | null): was is U {
  return to === "off" && was !== null;
}

/** The dials Off plans with: today's (a slider or weight changed since Full or Reduced kept), at the loaded route's ice. */
export function iceOffDials(current: Dials, ice: Dials["ice"]): Dials {
  const { ice: _planned, ...rest } = current;
  return ice ? { ...rest, ice } : rest;
}
