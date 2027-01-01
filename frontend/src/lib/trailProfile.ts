/**
 * A tapped mountain-bike trail's elevation profile in the road panel (the owner, 2026-10-19: "Include an
 * elevation profile of the trail if possible"). GET /api/trails/{way}/profile (core.trailprofile): the router's
 * USGS 3DEP heights along the trail's OSM way, which is the trail between two junctions or the whole trail where
 * it is mapped as one, so the panel calls it "this section". Drawn with the climb card's chart
 * (lib/climbCard.ts ElevationProfileChart), whose text alternative is the summary ("This section: 0.6 mi (1.0 km),
 * up 120 ft (37 m), down 80 ft (24 m), steepest 14%.").
 *
 * Written with createElement so a test renders it, as climbCard.ts.
 */
import { createElement as h, useEffect, useState, type ReactElement } from "react";
import { ElevationProfileChart, gradeText, profileEnds } from "./climbCard.ts";
import { formatClimb, formatDistance, unitsFirstDeep } from "./format.ts";
import { tEs } from "./i18n.ts";
import { setPanelTrail } from "./trailHighlight.ts";

/** GET /api/trails/{way}/profile (core.api.TrailProfileOut). */
export interface TrailProfile {
  way: number;
  length_m: number;
  gain_m: number;
  loss_m: number;
  max_grade_pct: number | null;
  interval_m: number;
  m: number[];
  elevation_m: (number | null)[];
  grade_pct: (number | null)[];
  /** The way's first and last points, [lon, lat]: the chart's left and right ends (older answers have neither). */
  start?: [number, number] | null;
  end?: [number, number] | null;
  /** The way's line, [lon, lat] from start to end, which the map lights up (older answers have none). */
  line?: [number, number][] | null;
  /** Ridden one way only: "forward" as the line is drawn, "backward" against it (left out where both ways). */
  oneway?: "forward" | "backward" | null;
}

export type TrailProfileState = { kind: "loading" } | { kind: "ready"; profile: TrailProfile } | { kind: "none" } | { kind: "error" };

export const TRAIL_PROFILE_HEADING = tEs("Elevation");
export const TRAIL_PROFILE_LOADING = tEs("Loading the elevation profile…");
export const TRAIL_ONE_WAY = tEs("One way: ridden left to right");
export const TRAIL_PROFILE_ERROR = tEs("The elevation profile is not available right now.");

export function trailProfileUrl(way: number): string {
  return `/api/trails/${encodeURIComponent(String(way))}/profile`;
}

function looksLikeProfile(body: unknown): body is TrailProfile {
  const b = body as Partial<TrailProfile> | null;
  return (
    !!b &&
    typeof b.length_m === "number" &&
    typeof b.gain_m === "number" &&
    typeof b.loss_m === "number" &&
    Array.isArray(b.m) &&
    Array.isArray(b.elevation_m) &&
    Array.isArray(b.grade_pct) &&
    b.m.length === b.elevation_m.length &&
    b.m.length === b.grade_pct.length &&
    b.elevation_m.some((e) => typeof e === "number")
  );
}

/**
 * The profile turned, where it needs to be, so it reads from its north end to its south end, or from its west end to
 * its east end, whichever way the trail mostly runs (the owner, 2026-11-03: "in general people tend to envision things
 * from North to South, and from west to east from an elevation graph"). OSM draws a way in whichever direction its
 * mapper did, so the chart, the map's start and end markers and the words all follow this turned profile. A loop (ends
 * within 50 m, where profileEnds gives no letters) and an older answer without its ends stay as drawn.
 *
 * A one-way trail runs the way it is ridden instead (the owner, 2026-11-03: "One way should keep it's one way. The
 * primary direction should win. This is mainly about keeping a convention unless there's a good reason to break it.").
 */
export function northOrWestFirst(p: TrailProfile): TrailProfile {
  if (p.oneway === "forward") return p;
  if (p.oneway === "backward") return turned(p);
  const start = p.start ?? p.line?.[0] ?? null;
  const end = p.end ?? (p.line && p.line.length > 0 ? p.line[p.line.length - 1] : null);
  if (!start || !end || !profileEnds(start, end)) return p;
  const east = (end[0] - start[0]) * Math.cos((((start[1] + end[1]) / 2) * Math.PI) / 180);
  const north = end[1] - start[1];
  const turn = Math.abs(north) >= Math.abs(east) ? north > 0 : east < 0;
  return turn ? turned(p) : p;
}

/** The profile from its other end. */
function turned(p: TrailProfile): TrailProfile {
  const total = p.m[p.m.length - 1] ?? 0;
  return {
    ...p,
    gain_m: p.loss_m,
    loss_m: p.gain_m,
    m: p.m.map((m) => total - m).reverse(),
    elevation_m: [...p.elevation_m].reverse(),
    // Grades are signed, positive uphill: the other way, uphill is downhill.
    grade_pct: p.grade_pct.map((g) => (g === null ? null : g === 0 ? 0 : -g)).reverse(),
    start: p.end ?? null,
    end: p.start ?? null,
    line: p.line ? [...p.line].reverse() : p.line,
    // A one-way trail turned to run the way it is ridden now runs forward.
    ...(p.oneway ? { oneway: "forward" as const } : {}),
  };
}

/** Ask the API: ready, none (not a drawn trail, or no heights) or error (try later). */
export async function fetchTrailProfile(
  way: number,
  signal?: AbortSignal,
  fetcher: (url: string, init?: RequestInit) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }> = (u, i) => fetch(u, i),
): Promise<TrailProfileState> {
  try {
    const response = await fetcher(trailProfileUrl(way), { headers: { Accept: "application/json" }, signal });
    if (response.status === 404) return { kind: "none" };
    if (!response.ok) return { kind: "error" };
    const body = unitsFirstDeep(await response.json());
    return looksLikeProfile(body) ? { kind: "ready", profile: northOrWestFirst(body) } : { kind: "error" };
  } catch (error) {
    if ((error as { name?: string })?.name === "AbortError") throw error;
    return { kind: "error" };
  }
}

/** The profile in words: its length, climbing, descending and steepest grade, US units first. */
export function trailProfileSummary(p: Pick<TrailProfile, "length_m" | "gain_m" | "loss_m" | "max_grade_pct">): string {
  const vars = { distance: formatDistance(p.length_m), up: formatClimb(p.gain_m), down: formatClimb(p.loss_m) };
  return p.max_grade_pct === null
    ? tEs("This section: {distance}, up {up}, down {down}.", vars)
    : tEs("This section: {distance}, up {up}, down {down}, steepest {grade}.", { ...vars, grade: gradeText(p.max_grade_pct) });
}

/** The panel's elevation part for one trail way: asked once the panel shows the trail; says nothing where there is none. */
export function TrailProfileView({ way, uid }: { way: number; uid: string }): ReactElement | null {
  const [state, setState] = useState<TrailProfileState>({ kind: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    fetchTrailProfile(way, controller.signal).then((next) => {
      if (controller.signal.aborted) return;
      setState(next);
      // The section the chart is of, lit up on the map while the panel shows it (lib/trailHighlight.ts).
      setPanelTrail(next.kind === "ready" ? (next.profile.line ?? null) : null);
    }, () => undefined);
    return () => {
      controller.abort();
      setPanelTrail(null);
    };
  }, [way]);
  return h(TrailProfileBody, { state, uid });
}

/** What the elevation part shows for a state (rendered alone by a test). */
export function TrailProfileBody({ state, uid }: { state: TrailProfileState; uid: string }): ReactElement | null {
  if (state.kind === "none") return null;
  return h(
    "section",
    { className: "road-info-trail-profile", "aria-labelledby": `${uid}-elevation` },
    h("h3", { id: `${uid}-elevation` }, TRAIL_PROFILE_HEADING),
    state.kind === "loading" && h("p", { className: "hint" }, TRAIL_PROFILE_LOADING),
    state.kind === "error" && h("p", { className: "hint" }, TRAIL_PROFILE_ERROR),
    state.kind === "ready" && h(TrailProfileChart, { profile: state.profile, uid }),
  );
}

/** The trail's chart, with the compass point at each end where the answer has the way's ends. */
export function TrailProfileChart({ profile, uid }: { profile: TrailProfile; uid: string }): ReactElement {
  const ends = profile.start && profile.end ? profileEnds(profile.start, profile.end, undefined, !!profile.oneway) : null;
  const summary = trailProfileSummary(profile);
  // A one-way trail says so, and which way (the owner, 2026-11-03: "Make that clear when clicking on it too").
  const way = ends ? ends.words : profile.oneway ? `${TRAIL_ONE_WAY}.` : null;
  return h(ElevationProfileChart, { profile, summary: way ? `${summary} ${way}` : summary, uid, ends });
}
