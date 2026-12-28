// The transit layer's other systems (lib/transitStops.ts): which box is asked for, what is drawn, and the stations
// their cards open with; against a stand-in map, as railLayer.test.ts does (the real map needs WebGL).
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  BUS_ICON,
  BUS_STOPS,
  BUS_UNDER,
  COMMUTER_BUS_ICON,
  COMMUTER_STOPS,
  COMMUTER_TILE,
  COMMUTER_TILE_DARK_MAP,
  FADED_ICON,
  FADED_TROLLEY,
  FADED_NAME,
  RAIL_STOPS,
  STOPS_SOURCE,
  STOP_ICON,
  RAIL_MIN_ZOOM,
  STOP_NAMES,
  STREET_MIN_ZOOM,
  STREET_NAME_MIN_ZOOM,
  STREET_STOPS,
  TROLLEY_ICON,
  trolleyIcon,
  attachTransitStops,
  busIcon,
  diamondIcon,
  setStopsFlavour,
  stopLayers,
  stopFeatures,
  stopsBox,
  stopIconId,
  stopLabel,
  type MapStop,
} from "./transitStops.ts";
import { setPlacesStoreForTest, type SquarePlaces } from "./offlinePlaces.ts";
import { stationPlaceName, type Station } from "./railStations.ts";
import { STATION_NAME, STATION_NAME_SIZE } from "./railLayer.ts";
import { MAP_MAX_ZOOM } from "./intersectionMarkers.ts";
import { OUTLINE } from "./stationIcons.ts";
import { clearStationTimes, requestStationTimes, stationTimeRows, stationTimesUrl } from "./stationTimes.ts";
import type { StationLineTime } from "./api.ts";

const UNION: Station = { id: "metro-1", name: "Union Station", point: [-77.0063, 38.8973], metro: ["red"], penn: true, elevators: [], osmElevators: [], entrances: [] };
const STATION_SQUARE: MapStop = { system: "PRT Light Rail", name: "Station Square", lon: -80.0046, lat: 40.4339, bus: false };
const VRE_AT_UNION: MapStop = { system: "VRE", name: "Union Station", lon: -77.0065, lat: 38.8975, bus: false };
const BUS_AT_UNION: MapStop = { system: "Metrobus", name: "Union Station", lon: -77.0064, lat: 38.8974, bus: true };

test("rail stations from mid zoom and bus stops close in, the box snapped so a pan back is the browser's cache", () => {
  assert.equal(stopsBox(-80.1, 40.3, -79.9, 40.5, 9.9), null);
  assert.equal(stopsBox(-80.1, 40.3, -79.9, 40.5, 12), "w=-81&s=40&e=-79&n=41&zoom=10");
  assert.equal(stopsBox(-80.012, 40.431, -79.998, 40.441, 16.5), "w=-80.05&s=40.4&e=-79.95&n=40.45&zoom=16");
  // Moved a little: the same box.
  assert.equal(stopsBox(-80.011, 40.432, -79.999, 40.44, 16), stopsBox(-80.012, 40.431, -79.998, 40.441, 16.5));
  // No bus stops before 16 (the owner, 2026-12-24; 15 until then).
  assert.match(stopsBox(-80.012, 40.431, -79.998, 40.441, 15.9)!, /zoom=10$/);
});

test("a view wider than the server answers (a wide screen, a pitched map) asks for the widest box, centred on it", () => {
  const spans = (box: string) => {
    const v = Object.fromEntries(new URLSearchParams(box)) as Record<string, string>;
    return [+v.e - +v.w, +v.n - +v.s].map((d) => +d.toFixed(6));
  };
  // Rail: 9 degrees wide at zoom 10 is capped at 6, round the view's middle.
  assert.equal(stopsBox(-84.5, 38.2, -75.5, 39.8, 10), "w=-83&s=38&e=-77&n=40&zoom=10");
  // Bus: a pitched view reaching far off, capped at 0.3 each way.
  const bus = stopsBox(-77.4, 38.7, -76.6, 39.1, 16)!;
  assert.deepEqual(spans(bus), [0.3, 0.3]);
  assert.equal(bus, "w=-77.15&s=38.75&e=-76.85&n=39.05&zoom=16");
});

test("a station the map already draws keeps its own card; a bus stop beside it is still drawn", () => {
  const { stations, data } = stopFeatures([STATION_SQUARE, VRE_AT_UNION, BUS_AT_UNION], [UNION]);
  assert.deepEqual(data.features.map((f) => [f.properties.name, f.properties.bus]), [["Station Square", false], ["Union Station", true]]);
  const square = stations.get(data.features[0].properties.id);
  assert.equal(square?.system, "PRT Light Rail");
  assert.deepEqual(square?.point, [-80.0046, 40.4339]);
  // Its point keeps its own name, not "... MARC station".
  assert.equal(stationPlaceName(square!), "Station Square");
  assert.equal(stations.get(data.features[1].properties.id)?.bus, true);
});

test("a station is a diamond: filled at its middle, empty at its corners", () => {
  const icon = diamondIcon(2);
  const alpha = (x: number, y: number) => icon.data[(y * icon.width + x) * 4 + 3];
  const c = icon.width / 2;
  assert.equal(alpha(c, c), 255);
  assert.equal(alpha(1, 1), 0);
  assert.equal(alpha(icon.width - 2, icon.height - 2), 0);
  // No line colour: the one other-rail colour (the owner, 2026-12-20: "Pick a color for the other rail
  // infrastructure"), the same on either map; its ring dark on the light map, light on the dark one.
  const px = (i: typeof icon, x: number, y: number) => [...i.data.slice((y * i.width + x) * 4, (y * i.width + x) * 4 + 3)];
  assert.deepEqual(px(icon, c, c), [0x8d, 0xb6, 0x00]);
  assert.deepEqual(px(diamondIcon(2, true), c, c), [0x8d, 0xb6, 0x00]);
  assert.ok(px(icon, c, 1)[0] < 60 && px(diamondIcon(2, true), c, 1)[0] > 200);
});

test("a station of thirteen lines is in their colours, not mostly the white between them", () => {
  // Philadelphia's Suburban Station.
  const thirteen = Array.from({ length: 13 }, (_, i) => `#${(0x203040 + i * 0x050301).toString(16)}`);
  const white = (count: number) => {
    const { data } = diamondIcon(2, false, thirteen.slice(0, count));
    let n = 0;
    for (let i = 0; i < data.length; i += 4) if (data[i + 3] > 0 && data[i] > 200) n += 1;
    return n;
  };
  assert.equal(white(13), 0);
  assert.ok(white(4) > 0);
});

// The owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those colors". PRT's own feed's colours.
const RED = "#FB1303";
const BLUE = "#00E9FF";
const SILVER = "#DBDBDB";

test("a T station is a diamond of its lines' colours, ringed so a pale line keeps its edge on either map", () => {
  const pixel = (icon: ReturnType<typeof diamondIcon>, x: number, y: number) => [...icon.data.slice((y * icon.width + x) * 4, (y * icon.width + x) * 4 + 3)];
  const red = diamondIcon(2, false, [RED]);
  const c = red.width / 2;
  assert.deepEqual(pixel(red, c, c), [0xfb, 0x13, 0x03]);
  // Still a diamond: empty at its corners.
  assert.equal(red.data[(1 * red.width + 1) * 4 + 3], 0);
  // Two lines: Red above and to the right, Blue below and to the left (from twelve o'clock, clockwise).
  const two = diamondIcon(2, false, [RED, BLUE]);
  assert.deepEqual(pixel(two, c + 4, c - 8), [0xfb, 0x13, 0x03]);
  assert.deepEqual(pixel(two, c - 4, c + 8), [0x00, 0xe9, 0xff]);
  // Silver's ring: dark on the light map, light on the dark one.
  const ringAt = (icon: ReturnType<typeof diamondIcon>) => pixel(icon, c, 1)[0];
  assert.ok(ringAt(diamondIcon(2, false, [SILVER])) < 60);
  assert.ok(ringAt(diamondIcon(2, true, [SILVER])) > 200);
  // No colour, or none valid: the plain diamond.
  assert.equal(stopIconId([]), STOP_ICON);
  assert.equal(stopIconId(["red"]), STOP_ICON);
  assert.equal(stopIconId([RED, BLUE, RED]), `${STOP_ICON}:#fb1303,#00e9ff`);
});

function standIn(zoom: number, bounds: [number, number, number, number]) {
  const layers = new Map<string, Record<string, unknown>>();
  const layout = new Map<string, unknown>();
  const sources = new Map<string, { data: unknown; setData(data: unknown): void }>();
  const images = new Set<string>();
  let moveend: (() => void) | null = null;
  const map = {
    zoom,
    bounds,
    getSource: (id: string) => sources.get(id),
    addSource(id: string, source: { data: unknown }) {
      const entry = { data: source.data, setData(data: unknown) { entry.data = data; } };
      sources.set(id, entry);
    },
    addLayer: (layer: { id: string }) => void layers.set(layer.id, layer),
    getLayer: (id: string) => layers.get(id),
    hasImage: (id: string) => images.has(id),
    addImage: (id: string) => void images.add(id),
    setLayoutProperty: (id: string, name: string, value: unknown) => void layout.set(`${id}.${name}`, value),
    getZoom: () => map.zoom,
    getBounds: () => ({ getWest: () => map.bounds[0], getSouth: () => map.bounds[1], getEast: () => map.bounds[2], getNorth: () => map.bounds[3] }),
    on: (_event: "moveend", listener: () => void) => void (moveend = listener),
    move: () => moveend?.(),
  };
  return { map, layers, layout, sources, images };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test("the layer asks for its box, draws the answer, and opens a stop's card by its id; hidden with the switch off", async () => {
  const asked: string[] = [];
  const answer = { stops: [STATION_SQUARE, { ...STATION_SQUARE, name: "Smithfield", lon: -80.0001, lat: 40.4401 }], truncated: false };
  const fetchImpl = async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify(answer), { status: 200 });
  };
  let on = true;
  const { map, layers, layout, sources, images } = standIn(13, [-80.1, 40.4, -79.9, 40.5]);
  const stops = attachTransitStops(map, { rail: () => ({ metro: on, marc: on }), stations: [UNION], pixelRatio: 2, fetchImpl });
  assert.deepEqual([...layers.keys()], [BUS_STOPS, COMMUTER_STOPS, STREET_STOPS, RAIL_STOPS, STOP_NAMES]);
  assert.ok(images.has(STOP_ICON));
  await settle();
  assert.deepEqual(asked, ["/api/transit/stops?w=-81&s=40&e=-79&n=41&zoom=10"]);
  const data = sources.get(STOPS_SOURCE)?.data as { features: Array<{ properties: { id: string; name: string } }> };
  assert.deepEqual(data.features.map((f) => f.properties.name), ["Station Square", "Smithfield"]);
  assert.equal(stops.station(data.features[1].properties.id)?.name, "Smithfield");
  assert.equal(layout.get(`${RAIL_STOPS}.visibility`), "visible");
  // A small pan inside the box asks nothing; zoomed out past mid zoom, nothing either.
  map.bounds = [-80.05, 40.41, -79.95, 40.49];
  map.move();
  map.zoom = 8;
  map.move();
  assert.equal(asked.length, 1);
  // The switch off: hidden, and nothing asked.
  on = false;
  map.zoom = 16;
  stops.sync();
  assert.equal(layout.get(`${BUS_STOPS}.visibility`), "none");
  assert.equal(asked.length, 1);
  // On again at street level: the bus stops' box.
  on = true;
  map.bounds = [-80.01, 40.43, -80.0, 40.44];
  stops.sync();
  await settle();
  assert.equal(asked[1], "/api/transit/stops?w=-80.05&s=40.4&e=-80&n=40.45&zoom=16");
});

test("the bus signs go under the base map's names, the stations under the route", () => {
  // The owner, 2026-12-24: a bus sign no longer covers a street's or a park's name.
  const { map } = standIn(16, [-80.01, 40.43, -80.0, 40.44]);
  for (const id of [BUS_UNDER, "route-casing"]) map.addLayer({ id });
  const under = new Map<string, string | undefined>();
  const add = map.addLayer;
  map.addLayer = (layer: { id: string }, before?: string) => (under.set(layer.id, before), add(layer));
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl: async () => new Response("{}", { status: 503 }) });
  assert.deepEqual([...under], [[BUS_STOPS, BUS_UNDER], [COMMUTER_STOPS, BUS_UNDER], [STREET_STOPS, "route-casing"], [RAIL_STOPS, "route-casing"], [STOP_NAMES, "route-casing"]]);
});

test("a T station's lines' colours draw its diamond, made once, and its card has them; the map flipped dark redraws it", async () => {
  const smithfield: MapStop = { ...STATION_SQUARE, name: "Smithfield", lon: -80.0001, lat: 40.4401, colors: [RED, BLUE, SILVER] };
  const answer = { stops: [{ ...STATION_SQUARE, colors: [RED, BLUE] }, smithfield, { ...STATION_SQUARE, name: "Plain", lon: -80.01 }], truncated: false };
  const { map, sources, images, layers } = standIn(13, [-80.1, 40.4, -79.9, 40.5]);
  const stops = attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 2, fetchImpl: async () => new Response(JSON.stringify(answer), { status: 200 }) });
  await settle();
  const data = sources.get(STOPS_SOURCE)?.data as { features: Array<{ properties: { id: string; icon: string } }> };
  const icons = data.features.map((f) => f.properties.icon);
  assert.deepEqual(icons, [`${STOP_ICON}:#fb1303,#00e9ff`, `${STOP_ICON}:#fb1303,#00e9ff,#dbdbdb`, STOP_ICON]);
  assert.ok(icons.every((id) => images.has(id)));
  assert.deepEqual((layers.get(RAIL_STOPS)!.layout as Record<string, unknown>)["icon-image"], ["coalesce", ["get", "icon"], STOP_ICON]);
  assert.deepEqual(stops.station(data.features[1].properties.id)?.colors, ["#fb1303", "#00e9ff", "#dbdbdb"]);
  assert.equal(stops.station(data.features[2].properties.id)?.colors, undefined);
  const updated: string[] = [];
  setStopsFlavour({ ...map, updateImage: (id: string) => void updated.push(id), setPaintProperty: () => {} }, 2, true);
  assert.deepEqual(updated.sort(), [STOP_ICON, BUS_ICON, COMMUTER_BUS_ICON, icons[0], icons[1]].sort());
});

test("a slow answer is waited for: moves within the same stops do not cancel it and ask again", async () => {
  // The v0.51.0 battery review: at 2.5 s an answer, a ride asked 20 times in 25 s and drew nothing.
  const asked: { signal?: AbortSignal | null; answer(): void }[] = [];
  const fetchImpl = (_url: string, init?: RequestInit) =>
    new Promise<Response>((resolve) => asked.push({ signal: init?.signal, answer: () => resolve(new Response(JSON.stringify({ stops: [STATION_SQUARE] }), { status: 200 })) }));
  const { map, sources } = standIn(13, [-80.1, 40.4, -79.9, 40.5]);
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl });
  for (let i = 1; i <= 5; i++) {
    map.bounds = [-80.1 + i / 1000, 40.4, -79.9 + i / 1000, 40.5];
    map.move();
  }
  assert.equal(asked.length, 1);
  assert.equal(asked[0].signal?.aborted, false);
  asked[0].answer();
  await settle();
  assert.equal((sources.get(STOPS_SOURCE)?.data as { features: unknown[] }).features.length, 1);
});

test("stops that fail are asked for again after 4 s, then 8 s, not at every move; other stops at once", async (t) => {
  t.mock.timers.enable({ apis: ["Date"] });
  let asked = 0;
  const fetchImpl = async () => {
    asked += 1;
    throw new TypeError("offline");
  };
  const { map } = standIn(13, [-80.1, 40.4, -79.9, 40.5]);
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl });
  await settle();
  const askedAt: number[] = [];
  for (let s = 1; s <= 13; s++) {
    t.mock.timers.tick(1000);
    const before = asked;
    map.move();
    await settle();
    if (asked > before) askedAt.push(s);
  }
  assert.deepEqual(askedAt, [4, 12]);
  map.bounds = [-77.1, 38.4, -76.9, 38.5];
  map.move();
  assert.equal(asked, 4);
});

test("a refused answer (429) is asked again at a move a little later; a station turned off lets its stop show", async (t) => {
  t.mock.timers.enable({ apis: ["Date"] });
  const asked: string[] = [];
  let status = 429;
  const fetchImpl = async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify({ stops: [VRE_AT_UNION, STATION_SQUARE] }), { status });
  };
  // Metro's Union Station alone (no MARC), so the Metro switch is what draws it.
  const metroOnly: Station = { ...UNION, penn: false };
  const rail = { metro: true, marc: true };
  const { map, sources } = standIn(12, [-77.1, 38.8, -76.9, 39.0]);
  const stops = attachTransitStops(map, { rail: () => rail, stations: [metroOnly], pixelRatio: 1, fetchImpl });
  await settle();
  status = 200;
  t.mock.timers.tick(4000);
  map.move();
  await settle();
  assert.equal(asked.length, 2);
  assert.equal(asked[0], asked[1]);
  const names = () => (sources.get(STOPS_SOURCE)?.data as { features: Array<{ properties: { name: string } }> }).features.map((f) => f.properties.name);
  // VRE's Union Station is Metro's, drawn by the map: left out.
  assert.deepEqual(names(), ["Station Square"]);
  // Metro off: VRE's own diamond shows, with nothing asked again.
  rail.metro = false;
  stops.sync();
  assert.deepEqual(names(), ["Union Station", "Station Square"]);
  assert.equal(asked.length, 2);
});

test("a quick pan away and back keeps the stops here: the answer for there, come late, is not drawn", async () => {
  const waiting: Array<() => void> = [];
  const fetchImpl = (url: string) =>
    new Promise<Response>((resolve) => {
      const name = url.includes("w=-81&") ? "Here" : "There";
      waiting.push(() => resolve(new Response(JSON.stringify({ stops: [{ ...STATION_SQUARE, name }] }), { status: 200 })));
    });
  const here: [number, number, number, number] = [-80.1, 40.4, -79.9, 40.5];
  const { map, sources } = standIn(13, here);
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl });
  waiting[0]();
  await settle();
  map.bounds = [-77.1, 38.4, -76.9, 38.5];
  map.move();
  map.bounds = here;
  map.move();
  waiting[1]();
  await settle();
  const data = sources.get(STOPS_SOURCE)?.data as { features: Array<{ properties: { name: string } }> };
  assert.deepEqual(data.features.map((f) => f.properties.name), ["Here"]);
});

test("with no schedule (503) the layer draws nothing and the map stays as it was", async () => {
  const { map, sources } = standIn(12, [-77.1, 38.8, -76.9, 39.0]);
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl: async () => new Response("{}", { status: 503 }) });
  await settle();
  assert.deepEqual((sources.get(STOPS_SOURCE)?.data as { features: unknown[] }).features, []);
});

const busLine = (over: Partial<StationLineTime>): StationLineTime => ({
  system: "Ride On", mode: "bus", line: "46", station: "Rockville Pike", kind: "next", every_min: null, toward: "Medical Center", time: "5:42 pm", at: null, today: true, ...over,
});

test("a bus stop's card asks for its buses and says them as buses", async () => {
  clearStationTimes();
  const point: [number, number] = [-77.12, 39.05];
  assert.equal(stationTimesUrl(point, true), "/api/transit/station-times?lon=-77.12000&lat=39.05000&bus=1");
  const asked: string[] = [];
  await requestStationTimes(point, { bus: true, fetchImpl: async (url) => (asked.push(url), new Response(JSON.stringify({ service_day: "2026-12-18", source: "scheduled", lines: [] }))) });
  assert.deepEqual(asked, ["/api/transit/station-times?lon=-77.12000&lat=39.05000&bus=1"]);
  const [next] = stationTimeRows([busLine({})]);
  assert.equal(next.shown, "🚌46 to Medical Center 5:42 pm, scheduled");
  assert.equal(next.spoken, "bus 46 to Medical Center 5:42 pm, scheduled");
  const [none] = stationTimeRows([busLine({ kind: "none", time: null })]);
  assert.match(none.spoken, /no more buses today/);
  clearStationTimes();
});

test("the map flipped dark: the stops' icon and paint follow it", () => {
  const { map, images } = standIn(15, [-80.01, 40.43, -80.0, 40.44]);
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl: async () => new Response("{}", { status: 503 }) });
  assert.ok(images.has(STOP_ICON));
  assert.ok(images.has(BUS_ICON));
  const updated: Array<{ id: string; data: Uint8ClampedArray | Uint8Array; width: number }> = [];
  const paint = new Map<string, unknown>();
  const flavourMap = {
    ...map,
    updateImage: (id: string, image: { data: Uint8ClampedArray | Uint8Array; width: number }) => void updated.push({ id, ...image }),
    setPaintProperty: (id: string, name: string, value: unknown) => void paint.set(`${id}.${name}`, value),
  };
  setStopsFlavour(flavourMap, 1, true);
  assert.deepEqual(updated.map((u) => u.id), [STOP_ICON, BUS_ICON, COMMUTER_BUS_ICON]);
  // The ring at the diamond's top point: light on the dark map (its middle is the other-rail colour on either).
  const ring = (u: (typeof updated)[number]) => u.data[(1 * u.width + u.width / 2) * 4];
  assert.ok(ring(updated[0]) > 200, "light on the dark map");
  // The bus tile's corner-side edge (its middle left): light on the dark map.
  const tile = (u: (typeof updated)[number]) => u.data[((u.width / 2) * u.width + 1) * 4];
  assert.ok(tile(updated[1]) > 200, "the bus tile light on the dark map");
  assert.ok(paint.has(`${STOP_NAMES}.text-color`));
  // And back to light.
  setStopsFlavour(flavourMap, 1, false);
  assert.ok(ring(updated[3]) < 60);
  assert.ok(tile(updated[4]) < 60, "the bus tile dark on the light map");
});

/** A layer's paint or layout value for one stop at `zoom`, as MapLibre works it out. */
async function evaluated(layerId: string, kind: "paint" | "layout", name: string, properties: Record<string, unknown>, zoom = 16) {
  const spec = await import("@maplibre/maplibre-gl-style-spec");
  const layer = stopLayers(false).find((l) => l.id === layerId)! as unknown as Record<string, Record<string, unknown>>;
  const type = "symbol";
  const style = (spec.latest as unknown as Record<string, Record<string, unknown>>)[`${kind}_${type}`][name];
  const compiled = spec.expression.createExpression(layer[kind][name] as never, style as never);
  assert.equal(compiled.result, "success", name);
  return (compiled.value as { evaluate(g: object, f: object): unknown }).evaluate({ zoom }, { properties });
}

test("a station's name is drawn as Metro's: as the name is written, without a trailing Station where that is not the name", async () => {
  // The owner, 2026-12-20: "Some of the new transit stations are shown way too big".
  const rail = (name: string) => stopLabel({ name, bus: false });
  assert.equal(rail("South Hills Junction Station"), "South Hills Junction");
  assert.equal(rail("Fallowfield Station"), "Fallowfield");
  assert.equal(rail("Broadway Ave at Belasco"), "Broadway Ave at Belasco");
  assert.equal(rail("Union Station"), "Union Station");
  assert.equal(rail("Baltimore Penn Station"), "Baltimore Penn Station");
  assert.equal(rail("Duquesne Incline at Lower Station"), "Duquesne Incline at Lower Station");
  assert.equal(stopLabel({ name: "Wilkinsburg Station", bus: true }), "Wilkinsburg Station");
  // The map shows the label; the card keeps the whole name.
  const junction: MapStop = { system: "PRT Light Rail", name: "South Hills Junction Station", lon: -80.0, lat: 40.41, bus: false };
  const { stations, data } = stopFeatures([junction], []);
  const shown = await evaluated(STOP_NAMES, "layout", "text-field", data.features[0].properties, 13);
  assert.equal(String(shown), "South Hills Junction");
  assert.equal(stations.get(data.features[0].properties.id)?.name, "South Hills Junction Station");
  // Metro's size.
  assert.equal(await evaluated(STOP_NAMES, "layout", "text-size", data.features[0].properties, 13), STATION_NAME_SIZE);
});

test("a stop a bike may not board at (the T's low platforms, a bus that takes none) is drawn faded, its name still readable", async () => {
  // The owner, 2026-12-20: "For the PRT, only high-platform stations are allowed to be boarded. Show the others, but
  // give them a fade."
  const high: MapStop = { system: "PRT Light Rail", name: "Fallowfield Station", lon: -80.03, lat: 40.4, bus: false, bike: "yes" };
  const low: MapStop = { system: "PRT Light Rail", name: "Broadway Ave at Belasco", lon: -80.02, lat: 40.41, bus: false, bike: "no" };
  const barredBus: MapStop = { system: "Washington County Transit", name: "Public Square", lon: -77.72, lat: 39.64, bus: true, bike: "no" };
  const unclearBus: MapStop = { system: "WinTran", name: "Old Town", lon: -78.16, lat: 39.18, bus: true, bike: "unclear" };
  const props = stopFeatures([high, low, barredBus, unclearBus], []).data.features.map((f) => f.properties);
  const [highP, lowP, barredP, unclearP] = props;
  assert.equal(await evaluated(RAIL_STOPS, "paint", "icon-opacity", highP), 1);
  assert.equal(await evaluated(RAIL_STOPS, "paint", "icon-opacity", lowP), FADED_ICON);
  assert.equal(await evaluated(STOP_NAMES, "paint", "text-opacity", highP), 1);
  assert.equal(await evaluated(STOP_NAMES, "paint", "text-opacity", lowP), FADED_NAME);
  assert.equal(await evaluated(BUS_STOPS, "paint", "icon-opacity", barredP), FADED_ICON);
  // A rule the agency does not state is taken as a bike on the rack: drawn as one.
  assert.equal(await evaluated(BUS_STOPS, "paint", "icon-opacity", unclearP), 1);
  // Where two names crowd, the boardable one is placed first.
  assert.ok(Number(await evaluated(STOP_NAMES, "layout", "symbol-sort-key", highP)) < Number(await evaluated(STOP_NAMES, "layout", "symbol-sort-key", lowP)));
  // The faded name, over white, still 4.5:1 or more (the names' dark grey at that opacity).
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(STATION_NAME.color.slice(i, i + 2), 16)).map((c) => FADED_NAME * c + (1 - FADED_NAME) * 255);
  const lin = (c: number) => ((c /= 255) <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  assert.ok(1.05 / (lum + 0.05) >= 4.5);
});

test("a bus stop is a bus on a tile, not a ring a junction's dot could be taken for", async () => {
  // The owner, 2026-12-21: "Can you add a bus icon at the bus stops instead of a circle, so it's not confused with
  // intersections".
  const layer = stopLayers(false).find((l) => l.id === BUS_STOPS)!;
  assert.equal(layer.type, "symbol");
  const barred: MapStop = { system: "Washington County Transit", name: "Public Square", lon: -77.72, lat: 39.64, bus: true, bike: "no" };
  const props = stopFeatures([barred], []).data.features[0].properties;
  assert.equal(await evaluated(BUS_STOPS, "layout", "icon-image", props), BUS_ICON);
  const { width, data } = busIcon(2, false);
  const at = (x: number, y: number) => Array.from(data.slice((y * width + x) * 4, (y * width + x) * 4 + 4));
  const c = width / 2;
  // A filled tile to its edges (a ring is hollow and round), dark, with the white bus on it and its windshield cut out.
  assert.deepEqual(at(1, c).slice(0, 3), [0x1f, 0x29, 0x37]);
  assert.deepEqual(at(c, Math.round((width * 9) / 16)), [255, 255, 255, 255]);
  assert.deepEqual(at(c, Math.round(width * 0.38)).slice(0, 3), [0x1f, 0x29, 0x37]);
  assert.equal(at(0, 0)[3], 0, "rounded corners");
});

/** Whether a layer's filter keeps a stop at `zoom`, as MapLibre works it out. */
async function kept(layerId: string, properties: Record<string, unknown>, zoom: number) {
  const spec = await import("@maplibre/maplibre-gl-style-spec");
  const layer = stopLayers(false).find((l) => l.id === layerId)! as { filter: unknown; minzoom: number };
  const filter = spec.featureFilter(layer.filter as never, `${layerId}.filter`);
  return zoom >= layer.minzoom && filter.filter({ zoom } as never, { type: 1, properties } as never);
}

test("a commuter bus stop is its own colour and shows, with its name, only fully zoomed in", async () => {
  // The owner, 2026-12-23: "Commuter busses and metro busses should have different colors. Only show the commuter bus
  // at full zoom, as they are way less frequent."
  const local: MapStop = { system: "Metrobus", name: "Stanton Park", lon: -76.9993, lat: 38.8935, bus: true };
  const commuter: MapStop = { system: "Commuter Bus", name: "Park and Ride", lon: -76.8, lat: 39.0, bus: true, commuter: true, bike: "no" };
  const [localP, commuterP] = stopFeatures([local, commuter], []).data.features.map((f) => f.properties);
  // The plain bus from street zoom; the commuter one only at the map's closest zoom, faded as any stop a bike may not board.
  assert.equal(await kept(BUS_STOPS, localP, 15.9), false);
  assert.equal(await kept(BUS_STOPS, localP, 16), true);
  // No smaller at 16 than it was there before.
  assert.ok(Number(await evaluated(BUS_STOPS, "layout", "icon-size", localP, 16)) > 0.93);
  assert.equal(await kept(BUS_STOPS, commuterP, MAP_MAX_ZOOM), false);
  assert.equal(await kept(COMMUTER_STOPS, commuterP, MAP_MAX_ZOOM - 0.5), false);
  assert.equal(await kept(COMMUTER_STOPS, commuterP, MAP_MAX_ZOOM), true);
  assert.equal(await kept(COMMUTER_STOPS, localP, MAP_MAX_ZOOM), false);
  assert.equal(await evaluated(COMMUTER_STOPS, "layout", "icon-image", commuterP, MAP_MAX_ZOOM), COMMUTER_BUS_ICON);
  assert.equal(await evaluated(COMMUTER_STOPS, "paint", "icon-opacity", commuterP, MAP_MAX_ZOOM), FADED_ICON);
  // Its name, too: none at 17 where the plain stop's shows, then at the closest zoom.
  assert.equal(String(await evaluated(STOP_NAMES, "layout", "text-field", localP, 17)), "Stanton Park");
  assert.equal(String(await evaluated(STOP_NAMES, "layout", "text-field", commuterP, 17)), "");
  assert.equal(String(await evaluated(STOP_NAMES, "layout", "text-field", commuterP, MAP_MAX_ZOOM)), "Park and Ride");
  // A rail station is never one.
  const [railP] = stopFeatures([{ ...STATION_SQUARE, commuter: true }], []).data.features.map((f) => f.properties);
  assert.equal(railP.commuter, false);
});

/** Philadelphia: 15th Street, one point for the L, the Broad Street line and the trolleys; and a trolley's own stop. */
const FIFTEENTH = { name: "15th St/City Hall Station", lon: -75.1652, lat: 39.9525, bus: false };
const TROLLEY: MapStop = { ...FIFTEENTH, system: "SEPTA Trolley", bike: "no", colors: ["#5A960A"], street: true };
const L: MapStop = { ...FIFTEENTH, system: "SEPTA L", colors: ["#0097D6"], rule: "No bikes weekdays 6-9 am or 3-6 pm." };
const B: MapStop = { ...FIFTEENTH, system: "SEPTA B", colors: ["#F26100"] };

test("a trolley's own stops show only closer in than stations, their names closer still", async () => {
  // The owner, 2026-12-27: "Reduce the zoom that the trolley stops are shown at in Philly".
  const [own, station] = stopFeatures([{ ...TROLLEY, name: "Walnut St" }, { ...L, lon: -75.2 }], []).data.features.map((f) => f.properties).sort((a, b) => Number(b.street) - Number(a.street));
  assert.equal(await kept(RAIL_STOPS, station, RAIL_MIN_ZOOM), true);
  assert.equal(await kept(RAIL_STOPS, own, MAP_MAX_ZOOM), false);
  assert.equal(await kept(STREET_STOPS, station, MAP_MAX_ZOOM), false);
  assert.equal(await kept(STREET_STOPS, own, STREET_MIN_ZOOM - 0.1), false);
  assert.equal(await kept(STREET_STOPS, own, STREET_MIN_ZOOM), true);
  const name = async (p: Record<string, unknown>, zoom: number) => String(await evaluated(STOP_NAMES, "layout", "text-field", p, zoom));
  assert.equal(await name(own, STREET_NAME_MIN_ZOOM - 0.1), "");
  assert.equal(await name(own, STREET_NAME_MIN_ZOOM), "Walnut St");
  assert.equal(await name(station, 13), "15th St/City Hall");
});

test("a station several systems share is one mark with every line's colours, a station for any of them", () => {
  // The owner, 2026-12-27: "several stations for the SEPTA L show only the trolley". In any order; at one point or a street's width apart.
  const near = { ...TROLLEY, name: "Market St & 15th St", lat: TROLLEY.lat + 0.0001 };
  for (const stops of [[L, B, TROLLEY], [near, L, B]]) {
    const { stations, data } = stopFeatures(stops, []);
    assert.equal(data.features.length, 1);
    const { id, icon, faded, street, name } = data.features[0].properties;
    assert.deepEqual([icon, faded, street, name], [`${STOP_ICON}:#0097d6,#f26100,#5a960a`, false, false, "15th St/City Hall Station"]);
    assert.equal(stations.size, 1);
    assert.equal(stations.get(id)?.system, "SEPTA L, SEPTA B, SEPTA Trolley · No bikes");
    assert.deepEqual(stations.get(id)?.shared, [
      { system: "SEPTA L · No bikes weekdays 6-9 am or 3-6 pm", colors: ["#0097d6"] },
      { system: "SEPTA B", colors: ["#f26100"] },
      { system: "SEPTA Trolley · No bikes", colors: ["#5a960a"] },
    ]);
  }
  // One system's stops side by side stay two, whatever their bike words, and a station a block off is its own.
  assert.equal(stopFeatures([TROLLEY, near], []).data.features.length, 2);
  assert.equal(stopFeatures([TROLLEY, { ...near, bike: "yes" }], []).data.features.length, 2);
  assert.equal(stopFeatures([L, { ...B, lat: B.lat + 0.001 }], []).data.features.length, 2);
});

test("a trolley's own stop is a trolley on its lines' colours, a station it shares the diamond", async () => {
  // The owner, 2026-12-27: "Give the trolley a different icon."
  const icon = (...stops: MapStop[]) => stopFeatures(stops, []).data.features[0].properties.icon;
  assert.equal(icon(TROLLEY), `${TROLLEY_ICON}:#5a960a`);
  assert.equal(await evaluated(STREET_STOPS, "paint", "icon-opacity", stopFeatures([TROLLEY], []).data.features[0].properties), FADED_TROLLEY);
  assert.equal(icon(TROLLEY, { ...TROLLEY, system: "Streetcar", colors: ["#ffd700"] }), `${TROLLEY_ICON}:#5a960a,#ffd700`);
  assert.equal(icon(TROLLEY, L), `${STOP_ICON}:#0097d6,#5a960a`);
  for (const dark of [false, true]) {
    const at = (colours: string[], x: number, y: number) => {
      const { width, data } = trolleyIcon(2, dark, colours);
      const i = (Math.floor((y * width) / 16) * width + Math.floor((x * width) / 16)) * 4;
      return `#${[...data.slice(i, i + 3)].map((n) => n.toString(16).padStart(2, "0")).join("")}`;
    };
    // The tile, a colour each side; the trolley's front, white or near black by the tile.
    assert.deepEqual([at(["#5a960a", "#ffd700"], 2.5, 8), at(["#5a960a", "#ffd700"], 13.5, 8)], ["#5a960a", "#ffd700"]);
    assert.deepEqual([at(["#ffd700"], 5, 9.5), at(["#dc2e6b"], 5, 9.5)], [OUTLINE, "#ffffff"]);
  }
});

test("the map is given each trolley's own picture, and again for a dark map", async () => {
  const images = new Map<string, Uint8Array>();
  const map = {
    getSource: () => undefined, addSource() {}, addLayer() {}, getLayer: () => undefined, hasImage: (id: string) => images.has(id),
    addImage: (id: string, image: { data: Uint8Array }) => void images.set(id, image.data), updateImage: (id: string, image: { data: Uint8Array }) => void images.set(id, image.data),
    setLayoutProperty() {}, setPaintProperty() {}, getZoom: () => 14,
    getBounds: () => ({ getWest: () => -75.2, getSouth: () => 39.9, getEast: () => -75.1, getNorth: () => 40 }), on() {},
  };
  attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl: async () => new Response(JSON.stringify({ stops: [TROLLEY] })) });
  const id = `${TROLLEY_ICON}:#5a960a`;
  for (let i = 0; i < 100 && !images.has(id); i += 1) await new Promise((resolve) => setTimeout(resolve, 5));
  assert.deepEqual(images.get(id), trolleyIcon(1, false, TROLLEY.colors).data);
  setStopsFlavour(map, 1, true);
  assert.deepEqual(images.get(id), trolleyIcon(1, true, TROLLEY.colors).data);
});

test("the commuter bus tile is violet, told from the plain tile, and its bus readable on it on either map", () => {
  const lum = (hex: string) => {
    const lin = (c: number) => ((c /= 255) <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
    const [r, g, b] = [1, 3, 5].map((i) => lin(parseInt(hex.slice(i, i + 2), 16)));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a: string, b: string) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  const hex = (px: number[]) => `#${px.slice(0, 3).map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  for (const [dark, tileColour, busColour] of [[false, COMMUTER_TILE, "#ffffff"], [true, COMMUTER_TILE_DARK_MAP, OUTLINE]] as const) {
    const { width, data } = busIcon(2, dark, true);
    const at = (x: number, y: number) => Array.from(data.slice((y * width + x) * 4, (y * width + x) * 4 + 4));
    const c = width / 2;
    assert.equal(hex(at(1, c)), tileColour);
    assert.equal(hex(at(c, Math.round((width * 9) / 16))), busColour);
    assert.ok(ratio(tileColour, busColour) >= 4.5, `${tileColour} on ${busColour}`);
    // Not the plain stop's tile.
    assert.notDeepEqual(at(1, c), Array.from(busIcon(2, dark).data.slice(((c * width) + 1) * 4, ((c * width) + 1) * 4 + 4)));
  }
});

test("our server out of reach: the stops kept with the fallback map are drawn, and its own once it answers", async (t) => {
  const items = new Map([["routemaker.regionPacks", JSON.stringify([{ id: "made", name: "Made up", buildId: "b", bytes: 1, sha256: "s", levelFactor: [1], key: "made", squares: { "-321_161": [1, "x"] } }])]]);
  const had = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: (k: string) => items.get(k) ?? null, setItem: () => {}, removeItem: () => {} } });
  const places = { systems: [], docks: [], stop_systems: ["PRT Light Rail"], stops: [[0, "Station Square", -80.0046, 40.4339, "rail", "yes"], [0, "Fifth Ave", -80.0046, 40.434, "bus", "yes"]] } as SquarePlaces;
  setPlacesStoreForTest({ get: async () => places, put: async () => {}, delete: async () => {}, keys: async () => [] });
  t.after(() => {
    setPlacesStoreForTest(null);
    if (had) Object.defineProperty(globalThis, "localStorage", had);
    else delete (globalThis as { localStorage?: unknown }).localStorage;
  });
  let up = false;
  const { map, sources } = standIn(13, [-80.1, 40.4, -79.9, 40.5]);
  const fetchImpl = async () => {
    if (!up) throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify({ stops: [{ ...STATION_SQUARE, name: "Smithfield" }] }));
  };
  const stops = attachTransitStops(map, { rail: () => ({ metro: true, marc: true }), stations: [], pixelRatio: 1, fetchImpl });
  const names = () => (sources.get(STOPS_SOURCE)?.data as { features: Array<{ properties: { name: string } }> }).features.map((f) => f.properties.name);
  for (let i = 0; i < 50 && !names().length; i++) await new Promise((resolve) => setTimeout(resolve, 10));
  assert.deepEqual(names(), ["Station Square"], "no bus stop from this far out");
  up = true;
  t.mock.timers.enable({ apis: ["Date"], now: Date.now() + 3_600_000 });
  stops.sync();
  await settle();
  await settle();
  assert.deepEqual(names(), ["Smithfield"]);
});
