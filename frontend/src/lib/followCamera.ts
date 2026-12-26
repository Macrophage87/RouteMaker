/**
 * Battery (the owner, 2026-11-01: battery audit): the follow camera eased the map at every fix, so a rider stood at a
 * light redrew the whole map once a second for nothing. A move is made only when it would show: the rider off the
 * camera's spot by a few screen pixels, the heading turned a few degrees, or a new zoom. The rider's marker moves as ever.
 */

/** A rider off the camera's spot by less than this many screen pixels is not worth a move. */
export const FOLLOW_STILL_PX = 3;
/** A bearing turned less than this many degrees is not worth a move. */
export const FOLLOW_STILL_DEG = 3;

export interface FollowMove {
  /** Where the rider is on screen now, and where the move would put them, in CSS pixels. */
  riderPx: readonly [number, number];
  targetPx: readonly [number, number];
  bearingNow: number;
  bearingWant: number;
  zoomNow: number;
  zoomWant: number;
  /** The first fix followed, or back on the rider after the screen was left alone (followReset): always moves. */
  first: boolean;
  /** The map mid-move, or left padded by the planner's framing: the camera is not where it rests, so it moves. */
  unsettled: boolean;
}

/** How long the follow camera eases at a fix. */
export const FOLLOW_EASE_MS = 400;
/** The fewest frames an ease is drawn in: at bike speed about a pixel each. */
const FOLLOW_MIN_FRAMES = 8;

/**
 * The time between the frames of a follow move, in ms; 0 for every frame the screen has. MapLibre draws the whole map
 * at every screen refresh of an ease, 24 or more, for a rider who moved some 6 px along a straight (the v0.51.0 battery
 * review). A small move needs about a frame per pixel. A turn, a zoom and a move that starts or resumes the following
 * stay as smooth as the screen allows.
 */
export function followGapMs(move: FollowMove): number {
  const turn = bearingGap(move.bearingNow, move.bearingWant);
  if (move.first || move.unsettled || turn >= FOLLOW_STILL_DEG || Math.abs(move.zoomNow - move.zoomWant) > 1e-6) return 0;
  const off = Math.hypot(move.riderPx[0] - move.targetPx[0], move.riderPx[1] - move.targetPx[1]);
  // A slight turn moves the far end of the map (the road ahead, up to its top) more than the rider.
  const far = (turn * Math.PI * move.targetPx[1]) / 180;
  const frames = Math.max(FOLLOW_MIN_FRAMES, off, far / 2);
  return frames > 16 ? 0 : FOLLOW_EASE_MS / frames;
}

/** The part of MapLibre's map `paceFrames` uses. */
export interface PacedMap {
  triggerRepaint(): void;
  once(type: "moveend", listener: () => void): unknown;
}

/**
 * Until the map's next move ends, by itself or stopped by a touch, draw it at most every `gapMs`. The ease asks for each
 * of its frames through the map's own `triggerRepaint`, so holding that back spaces them, and the ease still ends on
 * time in the right place. Called just before the ease, on a map at rest.
 */
export function paceFrames(map: PacedMap, gapMs: number): void {
  const real = map.triggerRepaint;
  let timer = 0;
  let last = performance.now();
  const paced = () => {
    timer ||= window.setTimeout(() => {
      timer = 0;
      last = performance.now();
      real.call(map);
    }, Math.max(0, last + gapMs - performance.now()));
  };
  map.triggerRepaint = paced;
  map.once("moveend", () => {
    window.clearTimeout(timer);
    map.triggerRepaint = real;
    // A frame held back is asked for now.
    if (timer) map.triggerRepaint();
  });
}

/** The page's class while the app is in its corner window (RidePip.tsx): the map is hidden, so its camera waits. */
export const PIP_CLASS = "ride-pip";

/** The smaller angle between two bearings, in degrees (359 and 1 are 2 apart). */
export function bearingGap(a: number, b: number): number {
  const d = (((a - b) % 360) + 360) % 360;
  return Math.min(d, 360 - d);
}

/** Whether the follow camera's move at this fix would show; when not, it is skipped. */
export function followMoveNeeded(move: FollowMove): boolean {
  if (move.first || move.unsettled) return true;
  if (Math.abs(move.zoomNow - move.zoomWant) > 1e-6) return true;
  if (bearingGap(move.bearingNow, move.bearingWant) >= FOLLOW_STILL_DEG) return true;
  const off = Math.hypot(move.riderPx[0] - move.targetPx[0], move.riderPx[1] - move.targetPx[1]);
  return off >= FOLLOW_STILL_PX;
}

/**
 * The map's drawing pixel ratio: in a ride or Roam at most 2, as a 3x screen draws more than twice the pixels of a
 * 2x one for a map read at a glance (the owner, 2026-11-01: battery audit). Off the bike, the screen's own.
 */
export function mapPixelRatio(devicePixelRatio: number, onBike: boolean): number {
  const screen = Number.isFinite(devicePixelRatio) && devicePixelRatio > 0 ? devicePixelRatio : 1;
  return onBike ? Math.min(screen, 2) : screen;
}
