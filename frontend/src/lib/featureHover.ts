/**
 * The hover cards of a climb and a mountain-bike trail (the owner, 2026-10-20: "Add the hover to climbs too" and
 * "Basically they would work sort of like how our metros do now."): as a station's, a small card under the mouse with
 * the feature's name and a line about it, and a click opens the whole card (the climb card, the trail's road panel).
 * Mouse only: a tap opens the card at once, and the keyboard reaches both cards as before.
 */
import { createElement as h, type ReactElement } from "react";
import { ClimbProfileChart, climbTitle, fetchClimbProfile } from "./climbCard.ts";
import { categoryName, climbClosedWords, climbLength, type Climb } from "./climbs.ts";
import { formatClimb } from "./format.ts";
import type { LonLat } from "./geo.ts";
import { tEs } from "./i18n.ts";
import { fetchSegmentInfo } from "./roadInfo.ts";
import { TrailProfileChart, fetchTrailProfile, type TrailProfile } from "./trailProfile.ts";
import { MTB_LEVEL_OPTIONS } from "./mtbMode.ts";
import { MTB_LEVELS } from "../stressStyle.js";

export interface HoverWords {
  /** Distinguishes one card from another, so the card is built only when it changes. */
  key: string;
  title: string;
  detail: string;
}

/** "Foxville Road up Catoctin Mountain" / "Category 3, 2.1 miles (3.4 km) at 4.6%, up 410 ft (125 m)". */
export function climbHoverWords(c: Climb): HoverWords {
  return {
    key: `climb|${c.id}`,
    title: climbTitle(c),
    // An unnamed climb's title is its category already ("Category 4 climb").
    detail: `${c.name ? `${categoryName(c.category)}, ` : ""}${tEs("{length} at {grade}%, up {climb}", { length: climbLength(c.lengthM), grade: c.gradePct.toFixed(1), climb: formatClimb(c.gainM) })}${c.event ? `. ${climbClosedWords(c)}` : ""}`,
  };
}

/**
 * A trail's name (the stress tiles' `name`, which they carry on mountain-bike trails: `mtb_name` in the table; else
 * "Mountain-bike trail"), then its difficulty and what that is based on (the owner, 2026-10-20: "You'd see trail name,
 * then the difficulty rating and what it's based on"): "Level 1 (green): rated S1 or IMBA 1 in OpenStreetMap", as the
 * road panel's "Mountain-bike difficulty" row says it, or that it is not rated.
 */
/** `way` names the drawn way, so the card is rebuilt (at its own point, with its own profile) on the next way along. */
export function trailHoverWords(properties: Record<string, unknown>, way = ""): HoverWords {
  const named = typeof properties.name === "string" ? properties.name.trim() : "";
  const level = MTB_LEVEL_OPTIONS.find((option) => option.level === Number(properties.mtb_level));
  // Which scale set it, and both where both are mapped (the owner, 2026-10-28); tiles from before the scales were
  // kept carry neither, and the card says what the level means on either, as before.
  const set = mtbScaleWords(properties.mtb_scale, properties.mtb_imba);
  const scale = level ? (set ?? tEs("rated {scale}", { scale: tEs(MTB_LEVELS.find((l: { level: number }) => l.level === level.level)?.scale ?? "") })) : undefined;
  const title = named || tEs("Mountain-bike trail");
  const rated = level ? tEs("{level}: {scale} in OpenStreetMap", { level: level.label, scale: scale! }) : tEs("Not rated: no difficulty is mapped for this trail");
  // What its yellow edge on the map means (stressStyle.js MTB_ATV_EDGE).
  const atv = properties.atv === true;
  return { key: `trail|${way}|${title}|${level?.level ?? ""}${atv ? "|atv" : ""}`, title, detail: atv ? `${tEs("Shared with ATVs.")} ${rated}` : rated };
}

/** The highest grade a scale value names, held to the scale's `top` (`routemaker.singletrack.scale_grade`): `2+` 2, `1-2` 2. */
function scaleGrade(value: unknown, top: number): number | null {
  if (typeof value !== "string") return null;
  const grades = (value.match(/\d+(?:\.\d+)?/g) ?? []).map((n) => Math.trunc(Number(n)));
  return grades.length ? Math.min(Math.max(...grades), top) : null;
}

/**
 * Which scale set a rated trail's level, from the tiles' `mtb_scale` and `mtb_imba` (`routemaker.singletrack.
 * mtb_scale_words`, which a test holds this to): "S2", "IMBA 2", "S2 and IMBA 2 (rated on both scales)", or, where the
 * two differ, the one that set the level first: "IMBA 3 (also rated S2, easier)". Null where neither is carried.
 */
export function mtbScaleWords(sScale: unknown, imba: unknown): string | null {
  const s = scaleGrade(sScale, 6);
  const i = scaleGrade(imba, 4);
  const sWords = `S${s}`;
  const iWords = `IMBA ${i}`;
  if (s !== null && i !== null) {
    const sLevel = Math.min(s, 4);
    if (sLevel === i) return tEs("{s} and {imba} (rated on both scales)", { s: sWords, imba: iWords });
    return tEs("{scale} (also rated {other}, easier)", sLevel > i ? { scale: sWords, other: iWords } : { scale: iWords, other: sWords });
  }
  if (s !== null) return sWords;
  if (i !== null) return iWords;
  return null;
}

// --- The profile in the card ---------------------------------------------------------------------------------------

/** An id-safe uid for a chart's patterns. */
const uidOf = (key: string) => `hover-${key.replace(/[^A-Za-z0-9_-]/g, "")}`;

const climbCharts = new Map<string, Promise<ReactElement | null>>();

/** The climb's profile chart (GET /api/climbs/{id}/profile), kept once drawn; null where there is none. */
export function climbHoverChart(c: Climb, fetcher?: Parameters<typeof fetchClimbProfile>[1]): () => Promise<ReactElement | null> {
  return () => {
    const kept = climbCharts.get(c.id);
    if (kept) return kept;
    const made = fetchClimbProfile(c.id, fetcher).then((state) =>
      state.kind === "ready" ? h(ClimbProfileChart, { climb: c, profile: state.profile, uid: uidOf(c.id) }) : null,
    );
    // An error is not kept: the next hover asks again.
    made.then((element) => element === null && climbCharts.delete(c.id), () => climbCharts.delete(c.id));
    climbCharts.set(c.id, made);
    return made;
  };
}

const trailProfiles = new Map<number, Promise<TrailProfile | null>>();

/**
 * The trail's profile chart: which OSM way the trail at `point` is (GET /api/segment-info, as a click asks), then its
 * heights (GET /api/trails/{way}/profile), kept by way once drawn; null where there is none. `onLine` gets the way's
 * line, for the map to light up (lib/trailHighlight.ts), where the answer has one.
 */
export function trailHoverChart(origin: string, point: LonLat, onLine?: (line: LonLat[]) => void): () => Promise<ReactElement | null> {
  return async () => {
    const info = await fetchSegmentInfo(origin, point, undefined, false, true);
    const way = info.kind === "ready" && info.info.found ? (info.info.osm_way_id ?? null) : null;
    if (way === null) return null;
    let made = trailProfiles.get(way);
    if (!made) {
      made = fetchTrailProfile(way).then((state) => (state.kind === "ready" ? state.profile : null));
      // An error or none is not kept: the next hover asks again.
      made.then((profile) => profile === null && trailProfiles.delete(way), () => trailProfiles.delete(way));
      trailProfiles.set(way, made);
    }
    const profile = await made;
    if (profile === null) return null;
    if (profile.line && profile.line.length >= 2) onLine?.(profile.line);
    return h(TrailProfileChart, { profile, uid: uidOf(String(way)) });
  };
}
