// The places-to-see signs and the ghost bikes, rendered with a stand-in map: what is drawn at each zoom, and what a
// press does: a sign with "+N" zooms in, a place or a ghost bike opens its card, the route beside one keeps its press.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { Point, type Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import { render } from "../testSupport/render.ts";
import { GHOST_BIKES_LAYER, GHOST_BIKES_MIN_ZOOM, GHOST_BIKES_SOURCE_ID, ghostBikesLayer, ghostSpotRows } from "../lib/ghostBikes.ts";
import { COVERAGE_BBOX, setCoverageAreas, settleCoverage } from "../lib/geo.ts";
import { PLACES_LAYER, PLACE_NAME_LAYER, PLACE_TAG_LAYER } from "../lib/placeSigns.ts";
import type { SightPlace } from "../lib/places.ts";
import { ROUTE_BOTTOM_LAYER } from "../lib/railLayer.ts";
import { ROUTE_LINE_LAYER } from "../lib/routeTrailLayers.ts";
import { sightWords } from "../lib/stopWords.ts";
import * as water from "../lib/waterRestrooms.ts";
import { ROUTE_HERE, type StopActionFor } from "../lib/stopCard.ts";
import { attachWaterInteraction } from "../waterInteraction.ts";
import { closeStopCard, stopCards } from "./mapOverlay.ts";
import { PlacesOverlay } from "./PlacesOverlay.ts";
import { WATER_LAYER } from "./signPress.ts";
import { GhostBikes, ghostRowsNear } from "./wildernessNear.ts";

const realFetch = globalThis.fetch;
settleCoverage();
afterEach(() => {
  setCoverageAreas([COVERAGE_BBOX]);
  closeStopCard();
  globalThis.fetch = realFetch;
});

const HOME: [number, number] = [-77.03, 38.89];
interface Feature {
  properties: Record<string, unknown>;
  geometry: { type: "Point"; coordinates: [number, number] };
}
/** A map 400 px across round HOME, that draws each source's points and a route line at `routeX`. */
function standInMap(zoom: number, routeX = -1000) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  Object.defineProperties(container, { clientWidth: { value: 400 }, clientHeight: { value: 600 } });
  const layers: Array<{ id: string; source?: string }> = [{ id: "roads" }, { id: ROUTE_BOTTOM_LAYER }, { id: ROUTE_LINE_LAYER }, { id: "route-name" }];
  const data = new Map<string, Feature[]>();
  const handlers = new Map<string, Set<(event: unknown) => void>>();
  const eased: Array<{ zoom: number; center: number[]; padding?: { bottom: number }; offset?: [number, number] }> = [];
  let sets = 0;
  const scale = () => (512 * 2 ** zoom) / 360;
  const project = (at: [number, number] | { lng: number; lat: number }) => {
    const [x, y] = Array.isArray(at) ? at : [at.lng, at.lat];
    return new Point(200 + (x - HOME[0]) * scale(), 300 - (y - HOME[1]) * scale());
  };
  const map = {
    getZoom: () => zoom,
    getBounds: () => ({ getWest: () => -78, getEast: () => -76, getSouth: () => 38, getNorth: () => 40 }),
    getSource: (id: string) => (data.has(id) ? { setData: (d: { features: Feature[] }) => void (data.set(id, d.features), (sets += 1)) } : undefined),
    addSource: (id: string, s: { data: { features: Feature[] } }) => void (data.set(id, s.data.features), (sets += 1)),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    getLayoutProperty: () => "visible",
    getLayersOrder: () => layers.map((l) => l.id),
    addLayer: (layer: { id: string }, before?: string) => void layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, layer),
    removeLayer: (id: string) => void layers.splice(layers.findIndex((l) => l.id === id), 1),
    hasImage: () => false,
    addImage: () => undefined,
    on: (type: string, f: unknown) => void (typeof f === "function" && handlers.set(type, (handlers.get(type) ?? new Set()).add(f as never))),
    off: (type: string, f: unknown) => void handlers.get(type)?.delete(f as never),
    once: () => undefined,
    easeTo: (to: { zoom: number; center: number[]; padding?: { bottom: number }; offset?: [number, number] }) => void eased.push(to),
    queryRenderedFeatures: ([[x0, y0], [x1, y1]]: number[][], { layers: asked }: { layers: string[] }) =>
      asked.flatMap((id): unknown[] => {
        if (id === ROUTE_LINE_LAYER) return x0 <= routeX && routeX <= x1 ? [{ properties: {}, geometry: { type: "LineString" } }] : [];
        if (id !== PLACES_LAYER && id !== GHOST_BIKES_LAYER) return [];
        return (data.get(layers.find((l) => l.id === id)!.source!) ?? []).filter((f) => {
          const at = project(f.geometry.coordinates);
          return at.x + 14 >= x0 && at.x - 14 <= x1 && at.y + 14 >= y0 && at.y - 14 <= y1;
        });
      }),
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project,
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 400, height: 600 } },
  };
  const fire = (type: string, event: unknown = {}) => act(async () => [...(handlers.get(type) ?? [])].forEach((f) => f(event)));
  return {
    map: map as unknown as MapLibreMap,
    order: () => layers.map((l) => l.id),
    drawn: (source: string) => (data.get(source) ?? []).map((f) => f.properties),
    sets: () => sets,
    eased,
    zoomTo: (to: number) => ((zoom = to), fire("zoom")),
    arrive: async (to: number) => {
      zoom = to;
      await fire("moveend");
      // The lazy code and its file: until both are drawn, at most 2 s.
      const settled = to < GHOST_BIKES_MIN_ZOOM ? 2 : 100;
      for (let i = 0; i < settled && !data.has(GHOST_BIKES_SOURCE_ID); i += 1) await act(async () => void (await new Promise((done) => setTimeout(done, 20))));
    },
    press: (x: number, y: number) => fire("click", { point: { x, y }, originalEvent: { target: container } }),
    card: () => container.querySelector(".maplibregl-popup")?.textContent ?? null,
  };
}
const action: StopActionFor = () => ({ text: ROUTE_HERE, run: () => undefined });

const PLACES = [
  { id: "a", name: "Washington Monument", category: "historic", lon: HOME[0], lat: HOME[1], wikis: 90 },
  { id: "b", name: "A small plaque", category: "historic", lon: HOME[0] + 0.002, lat: HOME[1] },
] as SightPlace[];
const overlay = (stand: ReturnType<typeof standInMap>, on = true) => <PlacesOverlay getMap={() => stand.map} places={PLACES} on={on} words={sightWords} actionFor={action} framePadding={() => ({ top: 60, bottom: 300, left: 0, right: 0 })} />;

test("zoomed out one sign stands for both, under the route; in close each has its own; off takes them away", async () => {
  const stand = standInMap(11);
  const screen = await render(overlay(stand));
  assert.deepEqual(stand.order(), ["roads", PLACE_NAME_LAYER, PLACE_TAG_LAYER, PLACES_LAYER, ROUTE_BOTTOM_LAYER, ROUTE_LINE_LAYER, "route-name"]);
  assert.deepEqual(stand.drawn(PLACES_LAYER).map((p) => [p.name, p.more]), [["Washington Monument", "+1"]]);
  const before = stand.sets();
  await stand.zoomTo(11.8);
  assert.equal(stand.sets(), before, "nothing is redrawn within a whole zoom");
  await stand.zoomTo(17);
  assert.deepEqual(stand.drawn(PLACES_LAYER).map((p) => [p.name, p.more]), [["Washington Monument", undefined], ["A small plaque", undefined]]);
  await screen.rerender(overlay(stand, false));
  assert.deepEqual(stand.order(), ["roads", ROUTE_BOTTOM_LAYER, ROUTE_LINE_LAYER, "route-name"]);
});

test("a press on +1 zooms in and opens no card; a press on a single place opens its card", async () => {
  const stand = standInMap(11);
  await render(overlay(stand));
  await stand.press(200, 300);
  assert.equal(stand.eased.length, 1);
  assert.ok(stand.eased[0].zoom > 11);
  assert.deepEqual(stand.eased[0].offset, [0, -120], "clear of the sheet");
  assert.deepEqual(stand.eased[0].padding, { top: 0, bottom: 0, left: 0, right: 0 }, "nothing left for the next route's framing to add to");
  assert.equal(stand.card(), null);
  await stand.zoomTo(17);
  await stand.press(200, 300);
  assert.match(stand.card() ?? "", new RegExp(`Washington Monument.*${ROUTE_HERE}`, "s"));
});

test("a press just beside a sign is its own, but the route's where the route runs there; the map's click is told", async () => {
  const alone = standInMap(17);
  const screen = await render(overlay(alone));
  assert.equal(stopCards(alone.map).hits({ x: 180, y: 300 }), true);
  assert.equal(stopCards(alone.map).hits({ x: 170, y: 300 }), false);
  await screen.unmount();
  const routed = standInMap(17, 178);
  await render(overlay(routed));
  await routed.press(180, 300);
  assert.equal(routed.card(), null);
  await routed.press(200, 300);
  assert.match(routed.card() ?? "", /Washington Monument/);
});

test("a press on a sign with a restroom's just beside it opens the sign's card alone; right on the restroom's, that one's", async () => {
  const stand = standInMap(17);
  const restroom = { id: "w1", kind: "restroom", name: "Comfort Station", lon: HOME[0], lat: HOME[1] } as never;
  const query = stand.map.queryRenderedFeatures.bind(stand.map) as unknown as (box: number[][], options: { layers: string[] }) => unknown[];
  const getLayer = stand.map.getLayer.bind(stand.map);
  // The restroom's sign covers x 160 to 188; the place's, 186 to 214.
  Object.assign(stand.map, {
    getLayer: (id: string) => (id === WATER_LAYER ? { id } : getLayer(id)),
    queryRenderedFeatures: (box: number[][], options: { layers: string[] }) => [
      ...query(box, options),
      ...(options.layers.includes(WATER_LAYER) && box[1][0] >= 160 && box[0][0] <= 188 ? [{ properties: { id: "w1" }, geometry: { type: "Point", coordinates: HOME } }] : []),
    ],
  });
  await render(overlay(stand));
  const restrooms = attachWaterInteraction(stand.map, { visible: () => true, otherPopupOpen: () => false, point: () => restroom });
  try {
    await stand.press(192, 300);
    assert.match(stand.card() ?? "", /Washington Monument/);
    assert.equal(restrooms.open(), false, "one press, one card");
    closeStopCard();
    await stand.press(170, 300);
    assert.equal(restrooms.open(), true);
  } finally {
    restrooms.detach();
  }
});

test("the ghost bikes are asked for at a ride's zoom, once, and drawn just over the route's line", async () => {
  let asked = 0;
  globalThis.fetch = (async () => ((asked += 1), new Response(JSON.stringify({ points: [{ id: "g", x: HOME[0], y: HOME[1], n: "Test Person" }, { id: "h", x: HOME[0] + 0.01, y: HOME[1] }] })))) as typeof fetch;
  const stand = standInMap(15.9);
  await render(<GhostBikes getMap={() => stand.map} riding={false} />);
  await stand.arrive(15.9);
  assert.equal(asked, 0);
  assert.equal(ghostBikesLayer().minzoom, GHOST_BIKES_MIN_ZOOM);
  await stand.arrive(GHOST_BIKES_MIN_ZOOM);
  assert.equal(asked, 1);
  const order = stand.order();
  assert.equal(order[order.indexOf(ROUTE_LINE_LAYER) + 1], GHOST_BIKES_LAYER);
  await stand.arrive(17);
  assert.equal(asked, 1);
  await stand.press(200, 300);
  assert.match(stand.card() ?? "", /^Test PersonGhost bike memorial/);
  const other = stand.map.project([HOME[0] + 0.01, HOME[1]]);
  await stand.press(other.x, other.y);
  assert.match(stand.card() ?? "", /^Ghost bike memorial/);
});

test("a ghost bike's card has the summary and web links only, and neither while riding", async () => {
  const bike = {
    id: "g", x: HOME[0], y: HOME[1], n: "Test Person", a: "A teacher who rode every day.",
    l: [{ u: "https://news.example/a", t: "Riders remember", p: "Test News", d: "2019-04-20" }, { u: "javascript:alert(1)", t: "Bad", p: "Bad" }],
  };
  globalThis.fetch = (async () => new Response(JSON.stringify({ points: [bike] }))) as typeof fetch;
  const stand = standInMap(16);
  const screen = await render(<GhostBikes getMap={() => stand.map} riding={false} />);
  await stand.arrive(16);
  await stand.press(200, 300);
  assert.equal(stand.map.getContainer().querySelector(".maplibregl-popup .place-card button"), null, "no Ride here: a memorial is no destination");
  assert.match(stand.card() ?? "", /Ghost bike memorialA teacher who rode every day\.Test News, 2019/);
  const links = [...stand.map.getContainer().querySelectorAll<HTMLAnchorElement>(".maplibregl-popup a")];
  assert.deepEqual(links.map((a) => [a.href, a.textContent]), [["https://news.example/a", "Test News, 2019"]]);
  await screen.rerender(<GhostBikes getMap={() => stand.map} riding />);
  await stand.press(200, 300);
  assert.match(stand.card() ?? "", /^Test PersonGhost bike memorial/);
  assert.doesNotMatch(stand.card() ?? "", /teacher|Test News/);
});

test("where a ghost bike and a place overlap the ghost bike has the press; beside both, the one it is on", async () => {
  const dx = (px: number) => (px * 360) / (512 * 2 ** 17);
  const bike = { id: "g", x: HOME[0] + dx(20), y: HOME[1], n: "Test Person" };
  globalThis.fetch = (async () => new Response(JSON.stringify({ points: [bike] }))) as typeof fetch;
  const stand = standInMap(17);
  await render(<>{overlay(stand)}<GhostBikes getMap={() => stand.map} riding={false} /></>);
  await stand.arrive(17);
  const taken = (x: number) => stopCards(stand.map).hits({ x, y: 300 });
  // The place's sign is 186 to 214, the ghost bike's 204 to 236.
  for (const x of [186, 203, 210, 236]) assert.equal(taken(x), true, `the press at ${x} is a sign's`);
  await stand.press(210, 300);
  assert.match(stand.card() ?? "", /^Test Person/);
  await stand.press(195, 300);
  assert.match(stand.card() ?? "", /^Washington Monument/);
});

test("a ghost bike the map does not serve yet is neither drawn nor in a tapped spot's list; once served it is", async () => {
  const QUEENS: [number, number] = [-73.84, 40.75];
  const points = [{ id: "here", x: HOME[0], y: HOME[1], n: "Test Person" }, { id: "queens", x: QUEENS[0], y: QUEENS[1], n: "Other Person" }];
  globalThis.fetch = (async () => new Response(JSON.stringify({ points }))) as typeof fetch;
  const shown = async () => {
    const stand = standInMap(17);
    await render(<GhostBikes getMap={() => stand.map} riding={false} />);
    await stand.arrive(17);
    return { drawn: stand.drawn(GHOST_BIKES_SOURCE_ID).length, listed: (await ghostRowsNear(QUEENS)).map((r) => r.name) };
  };
  assert.deepEqual(await shown(), { drawn: 1, listed: [] });
  setCoverageAreas([COVERAGE_BBOX, [-75, 40, -73, 42]]);
  assert.deepEqual(await shown(), { drawn: 2, listed: ["Other Person"] });
});

test("a tapped spot's list has the nearest ghost bikes by name, as memorials, never a sight", () => {
  const rows = ghostSpotRows([{ id: "g", x: HOME[0], y: HOME[1], n: "Test Person" }, { id: "h", x: HOME[0] + 0.001, y: HOME[1] }, { id: "far", x: HOME[0] + 0.01, y: HOME[1] }], HOME);
  assert.deepEqual(rows.map((r) => [r.kind, r.name, r.kindText]), [["ghost", "Test Person", "Ghost bike memorial"], ["ghost", "Ghost bike memorial", ""]]);
});

test("a ghost bike that is gone, or may be, is an outline and its card says so", async () => {
  const at = { x: HOME[0], y: HOME[1] };
  const bikes = [{ id: "g", ...at, n: "Test Person", g: "r", q: 1 }, { id: "h", ...at, x: HOME[0] + 0.001, g: "u" }, { id: "i", ...at, x: HOME[0] - 0.001 }];
  globalThis.fetch = (async () => new Response(JSON.stringify({ points: bikes }))) as typeof fetch;
  const stand = standInMap(16);
  await render(<GhostBikes getMap={() => stand.map} riding={false} />);
  await stand.arrive(16);
  assert.deepEqual(stand.drawn(GHOST_BIKES_SOURCE_ID).map((p) => p.gone), [true, true, undefined]);
  await stand.press(200, 300);
  assert.match(stand.card() ?? "", /^Test PersonGhost bike memorialNo longer herePin is approximate\./);
  const other = stand.map.project([HOME[0] + 0.001, HOME[1]]);
  await stand.press(other.x, other.y);
  assert.match(stand.card() ?? "", /^Ghost bike memorialMay no longer be here/);
});

test("the water layer's id kept out of its module is the same", () => {
  assert.equal(WATER_LAYER, water.WATER_LAYER);
});
