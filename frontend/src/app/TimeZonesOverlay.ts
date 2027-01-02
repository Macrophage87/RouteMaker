// The time zone lines on the map (the owner, 2027-01-02: "Put time zones lines on the map when they become relevant."):
// part of the map, with no switch and no card. A line (lib/zones.ts zoneLines) is drawn only where the areas the site
// serves reach well past it on both sides, and then only near them, so it comes by itself with an area across it.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { coverageOutlines, insideCoverage, untilAreasKnown, type LonLat } from "../lib/geo.ts";
import { t } from "../lib/i18n.ts";
import { MAP_LABEL_FONT } from "../lib/mapGlyphs.ts";
import { firstBaseLabel } from "../lib/mapStyle.ts";
import { CENTRAL, EASTERN, zoneAt, zoneLines, type Zone } from "../lib/zones.ts";
import { accessibilityOn, darkMapOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { setSource, useMap } from "./mapOverlay.ts";

export const TIME_ZONES_SOURCE_ID = "time-zones";
export const TIME_ZONES_LINE_LAYER = "time-zones-line";
export const TIME_ZONES_LABEL_LAYER = "time-zones-label";

/** The base map's first road over its water: the line goes under every road, trail and route. */
const FIRST_ROAD = "roads_tunnels_other_casing";

const MILES_A_DEGREE = 69;
/**
 * How far past a line the served areas must reach on each side for it to be drawn, and how far past the areas it is
 * then drawn, miles. Our default, unmeasured; over the strip of Alabama in Georgia's outline, which has no corner 10 miles in.
 */
export const PAST_MILES = 10;
/** The line is asked whether it is near the areas this often, miles. Our default, unmeasured. */
const STEP_MILES = 2;

const DIRECTIONS = [0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6, 7, -7, 8].map((k) => (k * Math.PI) / 8);
/** The places round `at`, `degrees` of latitude away. */
const around = (at: LonLat, degrees: number): LonLat[] => DIRECTIONS.map((a) => moved(at, degrees, a));
function moved([lon, lat]: LonLat, degrees: number, angle: number): LonLat {
  return [lon + (degrees * Math.cos(angle)) / Math.cos((lat * Math.PI) / 180), lat + degrees * Math.sin(angle)];
}

/** Whether the areas served reach PAST_MILES into the zone: an outline does so at one of its corners first. */
const reaches = (zone: Zone): boolean =>
  coverageOutlines().some((ring) => ring.some((p) => zoneAt(p) === zone && around(p, PAST_MILES / MILES_A_DEGREE).every((q) => zoneAt(q) === zone)));

const nearServed = (p: LonLat): boolean => insideCoverage(p) || around(p, PAST_MILES / MILES_A_DEGREE).some(insideCoverage);

/** The parts of a line near the areas served, in steps of at most STEP_MILES. */
function partsNear(points: readonly LonLat[]): LonLat[][] {
  const parts: LonLat[][] = [];
  let part: LonLat[] | null = null;
  let near = false;
  let since = Infinity;
  points.forEach((to, i) => {
    const from = points[Math.max(0, i - 1)];
    const miles = Math.hypot((to[0] - from[0]) * Math.cos((to[1] * Math.PI) / 180), to[1] - from[1]) * MILES_A_DEGREE;
    const steps = Math.max(1, Math.ceil(miles / STEP_MILES));
    for (let s = 1; s <= steps; s += 1) {
      const p: LonLat = [from[0] + ((to[0] - from[0]) * s) / steps, from[1] + ((to[1] - from[1]) * s) / steps];
      since += miles / steps;
      if (since >= STEP_MILES) {
        near = nearServed(p);
        since = 0;
      }
      if (!near) part = null;
      else if (part) part.push(p);
      else parts.push((part = [p]));
    }
  });
  return parts.filter((p) => p.length > 1);
}

/** What each side is called: whole from LABEL_WHOLE_ZOOM, in letters (lib/zones.ts LETTERS, the same in every language) further out. */
const NAMES: Readonly<Record<Zone, { letters: string; whole: () => string }>> = {
  [EASTERN]: { letters: "ET", whole: () => t("Eastern time") },
  [CENTRAL]: { letters: "CT", whole: () => t("Central time") },
};
/** Names are laid out for each of these zooms; past either end the nearest one's stand. Sizes below are our default, unmeasured. */
export const LABEL_ZOOMS = [4, 14] as const;
export const LABEL_WHOLE_ZOOM = 9;
/** Half the width of the words, how far they stand from the line (that and a gap), and from one pair to the next along it, px. */
const WHOLE = { half: 50, off: 60, every: 240 };
const LETTERS = { half: 14, off: 22, every: 160 };

type Feature = { type: "Feature"; properties: Record<string, unknown>; geometry: { type: string; coordinates: unknown } };

/**
 * The names along a part, in pairs, one each side. Each stands at a place of its own in its zone, clear of the line all
 * round, not beside a point on the line by a set offset: so it stays on its side as the line winds and as a ride turns the map.
 */
function labels(part: readonly LonLat[], west: Zone, east: Zone): Feature[] {
  const found: Feature[] = [];
  for (let z = LABEL_ZOOMS[0]; z <= LABEL_ZOOMS[1]; z += 1) {
    const whole = z >= LABEL_WHOLE_ZOOM;
    const { half, off, every } = whole ? WHOLE : LETTERS;
    let since = every / 2;
    part.forEach((p, i) => {
      // A pixel in degrees of latitude there.
      const px = (360 / (512 * 2 ** z)) * Math.cos((p[1] * Math.PI) / 180);
      const from = part[Math.max(0, i - 1)];
      since += Math.hypot((p[0] - from[0]) * Math.cos((p[1] * Math.PI) / 180), p[1] - from[1]) / px;
      if (since < every) return;
      const clear = (at: LonLat, zone: Zone) => zoneAt(at) === zone && around(at, half * px).every((q) => zoneAt(q) === zone);
      for (const angle of DIRECTIONS) {
        const places = [[moved(p, off * px, angle), east], [moved(p, off * px, angle + Math.PI), west]] as const;
        if (!places.every(([at, zone]) => clear(at, zone))) continue;
        for (const [at, zone] of places) {
          found.push({ type: "Feature", properties: { z, name: whole ? NAMES[zone].whole() : NAMES[zone].letters }, geometry: { type: "Point", coordinates: at } });
        }
        since = 0;
        return;
      }
    });
  }
  return found;
}

let made: { areas: unknown; data: { type: "FeatureCollection"; features: Feature[] } } | null = null;
/** The lines and their names for the areas held now (lib/geo.ts), worked out once for them; no features where none is relevant. */
export function timeZonesGeoJson(): { type: "FeatureCollection"; features: Feature[] } {
  const areas = coverageOutlines();
  if (made?.areas === areas) return made.data;
  const features = zoneLines()
    .filter(({ west, east }) => reaches(west) && reaches(east))
    .flatMap(({ points, west, east }) =>
      partsNear(points).flatMap((part): Feature[] => [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: part } }, ...labels(part, west, east)]),
    );
  made = { areas, data: { type: "FeatureCollection", features } };
  return made.data;
}

type Layer = { id: string; type: string; paint: Record<string, unknown> } & Record<string, unknown>;

/**
 * The layers, bottom first, for the light map or the dark, plain or with the accessibility switch. Our colors, picked by
 * eye: a warm gray, no closure's, ferry's or wilderness's, in a long and a short dash, where a state line's are all alike.
 */
export function timeZoneLayers(dark = darkMapOn(), strong = accessibilityOn()): Layer[] {
  const source = TIME_ZONES_SOURCE_ID;
  return [
    {
      id: TIME_ZONES_LINE_LAYER,
      type: "line",
      source,
      filter: ["==", ["geometry-type"], "LineString"],
      layout: { "line-join": "round" },
      paint: { "line-color": dark ? "#b8b0a6" : "#5f574f", "line-width": strong ? 2.5 : 1.5, "line-dasharray": [8, 3, 2, 3] },
    },
    {
      id: TIME_ZONES_LABEL_LAYER,
      type: "symbol",
      source,
      filter: ["==", ["get", "z"], ["max", LABEL_ZOOMS[0], ["min", LABEL_ZOOMS[1], ["floor", ["zoom"]]]]],
      layout: { "text-field": ["get", "name"], "text-font": [MAP_LABEL_FONT], "text-size": strong ? 15 : 13 },
      paint: {
        "text-color": dark ? (strong ? "#ffffff" : "#ddd6cd") : strong ? "#1f1b17" : "#4a433c",
        "text-halo-color": dark ? "#1f1f1f" : "#ffffff",
        "text-halo-width": 2,
      },
    },
  ];
}

export interface TimeZonesProps {
  getMap: () => MapLibreMap | null;
  /** Whether the site has said its areas: judged again then, if that took longer than untilAreasKnown waits. */
  served: boolean;
}

export function TimeZonesOverlay({ getMap, served }: TimeZonesProps) {
  const [data, setData] = useState<ReturnType<typeof timeZonesGeoJson> | null>(null);
  const style = useStressStyle();
  useEffect(() => {
    let live = true;
    void untilAreasKnown().then(() => live && setData(timeZonesGeoJson()));
    return () => void (live = false);
  }, [served]);
  useMap(
    getMap,
    (map) => {
      if (data && (data.features.length > 0 || map.getSource(TIME_ZONES_SOURCE_ID))) setSource(map, TIME_ZONES_SOURCE_ID, data);
    },
    [data],
  );
  // Again when the map turns dark or light, or the accessibility switch turns.
  useMap(
    getMap,
    (map) => {
      if (!map.getSource(TIME_ZONES_SOURCE_ID)) return;
      for (const layer of timeZoneLayers()) {
        if (map.getLayer(layer.id)) {
          for (const [name, value] of Object.entries(layer.paint)) map.setPaintProperty(layer.id, name as never, value as never);
          if (layer.type === "symbol") map.setLayoutProperty(layer.id, "text-size", (layer.layout as Record<string, unknown>)["text-size"] as never);
          continue;
        }
        // The names under the base map's own, which are placed first: they give way to a street's or a town's.
        map.addLayer(layer as never, layer.type !== "symbol" && map.getLayer(FIRST_ROAD) ? FIRST_ROAD : firstBaseLabel(map.getStyle().layers as never));
      }
    },
    [data, style],
  );
  return null;
}
