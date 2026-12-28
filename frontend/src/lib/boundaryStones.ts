/**
 * The 40 boundary stones of the original District of Columbia, set a mile apart in 1791 and 1792, Virginia's side too
 * (the owner, 2026-12-27: "Add all the DC boundary stones, with their own icon. People look for these a lot.").
 *
 * Places: DC's 2011 survey (DC Open Data, "Boundary Stones Location", CC BY 4.0), good to 2 in. SE 4, set again in 2016,
 * and SE 9, moved in 2016, are from the Boundary Stones Committee's map (dcstones.org, updated 2026-09-11). What stands there: the
 * committee's page on each stone and its May 2026 photos, read 2026-12-27. `where` is in our own words. A stone in a
 * yard says so, and gives no house number.
 */
import stones from "./boundary-stones.json" with { type: "json" };
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import type { SpotRow } from "./spotNearby.ts";
import { hexToRgb, rasterise, type Raster, type Rgb } from "./stationIcons.ts";
import type { StopCardWords } from "./stopCard.ts";

export interface BoundaryStone {
  /** "SW4"; "SOUTH" for a corner. */
  id: string;
  at: LonLat;
  /** For the place search. */
  town: string;
  /** Where to look, in English. */
  where: string;
  /** The year this stone was set. */
  set: number;
  /** Not the first stone. */
  replaced?: boolean;
  /** It stood somewhere else at first. */
  moved?: boolean;
  /** No stone stands here: a plaque only, or away in storage. */
  gone?: "plaque" | "stored";
  /** On private ground, in a front or a back yard, or inside a federal fence. */
  land?: "yard" | "back" | "federal";
  /** No Ride here: it cannot be reached or seen. */
  noRide?: boolean;
}

/** From the south corner, clockwise. The place search has the same file (src/core/geodata), which a test holds equal. */
export const STONES = stones as unknown as readonly BoundaryStone[];

const CORNERS: Readonly<Record<string, string>> = { SOUTH: t("South corner"), WEST: t("West corner"), NORTH: t("North corner"), EAST: t("East corner") };
/** "SW 4", "South corner". */
export const stoneName = ({ id }: BoundaryStone): string => CORNERS[id] ?? `${id.slice(0, 2)} ${id.slice(2)}`;

const GONE = { plaque: t("Stone gone. A plaque marks the spot."), stored: t("Stone in storage since a 2024 crash.") };
const LAND = { yard: t("In a private yard. Look from the street."), back: t("In a private back yard. Ask first."), federal: t("Inside a federal fence. No visitors.") };

/** `riding`: no link to read on the move. */
export function stoneWords(s: BoundaryStone, riding = false): StopCardWords {
  return {
    title: t("Boundary stone, {name}", { name: stoneName(s) }),
    lines: [
      s.gone ? GONE[s.gone] : s.replaced ? t("Replacement stone, set in {year}.", { year: s.set }) : t("Set in {year} on DC's first border.", { year: s.set }),
      ...(s.moved ? [t("Moved from its first spot.")] : []),
      ...(s.land ? [LAND[s.land]] : []),
    ],
    about: s.where,
    website: riding ? null : `https://dcstones.org/${s.id.toLowerCase()}${s.id in CORNERS ? "-cornerstone" : ""}`,
  };
}

/** The nearest stone within a quarter mile of a tapped spot, as lib/ghostBikes.ts ghostSpotRows, for a screen reader and the keyboard. */
export function stoneSpotRows(from: LonLat): SpotRow[] {
  return STONES.map((s) => ({ s, metres: haversineM(from, s.at) }))
    .filter(({ metres }) => metres <= 400)
    .sort((a, b) => a.metres - b.metres)
    .slice(0, 1)
    .map(({ s, metres }) => ({
      id: `stone-${s.id}`,
      kind: "stone",
      point: s.at,
      name: stoneWords(s).title,
      kindText: "",
      label: stoneName(s),
      icon: "star",
      noRide: s.noRide,
      words: (far) => {
        const words = stoneWords(s);
        return { ...words, lines: [...words.lines, far] };
      },
      metres,
    }));
}

/** The icon's size, in CSS px. */
export const STONE_PX = 30;
const INK = hexToRgb("#1f2937");
const WHITE = hexToRgb("#ffffff");
const FACE = hexToRgb("#e3c08a");
const SIDE = hexToRgb("#a37b45");

/** Square, its top edges cut as the real ones are, `grow` px larger all round. */
const block = (x: number, y: number, grow: number) => Math.abs(x - 15) < 7.2 + grow && y < 26 + grow && y > 4.5 - grow + Math.max(0, Math.abs(x - 15) - 3.5) * 0.9;
/** The iron fence most of them stand in, a post and two rails each side: so it is no gravestone. */
const fence = (x: number, y: number, grow: number) => {
  const side = Math.abs(x - 15);
  return (Math.abs(side - 12) < 0.9 + grow && y > 3 - grow && y < 27 + grow) || ([9.5, 21.5].some((rail) => Math.abs(y - rail) < 0.9 + grow) && side < 12);
};

/** A sandstone post in its iron fence. `gone`: an empty outline, white so a sign under it does not fill it. */
export function stoneIcon(icon: string, pixelRatio: number, scale = 1): Raster {
  const density = pixelRatio * scale;
  const at = (x: number, y: number): Rgb | null => {
    if (icon === "gone") {
      if (block(x, y, 1.3)) return block(x, y, 0) ? WHITE : INK;
    } else if (block(x, y, 1.3)) return block(x, y, 0) ? (x > 17 ? SIDE : FACE) : INK;
    return fence(x, y, 0) ? INK : fence(x, y, 1.6) || block(x, y, 2.5) ? WHITE : null;
  };
  return rasterise(Math.round(STONE_PX * density), pixelRatio, (px, py) => at(px / density, py / density));
}

export function stonesGeoJson(): object {
  return {
    type: "FeatureCollection",
    features: STONES.map((s) => ({ type: "Feature", properties: { id: s.id, icon: s.gone ? "gone" : "stone", name: stoneName(s) }, geometry: { type: "Point", coordinates: s.at } })),
  };
}
