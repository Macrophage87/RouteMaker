// Public water and restrooms from OpenStreetMap: the switches and what they
// keep, the data file, the icons, the points along a route and everything said in words.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { expression } from "@maplibre/maplibre-gl-style-spec";
import { parseRepair } from "./repair.ts";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import {
  ALONG_ROUTE_M,
  APPROXIMATE_DETAIL,
  THRONE_CAUTION,
  THRONE_DETAILS,
  WATER_CAUTION,
  ALONG_ROUTE_TEXT,
  WATER_ICONS,
  WATER_LAYER,
  waterLayerBefore,
  WATER_PREFS_DEFAULT,
  WATER_PREFS_KEY,
  RESTROOM_SIGN_PX,
  WATER_SOURCE_ID,
  addWaterRestrooms,
  loadWaterRestrooms,
  parseWaterRestrooms,
  readWaterPrefs,
  saveWaterPrefs,
  setWaterPrefs,
  waterAlongCount,
  waterAlongRoute,
  waterAlongLines,
  waterCard,
  waterDetails,
  waterFilter,
  waterGeoJson,
  waterIcon,
  waterIconId,
  waterIconSize,
  waterIconImage,
  waterIconOf,
  waterKindLabel,
  waterLayer,
  waterVisible,
  type WaterIcon,
  type WaterPoint,
  type WaterPrefs,
  WATER_ICON_PADDING_PX,
  WATER_ICON_CITY_PADDING_PX,
} from "./waterRestrooms.ts";
import {
  WATER_ALONG_NO_ROUTE,
  WATER_ALONG_NONE,
  WATER_BASIC_SWITCH,
  WATER_LEGEND,
  WATER_HELP,
  WATER_HINT,
  WATER_LOADING,
  WATER_UNAVAILABLE,
  WATER_UNTREATED_HELP,
  WATER_UNTREATED_SWITCH,
  WaterAlongList,
  WaterLegend,
  WaterLegendNotes,
  WaterSection,
  waterStatusText,
} from "./waterLegend.ts";
import { COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX, type Box, type LonLat } from "./geo.ts";

// The served boxes: the home box with Virginia's boxes joined (src/config/areas/virginia.json at the repo root,
// the owner, 2026-12-08), western Maryland to Pittsburgh's (western-md-pittsburgh.json), and Southwest Florida's.
const virginia = JSON.parse(readFileSync(new URL("../../../src/config/areas/virginia.json", import.meta.url), "utf8")) as { boxes: Box[] };
const westernMd = JSON.parse(readFileSync(new URL("../../../src/config/areas/western-md-pittsburgh.json", import.meta.url), "utf8")) as { boxes: Box[] };
const laterAreas = [
  "virginia-rest",
  "west-virginia",
  "maryland-delaware",
  "pennsylvania-south-jersey",
  "northern-pennsylvania",
  "new-york-city",
  "new-england",
  "upstate-new-york",
].flatMap(
  (name) => (JSON.parse(readFileSync(new URL(`../../../src/config/areas/${name}.json`, import.meta.url), "utf8")) as { boxes: Box[] }).boxes,
);
const SERVED_BOXES: readonly Box[] = [COVERAGE_BBOX, ...virginia.boxes, ...westernMd.boxes, ...laterAreas, SOUTHWEST_FLORIDA_BBOX];
const inServedBoxes = (lon: number, lat: number) =>
  SERVED_BOXES.some(([west, south, east, north]) => lon >= west && lon <= east && lat >= south && lat <= north);

function memoryStore(initial?: string) {
  const items = new Map<string, string>();
  if (initial !== undefined) items.set(WATER_PREFS_KEY, initial);
  return { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), items };
}

test("on by default for every ride type, with basic toilets and untreated water; kept on this device", () => {
  assert.deepEqual(WATER_PREFS_DEFAULT, { on: true, basic: true, untreated: true });
  assert.deepEqual(readWaterPrefs(memoryStore()), WATER_PREFS_DEFAULT);
  assert.deepEqual(readWaterPrefs(null), WATER_PREFS_DEFAULT);
  const store = memoryStore();
  assert.equal(saveWaterPrefs({ on: false, basic: false, untreated: true }, store), true);
  assert.deepEqual(readWaterPrefs(store), { on: false, basic: false, untreated: true });
  // A damaged or partial record falls back field by field.
  assert.deepEqual(readWaterPrefs(memoryStore("{not json")), WATER_PREFS_DEFAULT);
  assert.deepEqual(readWaterPrefs(memoryStore('{"basic":false,"on":"no"}')), { on: true, basic: false, untreated: true });
  // Storage that throws (blocked site data): the defaults, and nothing kept.
  const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  assert.deepEqual(readWaterPrefs(blocked), WATER_PREFS_DEFAULT);
  assert.equal(saveWaterPrefs(WATER_PREFS_DEFAULT, blocked), false);
});

const ALL: WaterPrefs = { on: true, basic: true, untreated: true };

test("the switches: a point shows for its restroom or for its water", () => {
  const basicWithWater: WaterPoint = { id: "n1", lon: 0, lat: 0, toilet: "b", water: "p" };
  const basic: WaterPoint = { id: "n2", lon: 0, lat: 0, toilet: "b" };
  const spring: WaterPoint = { id: "n3", lon: 0, lat: 0, water: "n" };
  const flush: WaterPoint = { id: "n4", lon: 0, lat: 0, toilet: "f" };
  const none: WaterPrefs = { on: true, basic: false, untreated: false };
  assert.ok([basicWithWater, basic, spring, flush].every((p) => waterVisible(p, ALL)));
  assert.deepEqual([basicWithWater, basic, spring, flush].filter((p) => waterVisible(p, none)).map((p) => p.id), ["n1", "n4"]);
  // The map's filter says the same.
  const filter = JSON.stringify(waterFilter(none));
  assert.ok(filter.includes('["!=",["get","t"],"b"]') && filter.includes('["!=",["get","w"],"n"]'));
  assert.equal(JSON.stringify(waterFilter(ALL)), '["any",["has","t"],["has","w"]]');
});

test("parses the file's short form and drops what it cannot place", () => {
  const points = parseWaterRestrooms({
    source: "x",
    points: [
      { id: "n1", x: -77, y: 38.9, w: "p", b: 1, fee: "no" },
      { id: "w2", x: -77.1, y: 38.8, w: "p", t: "f", n: " Comfort station ", wc: "limited", h: "24/7", s: "summer" },
      { id: "n3", x: -77.2, y: 38.7, t: "b", b: 1, fee: "maybe", wc: "sometimes" },
      { id: "n6", x: -77.3, y: 38.6, w: "n", b: 1 },
      { id: "n4", x: "bad", y: 38.7, t: "u" },
      { id: "n5", x: -77, y: 38.7, w: "x", t: "y" },
      { x: -77, y: 38.7, t: "u" },
    ],
  });
  assert.deepEqual(points, [
    { id: "n1", lon: -77, lat: 38.9, water: "p", fee: "no", bottle: true },
    { id: "w2", lon: -77.1, lat: 38.8, water: "p", toilet: "f", name: "Comfort station", wheelchair: "limited", hours: "24/7", seasonal: "summer" },
    // A bottle filler is said of drinking water only, whatever the file says.
    { id: "n3", lon: -77.2, lat: 38.7, toilet: "b" },
    { id: "n6", lon: -77.3, lat: 38.6, water: "n" },
  ]);
  assert.equal(parseWaterRestrooms({}), null);
  assert.equal(parseWaterRestrooms(null), null);
});

test("load: unavailable when the file fails, is malformed or is empty", async () => {
  const ok = (body: unknown) => async () => ({ ok: true, json: async () => body });
  assert.equal(await loadWaterRestrooms("u", async () => ({ ok: false, json: async () => ({}) })), null);
  assert.equal(await loadWaterRestrooms("u", async () => { throw new Error("offline"); }), null);
  assert.equal(await loadWaterRestrooms("u", ok({ points: [] })), null);
  assert.equal((await loadWaterRestrooms("u", ok({ points: [{ id: "n1", x: -77, y: 38.9, w: "p" }] })))?.length, 1);
});

test("the bundled file parses, every point in the coverage box, ids unique", () => {
  const raw = JSON.parse(readFileSync(new URL("../amenity-data/water-restrooms.json", import.meta.url), "utf8"));
  assert.equal(raw.source, "OpenStreetMap contributors, ODbL 1.0");
  const points = parseWaterRestrooms(raw);
  assert.ok(points);
  // Repair stands and bike shops share the file; lib/repair.ts draws those.
  const repair = new Set((parseRepair(raw) ?? []).map((p) => p.id));
  const drawn = new Set([...points.map((p) => p.id), ...repair]);
  assert.equal(drawn.size, raw.points.length, "every point in the file is one the map can draw");
  assert.equal(new Set(points.map((p) => p.id)).size, points.length);
  for (const p of points) assert.ok(inServedBoxes(p.lon, p.lat), p.id);
});

const outline = (icon: WaterIcon) => {
  const r = waterIcon(icon, 1);
  return Array.from({ length: r.width * r.height }, (_, i) => (r.data[i * 4 + 3] > 127 ? 1 : 0)).join("");
};
const whitePixels = (icon: WaterIcon) => {
  const r = waterIcon(icon, 1);
  return Array.from({ length: r.width * r.height }, (_, i) => r.data[i * 4] > 230 && r.data[i * 4 + 1] > 230 && r.data[i * 4 + 3] > 200).filter(Boolean).length;
};

test("icons: each kind is told apart by shape, not colour alone", () => {
  for (const icon of WATER_ICONS) {
    const r = waterIcon(icon, 1);
    // The restroom sign is 20 px, wider with a drop beside its figures; a drop and the green box 18.
    const sign = icon.startsWith("t-f") || icon.startsWith("t-u");
    assert.deepEqual([r.width, r.height], sign ? [icon.endsWith("-w") ? 26 : 20, 20] : [18, 18], icon);
    assert.equal(r.data.length, r.width * r.height * 4);
  }
  // Water is a drop, a flush restroom a tile, a basic toilet a box: three outlines.
  assert.equal(new Set([outline("w-p"), outline("t-f"), outline("t-b")]).size, 3);
  // Untreated water: the drop's outline, struck through in white.
  assert.equal(outline("w-n"), outline("w-p"));
  assert.ok(whitePixels("w-n") > whitePixels("w-p") + 8);
  // Unmapped: the sign's outline, inside out (purple figures on white).
  assert.equal(outline("t-u"), outline("t-f"));
  // With drinking water: a drop, inside the green box and beside the sign's figures.
  assert.equal(outline("t-b-w"), outline("t-b"));
  assert.ok(whitePixels("t-b-w") > whitePixels("t-b") + 10);
  const at = (icon: WaterIcon, x: number, y: number) => {
    const r = waterIcon(icon, 1);
    return [...r.data.slice((y * r.width + x) * 4, (y * r.width + x) * 4 + 3)];
  };
  assert.deepEqual([at("t-f", 10, 15), at("t-u", 10, 15)], [[0x6d, 0x28, 0xd9], [255, 255, 255]]);
  assert.deepEqual(at("t-u-w", 20, 12), [0x07, 0x5e, 0xa8], "a blue drop on the open sign");
  assert.deepEqual(at("t-f-w", 20, 12), [255, 255, 255], "a white one on the solid sign");
  // The drop's tip is up: more ink in the bottom half than the top.
  const w = waterIcon("w-p", 1);
  const ink = (y0: number, y1: number) => {
    let n = 0;
    for (let y = y0; y < y1; y++) for (let x = 0; x < 18; x++) if (w.data[(y * 18 + x) * 4 + 3] > 127) n++;
    return n;
  };
  assert.ok(ink(9, 18) > ink(0, 9));
});

test("a restroom is the standard sign (2026-12-24): a man and a woman, light on dark or the reverse, not a diamond", () => {
  for (const [icon, figures] of [["t-f", 1], ["t-u", 0]] as const) {
    const r = waterIcon(icon, 10);
    const white = (x: number, y: number) => Number(r.data[(y * 10 * r.width + x * 10) * 4] > 200);
    const width = (y: number, from: number, to: number) => {
      let n = 0;
      for (let x = from * 10; x < to * 10; x++) if (Number(r.data[(y * 10 * r.width + x) * 4] > 200) === figures) n++;
      return n / 10;
    };
    // Heads, and clear tile between the two figures' legs.
    assert.deepEqual([white(6.3, 4.3), white(13.6, 4.3), white(10, 15)], [figures, figures, 1 - figures], icon);
    // The man's shoulders are the wider, the woman's hem is.
    assert.ok(width(8, 3, 10) > width(8, 10, 17.5) && width(12, 10, 17.5) > width(12, 3, 10) + 1, icon);
    // A tile: ink near its corners, where a diamond has none.
    assert.equal(r.data[(20 * r.width + 20) * 4 + 3], 255);
  }
  // Bigger with the accessibility switch, and 18 px or more from the first zoom it shows at.
  const px = (zoom: number, strong: boolean) => {
    const size = expression.createExpression(waterIconSize(strong) as never, { type: "number", "property-type": "data-driven", expression: { interpolated: true, parameters: ["zoom", "feature"] } } as never);
    assert.equal(size.result, "success");
    return (size.value as { evaluate(g: object, f: object): number }).evaluate({ zoom }, { type: 1, properties: { t: "f" } }) * RESTROOM_SIGN_PX;
  };
  for (const zoom of [12, 13, 15, 18]) {
    assert.ok(px(zoom, false) >= 18, `zoom ${zoom}`);
    assert.ok(px(zoom, true) >= 1.2 * px(zoom, false), `zoom ${zoom}`);
  }
});

test("which icon a point gets", () => {
  const p = (water?: "p" | "n", toilet?: "f" | "b" | "u"): WaterPoint => ({ id: "n", lon: 0, lat: 0, water, toilet });
  assert.equal(waterIconOf(p("p")), "w-p");
  assert.equal(waterIconOf(p("n")), "w-n");
  assert.equal(waterIconOf(p(undefined, "f")), "t-f");
  assert.equal(waterIconOf(p("p", "b")), "t-b-w");
  assert.equal(waterIconOf(p("n", "u")), "t-u", "untreated water at a restroom is said in words, not drawn");
  // Every row of the legend is an icon the map draws, and every icon the map draws has a row but the two
  // restrooms with a drop, which the "A restroom with drinking water" row covers.
  for (const row of WATER_LEGEND) assert.ok(WATER_ICONS.includes(row.icon));
  assert.deepEqual(
    WATER_ICONS.filter((icon) => !WATER_LEGEND.some((row) => row.icon === icon)),
    ["t-b-w", "t-u-w"],
  );
});

test("the layer: one symbol layer, its icon by name, from street-network zoom, thinned where crowded (2026-10-21), filtered by the switches", () => {
  const layer = waterLayer() as { id: string; type: string; minzoom: number; filter: unknown; layout: Record<string, unknown> };
  assert.equal(layer.id, WATER_LAYER);
  assert.equal(layer.type, "symbol");
  assert.equal(layer.minzoom, 12);
  assert.equal(layer.layout["icon-allow-overlap"], false, "thinned downtown");
  assert.deepEqual(layer.layout["icon-padding"], ["step", ["zoom"], WATER_ICON_CITY_PADDING_PX, 14, WATER_ICON_PADDING_PX], "wider below zoom 14 (2026-10-23)");
  assert.ok(WATER_ICON_CITY_PADDING_PX > 2 * WATER_ICON_PADDING_PX);
  assert.equal(layer.layout["icon-ignore-placement"], false, "each icon blocks the next, or nothing is thinned");
  assert.deepEqual(layer.layout["icon-image"], ["concat", "water-restrooms-", ["get", "icon"]]);
  assert.equal(waterIconId("w-n"), "water-restrooms-w-n");
  assert.deepEqual(layer.filter, waterFilter(WATER_PREFS_DEFAULT));
  const [feature] = waterGeoJson([{ id: "n9", lon: -77, lat: 38.9, water: "n" }]).features;
  assert.deepEqual(feature.properties, { id: "n9", icon: "w-n", w: "n" });
});

function stubMap(layers: string[] = []) {
  const calls: string[] = [];
  const sources = new Map<string, unknown>();
  const images = new Set<string>();
  const added: Array<{ layer: Record<string, any>; before?: string }> = [];
  const visibility = new Map<string, string>();
  const filters = new Map<string, unknown>();
  const icons = new Map<string, unknown>();
  return {
    calls,
    icons,
    added,
    visibility,
    filters,
    sources,
    map: {
      getSource: (id: string) => sources.get(id),
      addSource: (id: string, source: unknown) => {
        sources.set(id, source);
        calls.push(`source ${id}`);
      },
      addLayer: (layer: Record<string, any>, before?: string) => {
        added.push({ layer, before });
        layers.push(layer.id);
      },
      getLayer: (id: string) => (layers.includes(id) ? {} : undefined),
      hasImage: (id: string) => images.has(id),
      addImage: (id: string, _image: unknown, options: { pixelRatio: number }) => {
        images.add(id);
        calls.push(`image ${id} @${options.pixelRatio}`);
      },
      setLayoutProperty: (id: string, name: string, value: unknown) => {
        if (name === "visibility") visibility.set(id, value as string);
        if (name === "icon-image") icons.set(id, value);
      },
      setFilter: (id: string, filter: unknown) => void filters.set(id, filter),
    },
  };
}

const POINT: WaterPoint = { id: "n1", lon: -77, lat: 38.9, water: "p" };

test("adds the icons, source and layer once, under the route, hidden or shown; the switches reach it", () => {
  const s = stubMap(["route-casing"]);
  assert.equal(addWaterRestrooms(s.map, [POINT], { ...ALL, on: false }, 2, "route-casing"), true);
  assert.deepEqual(s.calls.filter((c) => c.startsWith("image")), WATER_ICONS.map((k) => `image ${waterIconId(k)} @2`));
  assert.ok(s.sources.has(WATER_SOURCE_ID));
  assert.equal(s.added.length, 1);
  assert.equal(s.added[0].before, "route-casing");
  assert.equal(s.added[0].layer.layout.visibility, "none");
  assert.equal(addWaterRestrooms(s.map, [POINT], ALL, 2, "route-casing"), false, "only once");
  const some = { on: true, basic: false, untreated: true };
  setWaterPrefs(s.map, some);
  assert.equal(s.visibility.get(WATER_LAYER), "visible");
  assert.deepEqual(s.filters.get(WATER_LAYER), waterFilter(some));
  assert.deepEqual(s.icons.get(WATER_LAYER), waterIconImage(some));
  // Without the route's layer it goes on top (MapView adds the route's layers at load, so it is there).
  const t = stubMap();
  addWaterRestrooms(t.map, [POINT], ALL, 1, "route-casing");
  assert.equal(t.added[0].before, undefined);
  assert.equal(t.added[0].layer.layout.visibility, "visible");
});

// A straight route due east along 38.9 N, about 5.4 mi (8.7 km).
const LINE: LonLat[] = [
  [-77.1, 38.9],
  [-77.05, 38.9],
  [-77.0, 38.9],
];
const M_PER_DEG_LON = 111_320 * Math.cos((38.9 * Math.PI) / 180);
const M_PER_DEG_LAT = 111_320;

test("along the route: in riding order, with how far along and how far off", () => {
  const near: WaterPoint = { id: "n1", lon: -77.02, lat: 38.9 + 100 / M_PER_DEG_LAT, toilet: "u" };
  const first: WaterPoint = { id: "n2", lon: -77.09, lat: 38.9 - 5 / M_PER_DEG_LAT, water: "p" };
  const far: WaterPoint = { id: "n3", lon: -77.05, lat: 38.9 + 400 / M_PER_DEG_LAT, water: "p" };
  const beyond: WaterPoint = { id: "n4", lon: -77.0 + 200 / M_PER_DEG_LON, lat: 38.9, water: "p", toilet: "u" };
  const items = waterAlongRoute(LINE, [near, far, first, beyond]);
  assert.deepEqual(items.map((i) => i.point.id), ["n2", "n1", "n4"]);
  assert.ok(Math.abs(items[0].alongM - 0.01 * M_PER_DEG_LON) < 1);
  assert.ok(Math.abs(items[0].offM - 5) < 0.5);
  assert.ok(Math.abs(items[1].offM - 100) < 0.5);
  // Past the end: measured to the end, and placed there.
  assert.ok(Math.abs(items[2].offM - 200) < 1);
  assert.ok(Math.abs(items[2].alongM - 0.1 * M_PER_DEG_LON) < 1);
  assert.ok(ALONG_ROUTE_M > 300 && ALONG_ROUTE_M < 310);
  assert.deepEqual(waterAlongRoute(LINE.slice(0, 1), [near]), []);
  assert.deepEqual(waterAlongRoute(LINE, []), []);
});

test("an out-and-back keeps the nearer pass", () => {
  const back: LonLat[] = [...LINE, [-77.05, 38.9 + 200 / M_PER_DEG_LAT], [-77.1, 38.9 + 200 / M_PER_DEG_LAT]];
  const p: WaterPoint = { id: "n1", lon: -77.08, lat: 38.9 + 190 / M_PER_DEG_LAT, water: "p" };
  const [item] = waterAlongRoute(back, [p]);
  assert.ok(Math.abs(item.offM - 10) < 1);
  assert.ok(item.alongM > 0.1 * M_PER_DEG_LON, "on the way back");
});

test("in words: US units first, metric in brackets, every detail said", () => {
  const p: WaterPoint = { id: "w1", lon: 0, lat: 0, toilet: "f", water: "p", name: "Peirce Mill", fee: "no", wheelchair: "yes", seasonal: "summer", hours: "06:00-22:00" };
  assert.deepEqual(
    waterAlongLines({ point: p, alongM: 1609.344 * 4.2, offM: 61 }, false, new Date("2026-10-14T12:00:00-04:00")),
    ["Flush restroom, with drinking water, Peirce Mill.", "At 4.2 mi (6.8 km), 200 ft (61 m) off the route.", "Free.", "Wheelchair accessible.", "Seasonal: summer.", "Open now · closes 10 PM."],
  );
  assert.deepEqual(waterAlongLines({ point: POINT, alongM: 50, offM: 3 }), ["Drinking water.", "At 160 ft (50 m), on the route."]);
  assert.deepEqual(
    waterAlongLines({ point: { id: "n2", lon: 0, lat: 0, water: "n" }, alongM: 50, offM: 3 }),
    ["Untreated water, filter or treat it first.", "At 160 ft (50 m), on the route."],
  );
  assert.equal(waterKindLabel({ id: "n", lon: 0, lat: 0, toilet: "b" }), "Portable, pit or composting toilet");
  assert.equal(waterKindLabel({ id: "n", lon: 0, lat: 0, toilet: "u", water: "n" }), "Restroom, type not mapped, with untreated water");
  assert.deepEqual(waterDetails({ ...POINT, bottle: true, fee: "yes", wheelchair: "no", seasonal: "yes", hours: "24/7" }), [
    "Bottle filler.",
    "Fee to use.",
    "Not wheelchair accessible.",
    "Seasonal.",
    "Open 24 hours.",
  ]);
  const at = (point: WaterPoint) => ({ point, alongM: 0, offM: 0 });
  assert.equal(
    waterAlongCount([at(POINT), at({ ...POINT, toilet: "f" }), at({ id: "n", lon: 0, lat: 0, toilet: "b" })]),
    "3 along your route: 2 with drinking water, 2 restrooms.",
  );
  assert.equal(
    waterAlongCount([at({ id: "n", lon: 0, lat: 0, water: "n" }), at({ id: "m", lon: 0, lat: 0, toilet: "u" })]),
    "2 along your route: 0 with drinking water, 1 untreated water source, 1 restroom.",
  );
});

test("the section: one row, its switch the layer's, one status line; the kinds and one line inside, then the key and help while on", () => {
  const html = (status: "loading" | "ready" | "unavailable", prefs: WaterPrefs = ALL) =>
    renderToStaticMarkup(createElement(WaterSection, { prefs, onChange: () => {}, status }));
  const loading = html("loading");
  assert.match(loading, /<section aria-labelledby="water-heading" class="layer-group layer-section water-section">/);
  assert.match(loading, /<h3 id="water-heading">Water, restrooms and repair stands<\/h3><button type="button" role="switch" id="water-section-switch" class="switch section-switch" aria-checked="true" aria-labelledby="water-heading">/);
  assert.ok(loading.includes(`<input type="checkbox" checked=""/>${WATER_BASIC_SWITCH}`));
  assert.ok(loading.includes(`<input type="checkbox" checked=""/>${WATER_UNTREATED_SWITCH}`));
  assert.ok(loading.includes("<legend>Also show</legend>"));
  assert.ok(loading.includes(`role="status">${WATER_LOADING}<`));
  assert.ok(loading.includes(`<p class="hint">${WATER_HINT}</p>`));
  // The key and its help are inside (the owner, 2026-10-19: "include the legend within the accordion settings in
  // layers"), the key once the layer is ready; the list along the route stays the route's fold.
  const ready = html("ready");
  assert.ok(ready.includes("water-legend") && ready.includes(WATER_HELP[0]));
  assert.ok(!loading.includes("water-legend"));
  assert.ok(!ready.includes(WATER_ALONG_NO_ROUTE));
  assert.ok(!html("ready", { ...ALL, on: false }).includes(WATER_HELP[0]), "off: no key or help");
  assert.ok(html("unavailable").includes(WATER_UNAVAILABLE));
  // Off: the status line stays in the page, empty, so the next words are read.
  const off = html("loading", { ...ALL, on: false });
  assert.ok(off.includes('role="status"></p>'));
  assert.match(off, /id="water-section-switch" class="switch section-switch" aria-checked="false"/);
  assert.equal(waterStatusText(false, "unavailable"), "");
});

test("the section's water key: the legend by kind, then the help, and the untreated note while untreated water shows", () => {
  const legend = renderToStaticMarkup(createElement(WaterLegend, { prefs: ALL }));
  assert.ok(legend.includes('aria-label="Water and restrooms legend"'));
  for (const row of WATER_LEGEND) assert.ok(legend.includes(`>${row.shape ? `${row.label}: ${row.shape}` : row.label}<`), row.icon);
  // A kind switched off leaves the legend too.
  const flushOnly = renderToStaticMarkup(createElement(WaterLegend, { prefs: { on: true, basic: false, untreated: false } }));
  assert.ok(!flushOnly.includes("green upright box") && !flushOnly.includes("struck through"));
  const notes = (prefs: WaterPrefs) => renderToStaticMarkup(createElement(WaterLegendNotes, { prefs }));
  assert.ok(notes(ALL).includes(WATER_HELP[0]) && notes(ALL).includes(WATER_UNTREATED_HELP));
  assert.ok(!notes({ ...ALL, untreated: false }).includes(WATER_UNTREATED_HELP));
});

test("the list: a heading it is labelled by, one item per point, an Add as stop button named for it", () => {
  const items = [{ point: { ...POINT, name: "Mile 4" }, alongM: 1609.344 * 4, offM: 0 }];
  const html = renderToStaticMarkup(createElement(WaterAlongList, { items, onAddStop: () => {}, headingId: "h", level: "h3" }));
  assert.match(html, /<h3 id="h">Water and restrooms along your route<\/h3>/);
  assert.match(html, /<ul aria-labelledby="h">/);
  assert.ok(html.includes('<strong>Drinking water, Mile 4.</strong> <span class="row-line">At 4.0 mi (6.4 km), on the route. </span>'));
  assert.ok(html.includes('aria-label="Add as stop: Drinking water, Mile 4 at 4.0 mi (6.4 km)"'));
  assert.ok(html.includes(">Add as stop</button>"));
  // Empty, or with no route yet: still the heading, then why there is nothing.
  const none = renderToStaticMarkup(createElement(WaterAlongList, { items: [], headingId: "h" }));
  assert.match(none, /<h4 id="h">Water and restrooms along your route<\/h4><p class="hint">None within 1,000 ft \(305 m\) of your route\.<\/p>/);
  assert.equal(WATER_ALONG_NONE, `None within ${ALONG_ROUTE_TEXT} of your route.`);
  const noRoute = renderToStaticMarkup(createElement(WaterAlongList, { items: null, headingId: "h" }));
  assert.ok(noRoute.includes('<h4 id="h">') && noRoute.includes(WATER_ALONG_NO_ROUTE));
  assert.ok(!renderToStaticMarkup(createElement(WaterAlongList, { items, headingId: "h" })).includes("<button"));
});

test("the list: the first three, then Show all N; a Throne's how-to once under it (the 2026-10-28 audit, P7)", () => {
  const items = Array.from({ length: 5 }, (_, i) => ({ point: { ...POINT, id: `n${i}`, operator: "Throne", name: `Unit ${i}` }, alongM: 1609.344 * (i + 1), offM: 0 }));
  const html = renderToStaticMarkup(createElement(WaterAlongList, { items, onAddStop: () => {}, headingId: "h" }));
  assert.equal((html.match(/<li /g) ?? []).length, 3);
  assert.match(html, /<button type="button" class="secondary water-all">Show all 5<\/button>/);
  // The count line still counts them all.
  assert.ok(html.includes("5 along your route"));
  assert.equal(html.split("10-minute limit").length - 1, 1, "the how-to once, not on each row");
  assert.ok(html.includes("Open with the Throne app or text THRONE to 202-751-3694."));
  const three = renderToStaticMarkup(createElement(WaterAlongList, { items: items.slice(0, 3), headingId: "h" }));
  assert.ok(!three.includes("Show all"), "three or fewer: no button");
  assert.ok(waterAlongLines(items[0]).includes(THRONE_DETAILS[0]), "said in full outside a list");
  assert.ok(!waterAlongLines(items[0], true).includes(THRONE_DETAILS[0]));
});

// --- As MapLibre itself reads the layer ------------------------------------

const KINDS: WaterPoint[] = [];
for (const water of [undefined, "p", "n"] as const) {
  for (const toilet of [undefined, "f", "b", "u"] as const) {
    if (water || toilet) KINDS.push({ id: `n-${water}-${toilet}`, lon: -77, lat: 38.9, water, toilet });
  }
}
const SWITCHES: WaterPrefs[] = [
  { on: true, basic: true, untreated: true },
  { on: true, basic: false, untreated: true },
  { on: true, basic: true, untreated: false },
  { on: true, basic: false, untreated: false },
];

test("the filter draws exactly the points waterVisible lists, for every kind and every switch", () => {
  for (const prefs of SWITCHES) {
    const { filter } = spec.featureFilter(waterFilter(prefs) as never, "layers[0].filter");
    for (const [k, feature] of waterGeoJson(KINDS).features.entries()) {
      const drawn = filter({ zoom: 14 } as never, { type: 1, properties: feature.properties, geometry: [] } as never);
      assert.equal(drawn, waterVisible(KINDS[k], prefs), `${KINDS[k].id} with ${JSON.stringify(prefs)}`);
    }
  }
});

test("a drawn point never shows an icon its switch hid: a basic toilet with water is its drop when basic is off", () => {
  for (const prefs of SWITCHES) {
    const parsed = spec.expression.createExpression(waterIconImage(prefs) as never, "layers[0].layout.icon-image" as never);
    assert.equal(parsed.result, "success");
    const expr = (parsed as { value: { evaluate(g: unknown, f: unknown): unknown } }).value;
    for (const [k, feature] of waterGeoJson(KINDS).features.entries()) {
      if (!waterVisible(KINDS[k], prefs)) continue;
      const image = String(expr.evaluate({ zoom: 14 }, { type: 1, properties: feature.properties, geometry: [] }));
      const icon = image.replace("water-restrooms-", "") as WaterIcon;
      assert.ok(WATER_ICONS.includes(icon), image);
      if (!prefs.basic) assert.ok(!icon.startsWith("t-b"), `${KINDS[k].id}: ${icon}`);
      if (!prefs.untreated) assert.notEqual(icon, "w-n");
    }
  }
  const basicWithWater = waterGeoJson([{ id: "n1", lon: 0, lat: 0, water: "p", toilet: "b" }]).features[0];
  const off = (spec.expression.createExpression(waterIconImage({ ...ALL, basic: false }) as never, "layers[0].layout.icon-image" as never) as { value: { evaluate(g: unknown, f: unknown): unknown } }).value;
  assert.equal(off.evaluate({ zoom: 14 }, { type: 1, properties: basicWithWater.properties, geometry: [] }), "water-restrooms-w-p");
});

test("the layer validates as MapLibre style, with every switch", () => {
  for (const prefs of SWITCHES) {
    const style = {
      version: 8,
      sources: { [WATER_SOURCE_ID]: { type: "geojson", data: { type: "FeatureCollection", features: [] } } },
      layers: [waterLayer(prefs)],
    };
    assert.deepEqual(spec.validateStyleMin(style as never), []);
  }
});

test("along a bent route: placed on a later segment, counted from the start; a repeated vertex changes nothing", () => {
  // East 0.05 deg, then north 0.02 deg, with the corner given twice.
  const bent: LonLat[] = [
    [-77.1, 38.9],
    [-77.05, 38.9],
    [-77.05, 38.9],
    [-77.05, 38.92],
  ];
  const p: WaterPoint = { id: "n1", lon: -77.05 + 50 / M_PER_DEG_LON, lat: 38.91, water: "p" };
  const [item] = waterAlongRoute(bent, [p]);
  // The bend's own frame is the route's mid-latitude, 38.91; at these sizes that is within a metre or two.
  const kx = 111_320 * Math.cos((38.91 * Math.PI) / 180);
  assert.ok(Math.abs(item.alongM - (0.05 * kx + 0.01 * M_PER_DEG_LAT)) < 1, String(item.alongM));
  assert.ok(Math.abs(item.offM - 50) < 1, String(item.offM));
});

test("the card says the kind, the name, the details and the caution", () => {
  assert.deepEqual(waterCard({ id: "n1", lon: 0, lat: 0, water: "p", name: "Mile 4", bottle: true, fee: "no" }), {
    kind: "Drinking water",
    name: "Mile 4",
    details: ["Bottle filler.", "Free."],
    caution: "Check before you go. From OpenStreetMap.",
  });
  assert.equal(waterCard({ id: "n2", lon: 0, lat: 0, toilet: "b" }).name, null);
});

test("a Throne smart restroom: how to open it first, and a list unit says it is not from OSM", () => {
  const [osm, listed, water] = parseWaterRestrooms({
    points: [
      { id: "n7", x: -77, y: 38.9, t: "u", op: "Throne" },
      { id: "throne-dc-dupont-circle", x: -77.04, y: 38.91, t: "f", n: "Throne, Dupont Circle", fee: "no", wc: "yes", op: "Throne", ap: 1 },
      // Said of restrooms only, and only the one operator the file knows.
      { id: "n8", x: -77, y: 38.8, w: "p", op: "Throne" },
      { id: "n9", x: -77, y: 38.7, t: "f", op: "Other" },
    ],
  })!;
  assert.equal(osm.operator, "Throne");
  assert.equal(water.operator, undefined);
  assert.equal(parseWaterRestrooms({ points: [{ id: "n9", x: -77, y: 38.7, t: "f", op: "Other" }] })![0].operator, undefined);
  assert.deepEqual(waterCard(listed), {
    kind: "Flush restroom",
    name: "Throne, Dupont Circle",
    details: [...THRONE_DETAILS, APPROXIMATE_DETAIL, "Wheelchair accessible."],
    caution: THRONE_CAUTION,
  });
  // An OSM restroom marked as a Throne keeps the OSM caution.
  assert.equal(waterCard(osm).caution, WATER_CAUTION);
  assert.equal(waterCard(osm).details[0], THRONE_DETAILS[0]);
  // An OSM point sits where it was mapped: no approximate note.
  assert.equal(osm.approximate, undefined);
  assert.ok(!waterCard(osm).details.includes(APPROXIMATE_DETAIL));
  assert.match(THRONE_DETAILS[0], /free/i);
  assert.match(THRONE_DETAILS[2], /202-751-3694/);
});

test("the bundled file has the open Throne units, each a flush restroom", () => {
  const points = parseWaterRestrooms(JSON.parse(readFileSync(new URL("../amenity-data/water-restrooms.json", import.meta.url), "utf8")))!;
  const listed = points.filter((p) => p.id.startsWith("throne-"));
  assert.ok(listed.length >= 1);
  for (const p of listed) {
    assert.equal(p.operator, "Throne");
    assert.equal(p.toilet, "f");
    // Placed from a street address: the card says the pin is approximate.
    assert.equal(p.approximate, true);
    assert.match(p.name ?? "", /^Throne, /);
  }
});

test("the route's Water and restrooms fold lists the water along the route with the map layer off too (review of #96)", () => {
  // The fold is route data, not map clutter: a rider turning the layer off must not hide it.
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  const panel = readFileSync(new URL("../app/RoutePanel.tsx", import.meta.url), "utf8");
  assert.match(app, /useEffect\(\(\) => \{\s*if \(routeShown\) void ensureWater\(\);\s*\}, \[routeShown, ensureWater\]\);/, "the file loads once a route is shown");
  assert.match(app, /const waterAlong = useMemo\(\s*\(\) =>\s*waterData && shown\s*\?/, "the list does not wait for the layer");
  assert.doesNotMatch(app, /waterOn && waterData && shown/);
  assert.match(panel, /water=\{waterStatus === "ready" \? \{ items: waterAlong, onAddStop: addWaterStop \} : null\}/);
  assert.doesNotMatch(panel, /waterOn && waterStatus/);
});

test("the icons go just over the route's line, under its names and marks, so a restroom beside the path shows", () => {
  // The owner, 2026-11-27: "2 public flush restrooms weren't marked"; one sat a few feet off the path, under the line.
  const lines = ["route-line", "route-drawn-gaps", "route-trail"];
  const order = ["base", "route-casing", "route-stress", "route-line", "route-drawn-gaps", "route-trail", "route-name", "route-hazard-marks"];
  assert.equal(waterLayerBefore(order, lines), "route-name");
  // In a ride the lifted names sit just over the route's trail layers: the water goes under them.
  const ride = ["base", "route-casing", "route-line", "route-drawn-gaps", "route-trail", "trail-label", "road-label", "route-name", "rail-names", "route-hazard-marks"];
  assert.equal(waterLayerBefore(ride, lines), "trail-label");
  // Nothing over the line, or no route at all: the very top.
  assert.equal(waterLayerBefore(["base", "route-line"], lines), undefined);
  assert.equal(waterLayerBefore(["base"], lines), undefined);
});

test("by the route's real layer ids, as MapView adds them: the icons go just over its trail layers, under its names", async () => {
  const { ROUTE_LINE_LAYER, ROUTE_DRAWN_GAPS_LAYER, ROUTE_LINE_LAYERS, routeTrailLayers } = await import("./routeTrailLayers.ts");
  const { routeNameLayer } = await import("./routeNames.ts");
  // A map that keeps its layers in order and puts one under `before`, as MapLibre does.
  const order: string[] = [];
  const sources = new Map<string, unknown>();
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, source: unknown) => void sources.set(id, source),
    addLayer: (layer: { id: string }, before?: string) => void order.splice(before && order.includes(before) ? order.indexOf(before) : order.length, 0, layer.id),
    getLayer: (id: string) => (order.includes(id) ? {} : undefined),
    hasImage: () => true,
    addImage: () => {},
    setLayoutProperty: () => {},
    setFilter: () => {},
  };
  // MapView's load: the route's line, its drawn gaps, the trail layers it adds (routeTrailLayers), then its names.
  const trail = routeTrailLayers().map((layer) => String(layer.id));
  for (const id of ["base", ROUTE_LINE_LAYER, ROUTE_DRAWN_GAPS_LAYER, ...trail, String(routeNameLayer().id)]) map.addLayer({ id });
  // Every line layer waterLayerBefore looks for is one MapView adds: a renamed trail layer leaves the icons under it.
  assert.deepEqual(ROUTE_LINE_LAYERS.filter((id) => !order.includes(id)), []);
  assert.deepEqual(trail.filter((id) => !ROUTE_LINE_LAYERS.includes(id as never)), [], "each trail layer MapView adds is a route line layer");
  addWaterRestrooms(map, [POINT], ALL, 1, waterLayerBefore(order, ROUTE_LINE_LAYERS));
  const water = order.indexOf(WATER_LAYER);
  assert.ok(ROUTE_LINE_LAYERS.every((id) => order.indexOf(id) < water), "over every line layer");
  assert.equal(order[water + 1], String(routeNameLayer().id), "under the route's names");
  // A route planned after the layer is on: its layers were there, empty, from the map's load, so the icons stay over
  // it. Were the route's layers added after the water layer, they would cover the icons: waterLayerBefore puts the
  // icons at the top then, and MapView adds the route's layers at load, first.
  const late: string[] = [];
  const lateMap = { ...map, addLayer: (layer: { id: string }, before?: string) => void late.splice(before && late.includes(before) ? late.indexOf(before) : late.length, 0, layer.id), getSource: () => undefined };
  addWaterRestrooms(lateMap, [POINT], ALL, 1, waterLayerBefore(["base"], ROUTE_LINE_LAYERS));
  assert.deepEqual(late, [WATER_LAYER], "no route yet: the very top");
});
