// The mountain-bike trail areas zoomed out (the owner, 2026-12-20: "When zoomed out and mtb is shown, maybe put an icon
// where the trails are, so people can zoom to them."; then "Given the sparsity, maybe something to indicate the number
// and difficulty of trails in the area too."): z7-11, one badge per area of trails, with its length and a bar by
// difficulty, that fits the map to the area when tapped; then (Stephen, 2026-12-20) "Also make the bar wider if there's
// more trails. If the area is named, include that."
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { baseSurfaces } from "../testSupport/baseSurfaces.ts";
import {
  MTB_AREA,
  MTB_AREA_LAYER_ID,
  MTB_AREA_SOURCE_ID,
  MTB_LEVELS,
  MTB_MIN_ZOOM,
  MTB_MODE_MIN_ZOOM,
  MTB_SIGN,
  MTB_TRAIL,
  contrastRatio,
  fadeOverlayLayer,
  mapLevelFilter,
  mtbAreaLayers,
  mtbAreaTrailFilter,
} from "../stressStyle.js";
import { mtbAreaAt, mtbAreaCamera, mtbAreaPressFree, mtbTrailAt, overlayLayerShown, setOverlayFade, zoomToMtbArea } from "./mapGlue.ts";
import { flavourColours } from "./mapFlavour.ts";
import { METRES_PER_MILE } from "./format.ts";
import {
  AREA_LEVEL_KEYS,
  SIMPLIFIED_LENGTH_RATIO,
  AREA_NAME_KINDS,
  AREA_SAMPLES,
  NOT_A_PARK,
  areaName,
  barUnits,
  mtbAreaShortName,
  thinSamples,
  mtbAreaBarWidth,
  mtbAreaBox,
  mtbAreaName,
  mtbAreaWords,
  namedPlaces,
  mtbAreaFeature,
  mtbAreaIcon,
  mtbAreaImageId,
  mtbAreaLabel,
  syncMtbAreas,
  thinAreas,
  trailAreas,
  type MtbAreaMap,
  type TrailArea,
  type TrailPiece,
} from "./mtbAreas.ts";
import { hexToRgb } from "./stationIcons.ts";

type Symbol = { id: string; type: string; source: string; minzoom: number; maxzoom: number; filter: unknown; layout: Record<string, unknown>; paint: Record<string, unknown> };

function draws(filter: unknown, properties: Record<string, unknown>, zoom = 10): boolean {
  const compiled = spec.featureFilter(filter as never, "filter").filter;
  return compiled({ zoom } as never, { type: 2, properties, geometry: [] } as never);
}

// A tile's edges in degrees (z/x/y as MapLibre numbers them).
const tileLon = (x: number, z: number) => (x / 2 ** z) * 360 - 180;
const tileLat = (y: number, z: number) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 2 ** z))) * 180) / Math.PI;
/** Metres along an east-west line, on the sphere MapLibre's Mercator uses. */
const eastWestM = (dLon: number, lat: number) => ((dLon * Math.PI) / 180) * 6378137 * Math.cos((lat * Math.PI) / 180);

// Two z10 tiles side by side over the Patapsco valley; the edge between them at lon -76.9921875.
const Z = 10;
const Y = 391;
const EDGE = tileLon(293, Z);
const LAT = (tileLat(Y, Z) + tileLat(Y + 1, Z)) / 2;
const west = { z: Z, x: 292, y: Y };
const east = { z: Z, x: 293, y: Y };

test("one symbol layer from zoom 7 to 11, from its own source: a badge per area, never hidden by another layer's name, upright", () => {
  const [layer] = mtbAreaLayers("stress", "weekday_offpeak", false) as Symbol[];
  assert.equal(layer.id, MTB_AREA_LAYER_ID);
  assert.equal(layer.type, "symbol");
  assert.equal(layer.source, MTB_AREA_SOURCE_ID);
  assert.equal(layer.minzoom, MTB_MODE_MIN_ZOOM);
  assert.equal(layer.maxzoom, MTB_MIN_ZOOM, "none from zoom 12, where the trails and their signs draw");
  assert.deepEqual(layer.layout["icon-image"], ["get", "image"]);
  assert.deepEqual(layer.layout["text-field"], ["get", "label"]);
  for (const part of ["icon", "text"]) {
    assert.equal(layer.layout[`${part}-allow-overlap`], true, `${part}: a town's name does not hide it (badges are thinned by lib/mtbAreas.ts)`);
    assert.equal(layer.layout[`${part}-ignore-placement`], false, `${part}: the names under it give way`);
  }
  assert.equal(layer.layout["icon-rotation-alignment"], "viewport", "upright, not turned with the map");
  assert.equal(layer.layout["icon-pitch-alignment"], "viewport", "flat to the screen when the map tilts");
  assert.equal(layer.layout["text-anchor"], "left", "its length beside it");
  // The words start past the image's widest part, the badge's or its wider bar's (the feature's `half`).
  const offset = (l: Symbol, half: number) => {
    const compiled = spec.createPropertyExpression(l.layout["text-offset"] as never, "layout", spec.latest.layout_symbol["text-offset" as never] as never);
    assert.equal(compiled.result, "success");
    return (compiled.value as { evaluate(g: object, f: object): number[] }).evaluate({ zoom: 10 }, { type: 1, properties: { half }, geometry: [] });
  };
  const size = layer.layout["text-size"] as number;
  assert.deepEqual(offset(layer, 12).map((v) => +v.toFixed(4)), [+((12 + MTB_AREA.text.gap) / size).toFixed(4), 0]);
  assert.deepEqual(offset(layer, 26).map((v) => +v.toFixed(4)), [+((26 + MTB_AREA.text.gap) / size).toFixed(4), 0]);
  const strong = (mtbAreaLayers("stress", "weekday_offpeak", true) as Symbol[])[0];
  assert.ok((strong.layout["text-size"] as number) > (layer.layout["text-size"] as number), "larger words with the switch");
  assert.equal(strong.paint["text-color"], MTB_TRAIL.strongColor);
  const errors = spec.validateStyleMin({ version: 8, glyphs: "https://x/{fontstack}/{range}.pbf", sources: { [MTB_AREA_SOURCE_ID]: { type: "geojson", data: { type: "FeatureCollection", features: [] } } }, layers: [layer] } as never);
  assert.deepEqual(errors, []);
});

test("the trails it counts: the ones the signs mark, rated or not; in Mountain Bike every trail, as its overview line", () => {
  const plain = mtbAreaTrailFilter("weekday_offpeak", false);
  for (const level of [undefined, 1, 2, 3, 4]) assert.equal(draws(plain, { mtb: true, ...(level ? { mtb_level: level } : {}) }), true, `level ${level ?? "unrated"}`);
  assert.equal(draws(plain, { tier: 1, trail: true }), false, "not an ordinary trail");
  assert.equal(draws(plain, { mtb: true, car_free_only: ["weekend"] }), false, "not one kept for another ride time");
  for (const level of [undefined, 1, 2, 3, 4]) assert.equal(draws(mtbAreaTrailFilter("weekday_offpeak", 2), { mtb: true, ...(level ? { mtb_level: level } : {}) }), true);
  assert.equal(draws(mtbAreaTrailFilter("weekday_offpeak", true), { mtb: true }), false, "none while every trail is routable (no not-for-routes trails to find)");
});

test("it shows with the trail layer's switch alone; a key's faded difficulties fade a badge whose every trail is one of them, its words too", () => {
  for (const visible of [true, false]) {
    assert.equal(overlayLayerShown(MTB_AREA_LAYER_ID, visible, false, true), true);
    assert.equal(overlayLayerShown(MTB_AREA_LAYER_ID, visible, false, false), false);
  }
  const [layer] = mtbAreaLayers("stress", "weekday_offpeak", false) as Symbol[];
  const faded = fadeOverlayLayer(layer, { ...mapLevelFilter(), mtb: [3, 4] }) as Symbol;
  const fadedWhen = (has: number[]) => {
    const properties = Object.fromEntries(AREA_LEVEL_KEYS.map((k) => [`has_${k}`, has.includes(k)]));
    const opacity = (name: string) => {
      const compiled = spec.createPropertyExpression(faded.paint[name] as never, "paint", spec.latest.paint_symbol[name as never] as never);
      assert.equal(compiled.result, "success", name);
      return (compiled.value as { evaluate(g: object, f: object): number }).evaluate({ zoom: 10 }, { type: 1, properties, geometry: [] });
    };
    const icon = opacity("icon-opacity");
    assert.equal(opacity("text-opacity"), icon, "its words with its icon");
    return icon < 1;
  };
  assert.equal(fadedWhen([3]), true, "black only");
  assert.equal(fadedWhen([3, 4]), true, "black and red");
  assert.equal(fadedWhen([1, 3]), false, "a green trail still shown");
  assert.equal(fadedWhen([0]), false, "unrated, not faded");
});

test("it fades under a route as the trail signs do, its words with it", () => {
  const paint: Record<string, unknown> = {};
  const map = { getLayer: (id: string) => (id === MTB_AREA_LAYER_ID ? {} : undefined), setPaintProperty: (id: string, name: string, value: unknown) => void (paint[`${id}.${name}`] = value) };
  setOverlayFade(map, 0.5);
  assert.deepEqual(paint, { [`${MTB_AREA_LAYER_ID}.icon-opacity`]: 0.5, [`${MTB_AREA_LAYER_ID}.text-opacity`]: 0.5 });
});

/** A trail at `lat` from `from` to `to` degrees of longitude, as `tile` carries it. */
const piece = (tile: TrailPiece["tile"], from: number, to: number, level: number | null = null, lat = LAT): TrailPiece => ({ tile, level, lines: [[[from, lat], [to, lat]]] });
const close = (a: number, b: number, share = 0.005) => Math.abs(a - b) <= Math.abs(b) * share;
// A z10 or z9 tile's lengths are put back to their true length (SIMPLIFIED_LENGTH_RATIO).
const F10 = 1 / 0.989;
const F9 = 1 / 0.967;

test("a trail across two tiles counts once: each tile's copy only within its own tile, not the buffer it shares", () => {
  // Both tiles carry the whole trail (each with its buffer past the edge): it is 0.02 degrees long.
  const [area, ...rest] = trailAreas([piece(west, EDGE - 0.01, EDGE + 0.01, 2), piece(east, EDGE - 0.01, EDGE + 0.01, 2)]);
  assert.equal(rest.length, 0, "one area");
  assert.ok(close(area.total, eastWestM(0.02, LAT) * F10), `${area.total} m`);
  assert.ok(close(area.metres[2], area.total), "all blue");
  // Without its tile, a piece is measured whole: the same trail twice would count twice.
  assert.ok(close(trailAreas([piece(null, EDGE - 0.01, EDGE + 0.01), piece(null, EDGE - 0.01, EDGE + 0.01)])[0].total, 2 * eastWestM(0.02, LAT)));
  // A tile's buffer alone (a trail wholly over the edge in the neighbour) counts nothing there.
  assert.deepEqual(trailAreas([piece(west, EDGE + 0.002, EDGE + 0.004)]), []);
  // A parent tile kept on screen while its children load: the children's copies are left out.
  const parent = { z: Z - 1, x: 146, y: Y >> 1 };
  assert.ok(close(trailAreas([piece(parent, EDGE - 0.01, EDGE + 0.01), piece(west, EDGE - 0.01, EDGE + 0.01), piece(east, EDGE - 0.01, EDGE + 0.01)])[0].total, eastWestM(0.02, LAT) * F9));
});

test("zoomed out, a trail's length is put back to its true length: the farther-out tiles are simplified, which cuts its corners", () => {
  // Measured 2026-12-20 on the Patapsco tiles (one sample): the length as drawn over the true length, by the tile's zoom.
  assert.deepEqual(SIMPLIFIED_LENGTH_RATIO, { 7: 0.884, 8: 0.936, 9: 0.967, 10: 0.989 });
  const at = (z: number) => {
    const n = 2 ** z;
    const tile = { z, x: Math.floor(((-76.8 + 180) / 360) * n), y: Math.floor(((1 - Math.log(Math.tan(Math.PI / 4 + (39.3 * Math.PI) / 360)) / Math.PI) / 2) * n) };
    return trailAreas([{ tile, level: 1, lines: [[[-76.801, 39.3], [-76.799, 39.3]]] }])[0].total;
  };
  const drawn = eastWestM(0.002, 39.3);
  for (const [z, ratio] of [[7, 0.884], [8, 0.936], [9, 0.967], [10, 0.989]]) assert.ok(close(at(z), drawn / ratio, 1e-6), `zoom ${z}: ${at(z)} m`);
  for (const z of [11, 12]) assert.ok(close(at(z), drawn, 1e-6), `zoom ${z}: as drawn`);
  assert.ok(close(trailAreas([piece(null, -76.801, -76.799, 1, 39.3)])[0].total, drawn, 1e-6), "no tile: as measured");
  assert.ok(at(7) > at(10) && at(10) > at(11), "the farther out, the more is put back");
});

test("a park's trails are one area, with its length by difficulty; a park 10 km off is another; the longer first", () => {
  const lat2 = LAT + 0.002; // about 220 m north
  const park = [
    piece(west, EDGE - 0.03, EDGE - 0.02, 1),
    piece(west, EDGE - 0.02, EDGE - 0.01, 3, lat2),
    piece(west, EDGE - 0.012, EDGE - 0.011, null),
    piece(west, EDGE - 0.012, EDGE - 0.006, 4, LAT - 0.003),
  ];
  const far = [piece(west, EDGE - 0.2, EDGE - 0.19, 2)];
  const areas = trailAreas([...far, ...park]);
  assert.equal(areas.length, 2);
  const [big, small] = areas;
  assert.ok(big.total > small.total);
  const m = (d: number, lat = LAT) => eastWestM(d, lat) * F10;
  assert.deepEqual(
    big.metres.map((v) => Math.round(v)),
    [m(0.001), m(0.01), 0, m(0.01, lat2), m(0.006, LAT - 0.003)].map((v) => Math.round(v)),
    "unrated, green, blue, black, red",
  );
  assert.ok(close(small.metres[2], m(0.01)) && small.total === small.metres[2]);
  // Its box and its point: the point is on one of its trails, near the middle.
  assert.ok(close(big.bounds[0], EDGE - 0.03, 1e-6) && close(big.bounds[2], EDGE - 0.006, 1e-6));
  assert.ok(big.bounds[1] < LAT - 0.0029 && big.bounds[3] > lat2 - 1e-6);
  const onTrail = [LAT, lat2, LAT - 0.003].some((lat) => Math.abs(big.at[1] - lat) < 1e-9);
  assert.ok(onTrail, `the badge's point ${big.at} is on a trail`);
  // The same areas whichever order the tiles come in.
  assert.deepEqual(trailAreas([...park].reverse().concat(far)).map((a) => Math.round(a.total)), areas.map((a) => Math.round(a.total)));
});

test("one feature of a zoomed-out tile, its trails far apart, is an area for each place, not one for them all", () => {
  // As the tiles below zoom 11 carry them: every unnamed, unrated trail in the tile merged into one MultiLineString.
  // Joined whole, beta said "Patapsco Valley State Park, 1753 mi" northwest of DC (2026-12-27).
  const tile = { z: 8, x: 73, y: 97 };
  const trail = (lon: number, lat: number) => [[lon, lat], [lon + 0.02, lat]];
  const merged: TrailPiece = { tile, level: null, lines: [trail(-77.3, 39.13), trail(-77.3, 39.132), trail(-76.8, 39.3)] };
  const areas = trailAreas([merged]);
  assert.equal(areas.length, 2);
  assert.ok(close(areas[0].total, (2 * eastWestM(0.02, 39.13)) / 0.936, 0.01), String(areas[0].total));
  assert.ok(areas[0].bounds[2] < -77.27 && areas[1].bounds[0] > -76.81, "each area's box is its own trails'");
});

test("the areas are the same at every zoom: the join is by metres on a fixed grid, about MTB_AREA.joinM", () => {
  const gapDeg = (metres: number) => metres / eastWestM(1, LAT);
  const join = (metres: number) => trailAreas([piece(null, -77.2, -77.19, 1), piece(null, -77.19 + gapDeg(metres), -77.18 + gapDeg(metres), 1)]).length === 1;
  assert.equal(join(MTB_AREA.joinM * 0.8), true, "nearer than the join: one area");
  assert.equal(join(MTB_AREA.joinM * 4), false, "far apart: two");
  // Thousands of pieces stay fast (a view's worth of trails at z11).
  const many: TrailPiece[] = [];
  for (let i = 0; i < 4000; i += 1) many.push(piece(null, -77 + (i % 200) * 0.01, -77 + (i % 200) * 0.01 + 0.004, (i % 5) || null, 38.5 + Math.floor(i / 200) * 0.02));
  const started = performance.now();
  trailAreas(many);
  assert.ok(performance.now() - started < 2000, "under two seconds");
});

test("the bar: each difficulty's share of the length, in whole pixels, at least two for any the area has, a pixel's gap between two", () => {
  const W = MTB_AREA.bar.width;
  const G = MTB_AREA.bar.gap;
  assert.equal(G, 1);
  /** The bar's whole width: its colours and the gaps between them. */
  const across = (u: number[]) => u.reduce((a, b) => a + b, 0) + G * (u.filter((v) => v > 0).length - 1);
  assert.deepEqual(barUnits([1, 1, 1, 0, 0]), [6, 6, 6, 0, 0], "three levels: two gaps");
  assert.deepEqual(barUnits([5, 0, 0, 0, 0]), [W, 0, 0, 0, 0], "unrated only: all brown, no gap");
  assert.deepEqual(barUnits([0, 0, 0, 0, 5]), [0, 0, 0, 0, W], "red only");
  assert.deepEqual(barUnits([0, 0, 0, 0, 0]), [W, 0, 0, 0, 0], "nothing measured: brown");
  const units = barUnits([700, 200, 100, 0, 0]);
  assert.equal(across(units), W);
  assert.deepEqual(units, [12, 4, 2, 0, 0]);
  const short = barUnits([1000, 0, 0, 1, 0]);
  assert.equal(short[3], MTB_AREA.bar.minPx, "one short black trail still shows");
  assert.equal(short[0], W - G - MTB_AREA.bar.minPx);
  for (const metres of [[3, 5, 7, 11, 13], [1, 0, 0, 0, 1e6], [5, 5, 5, 0, 0], [1, 1, 1, 1, 0]]) {
    const u = barUnits(metres);
    assert.equal(across(u), W, String(metres));
    const coloured = W - G * (metres.filter((m) => m > 0).length - 1);
    const total = metres.reduce((a, b) => a + b, 0);
    for (const [i, m] of metres.entries()) if (m > 0) assert.ok(u[i] >= MTB_AREA.bar.minPx && Math.abs(u[i] - (m / total) * coloured) <= MTB_AREA.bar.minPx, `${metres}: ${u}`);
  }
});

/** The pixel at (x, y) of an image, as [r, g, b, a]. */
function pixel(image: { width: number; data: Uint8Array }, x: number, y: number): number[] {
  const i = (Math.floor(y) * image.width + Math.floor(x)) * 4;
  return [...image.data.slice(i, i + 4)];
}

test("the badge's image: the brown badge with white peaks, and under it the bar in the levels' colours by their share, in one white outline", () => {
  for (const strong of [false, true]) {
    const scale = strong ? MTB_SIGN.strongScale : 1;
    const units = [2, 9, 4, 2, 0];
    const image = mtbAreaIcon(units, strong, 2);
    const half = MTB_AREA.px / 2 + MTB_SIGN.outline;
    assert.equal(image.width, Math.ceil(2 * half * 2 * scale));
    assert.equal(image.height, Math.ceil((half + MTB_AREA.bar.top + MTB_AREA.bar.height + MTB_SIGN.outline) * 2 * scale));
    // A point (dx, dy) CSS px from the badge's middle.
    const at = (dx: number, dy: number) => pixel(image, (half + dx) * 2 * scale, (half + dy) * 2 * scale);
    const brown = strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color;
    assert.deepEqual(at(-8, -8), [...hexToRgb(brown), 255], "brown in the badge's top corner");
    assert.deepEqual(at(2, 0), [255, 255, 255, 255], "a white peak in the middle");
    assert.equal(pixel(image, 0, 0)[3], 0, "a clear corner, rounded");
    // Along the bar's middle: 2 px brown, 9 green, 4 blue, 2 black, no red, a white pixel between each two.
    const y = MTB_AREA.bar.top + MTB_AREA.bar.height / 2;
    const left = -MTB_AREA.bar.width / 2;
    const colours = [brown, MTB_LEVELS[0].color, MTB_LEVELS[1].color, MTB_LEVELS[2].color, "#ffffff"];
    const along: Array<[number, number]> = [[0.5, 0], [1.5, 0], [2.5, 4], [3.5, 1], [11.5, 1], [12.5, 4], [13.5, 2], [16.5, 2], [17.5, 4], [18.5, 3], [19.5, 3]];
    for (const [x, colour] of along) assert.deepEqual(at(left + x, y), [...hexToRgb(colours[colour]), 255], `bar at ${x}`);
    // The white outline between the badge and the bar, and round the bar.
    assert.deepEqual(at(0, MTB_AREA.bar.top - 1), [255, 255, 255, 255]);
    assert.deepEqual(at(left - 1, y), [255, 255, 255, 255]);
    assert.deepEqual(at(0, MTB_AREA.bar.top + MTB_AREA.bar.height + 1), [255, 255, 255, 255]);
  }
  assert.notEqual(mtbAreaImageId([9, 4, 2, 0, 2], false), mtbAreaImageId([9, 4, 2, 0, 2], true));
  assert.notEqual(mtbAreaImageId([9, 4, 2, 0, 2], false), mtbAreaImageId([9, 4, 0, 2, 2], false));
});

test("its words: the area's length, miles or kilometres as the Units setting says", () => {
  assert.equal(mtbAreaLabel(14 * METRES_PER_MILE, false), "14 mi");
  assert.equal(mtbAreaLabel(3.24 * METRES_PER_MILE, false), "3.2 mi");
  assert.equal(mtbAreaLabel(23_000, true), "23 km");
  assert.equal(mtbAreaLabel(20, false), "0.1 mi", "never 0.0");
  const feature = mtbAreaFeature({ metres: [0, 1609.344, 0, 0, 0], total: 1609.344, bounds: [-77, 39, -76.9, 39.1], at: [-76.95, 39.05] }, false, false);
  assert.equal(feature.properties.label, "1.0 mi");
  assert.deepEqual([feature.properties.has_1, feature.properties.has_2, feature.properties.has_0], [true, false, false]);
  assert.deepEqual(feature.geometry.coordinates, [-76.95, 39.05]);
});

test("the bar's colours are 3:1 or more on its white outline, the words 4.5:1 on their white halo; the badge reads on the light and dark maps", () => {
  for (const colour of [...MTB_LEVELS.map((l) => l.color), MTB_TRAIL.color, MTB_TRAIL.strongColor]) assert.ok(contrastRatio(colour, MTB_SIGN.outlineColor) >= 3, colour);
  for (const strong of [false, true]) {
    const [layer] = mtbAreaLayers("stress", "weekday_offpeak", strong) as Symbol[];
    assert.ok(contrastRatio(layer.paint["text-color"] as string, layer.paint["text-halo-color"] as string) >= 4.5);
    assert.ok((layer.paint["text-halo-width"] as number) >= 2);
  }
  const dark = flavourColours("dark") as unknown as Record<string, unknown>;
  const darkSurfaces = Object.entries(dark).filter(([k, v]) => typeof v === "string" && /^#[0-9a-f]{6}$/i.test(v) && /^(background|earth|park_|wood_|scrub_|water|landcover)/.test(k)) as Array<[string, string]>;
  assert.ok(darkSurfaces.length > 3);
  for (const colour of [MTB_TRAIL.color, MTB_TRAIL.strongColor]) {
    for (const [name, surface] of [...Object.entries(baseSurfaces()), ...darkSurfaces]) {
      assert.ok(Math.max(contrastRatio(colour, surface), contrastRatio("#ffffff", surface)) >= 3, `${colour} on ${name} ${surface}`);
    }
  }
});

test("two badges never overlap: where they would at this zoom, the longer area's stays", () => {
  const area = (total: number, x: number): TrailArea & { x: number } => ({ metres: [total, 0, 0, 0, 0], total, bounds: [0, 0, 0, 0], at: [0, 0], x });
  const box = () => mtbAreaBox("14 mi", false);
  const kept = thinAreas([area(1000, 0), area(5000, 30), area(2000, 300)], (a) => ({ x: a.x, y: 100 }), box);
  assert.deepEqual(kept.map((k) => k.area.total), [5000, 2000], "the short one beside the long one waits for a closer zoom");
  assert.equal(thinAreas([area(1000, 0), area(5000, 400)], (a) => ({ x: a.x, y: 100 }), box).length, 2);
  // A wider bar takes more room: two badges 30 px apart fit with the narrowest bars, not with the widest.
  const at = (bar: number) => thinAreas([area(1000, 0), area(5000, 40)], (a) => ({ x: a.x, y: 100 }), () => ({ ...mtbAreaBox("", false, bar), right: mtbAreaBox("", false, bar).right - MTB_AREA.text.gap }), 0);
  assert.equal(at(20).length, 2);
  assert.equal(at(48).length, 1);
});

test("a name that does not fit beside another badge is left off, the badge kept; one that fits stays", () => {
  const area = (total: number, x: number, y: number) => ({ total, x, y, name: "Patapsco Valley State Park" });
  const boxes = (a: { total: number; name: string }) => [mtbAreaBox(mtbAreaWords(a.total, false, a.name), false, mtbAreaBarWidth(a.total)), mtbAreaBox(mtbAreaWords(a.total, false), false, mtbAreaBarWidth(a.total))];
  // The short one below the long one's name: its own name, taller, would run into it; its length alone does not.
  const kept = thinAreas([area(30_000, 0, 100), area(3000, 90, 150)], (a) => ({ x: a.x, y: a.y }), boxes);
  assert.deepEqual(kept.map((k) => [k.area.total, k.fit]), [[30_000, 0], [3000, 1]], "the longer keeps its name; the shorter shows without");
  const apart = thinAreas([area(30_000, 0, 100), area(3000, 600, 100)], (a) => ({ x: a.x, y: a.y }), boxes);
  assert.deepEqual(apart.map((k) => k.fit), [0, 0]);
  // A shorter badge where the longer one's name would run: every bare badge is placed first, so the name gives way and
  // the shorter badge stays (with its own name, which runs off to the right, clear of the longer badge).
  const named = mtbAreaBox(mtbAreaWords(30_000, false, "Patapsco Valley State Park"), false, mtbAreaBarWidth(30_000));
  const bare = mtbAreaBox(mtbAreaWords(30_000, false), false, mtbAreaBarWidth(30_000));
  const x = 120;
  assert.ok(bare.right + 4 < x + mtbAreaBox("1.9 mi", false).left - 4 && named.right > x, "the bare badges clear, the name over the shorter one");
  const under = thinAreas([area(30_000, 0, 100), area(3000, x, 100)], (a) => ({ x: a.x, y: a.y }), boxes);
  assert.deepEqual(under.map((k) => [k.area.total, k.fit]), [[30_000, 1], [3000, 0]], "both badges; the longer one's name left off");
});

test("a name too long for two lines drops a parent park's name it starts with; else it ends with an ellipsis", () => {
  const parents = ["Patapsco Valley State Park", "Patapsco Valley State Park Orange Grove Area", "Rock Creek Park"];
  assert.equal(mtbAreaShortName("Patapsco Valley State Park Orange Grove Area", parents), "Orange Grove Area");
  assert.equal(mtbAreaName(mtbAreaShortName("Patapsco Valley State Park Orange Grove Area", parents)), "Orange Grove Area");
  assert.equal(mtbAreaShortName("Patapsco Valley State Park", parents), "Patapsco Valley State Park", "two lines: as it is");
  assert.equal(mtbAreaShortName("Patapsco Valley State Park Orange Grove Area", ["Rock Creek Park"]), "Patapsco Valley State Park Orange Grove Area", "no parent in view");
  const long = mtbAreaName(mtbAreaShortName("Patapsco Valley State Park Orange Grove Area", []));
  assert.equal(long, "Patapsco Valley\nState Park Orange…");
});

/** A stand-in map with a badge at (250, 100) (lon -76.75, lat 39.3; 1000 pixels to a degree), or none. */
function pressMap(badge: boolean, layer = true, label = "14 mi") {
  const asked: string[][] = [];
  return {
    asked,
    getLayer: (id: string) => (layer && id === MTB_AREA_LAYER_ID ? {} : undefined),
    queryRenderedFeatures: (_box: unknown, options: { layers: string[] }) => {
      asked.push(options.layers);
      return badge ? [{ properties: { label, w: -76.8, s: 39.28, e: -76.74, n: 39.31 }, geometry: { type: "Point", coordinates: [-76.75, 39.3] } }] : [];
    },
    project: ([lon, lat]: [number, number]) => ({ x: (lon + 77) * 1000, y: 100 + (39.3 - lat) * 1000 }),
    unproject: ([x, y]: [number, number]) => ({ lng: -77 + x / 1000, lat: 39.3 - (y - 100) / 1000 }),
  };
}

test("a longer area's bar is wider: 20 px to 2 mi, 48 px from 40 mi, by steps of its length's ratio between", () => {
  const mi = (n: number) => n * METRES_PER_MILE;
  assert.equal(mtbAreaBarWidth(mi(0.3)), 20);
  assert.equal(mtbAreaBarWidth(mi(2)), 20);
  assert.equal(mtbAreaBarWidth(mi(40)), 48);
  assert.equal(mtbAreaBarWidth(mi(400)), 48);
  assert.equal(mtbAreaBarWidth(0), 20);
  let last = 0;
  for (const n of [1, 2, 3, 5, 8, 14, 25, 40, 60]) {
    const w = mtbAreaBarWidth(mi(n));
    assert.equal(w % 2, 0, `${n} mi: even, centred under the badge`);
    assert.ok(w >= last, `${n} mi: never narrower for more trail`);
    last = w;
  }
  assert.ok(mtbAreaBarWidth(mi(14)) > 30 && mtbAreaBarWidth(mi(14)) < 44, "a middling park, in between");
  // The bar's colours and gaps fill the wider bar.
  const units = barUnits([700, 200, 100, 50, 0], 48);
  assert.equal(units.reduce((a, b) => a + b, 0) + 3 * MTB_AREA.bar.gap, 48);
});

test("the wider bar's image: the badge still in its middle, the outline round the whole bar; its own image", () => {
  for (const strong of [false, true]) {
    const scale = strong ? MTB_SIGN.strongScale : 1;
    const units = barUnits([600, 300, 100, 0, 0], 48);
    const image = mtbAreaIcon(units, strong, 2);
    const side = 48 / 2 + MTB_SIGN.outline;
    const half = MTB_AREA.px / 2 + MTB_SIGN.outline;
    assert.equal(image.width, Math.ceil(2 * side * 2 * scale), "as wide as the bar and its outline");
    const at = (dx: number, dy: number) => pixel(image, (side + dx) * 2 * scale, (half + dy) * 2 * scale);
    const brown = strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color;
    assert.deepEqual(at(-8, -8), [...hexToRgb(brown), 255], "the badge in the middle");
    assert.deepEqual(at(8, -8), [...hexToRgb(brown), 255]);
    assert.equal(at(-20, -8)[3], 0, "clear beside the badge");
    const y = MTB_AREA.bar.top + MTB_AREA.bar.height / 2;
    assert.deepEqual(at(-23.5, y), [...hexToRgb(brown), 255], "the bar to its left end");
    assert.deepEqual(at(23.5, y), [...hexToRgb(MTB_LEVELS[1].color), 255], "and its right");
    assert.deepEqual(at(-24.5, y), [255, 255, 255, 255], "the outline round its end");
    assert.deepEqual(at(20, MTB_AREA.bar.top - 1), [255, 255, 255, 255]);
  }
  assert.notEqual(mtbAreaImageId(barUnits([1, 0, 0, 0, 0], 20), false), mtbAreaImageId(barUnits([1, 0, 0, 0, 0], 48), false), "each width its own image");
});

test("only a press on the badge, its bar or its words, within the slop, counts; larger with the switch", () => {
  const box = mtbAreaBox("14 mi", false);
  const hit = (x: number, y: number, strong = false) => mtbAreaAt(pressMap(true), { x, y }, 6, strong);
  for (const [x, y] of [[250, 100], [250 + box.left - 6, 100], [250, 100 + box.top - 6], [250, 100 + box.bottom + 6], [250 + box.right + 6, 100]]) {
    assert.deepEqual(hit(x, y), { at: [-76.75, 39.3], bounds: [-76.8, 39.28, -76.74, 39.31] }, `hit at ${x},${y}`);
  }
  for (const [x, y] of [[250 + box.left - 7, 100], [250, 100 + box.bottom + 7], [250 + box.right + 7, 100], [250, 100 + box.top - 7]]) assert.equal(hit(x, y), null, `miss at ${x},${y}`);
  assert.ok(hit(250, 100 + box.bottom + 8, true), "the switch's larger badge reaches further");
  assert.ok(mtbAreaBox("140 mi", false).right > box.right, "longer words, a wider box");
});

test("the press follows the wider bar and the name: on the bar's end or the name's last letters it counts", () => {
  const label = mtbAreaWords(30 * METRES_PER_MILE, false, "Patapsco Valley State Park");
  const map = (bar: number) => ({ ...pressMap(true, true, label), queryRenderedFeatures: () => [{ properties: { label, bar, w: -76.8, s: 39.28, e: -76.74, n: 39.31 }, geometry: { type: "Point", coordinates: [-76.75, 39.3] } }] });
  const narrow = mtbAreaBox("14 mi", false);
  const wide = mtbAreaBox(label, false, 48);
  assert.ok(wide.left < narrow.left - 10 && wide.right > narrow.right + 60 && wide.top < narrow.top, String(Object.values(wide)));
  const y = 100 + MTB_AREA.bar.top;
  assert.ok(mtbAreaAt(map(48), { x: 250 + wide.left - 3, y }, 6, false), "the wide bar's left end");
  assert.equal(mtbAreaAt(pressMap(true), { x: 250 + wide.left - 3, y }, 6, false), null, "not a narrow badge's");
  assert.ok(mtbAreaAt(map(48), { x: 250 + wide.right - 2, y: 100 + wide.top + 4 }, 6, false), "the name's end");
});

test("the name: wrapped to lines of about 20 letters, two at most, over the length; none, the length alone", () => {
  assert.equal(mtbAreaName("Rock Creek Park"), "Rock Creek Park");
  assert.equal(mtbAreaName("Patapsco Valley State Park"), "Patapsco Valley\nState Park");
  assert.equal(mtbAreaName("Northwest Branch Stream Valley Park"), "Northwest Branch\nStream Valley Park");
  assert.equal(mtbAreaName("Seneca Creek State Park"), "Seneca Creek\nState Park", "two lines evened out, no word alone");
  const long = mtbAreaName("Patapsco Valley State Park Woodstock Area Annex");
  assert.equal(long.split("\n").length, 2);
  assert.ok(long.endsWith("…") && long.split("\n").every((l) => l.length <= MTB_AREA.text.nameChars));
  assert.equal(mtbAreaName("Supercalifragilisticexpialidocious"), "Supercalifragilisticexpialidocious", "a long word alone on its line");
  assert.equal(mtbAreaWords(14 * METRES_PER_MILE, false, "Rock Creek Park"), "Rock Creek Park\n14 mi");
  assert.equal(mtbAreaWords(23_000, true, "Rock Creek Park"), "Rock Creek Park\n23 km", "the length in the Units setting's units");
  assert.equal(mtbAreaWords(14 * METRES_PER_MILE, false, null), "14 mi");
  const feature = mtbAreaFeature({ metres: [0, 30_000, 0, 0, 0], total: 30_000, bounds: [-77, 39, -76.9, 39.1], at: [-76.95, 39.05] }, false, false, "Rock Creek Park");
  assert.equal(feature.properties.label, "Rock Creek Park\n19 mi");
  assert.equal(feature.properties.bar, mtbAreaBarWidth(30_000));
  assert.equal(feature.properties.half, feature.properties.bar / 2 + MTB_SIGN.outline);
});

/** A base map place: its `pois` point (name, kind, id, min_zoom) and `landuse` square, [w, s, e, n] in degrees. */
function basePlace(id: number, name: string | null, kind: string, [w, s, e, n]: number[], minZoom = 9) {
  return {
    poi: { id, properties: { kind, ...(name ? { name } : {}), min_zoom: minZoom }, geometry: { type: "Point", coordinates: [(w + e) / 2, (s + n) / 2] } },
    landuse: { id, properties: { kind }, geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } },
  };
}

test("an area is named for the smallest named park that holds most of its trails; with none, no name", () => {
  // Trails from -76.80 to -76.76 at lat 39.30: inside a park, inside a state forest round it, in a county park beside.
  const line = Array.from({ length: 41 }, (_, i) => [-76.8 + i * 0.001, 39.3]);
  const [area] = trailAreas([{ tile: null, level: 1, lines: [line] }]);
  const forest = basePlace(1, "Big State Forest", "nature_reserve", [-77.2, 39.0, -76.4, 39.6]);
  const park = basePlace(2, "Avalon Area", "nature_reserve", [-76.81, 39.29, -76.75, 39.31]);
  const half = basePlace(3, "Quarter Park", "park", [-76.77, 39.29, -76.7, 39.31]);
  const other = basePlace(4, "Far Park", "park", [-76.5, 39.29, -76.4, 39.31]);
  const unnamed = basePlace(5, null, "park", [-76.805, 39.295, -76.77, 39.305]);
  const golf = basePlace(6, "Links", "golf_course", [-76.805, 39.295, -76.77, 39.305]);
  const all = [forest, park, half, other, unnamed, golf];
  const places = namedPlaces(all.map((p) => p.poi), all.map((p) => p.landuse));
  assert.deepEqual(places.map((p) => p.name).sort(), ["Avalon Area", "Big State Forest", "Far Park", "Quarter Park"], "a golf course or a nameless park names nothing");
  assert.equal(areaName(area, places), "Avalon Area", "the smallest that holds most of it, not the forest round it");
  assert.equal(areaName(area, namedPlaces([forest.poi, half.poi], [forest.landuse, half.landuse])), "Big State Forest", "a park holding a quarter of it is not its name");
  assert.equal(areaName(area, namedPlaces([other.poi], [other.landuse])), null, "a park beside it is not its name");
  assert.equal(areaName(area, namedPlaces([], [park.landuse])), null, "a polygon with no named point names nothing");
  assert.equal(areaName(area, []), null);
  // A park split over two tiles: both pieces count; a hole in it does not.
  const west = { ...park.landuse, geometry: { type: "Polygon", coordinates: [[[-76.81, 39.29], [-76.775, 39.29], [-76.775, 39.31], [-76.81, 39.31], [-76.81, 39.29]]] } };
  const east = { ...park.landuse, geometry: { type: "MultiPolygon", coordinates: [[[[-76.775, 39.29], [-76.75, 39.29], [-76.75, 39.31], [-76.775, 39.31], [-76.775, 39.29]]]] } };
  assert.equal(areaName(area, namedPlaces([park.poi], [west, east])), "Avalon Area");
  assert.equal(areaName(area, namedPlaces([park.poi], [west])), "Avalon Area", "over half of it, in one piece, is enough");
  const westThird = { ...west, geometry: { type: "Polygon", coordinates: [[[-76.81, 39.29], [-76.785, 39.29], [-76.785, 39.31], [-76.81, 39.31], [-76.81, 39.29]]] } };
  assert.equal(areaName(area, namedPlaces([park.poi], [westThird])), null, "under half is not");
  const holed = { ...park.landuse, geometry: { type: "Polygon", coordinates: [park.landuse.geometry.coordinates[0], [[-76.805, 39.295], [-76.765, 39.295], [-76.765, 39.305], [-76.805, 39.305], [-76.805, 39.295]]] } };
  assert.equal(areaName(area, namedPlaces([park.poi], [holed])), null, "trails in the park's hole are not in it");
});

test("a state park the base map has only as a point (a protected_area, no polygon) names the area its point is among", () => {
  // Patapsco Valley and Gunpowder Falls State Parks, in our archive: a pois point, min_zoom 8, and no landuse polygon.
  const line = Array.from({ length: 41 }, (_, i) => [-76.8 + i * 0.001, 39.3]);
  const [area] = trailAreas([{ tile: null, level: 1, lines: [line] }]);
  const point = (id: number, name: string, lon: number, lat: number, minZoom: number) => basePlace(id, name, "protected_area", [lon, lat, lon, lat], minZoom).poi;
  const state = point(1, "Patapsco Valley State Park", -76.79, 39.301, 8);
  assert.equal(areaName(area, namedPlaces([state], [])), "Patapsco Valley State Park", "its point among the trails");
  assert.equal(areaName(area, namedPlaces([point(1, "Patapsco Valley State Park", -76.79, 39.308, 8)], [])), "Patapsco Valley State Park", "or within about a kilometre of them");
  assert.equal(areaName(area, namedPlaces([point(1, "Patapsco Valley State Park", -76.79, 39.32, 8)], [])), null, "2 km off, not");
  assert.equal(areaName(area, namedPlaces([point(2, "Little Park", -76.78, 39.3, 12), state], [])), "Patapsco Valley State Park", "of two points, the bigger place's (lowest min_zoom)");
  // A long run of trails (here 80 miles) is not named for a park at one end of it, nor for one inside its box but off its trails.
  const long = Array.from({ length: 1501 }, (_, i) => [-77.5 + i * 0.001, 39.3]);
  const [run] = trailAreas([{ tile: null, level: 1, lines: [long] }]);
  assert.equal(areaName(run, namedPlaces([point(1, "Patapsco Valley State Park", -76.01, 39.301, 8)], [])), null, "most of the trails are not there");
  const [bent] = trailAreas([{ tile: null, level: 1, lines: [[...line, ...Array.from({ length: 41 }, (_, i) => [-76.76, 39.3 + i * 0.001])]] }]);
  assert.equal(areaName(bent, namedPlaces([point(1, "Patapsco Valley State Park", -76.79, 39.33, 8)], [])), null, "in the box, 2.6 km from a trail");
  // A big park's samples stand for a kilometer or more each: a point on its trail between two of them still names it.
  const winding = Array.from({ length: 5001 }, (_, i) => [-76.8 + Math.abs((i % 200) - 100) * 0.001, 39.2 + i * 0.00002]);
  const [big] = trailAreas([{ tile: null, level: 1, lines: [winding] }]);
  assert.ok(big.total / AREA_SAMPLES > 1000, String(big.total));
  for (let i = 2000; i < 2200; i += 7) assert.equal(areaName(big, namedPlaces([point(1, "Patapsco Valley State Park", winding[i][0], winding[i][1], 8)], [])), "Patapsco Valley State Park", String(i));
  // Half of an even straight trail must be within 10 km of a point at its end: 19 km of trail is, 21 km is not.
  for (const [km, name] of [[19, "Patapsco Valley State Park"], [21, null]] as const) {
    const lon = (km * 1000) / eastWestM(1, 39.3);
    const [straight] = trailAreas([{ tile: null, level: 1, lines: [Array.from({ length: 401 }, (_, i) => [-76.8 + (i / 400) * lon, 39.3])] }]);
    assert.equal(areaName(straight, namedPlaces([point(1, "Patapsco Valley State Park", -76.8, 39.3, 8)], [])), name, `${km} km`);
  }
  // Only when no polygon holds the trails: a sub-area's polygon names it before the state park's point.
  const avalon = basePlace(3, "Avalon Area", "nature_reserve", [-76.81, 39.29, -76.75, 39.31], 12);
  assert.equal(areaName(area, namedPlaces([state, avalon.poi], [avalon.landuse])), "Avalon Area");
  // A place whose polygon is in the tiles but holds too little of the trails does not name it by its point either.
  const beside = basePlace(4, "Quarter Park", "park", [-76.77, 39.29, -76.7, 39.31]);
  assert.equal(areaName(area, namedPlaces([beside.poi], [beside.landuse])), null);
});

test("a name that is a road, a trail, a race course or a leftover holding names nothing; nor a recreation ground", () => {
  const line = Array.from({ length: 41 }, (_, i) => [-76.8 + i * 0.001, 39.3]);
  const [area] = trailAreas([{ tile: null, level: 1, lines: [line] }]);
  const square = [-76.81, 39.29, -76.75, 39.31];
  // Each of these is in our archive as a park or a reserve; the rule is by the name's words, not a list of places.
  for (const name of ["Baltimore-Washington Parkway", "Glatfelter Easement", "Chapman Residual", "Dogwood Surplus Site", "Torrey C Brown Rail Trail", "Gwynns Falls Trail", "Pimlico Race Course", "Laurel Racecourse"]) {
    assert.match(name, NOT_A_PARK);
    const place = basePlace(1, name, "nature_reserve", square);
    assert.equal(areaName(area, namedPlaces([place.poi], [place.landuse])), null, name);
    assert.equal(areaName(area, namedPlaces([place.poi], [])), null, `${name}, by its point`);
  }
  for (const name of ["Patapsco Valley State Park", "Rock Creek Park", "Trailside Nature Center Park", "Parkville Woods", "Gunpowder Falls State Park"]) assert.doesNotMatch(name, NOT_A_PARK, name);
  const field = basePlace(1, "Avalon Fields", "recreation_ground", square);
  assert.equal(areaName(area, namedPlaces([field.poi], [field.landuse])), null, "a recreation ground");
  assert.ok(!AREA_NAME_KINDS.includes("recreation_ground"));
});

test("an area's samples for its name are thinned to about 200 by length, their metres still its length", () => {
  const line = Array.from({ length: 3001 }, (_, i) => [-76.8 + i * 0.0001, 39.3 + (i % 2) * 0.0001]);
  const [area] = trailAreas([{ tile: null, level: 1, lines: [line] }]);
  const count = area.samples!.length / 3;
  assert.ok(count <= AREA_SAMPLES + 1 && count >= AREA_SAMPLES - 10, String(count));
  let sum = 0;
  for (let i = 2; i < area.samples!.length; i += 3) sum += area.samples![i];
  assert.ok(Math.abs(sum - area.total) < 1e-6 * area.total);
  assert.deepEqual(thinSamples([1, 2, 3, 4, 5, 6], 9), [1, 2, 3, 4, 5, 6], "fewer than that: kept as they are");
});

test("a tap fits the map to the area: never closer than zoom 15, nor farther out than 13, where the trails draw", () => {
  const area = { at: [-76.75, 39.3] as [number, number], bounds: [-76.8, 39.28, -76.74, 39.31] as [number, number, number, number] };
  const asked: unknown[] = [];
  const fit = (zoom: number) => ({
    cameraForBounds: (bounds: unknown, options: unknown) => {
      asked.push([bounds, options]);
      return { center: { lng: -76.77, lat: 39.295 }, zoom, bearing: 0 };
    },
  });
  assert.deepEqual(mtbAreaCamera(fit(14.2), area), { center: [-76.77, 39.295], zoom: 14.2 }, "the whole area");
  assert.deepEqual(asked[0], [[[-76.8, 39.28], [-76.74, 39.31]], { padding: 48, maxZoom: MTB_AREA.maxZoom }]);
  assert.equal(MTB_AREA.maxZoom, 15);
  assert.deepEqual(mtbAreaCamera(fit(16), area).zoom, 15);
  assert.deepEqual(mtbAreaCamera(fit(11.5), area), { center: [-76.75, 39.3], zoom: MTB_MIN_ZOOM + 1 }, "too big to fit at 13: about the badge, at 13");
  assert.deepEqual(mtbAreaCamera({}, area), { center: [-76.75, 39.3], zoom: 13 });
  // The press: moved once, to the area; nothing under it, or no layer, moves nothing; the hover only asks.
  const moves: unknown[] = [];
  assert.equal(zoomToMtbArea({ ...pressMap(true), ...fit(14) }, { x: 254, y: 103 }, 6, (to) => moves.push(to)), true);
  assert.deepEqual(moves, [{ center: [-76.77, 39.295], zoom: 14 }]);
  assert.equal(zoomToMtbArea(pressMap(false), { x: 250, y: 100 }, 6, (to) => moves.push(to)), false, "nothing under the press");
  assert.equal(zoomToMtbArea(pressMap(true, false), { x: 250, y: 100 }, 6, (to) => moves.push(to)), false, "the layer not on the map");
  assert.equal(zoomToMtbArea(pressMap(true), { x: 250, y: 100 }, 6), true, "the hover asks without moving");
  assert.equal(moves.length, 1);
});

test("a badge's press gives way to a station, the route, a card, Go's other routes, an open card, a drag's end and a faded badge", () => {
  const free = { station: false, line: false, goPress: false, popupOpen: false, afterDrag: false, featureCard: false, choiceLine: false, routeFade: 1 };
  assert.equal(mtbAreaPressFree(free), true);
  for (const key of ["station", "line", "popupOpen", "afterDrag", "featureCard", "choiceLine"] as const) assert.equal(mtbAreaPressFree({ ...free, [key]: true }), false, key);
  assert.equal(mtbAreaPressFree({ ...free, line: true, goPress: true }), true, "in Go a press on the route's line plans nothing");
  assert.equal(mtbAreaPressFree({ ...free, routeFade: 0.5 }), false, "faded under a route, the press is the route's");
});

test("a badge is not a trail's line: a press on one never opens the road panel", () => {
  const map = pressMap(true);
  assert.equal(mtbTrailAt(map, { x: 250, y: 100 }, 6, [MTB_AREA_LAYER_ID]), null);
  assert.deepEqual(map.asked, []);
});

/** A stand-in map for syncMtbAreas: the stress tiles' trails, its zoom, the layer's visibility, its images and source. */
function syncMap(features: unknown[], zoom = 10, visibility = "visible") {
  const listeners = new Map<string, Array<(event: { sourceId?: string }) => void>>();
  const images = new Map<string, { width: number }>();
  const data: Array<{ features: Array<{ properties: Record<string, unknown> }> }> = [];
  const state = { zoom, visibility, features, removed: [] as string[], queries: 0, baseQueries: 0, base: null as null | { pois: unknown[]; landuse: unknown[] } };
  const source = { setData: (d: object) => void data.push(d as never) };
  const map: MtbAreaMap = {
    getLayer: (id) => (id === MTB_AREA_LAYER_ID ? {} : undefined),
    getSource: (id) => (id === MTB_AREA_SOURCE_ID ? source : id === "stress" || (id === "protomaps" && state.base) ? {} : undefined),
    getLayoutProperty: () => state.visibility,
    getZoom: () => state.zoom,
    querySourceFeatures: (id, { sourceLayer }) => {
      if (id === "protomaps") {
        state.baseQueries += 1;
        return state.base?.[sourceLayer as "pois" | "landuse"] ?? [];
      }
      state.queries += 1;
      return state.features;
    },
    project: ([lon, lat]) => ({ x: (lon + 77) * 1000, y: (39.3 - lat) * 1000 }),
    hasImage: (id) => images.has(id),
    addImage: (id, image) => void images.set(id, image),
    removeImage: (id) => {
      images.delete(id);
      state.removed.push(id);
    },
    on: (type, listener) => void listeners.set(type, [...(listeners.get(type) ?? []), listener]),
    off: (type, listener) => void listeners.set(type, (listeners.get(type) ?? []).filter((l) => l !== listener)),
    triggerRepaint: () => {},
  };
  const fire = (type: string, event = {}) => (listeners.get(type) ?? []).forEach((l) => l(event));
  return { map, fire, images, data, state, listeners };
}

const tileFeature = (tile: { z: number; x: number; y: number }, from: number, to: number, level?: number) => ({
  tile,
  properties: { mtb: true, ...(level ? { mtb_level: level } : {}) },
  geometry: { type: "LineString", coordinates: [[from, LAT], [to, LAT]] },
});

test("on the map: the badges are worked out as it comes to rest, set only when they change, and their unused images go", () => {
  const park = [tileFeature(west, EDGE - 0.02, EDGE + 0.01, 1), tileFeature(east, EDGE - 0.02, EDGE + 0.01, 1), tileFeature(west, EDGE - 0.015, EDGE - 0.01, 3)];
  const { map, fire, images, data, state, listeners } = syncMap(park);
  const sync = syncMtbAreas(map);
  fire("idle");
  assert.equal(data.length, 1);
  const [badge] = data[0].features;
  assert.equal(data[0].features.length, 1, "one park, one badge");
  assert.equal(badge.properties.label, mtbAreaLabel(eastWestM(0.035, LAT) * F10, false));
  assert.ok(images.has(badge.properties.image as string), "its image added");
  // Coming to rest again with nothing new asks nothing and sets nothing (the render after setData does not loop).
  fire("idle");
  assert.equal(state.queries, 1);
  fire("moveend");
  fire("idle");
  assert.equal(state.queries, 2);
  assert.equal(data.length, 1, "the same badges: not set again");
  // A tile of the stress source loads: worked out again; another source's data does not.
  fire("sourcedata", { sourceId: MTB_AREA_SOURCE_ID });
  fire("idle");
  assert.equal(state.queries, 2);
  // Another park instead: a new image, and the first goes once two updates have not used it.
  state.features = [tileFeature(west, EDGE - 0.02, EDGE - 0.01, 4)];
  fire("sourcedata", { sourceId: "stress" });
  fire("idle");
  assert.equal(data.length, 2);
  assert.ok(images.has(badge.properties.image as string), "kept while the last data may still draw it");
  fire("moveend");
  fire("idle");
  assert.ok(!images.has(badge.properties.image as string) && state.removed.includes(badge.properties.image as string));
  // The layer hidden (the switch off): no badges, and no query.
  state.visibility = "none";
  const queries = state.queries;
  fire("idle");
  assert.deepEqual(data.at(-1)!.features, []);
  assert.equal(state.queries, queries);
  sync.stop();
  assert.ok([...listeners.values()].every((l) => l.length === 0));
});

test("zoomed far out, an area under half a mile is left out; from zoom 10 it shows", () => {
  const tiny = [tileFeature(west, EDGE - 0.005, EDGE - 0.001, 1)];
  for (const [zoom, count] of [[9, 0], [10, 1]] as const) {
    const { map, fire, data } = syncMap(tiny, zoom);
    syncMtbAreas(map);
    fire("idle");
    assert.equal(data.at(-1)!.features.length, count, `zoom ${zoom}`);
  }
  const { map, fire, data } = syncMap(tiny, 12);
  syncMtbAreas(map);
  fire("idle");
  assert.deepEqual(data.at(-1)!.features, [], "none from zoom 12, where the trails draw");
});

test("on the map: a badge takes its park's name from the base map's tiles, and gets it when they come", () => {
  const park = [tileFeature(west, EDGE - 0.02, EDGE + 0.01, 1), tileFeature(east, EDGE - 0.02, EDGE + 0.01, 1)];
  const { map, fire, data, state } = syncMap(park);
  syncMtbAreas(map);
  fire("idle");
  assert.equal(data.at(-1)!.features[0].properties.label, mtbAreaLabel(eastWestM(0.03, LAT) * F10, false), "no base map: the length alone");
  const place = basePlace(7, "Patapsco Valley State Park", "nature_reserve", [EDGE - 0.05, LAT - 0.01, EDGE + 0.05, LAT + 0.01]);
  state.base = { pois: [place.poi], landuse: [place.landuse] };
  fire("sourcedata", { sourceId: "protomaps" });
  fire("idle");
  const [badge] = data.at(-1)!.features;
  assert.equal(badge.properties.label, `Patapsco Valley\nState Park\n${mtbAreaLabel(eastWestM(0.03, LAT) * F10, false)}`);
  assert.equal(badge.properties.bar, mtbAreaBarWidth(eastWestM(0.03, LAT) * F10));
  // At rest again after a move that brought no base map tile: the name is kept, the base map not asked again.
  const asked = state.baseQueries;
  fire("moveend");
  fire("idle");
  assert.equal(state.baseQueries, asked, "the same areas, the same base map tiles: nothing asked");
  assert.equal(data.at(-1)!.features[0].properties.label, badge.properties.label);
  // A base map tile comes: asked again. The state park as the archive has it, a protected_area point with no polygon,
  // among the trails, names the badge; a sub-area's long name drops the park's name it starts with.
  const point = basePlace(8, "Patapsco Valley State Park", "protected_area", [EDGE, LAT, EDGE, LAT], 8);
  state.base = { pois: [point.poi], landuse: [] };
  fire("sourcedata", { sourceId: "protomaps" });
  fire("idle");
  assert.ok(state.baseQueries > asked);
  assert.equal(data.at(-1)!.features[0].properties.label, `Patapsco Valley\nState Park\n${mtbAreaLabel(eastWestM(0.03, LAT) * F10, false)}`);
  const sub = basePlace(9, "Patapsco Valley State Park Orange Grove Area", "nature_reserve", [EDGE - 0.05, LAT - 0.01, EDGE + 0.05, LAT + 0.01], 12);
  state.base = { pois: [point.poi, sub.poi], landuse: [sub.landuse] };
  fire("sourcedata", { sourceId: "protomaps" });
  fire("idle");
  assert.equal(data.at(-1)!.features[0].properties.label, `Orange Grove Area\n${mtbAreaLabel(eastWestM(0.03, LAT) * F10, false)}`);
});
