/**
 * Riders' snow and ice reports said ahead in a ride (the owner, 2026-12-24: "If there's a report of ice in a specific
 * location thst should have a warning. The fact that it's below freezing doesn't need to be repeatedly pointed out."):
 * a current report on the route ahead is said once, as a road hazard is and at its distance (navigate.ts phasesFor), "In
 * 500 feet, snow or ice reported.", shown for a moment over the map and on the turn card's small line where it is
 * free. Cold or a forecast alone is never said.
 *
 * Asked whatever the weather says, since a report can stand on a day the forecast calls clear: one small request as the
 * ride starts, every WINTER_MARKS_EVERY_MS and when this rider reports. It sends the whole line's box, rounded out to
 * BOX_DEG, never where the rider is. With no answer nothing is said of it, and the last answer is kept.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { formatDistance, formatDistanceOneUnit } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { fullStop, t } from "./i18n.ts";
import { ridesHidden } from "./nativeShell.ts";
import { cueSpoken, inSentence, nearPoints, PASS_GAP_M, phasesFor, type Cue, type RideModel, type RideState, type Verbosity } from "./navigate.ts";
import { WINTER_MARKS_EVERY_MS, WINTER_SENT_EVENT } from "./winterLevels.ts";
import { loadWinterMarks, type WinterMark } from "./winterMarks.ts";

/** A report this near the line is on the route: the server's own measure (routemaker/winter_reports.py NEAR_M). */
export const ICE_NEAR_M = 40;
/** Reports this near the rider's own, just sent, are that spot (the server's SPOT_M): not said back. */
export const ICE_SPOT_M = 50;
/** Reports this near one already said are not said again, unless they are worse. Our default, unmeasured. */
export const ICE_CLUSTER_M = 150;
/** The box asked is rounded out to this many degrees (about 0.7 mi). Our default, unmeasured. */
const BOX_DEG = 0.01;

/** A report on the line: metres along it where the line passes it. */
export interface IceSpot {
  at: LonLat;
  atM: number;
  /** 2 for impassable, 1 for a walk with the bike, 0 for any other: what is said besides the ice. */
  rank: number;
}

const rankOf = (level: number) => (level >= 5 ? 2 : level === 4 ? 1 : 0);

/** The reports on the line, first along it first; one the line passes twice is there twice. */
export function iceOnLine(model: Pick<RideModel, "coordinates" | "along">, reports: readonly WinterMark[]): IceSpot[] {
  const spots: IceSpot[] = [];
  const line = model.coordinates;
  // A box round each piece of the line first (about 220 ft past it), so a storm's hundreds of reports stay cheap.
  const PAD = 0.0006;
  const by = (x: number, a: number, b: number, pad: number) => x >= Math.min(a, b) - pad && x <= Math.max(a, b) + pad;
  for (const { lon, lat, level } of reports) {
    const padLon = PAD / Math.max(Math.cos((lat * Math.PI) / 180), 0.1);
    if (!line.some((p, i) => i > 0 && by(lat, line[i - 1][1], p[1], PAD) && by(lon, line[i - 1][0], p[0], padLon))) continue;
    const at: LonLat = [lon, lat];
    let last: { spot: IceSpot; offM: number; toM: number } | null = null;
    for (const near of nearPoints(model, at, -Infinity, Infinity).found) {
      if (near.offM > ICE_NEAR_M) continue;
      if (!last || near.alongM - last.toM > PASS_GAP_M) {
        last = { spot: { at, atM: near.alongM, rank: rankOf(level) }, offM: near.offM, toM: near.alongM };
        spots.push(last.spot);
      } else {
        if (near.offM < last.offM) {
          last.offM = near.offM;
          last.spot.atM = near.alongM;
        }
        last.toM = near.alongM;
      }
    }
  }
  return spots.sort((a, b) => a.atM - b.atM);
}

/** What was said, by place and not by route, so a re-route does not say it again: each spot, how bad, and how far it covers. */
export type IceSaid = Map<string, { at: LonLat; rank: number; coversM: number }>;

/** The spot to warn of at `progressM`, the first within `withinM` ahead not yet said, with those close by it; or null. */
export function iceStep(said: IceSaid, spots: readonly IceSpot[], progressM: number, withinM: number): { atM: number; rank: number; keys: string[] } | null {
  const covered = (s: IceSpot) => [...said.values()].some((o) => o.rank >= s.rank && haversineM(o.at, s.at) <= o.coversM);
  const mark = (s: IceSpot, rank: number) => {
    const key = s.at.join();
    said.set(key, { at: s.at, rank: Math.max(rank, said.get(key)?.rank ?? 0), coversM: ICE_CLUSTER_M });
    return key;
  };
  for (const spot of spots) {
    if (spot.atM <= progressM) continue;
    if (spot.atM - progressM > withinM) return null;
    if (covered(spot)) {
      // A long icy stretch reported all along it is one warning.
      mark(spot, spot.rank);
      continue;
    }
    const close = spots.filter((s) => s.atM >= spot.atM && s.atM - spot.atM <= ICE_CLUSTER_M);
    const rank = Math.max(...close.map((s) => s.rank));
    return { atM: spot.atM, rank, keys: close.map((s) => mark(s, rank)) };
  }
  return null;
}

/** The warning as a cue, so it is timed, worded and kept to the voice level as a road hazard is. */
function iceCue(rank: number, onFoot: boolean): Cue {
  const more = rank === 2 ? t("Impassable") : rank === 1 && !onFoot ? t("Walk the bike") : null;
  const text = t("Snow or ice reported.") + (more ? ` ${more}${fullStop()}` : "");
  return { index: -1, kind: "hazard", source: "hazard", atM: 0, text, movement: null, street: null, severity: null, tier: null, stop: null };
}

/** The line's box, rounded out: the same for wherever along it the rider is. */
function boxOf(line: readonly LonLat[]) {
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [lon, lat] of line) {
    west = Math.min(west, lon);
    south = Math.min(south, lat);
    east = Math.max(east, lon);
    north = Math.max(north, lat);
  }
  const down = (deg: number) => (Math.floor(deg / BOX_DEG) - 1) * BOX_DEG;
  const up = (deg: number) => (Math.ceil(deg / BOX_DEG) + 1) * BOX_DEG;
  return { west: down(west), south: down(south), east: up(east), north: up(north) };
}

/** The current reports in the line's box, asked while `on`. */
function useReports(line: readonly LonLat[], on: boolean, onOwn: (at: LonLat, level: number) => void): readonly WinterMark[] {
  const [reports, setReports] = useState<readonly WinterMark[]>([]);
  const own = useRef(onOwn);
  useEffect(() => void (own.current = onOwn));
  const { west, south, east, north } = useMemo(() => boxOf(line), [line]);
  useEffect(() => {
    if (!on || !Number.isFinite(west)) return;
    let live = 0;
    const ask = () => {
      const asked = ++live;
      void loadWinterMarks(window.location.origin, { west, south, east, north }).then((found) => {
        if (asked === live && found) setReports((had) => (JSON.stringify(had) === JSON.stringify(found) ? had : found));
      });
    };
    const sent = (event: Event) => {
      const { at, level } = (event as CustomEvent<{ at: LonLat; level: number } | null>).detail ?? {};
      if (at && level) own.current(at, level);
      ask();
    };
    ask();
    window.addEventListener(WINTER_SENT_EVENT, sent);
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "hidden" || ridesHidden()) ask();
    }, WINTER_MARKS_EVERY_MS);
    return () => {
      live = -1;
      window.removeEventListener(WINTER_SENT_EVENT, sent);
      window.clearInterval(timer);
    };
  }, [on, west, south, east, north]);
  return reports;
}

/**
 * Says the reports ahead through `tell` (the words said, those shown, and the words as they are later, for a warning held
 * behind a turn's), and gives the card's small line while the one said is still ahead. `on`: riding the line, not a train.
 */
export function useIceAhead(
  { model, ride, level, on, onFoot }: { model: RideModel; ride: RideState; level: Verbosity; on: boolean; onFoot: boolean },
  tell: (said: string, shown: string, again: () => string | null) => void,
): string | null {
  const said = useRef<IceSaid>(new Map());
  const [now, setNow] = useState<{ atM: number; rank: number; spots: readonly IceSpot[] } | null>(null);
  const reports = useReports(model.coordinates, on, (at, own) => said.current.set(`own ${at.join()}`, { at, rank: rankOf(own), coversM: ICE_SPOT_M }));
  const spots = useMemo(() => iceOnLine(model, reports), [model, reports]);
  const latest = useRef({ ride, spots, tell });
  // Where a hazard on the line is said: on it, placed, and no turn missed.
  const progress = on && !ride.off && !ride.alongside && ride.toStartM === undefined && ride.missed === undefined ? ride.progressM : null;
  const speed = ride.speedMs;
  useEffect(() => {
    latest.current = { ride, spots, tell };
  });
  useEffect(() => {
    if (progress === null) return;
    const phase = phasesFor(level, iceCue(0, onFoot), speed, onFoot)[0];
    const due = phase && iceStep(said.current, spots, progress, phase.withinM);
    if (!due) return;
    const cue = iceCue(due.rank, onFoot);
    const again = () => {
      const { ride: at, spots: line } = latest.current;
      if (line !== spots || at.off) {
        // Never heard, and the route or the reports changed since: weighed again.
        for (const key of due.keys) said.current.delete(key);
        return null;
      }
      const leftM = due.atM - (at.progressM ?? 0);
      return leftM > 0 ? cueSpoken(cue, phase.phase, leftM) : null;
    };
    const aheadM = due.atM - progress;
    latest.current.tell(cueSpoken(cue, phase.phase, aheadM), t("In {distance}, {cue}", { distance: formatDistance(aheadM), cue: inSentence(cue, cue.text) }), again);
    setNow({ atM: due.atM, rank: due.rank, spots });
  }, [spots, progress, speed, level, onFoot]);
  // Gone once passed, cleared or left off a new route.
  if (!now || progress === null || now.atM <= progress || !spots.some((s) => s.atM === now.atM)) return null;
  const distance = formatDistanceOneUnit(now.atM - progress);
  // One line, cut off at its end: what to do first.
  if (now.rank === 2) return t("Impassable in {distance}: snow or ice.", { distance });
  if (now.rank === 1 && !onFoot) return t("Walk the bike in {distance}: snow or ice.", { distance });
  const cue = iceCue(0, onFoot);
  return t("In {distance}, {cue}", { distance, cue: inSentence(cue, cue.text) });
}
