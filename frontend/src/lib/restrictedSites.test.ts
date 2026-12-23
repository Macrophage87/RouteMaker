import { test } from "node:test";
import assert from "node:assert/strict";
import {
  GATED_KIND,
  GATED_MIN_ZOOM,
  GATED_STYLE,
  NO_PUBLIC_ACCESS,
  RESTRICTED_EDGE_LAYER,
  RESTRICTED_HATCH_IMAGE,
  RESTRICTED_HATCH_LAYER,
  RESTRICTED_LABEL_LAYER,
  RESTRICTED_SOURCE_ID,
  RESTRICTED_TINT_LAYER,
  addRestrictedSites,
  hatchImage,
  restrictedDarkPaint,
  restrictedLayers,
  restrictedLightPaint,
} from "./restrictedSites.ts";
import { restrictedSitesFeed } from "./restrictedFeed.ts";
import { cellStore, type Box } from "./cellStore.ts";
import { buildMapCells } from "./mapCellsPlugin.mjs";
import { CELL_LAYERS } from "./mapCells.mjs";
import { readFileSync } from "node:fs";
import { featureFilter } from "@maplibre/maplibre-gl-style-spec";
import { overlayDarkPaint, overlayLightPaint } from "./mapFlavour.ts";
import { BASEMAP_SOURCE_ID } from "./mapStyle.ts";

function stub(layers: Array<{ id: string; type: string; source?: string }>) {
  const added: Array<{ layer: { id: string; type: string }; before?: string }> = [];
  const sources = new Map<string, object>();
  const images = new Set<string>();
  return {
    added,
    map: {
      getSource: (id: string) => sources.get(id),
      addSource: (id: string, source: object) => void sources.set(id, source),
      getStyle: () => ({ layers }),
      addLayer: (layer: object, before?: string) => void added.push({ layer: layer as { id: string; type: string }, before }),
      hasImage: (id: string) => images.has(id),
      addImage: (id: string) => void images.add(id),
    },
  };
}

test("closed sites: washes, hatches and edges the sites under the labels, and names them under the overlays", () => {
    const { map, added } = stub([
      { id: "earth", type: "fill" },
      { id: "roads", type: "line" },
      { id: "places", type: "symbol" },
      { id: "stress-lines", type: "line" },
    ]);
    assert.equal(addRestrictedSites(map, false, new Set(["stress-lines"])), true);
    assert.deepEqual(added.map((a) => [a.layer.id, a.before]), [
      [RESTRICTED_TINT_LAYER, "places"],
      ["restricted-sites-hatch", "places"],
      [RESTRICTED_EDGE_LAYER, "places"],
      [RESTRICTED_LABEL_LAYER, "stress-lines"],
    ]);
    // No sites yet: restrictedSitesFeed gives it those near the view.
    assert.deepEqual(map.getSource(RESTRICTED_SOURCE_ID), { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    assert.equal(map.hasImage(RESTRICTED_HATCH_IMAGE), true);
    // Once only.
    assert.equal(addRestrictedSites(map, false), false);
  });

test("closed sites: with the contours added first, still over the base map's roads, under its first label", () => {
  // 2026-12-20 (#1810): the contours' labels sit under the base map's roads; a layer put under them is hidden.
  const base = (id: string, type: string) => ({ id, type, source: BASEMAP_SOURCE_ID });
  const { map, added } = stub([
    base("earth", "fill"),
    { id: "topo-100-label", type: "symbol", source: "topo-contours" },
    base("roads", "line"),
    base("places", "symbol"),
  ]);
  addRestrictedSites(map, false);
  for (const a of added) if (a.layer.id !== RESTRICTED_LABEL_LAYER) assert.equal(a.before, "places", a.layer.id);
});

test("closed sites: says 'No public access' under the name, and dashes the edge (a cue beyond colour)", () => {
    const layers = restrictedLayers(false);
    const label = layers.find((l) => l.id === RESTRICTED_LABEL_LAYER) as { layout: Record<string, unknown> };
    assert.ok((JSON.stringify(label.layout["text-field"])).includes(NO_PUBLIC_ACCESS));
    const edge = layers.find((l) => l.id === RESTRICTED_EDGE_LAYER) as { paint: Record<string, unknown> };
    assert.deepEqual(edge.paint["line-dasharray"], [3, 2]);
  });

test("closed sites: no names on a city-wide view; the name from zoom 13, 'No public access' from 14, a small piece from 15", () => {
    const label = restrictedLayers(false).find((l) => l.id === RESTRICTED_LABEL_LAYER) as {
      minzoom: number;
      layout: Record<string, unknown>;
    };
    assert.equal(label.minzoom, 13);
    const field = label.layout["text-field"] as unknown[];
    const small = ["==", ["get", "small"], true];
    assert.deepEqual(field.slice(0, 2), ["step", ["zoom"]]);
    // 13-14: the name alone, none on a small piece.
    assert.deepEqual(field[2], ["case", small, "", ["get", "name"]]);
    // 14-15: the name and 'No public access', still none on a small piece.
    assert.equal(field[3], 14);
    assert.deepEqual((field[4] as unknown[]).slice(0, 3), ["case", small, ""]);
    assert.ok(JSON.stringify(field[4]).includes(NO_PUBLIC_ACCESS));
    // 15 on: both lines on every piece.
    assert.equal(field[5], 15);
    assert.equal((field[6] as unknown[])[0], "format");
    assert.ok(JSON.stringify(field[6]).includes(NO_PUBLIC_ACCESS));
    // The shading stays from zoom 10.
    assert.equal((restrictedLayers(false).find((l) => l.id === RESTRICTED_TINT_LAYER) as { minzoom: number }).minzoom, 10);
  });

test("closed sites: repaints for the dark map and back", () => {
    const dark = overlayDarkPaint();
    const light = overlayLightPaint();
    for (const id of Object.keys(restrictedDarkPaint())) {
      assert.ok(dark[id] !== undefined);
      assert.ok(light.find((l) => l.id === id) !== undefined);
    }
    // A light wash over the base map, for either kind: [match, kind, gated, its opacity, the others'].
    const opacity = restrictedLightPaint()[0].paint["fill-opacity"] as unknown[];
    assert.ok((opacity[3] as number) < 0.2 && (opacity[4] as number) < 0.2);
  });

test("closed sites: draws a striped tile", () => {
    const tile = hatchImage([1, 2, 3, 4]);
    assert.equal(tile.width * tile.height * 4, tile.data.length);
    assert.deepEqual(Array.from(tile.data.slice(0, 4)), [1, 2, 3, 4]);
    assert.deepEqual(Array.from(tile.data.slice(4, 8)), [0, 0, 0, 0]);
  });


test("closed sites: a gated community is washed and edged in its own colour, on both maps", () => {
  for (const dark of [false, true]) {
    const layers = restrictedLayers(dark);
    const tint = layers.find((l) => l.id === RESTRICTED_TINT_LAYER) as { paint: Record<string, unknown> };
    const edge = layers.find((l) => l.id === RESTRICTED_EDGE_LAYER) as { paint: Record<string, unknown> };
    const g = dark ? GATED_STYLE.dark : GATED_STYLE.light;
    assert.deepEqual(tint.paint["fill-color"], ["match", ["get", "kind"], GATED_KIND, g.tint, dark ? "#000000" : "#6b6b78"]);
    assert.deepEqual((edge.paint["line-color"] as unknown[]).slice(0, 4), ["match", ["get", "kind"], GATED_KIND, g.edge]);
    assert.notEqual(g.tint, dark ? "#000000" : "#6b6b78");
  }
});

test("closed sites: a gated community is drawn from zoom 14, the other sites from 10", () => {
  // The owner, 2026-12-04: zoomed out, the small gated lanes "look like noise".
  assert.equal(GATED_MIN_ZOOM, 14);
  for (const id of [RESTRICTED_TINT_LAYER, RESTRICTED_HATCH_LAYER, RESTRICTED_EDGE_LAYER]) {
    const layer = restrictedLayers(false).find((l) => l.id === id) as { minzoom: number; filter: unknown };
    assert.equal(layer.minzoom, 10);
    const shown = featureFilter(layer.filter as never, "layers[0].filter");
    const at = (zoom: number, kind: string) =>
      shown.filter({ zoom }, { type: 3, properties: { kind }, geometry: [] } as never);
    assert.equal(at(13, GATED_KIND), false);
    assert.equal(at(14, GATED_KIND), true);
    assert.equal(at(10, "military"), true);
  }
});

// --- Only the sites near the view (the memory audit of 2026-12-23, finding 1) ---------------------------------------

type Site = { properties?: Record<string, unknown> | null; geometry: { type: string; coordinates: unknown } };
const siteFile = JSON.parse(readFileSync(new URL("../restricted-data/restricted-sites.json", import.meta.url), "utf8")) as { features: Site[] };

/** A phone's view (412 x 915 CSS pixels) round `[lon, lat]` at `zoom`. */
function viewAt([lon, lat]: [number, number], zoom: number): Box {
  const deg = 360 / (512 * 2 ** zoom);
  const w = (412 / 2) * deg;
  const h = (915 / 2) * deg * Math.cos((lat * Math.PI) / 180);
  return [lon - w, lat - h, lon + w, lat + h];
}

function boxOf(coords: unknown, box = [Infinity, Infinity, -Infinity, -Infinity]): number[] {
  if (Array.isArray(coords) && typeof coords[0] === "number") {
    box[0] = Math.min(box[0], coords[0]);
    box[1] = Math.min(box[1], coords[1] as number);
    box[2] = Math.max(box[2], coords[0]);
    box[3] = Math.max(box[3], coords[1] as number);
  } else if (Array.isArray(coords)) for (const c of coords) boxOf(c, box);
  return box;
}

/** What each layer draws in `view` at `zoom` from `sites`, by the layers' own zoom ranges and filters: "layer:feature". */
function drawnIn(sites: Site[], view: Box, zoom: number): string[] {
  const out: string[] = [];
  for (const layer of restrictedLayers(false) as Array<{ id: string; minzoom: number; filter: unknown }>) {
    if (zoom < layer.minzoom) continue;
    const { filter } = featureFilter(layer.filter as never, `layers[${layer.id}].filter`);
    for (const site of sites) {
      const [w, s, e, n] = boxOf(site.geometry.coordinates);
      if (w > view[2] || e < view[0] || s > view[3] || n < view[1]) continue;
      const type = site.geometry.type === "Point" ? 1 : site.geometry.type.endsWith("LineString") ? 2 : 3;
      const ring = [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 0 }];
      const feature = { type, properties: site.properties ?? {}, geometry: type === 1 ? [[{ x: 0, y: 0 }]] : [ring] };
      if (filter({ zoom: Math.floor(zoom) } as never, feature as never)) out.push(`${layer.id}:${JSON.stringify(site)}`);
    }
  }
  return out.sort();
}

test("closed sites: round sites of every kind, at every zoom they show at, the map draws the same from the squares near the view", async () => {
  // A site of each kind, and a named point, as the centres.
  const kinds = new Map<string, Site>();
  for (const f of siteFile.features) {
    const key = f.geometry.type === "Point" ? (f.properties?.name ? "label" : "gate") : f.geometry.type.endsWith("LineString") ? "way" : String(f.properties?.kind);
    if (!kinds.has(key)) kinds.set(key, f);
  }
  assert.deepEqual([...kinds.keys()].sort(), ["closed", "gate", "gated", "label", "military", "secured", "way"]);
  let checked = 0;
  for (const site of kinds.values()) {
    const [w, s, e, n] = boxOf(site.geometry.coordinates);
    for (const zoom of [9, 10, 11.5, 12, 13, 13.6, 14, 15, 16.5]) {
      const view = viewAt([(w + e) / 2, (s + n) / 2], zoom);
      // As the feed gives them.
      const m = feedMap();
      m.move([(w + e) / 2, (s + n) / 2], zoom);
      restrictedSitesFeed(m.map, store);
      await settle();
      // The map draws a little past the view (a tile's buffer, a pan of half a view before the next feed).
      const seen: Box = [view[0] - (view[2] - view[0]) / 2, view[1] - (view[3] - view[1]) / 2, view[2] + (view[2] - view[0]) / 2, view[3] + (view[3] - view[1]) / 2];
      const all = drawnIn(siteFile.features, seen, zoom);
      checked += all.length;
      assert.deepEqual(drawnIn(m.fed.at(-1)?.features ?? [], seen, zoom), all, `zoom ${zoom}`);
    }
  }
  assert.ok(checked > 50, "some sites were drawn");
});

/** The squares the build cuts, as the site serves them; `down` names (part of) those that fail, `wait` holds answers back. */
const cut = buildMapCells(new URL("..", import.meta.url).pathname, CELL_LAYERS.filter((layer) => layer.name.startsWith("closed")));
function site() {
  const asked: string[] = [];
  const state = { down: "", wait: Promise.resolve() };
  const store = cellStore(`/assets/${cut.manifestFile}`, {
    fetch: async (url: string) => {
      asked.push(url.slice("/assets/".length));
      await state.wait;
      if (state.down && url.includes(state.down)) throw new TypeError("Failed to fetch");
      return new Response(cut.files.get(url.slice("/assets/".length)));
    },
  });
  return { asked, state, store };
}
const { store } = site();

function feedMap() {
  const fed: Array<{ features: Site[] }> = [];
  let zoom = 8;
  let view: Box = viewAt([-77.02, 38.87], zoom);
  return {
    fed,
    move(to: [number, number], z: number) {
      zoom = z;
      view = viewAt(to, z);
    },
    map: {
      getSource: (id: string) => (id === RESTRICTED_SOURCE_ID ? { setData: (d: { features: Site[] }) => void fed.push(d) } : undefined),
      getZoom: () => zoom,
      getBounds: () => ({ getWest: () => view[0], getSouth: () => view[1], getEast: () => view[2], getNorth: () => view[3] }),
    },
  };
}
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));
const gated = (d: { features: Site[] }) => d.features.some((f) => f.properties?.kind === GATED_KIND);

const DC: [number, number] = [-77.02, 38.87];
const BALTIMORE: [number, number] = [-76.6, 39.29];

test("closed sites: only the squares near the view are fetched, the gated ones only from a zoom before theirs", async () => {
  const m = feedMap();
  const { asked, store } = site();
  const feed = restrictedSitesFeed(m.map, store);
  feed.update();
  await settle();
  assert.equal(asked.length, 0, "nothing fetched while zoomed out");
  m.move(DC, 12);
  feed.update();
  feed.update();
  await settle();
  assert.equal(m.fed.length, 1);
  assert.ok(m.fed[0].features.length > 0 && !gated(m.fed[0]));
  assert.ok(m.fed[0].features.every((f) => !f.geometry.type.endsWith("LineString")), "the open ways are the API's");
  assert.ok(asked.length <= 5 && asked.every((name) => !name.includes("gated")), asked.join());
  m.move([-77.021, 38.871], 12);
  feed.update();
  await settle();
  assert.equal(m.fed.length, 1, "a small pan feeds nothing new");
  m.move(BALTIMORE, 12);
  feed.update();
  await settle();
  assert.equal(m.fed.length, 2, "far off");
  m.move(BALTIMORE, GATED_MIN_ZOOM - 1);
  feed.update();
  await settle();
  assert.equal(m.fed.length, 3);
  assert.ok(gated(m.fed[2]), "the gated areas, a zoom early");
  m.move(BALTIMORE, 6);
  feed.update();
  feed.update();
  assert.deepEqual([m.fed.length, m.fed[3].features.length], [4, 0], "let go when zoomed out");
  assert.equal(new Set(asked).size, asked.length, "no square twice");
});

test("closed sites: what is drawn stays until the new squares are in, and a late answer never replaces a newer one", async () => {
  const m = feedMap();
  const { state, store } = site();
  const feed = restrictedSitesFeed(m.map, store);
  m.move(DC, 12);
  feed.update();
  await settle();
  let arrive = () => {};
  state.wait = new Promise((resolve) => (arrive = resolve));
  m.move(BALTIMORE, 12);
  feed.update();
  await settle();
  assert.equal(m.fed.length, 1, "nothing cleared while they load");
  m.move(DC, 12);
  feed.update();
  await settle();
  assert.deepEqual(m.fed[1], m.fed[0]);
  arrive();
  await settle();
  assert.equal(m.fed.length, 2, "Baltimore's came after the rider was back in DC");
});

/** A feed whose answers the test gives, in any order: `answers[n]` is the nth ask's. */
function heldFeed() {
  const m = feedMap();
  const answers: Array<{ box: Box; early: (rows: unknown[]) => void; whole: (rows: unknown[]) => void }> = [];
  const rows = (_: readonly string[], box: Box, early: (rows: unknown[]) => void) =>
    new Promise((resolve) => answers.push({ box, early, whole: (got) => resolve({ rows: got, complete: true, count: 1, all: false }) }));
  const feed = restrictedSitesFeed(m.map, { rows } as never);
  const go = async (to: [number, number], zoom = 12) => {
    m.move(to, zoom);
    feed.update();
    await settle();
  };
  return { ...m, answers, go };
}
const siteAt = ([x, y]: [number, number]): Site => ({ geometry: { type: "Polygon", coordinates: [[[x, y], [x, y + 0.001], [x + 0.001, y], [x, y]]] } });

test("closed sites: with one square slow, the sites already in are drawn before it comes", async () => {
  const { fed, answers, go } = heldFeed();
  await go(DC);
  answers[0].early([siteAt(DC)]);
  assert.deepEqual(fed.map((d) => d.features.length), [1]);
  answers[0].whole([siteAt(DC), siteAt([DC[0], DC[1] + 0.001])]);
  await settle();
  assert.deepEqual(fed.map((d) => d.features.length), [1, 2]);
});

test("closed sites: while a pan's sites load, an answer from before it that covers the view is drawn, and one that does not is not", async () => {
  for (const [degrees, drawn] of [[0.05, 1], [0.3, 0]] as const) {
    const { fed, answers, go } = heldFeed();
    await go(DC);
    await go([DC[0] + degrees, DC[1]]);
    assert.equal(answers.length, 2);
    answers[0].whole([siteAt(DC)]);
    await settle();
    assert.equal(fed.length, drawn, `panned ${degrees} degrees`);
    answers[1].whole([siteAt(DC)]);
    await settle();
    assert.equal(fed.length, drawn + 1);
  }
});

test("closed sites: a square that fails leaves the others drawn, and is tried again later, not at every move", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1_000_000 });
  const m = feedMap();
  const { asked, state, store } = site();
  const feed = restrictedSitesFeed(m.map, store);
  state.down = "gated";
  m.move(DC, 14);
  feed.update();
  await settle();
  assert.ok(m.fed.length === 1 && m.fed[0].features.length > 0 && !gated(m.fed[0]));
  const before = asked.length;
  feed.update();
  await settle();
  assert.equal(asked.length, before);
  state.down = "";
  t.mock.timers.tick(30_000);
  feed.update();
  await settle();
  assert.ok(gated(m.fed[1]));
});

test("closed sites: with nothing loaded the map is left as it is, and tried again later", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: 1_000_000 });
  const m = feedMap();
  const { asked, state, store } = site();
  state.down = "cells-";
  const feed = restrictedSitesFeed(m.map, store);
  m.move(DC, 12);
  feed.update();
  await settle();
  feed.update();
  await settle();
  assert.deepEqual([asked.length, m.fed.length], [1, 0]);
  state.down = "";
  t.mock.timers.tick(30_000);
  feed.update();
  await settle();
  assert.equal(m.fed.length, 1);
});

test("closed sites: back online, a square that failed is tried again at once, without a move", async () => {
  const m = feedMap();
  const { asked, state, store } = site();
  const events = new EventTarget();
  m.move(DC, 14);
  state.down = "gated";
  restrictedSitesFeed(m.map, store, events);
  await settle();
  assert.ok(m.fed.length === 1 && !gated(m.fed[0]));
  state.down = "";
  events.dispatchEvent(new Event("online"));
  await settle();
  assert.ok(m.fed.length === 2 && gated(m.fed[1]));
  const before = asked.length;
  events.dispatchEvent(new Event("online"));
  await settle();
  assert.deepEqual([asked.length, m.fed.length], [before, 2], "with nothing missing, nothing is asked for");
});

test("closed sites: squares that come after the map is gone feed nothing, and nothing more is asked for", async () => {
  const m = feedMap();
  const { asked, state, store } = site();
  const events = new EventTarget();
  let arrive = () => {};
  state.wait = new Promise((resolve) => (arrive = resolve));
  m.move(DC, 12);
  const feed = restrictedSitesFeed(m.map, store, events);
  await settle();
  feed.dispose();
  arrive();
  await settle();
  const before = asked.length;
  m.move(BALTIMORE, 12);
  events.dispatchEvent(new Event("online"));
  feed.update();
  await settle();
  assert.deepEqual([asked.length, m.fed.length], [before, 0]);
});
