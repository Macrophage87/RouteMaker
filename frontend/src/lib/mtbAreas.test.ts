// The mountain-bike trail areas zoomed out (the owner, 2026-12-20: "When zoomed out and mtb is shown, maybe put an icon
// where the trails are, so people can zoom to them."): a badge per park, z7-11, with the trail layer's switch, that eases
// the map in to where the trails draw when tapped.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { baseSurfaces } from "../testSupport/baseSurfaces.ts";
import {
  MTB_AREA,
  MTB_AREA_LAYER_ID,
  MTB_MIN_ZOOM,
  MTB_MODE_MIN_ZOOM,
  MTB_SIGN,
  MTB_TRAIL,
  contrastRatio,
  fadeOverlayLayer,
  mapLevelFilter,
  mtbAreaImageId,
  mtbAreaLayers,
  stressFilters,
} from "../stressStyle.js";
import { lineCenter, mtbAreaAt, mtbAreaPressFree, mtbTrailAt, overlayLayerShown, setOverlayFade, zoomToMtbArea } from "./mapGlue.ts";
import { flavourColours } from "./mapFlavour.ts";
import { mtbAreaHalfSize, mtbSignIcon, mtbSignShape } from "./mtbSigns.ts";
import { hexToRgb } from "./stationIcons.ts";

type Symbol = { id: string; type: string; minzoom: number; maxzoom: number; filter: unknown; layout: Record<string, unknown>; paint: Record<string, unknown> };

function draws(filter: unknown, properties: Record<string, unknown>, zoom = 10): boolean {
  const compiled = spec.featureFilter(filter as never, "filter").filter;
  return compiled({ zoom } as never, { type: 2, properties, geometry: [] } as never);
}

test("one symbol layer from zoom 7 to 11, a badge at each trail's middle that gives way to another, thinner by zoom", () => {
  const [layer] = mtbAreaLayers("stress", "weekday_offpeak", false) as Symbol[];
  assert.equal(layer.id, MTB_AREA_LAYER_ID);
  assert.equal(layer.type, "symbol");
  assert.equal(layer.minzoom, MTB_MODE_MIN_ZOOM);
  assert.equal(layer.maxzoom, MTB_MIN_ZOOM, "none from zoom 12, where the trails and their signs draw");
  assert.equal(layer.layout["symbol-placement"], "line-center", "one per line, not one every few hundred pixels");
  assert.equal(layer.layout["icon-allow-overlap"], false, "a park's many trails thin to about one badge");
  // An ignored placement puts a symbol outside MapLibre's collision grid, so no badge would thin another.
  assert.equal(layer.layout["icon-ignore-placement"], false, "the badges collide with each other");
  assert.equal(layer.layout["icon-rotation-alignment"], "viewport", "upright, not turned with the trail");
  assert.equal(layer.layout["icon-pitch-alignment"], "viewport", "flat to the screen when the map tilts");
  assert.equal(layer.layout["icon-image"], mtbAreaImageId(false));
  assert.equal((mtbAreaLayers("stress", "weekday_offpeak", true) as Symbol[])[0].layout["icon-image"], mtbAreaImageId(true));
  // The padding grows with the zoom, so a park keeps about one badge as it grows on the screen.
  const padding = MTB_AREA.padding as unknown as [string, unknown, unknown, number, number, number, number];
  assert.deepEqual(padding.slice(0, 4), ["interpolate", ["linear"], ["zoom"], MTB_MODE_MIN_ZOOM]);
  assert.ok(padding[4] >= 20 && padding[6] > padding[4]);
  const errors = spec.validateStyleMin({ version: 8, sources: { stress: { type: "vector", tiles: ["https://x/{z}/{x}/{y}"] } }, layers: [layer] } as never);
  assert.deepEqual(errors, []);
});

test("the trails the signs mark, rated or not; in Mountain Bike every trail, as its overview line", () => {
  const plain = stressFilters("weekday_offpeak", false, false, false) as Record<string, unknown>;
  for (const level of [undefined, 1, 2, 3, 4]) assert.equal(draws(plain[MTB_AREA_LAYER_ID], { mtb: true, ...(level ? { mtb_level: level } : {}) }), true, `level ${level ?? "unrated"}`);
  assert.equal(draws(plain[MTB_AREA_LAYER_ID], { tier: 1, trail: true }), false, "not an ordinary trail");
  assert.equal(draws(plain[MTB_AREA_LAYER_ID], { mtb: true, car_free_only: ["weekend"] }), false, "not one kept for another ride time");
  for (const mass of [false, true]) {
    const atTwo = stressFilters("weekday_offpeak", false, mass, 2) as Record<string, unknown>;
    for (const level of [undefined, 1, 2, 3, 4]) assert.equal(draws(atTwo[MTB_AREA_LAYER_ID], { mtb: true, ...(level ? { mtb_level: level } : {}) }), true);
  }
});

test("it shows with the trail layer's switch alone, and fades with a faded difficulty in the key", () => {
  for (const visible of [true, false]) {
    assert.equal(overlayLayerShown(MTB_AREA_LAYER_ID, visible, false, true), true);
    assert.equal(overlayLayerShown(MTB_AREA_LAYER_ID, visible, false, false), false);
  }
  const [layer] = mtbAreaLayers("stress", "weekday_offpeak", false) as Symbol[];
  const faded = fadeOverlayLayer(layer, { ...mapLevelFilter(), mtb: [3] }) as Symbol;
  assert.ok("icon-opacity" in faded.paint, "its icon, as the signs'");
});

test("it fades under a route as the trail signs do", () => {
  const paint: Record<string, unknown> = {};
  const map = { getLayer: (id: string) => (id === MTB_AREA_LAYER_ID ? {} : undefined), setPaintProperty: (id: string, name: string, value: unknown) => void (paint[`${id}.${name}`] = value) };
  setOverlayFade(map, 0.5);
  assert.deepEqual(paint, { [`${MTB_AREA_LAYER_ID}.icon-opacity`]: 0.5 });
});

/**
 * A stand-in map with a badge (or not) under every press: a trail from lon -76.8 to -76.7 at lat 39.3, its middle at
 * (250, 100) on a screen 1000 pixels to a degree of longitude.
 */
function pressMap(badge: boolean, layer = true) {
  const asked: string[][] = [];
  return {
    asked,
    getLayer: (id: string) => (layer && id === MTB_AREA_LAYER_ID ? {} : undefined),
    queryRenderedFeatures: (_box: unknown, options: { layers: string[] }) => {
      asked.push(options.layers);
      return badge ? [{ properties: { mtb: true }, geometry: { type: "LineString", coordinates: [[-76.8, 39.3], [-76.7, 39.3]] } }] : [];
    },
    project: ([lon, lat]: [number, number]) => ({ x: (lon + 77) * 1000, y: 100 + (39.3 - lat) * 1000 }),
    unproject: ([x, y]: [number, number]) => ({ lng: -77 + x / 1000, lat: 39.3 - (y - 100) / 1000 }),
  };
}

const near = (a: [number, number] | null, b: [number, number]) => a !== null && Math.abs(a[0] - b[0]) < 1e-9 && Math.abs(a[1] - b[1]) < 1e-6;

test("a badge sits where MapLibre puts it: halfway along its trail, by the trail's length", () => {
  assert.ok(near(lineCenter([[-76.8, 39.3], [-76.7, 39.3]]), [-76.75, 39.3]));
  // A short leg and a long one: the middle is on the long one, not at the middle point.
  assert.ok(near(lineCenter([[-76.8, 39.3], [-76.79, 39.3], [-76.6, 39.3]]), [-76.7, 39.3]));
  // A part of a MultiLineString with one point draws nothing.
  assert.equal(lineCenter([[-76.8, 39.3]]), null);
});

test("a tap on the badge eases the map to the badge, to zoom 13, where the trails and their signs draw", () => {
  const moves: unknown[] = [];
  assert.equal(zoomToMtbArea(pressMap(true), { x: 254, y: 103 }, 6, (to) => moves.push(to)), true);
  assert.equal(moves.length, 1);
  const [{ center, zoom }] = moves as Array<{ center: [number, number]; zoom: number }>;
  assert.ok(near(center, [-76.75, 39.3]), `to the badge, not the press: ${center}`);
  assert.equal(zoom, MTB_MIN_ZOOM + 1);
  assert.equal(zoomToMtbArea(pressMap(false), { x: 250, y: 100 }, 6, (to) => moves.push(to)), false, "nothing under the press");
  assert.equal(zoomToMtbArea(pressMap(true, false), { x: 250, y: 100 }, 6, (to) => moves.push(to)), false, "the layer not on the map");
  assert.equal(moves.length, 1);
  assert.equal(zoomToMtbArea(pressMap(true), { x: 250, y: 100 }, 6), true, "the hover asks without moving");
});

test("only a press on the badge, within its half size and the slop, counts: not the padded box MapLibre's query hits", () => {
  const half = mtbAreaHalfSize(false);
  assert.equal(half, MTB_AREA.px / 2 + MTB_SIGN.outline);
  assert.equal(mtbAreaHalfSize(true), half * MTB_SIGN.strongScale, "larger with the accessibility switch");
  const at = (x: number, y: number, h = half) => mtbAreaAt(pressMap(true), { x, y }, 6, h);
  for (const [x, y] of [[250, 100], [250 + half + 6, 100], [250, 100 - half - 6], [250 - half - 5, 100 + half + 5]]) assert.ok(near(at(x, y), [-76.75, 39.3]), `hit at ${x},${y}`);
  // MapLibre's query still answers for these (the stand-in returns the badge for any box): the anchor test refuses them.
  for (const [x, y] of [[250 + half + 7, 100], [250, 100 + half + 7], [300, 100], [180, 140]]) assert.equal(at(x, y), null, `miss at ${x},${y}`);
  assert.equal(at(250 + half + 8, 100), null);
  assert.ok(at(250 + half + 8, 100, half * MTB_SIGN.strongScale), "the switch's larger badge reaches further");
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

/** The pixel at (x, y) of an image, as [r, g, b, a]. */
function pixel(image: { width: number; data: Uint8Array }, x: number, y: number): number[] {
  const i = (Math.floor(y) * image.width + Math.floor(x)) * 4;
  return [...image.data.slice(i, i + 4)];
}

test("the badge: a brown rounded square in a white outline with white peaks, larger and darker with the switch", () => {
  const { width } = mtbSignShape("area");
  assert.equal(width, MTB_AREA.px + 2 * MTB_SIGN.outline);
  for (const [colour, scale] of [
    [MTB_TRAIL.color, 1],
    [MTB_TRAIL.strongColor, MTB_SIGN.strongScale],
  ] as const) {
    const image = mtbSignIcon("area", colour, 2, scale);
    const at = (dx: number, dy: number) => pixel(image, image.width / 2 + dx * 2 * scale, image.height / 2 + dy * 2 * scale);
    assert.deepEqual(at(-8, -8), [...hexToRgb(colour), 255], "brown in its top corner");
    assert.deepEqual(at(2, 0), [255, 255, 255, 255], "a white peak in the middle");
    assert.deepEqual(at(0, -(MTB_AREA.px / 2 + MTB_SIGN.outline / 2)), [255, 255, 255, 255], "the white outline");
    assert.equal(pixel(image, 0, 0)[3], 0, "a clear corner, rounded");
  }
});

test("the badge reads on the light and dark base maps: its brown or its white outline 3:1 on every surface, its peaks 4.5:1 on the brown", () => {
  const dark = flavourColours("dark") as unknown as Record<string, unknown>;
  const darkSurfaces = Object.entries(dark).filter(([k, v]) => typeof v === "string" && /^#[0-9a-f]{6}$/i.test(v) && /^(background|earth|park_|wood_|scrub_|water|landcover)/.test(k)) as Array<[string, string]>;
  assert.ok(darkSurfaces.length > 3);
  for (const colour of [MTB_TRAIL.color, MTB_TRAIL.strongColor]) {
    assert.ok(contrastRatio(colour, "#ffffff") >= 4.5, colour);
    for (const [name, surface] of [...Object.entries(baseSurfaces()), ...darkSurfaces]) {
      assert.ok(Math.max(contrastRatio(colour, surface), contrastRatio("#ffffff", surface)) >= 3, `${colour} on ${name} ${surface}`);
    }
  }
});
