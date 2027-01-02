/**
 * The map's style: the self-hosted Protomaps base map under the stress overlay.
 *
 * Everything the style loads is on this site (PLAN.md, Base map): the archive
 * through the pmtiles protocol, glyphs and sprites from /basemap/, stress tiles
 * from the API. The base map layers themselves come from @protomaps/basemaps
 * and are passed in, so this module stays plain data that node --test can run
 * without the package installed.
 */
import { BASEMAP } from "../stressStyle.js";
import { MASS_SOURCE_ID } from "../massStyle.js";
import CREDITS_DATA from "./credits.json" with { type: "json" };
import { protocolUrl } from "./stressProtocol.ts";
import { refreshTiles, revSuffix } from "./tileRev.ts";
import { t } from "./i18n.ts";
import { SEA_NAME_SOURCE_ID, seaNameSource } from "./seaNames.ts";

export const BASEMAP_SOURCE_ID = "protomaps";

/**
 * The base map's first label layer (else the first label of any): what overlays go under. Not an overlay's own label:
 * the contours' (lib/topoLines.ts) sit under the base map's roads, so a layer put under them is hidden (2026-12-20).
 */
export function firstBaseLabel(layers: ReadonlyArray<{ id: string; type: string; source?: string }>): string | undefined {
  const labels = layers.filter((layer) => layer.type === "symbol");
  return (labels.find((layer) => layer.source === BASEMAP_SOURCE_ID) ?? labels[0])?.id;
}
export const STRESS_SOURCE_ID = "stress";
export { MASS_SOURCE_ID };
export const SPRITE_FLAVOR = "light";
/** The zoom the map opens at, over central DC (MapView.tsx); the rail stations show from it. */
export const OPENING_ZOOM = 11.2;

/**
 * The credits every map view carries, brief, as an in-text citation is
 * (OWNER-DECISIONS 306, amending 301: "keep it brief and put the full information
 * in documentation"): short source names, from credits.json, which
 * tests/test_credits.py holds to the full references in docs/SOURCES.md (dataset,
 * publisher, licence, link, date). Every source a rider sees the work of is here,
 * whatever its licence asks (301):
 *
 * - OpenStreetMap, the base map, routing and place names (ODbL), and Protomaps,
 *   the base map's style and tiles;
 * - DC Open Data, one entry for every District layer used (DDOT traffic volume
 *   and the Central Business District, the Architect of the Capitol boundary, the
 *   Roadway Block, Traffic Signals, Metro stations and entrances, and the
 *   federal-land layers):
 *   CC BY 4.0 asks for the licence and that the data was changed, so both stay;
 * - VDOT traffic volume; Open Baltimore's streets and bike facilities; MDOT SHA's
 *   traffic counts, scenic byways and traffic signals; the City of Alexandria's
 *   streets and traffic signals;
 * - Montgomery County Planning Department's Bicycle LTS (its licence asks for
 *   that name);
 * - USGS 3DEP elevation, for the climb and the Hills slider; the U.S. Census
 *   Bureau's TIGER urban areas, which the stress tiers read; and Photon, the
 *   place search.
 *
 * The panel's font, Atkinson Hyperlegible, is a bundled asset like maplibre-gl: it is
 * credited in the shipped licenses.txt (the "Software licences" link below), not here
 * (OWNER-DECISIONS 384: "credited in licenses.txt").
 *
 * Comparison data used only inside the project is not shown anywhere
 * (credits.test.ts holds it absent).
 */
export const CREDITS: ReadonlyArray<{ text: string; html: string }> = CREDITS_DATA;

/** In the order the map shows them: OpenStreetMap first. */
export const MAP_CREDITS: readonly string[] = CREDITS.map((credit) => credit.html);

/**
 * The rider-facing page that names every data source and open source project with its
 * link and licence (the owner, 2026-10-19), a static page in public/about/ like the stress page.
 */
export const ACKNOWLEDGEMENTS_LINK = `<a href="/about/acknowledgements.html">${t("Acknowledgements")}</a>`;

/**
 * The attribution control's one entry. MapLibre sorts separate entries by
 * length (which put VDOT's first) and drops any entry that is part of a longer
 * one, so a single combined string keeps OpenStreetMap first and absorbs the
 * base map source's own copy of its credit. It ends with the acknowledgements page
 * and the third-party licence notices the build ships (licenses.txt, written by Vite).
 */
export const MAP_ATTRIBUTION: string = [
  ...MAP_CREDITS,
  ACKNOWLEDGEMENTS_LINK,
  `<a href="/licenses.txt">${t("Software licences")}</a>`,
].join(" | ");

export interface BasemapStyle {
  version: 8;
  glyphs: string;
  sprite: string;
  sources: Record<string, unknown>;
  layers: unknown[];
}

/** `flavour`: the sprite's, light unless the map opens dark (lib/mapFlavour.ts; the owner, 2026-11-01: battery audit). */
export function buildStyle(origin: string, basemapLayers: readonly unknown[], flavour: string = SPRITE_FLAVOR): BasemapStyle {
  return {
    version: 8,
    // Absolute because MapLibre resolves glyph and sprite URLs itself; both are
    // fetched on the page's thread, so they carry the page as Referer.
    glyphs: `${origin}/basemap/fonts/{fontstack}/{range}.pbf`,
    sprite: `${origin}/basemap/sprites/v4/${flavour}`,
    sources: {
      [BASEMAP_SOURCE_ID]: {
        type: "vector",
        url: BASEMAP.url,
        // Stated, because the archive's own attribution names only OSM.
        attribution: BASEMAP.attribution,
      },
      [SEA_NAME_SOURCE_ID]: seaNameSource(),
    },
    layers: [...basemapLayers],
  };
}

/**
 * The tile URL templates. After an instance admin's change in the road panel they carry `?rev=<edit
 * generation>` (lib/tileRev.ts), which makes the URL new so the browser and MapLibre ask again; the
 * server ignores it.
 */
export function stressTileTemplate(origin: string): string {
  return protocolUrl(`${origin}/tiles/stress/{z}/{x}/{y}.pbf${revSuffix()}`);
}

export function massTileTemplate(origin: string): string {
  return protocolUrl(`${origin}/tiles/mass/{z}/{x}/{y}.pbf${revSuffix()}`);
}

/** Ask for the stress and Mass Ride tiles again under the new edit generation; returns the sources told. */
export function refreshStressTiles(map: { getSource(id: string): unknown }, origin: string, generation: number): number {
  return refreshTiles(
    map,
    [
      { id: STRESS_SOURCE_ID, template: stressTileTemplate },
      { id: MASS_SOURCE_ID, template: massTileTemplate },
    ],
    origin,
    generation,
  );
}

/**
 * The stress overlay's source. The tiles are fetched through the stress
 * protocol (stressProtocol.ts), which asks again for a tile the API asks to be
 * fetched again; the URL it carries is absolute, the contract's path.
 */
export function stressSource(origin: string) {
  return {
    type: "vector" as const,
    tiles: [stressTileTemplate(origin)],
    minzoom: STRESS_ZOOMS.spines,
    maxzoom: STRESS_ZOOMS.max,
  };
}

/**
 * The Mass Ride map's own tiles (core/mass_tiles.py; OWNER-DECISIONS 415, 417, 418): every road
 * with a capacity, inside the District, at every zoom the stress tiles are asked for. Only Mass
 * Ride mode draws from it; a source no visible layer reads fetches nothing.
 */
export function massSource(origin: string) {
  return {
    type: "vector" as const,
    tiles: [massTileTemplate(origin)],
    minzoom: MASS_MIN_ZOOM,
    maxzoom: STRESS_ZOOMS.max,
  };
}

/**
 * The zooms the stress tiles are drawn at, and where each level of detail
 * starts (core/stress_tiles.py, whose levels tests/test_stress_tiles.py holds
 * equal to these). The owner, 2026-09-29: "Zoom less than 12, show just bike
 * paths and the metro/MARC. 12 and 13, show LTS 3+, 14+ show show the quiet
 * streets." (OWNER-DECISIONS 73); on 2026-10-05, of 12 and 13: "I'm more
 * concerned with the places to ride than the places not to." (391); and on
 * 2026-10-17: "Show traffic stress a couple more zoom levels up", then, of the
 * busy roads and every street, "Both from 12". Below `min`, from `spines`, only the national bike routes are drawn;
 * from `min` only the long traffic-free paths and trails; from `quiet` every
 * segment: the busy roads at LTS 3 and above, the quiet streets, and the rest
 * (QUIET_STREETS_MIN_ZOOM in core/stress_tiles.py). `max` is the source's
 * maxzoom: the deepest tile the map asks for, all of them drawn ahead after
 * each rebuild (core/tile_cache.py), and z15-16 are drawn from the z14 tile.
 */
// `min` 7 (the map's widest until 2027-01-02, lib/widestZoom.ts; was 10): the long trails as far out as the base map's major roads (the
// owner, 2026-10-21: "Long trails as far out as roads").
export const STRESS_ZOOMS = { spines: 2, min: 7, quiet: 12, max: 14 } as const;
/** The Mass Ride capacity tiles' widest zoom (core/mass_tiles.py MIN_ZOOM): z10, where the stress tiles began before. */
export const MASS_MIN_ZOOM = 10;
