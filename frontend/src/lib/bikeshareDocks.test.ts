/** Bikeshare docks and free e-bikes on the map (v0.7.0): asking, reading, words, choices, drawing, Layers. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { contrastRatio } from "../stressStyle.js";
import { setCatalogForTest, setLanguageForTest } from "./i18n.ts";
import {
  BIKE_ICON,
  BOLT_ICON,
  BUBBLE_EDGE,
  BUBBLE_ICON,
  CLOSED_COLOUR,
  DOCKS_ALL_OFF,
  DOCKS_UNAVAILABLE,
  DOCK_CLUSTER_COUNT,
  DOCKS_MIN_ZOOM,
  DOCKS_ZOOM_IN,
  SYSTEM_LABELS,
  labelRoom,
  parseSystems,
  systemCounts,
  systemsGeoJson,
  systemsPath,
  DOCK_CLUSTERS,
  DOCK_LABELS,
  DOCK_LABELS_ZOOM,
  DOCK_POINTS,
  FREE_POINTS,
  KNOWN_OPERATORS,
  MAX_SPAN_LAT,
  MAX_SPAN_LON,
  OPERATORS_PREF_KEY,
  OTHER_RIDES_PREF_KEY,
  SIGN_COLOURS,
  SPACE_ICON,
  closedLabel,
  dockCard,
  dockColour,
  dockCounts,
  dockKey,
  docksBox,
  docksGeoJson,
  docksImages,
  docksLayers,
  docksPath,
  docksSource,
  docksStatus,
  freeBikeCard,
  freeGeoJson,
  mergeOperators,
  operatorsToAsk,
  parseDocks,
  readOperatorChoices,
  saveOperatorChoices,
  type DocksAnswer,
} from "./bikeshareDocks.ts";

const answer = {
  availability: "live",
  as_of: 1_760_000_000,
  docks: [
    { id: "s1", name: "Union Station", lon: -77.006, lat: 38.897, classic: 5, ebikes: 2, docks: 3, closed: false },
    { id: "s2", name: "  ", lon: -77.01, lat: 38.9, classic: 0, ebikes: 0, docks: 1, closed: false },
    { id: "s3", name: "Closed one", lon: -77.02, lat: 38.9, classic: null, ebikes: null, docks: null, closed: true },
    { id: "s4", name: "Unknown", lon: -77.03, lat: 38.9, classic: null, ebikes: null, docks: null, closed: false },
    { name: "no id", lon: 0, lat: 0 },
  ],
  free_bikes: [{ operator: "cabi", lon: -77.0, lat: 38.9 }, { operator: 7 }],
  operators: [...KNOWN_OPERATORS, { id: "bad", name: "Bad", colour: "red" }],
  credit: ["Capital Bikeshare"],
};

/** Every service, in the server's order. */
const IDS = ["cabi", "pogoh", "rva", "indego", "danville", "chestertown", "susquecycle", "hershey", "lancaster", "wyoways", "meadville", "citibike", "wolfride", "mover", "bluebikes", "newhaven", "valleybike", "minuteman", "port", "portland", "cdphp", "ithaca", "reddy"];

test("the view asked for is the map's, cut to the server's largest around its middle", () => {
  assert.deepEqual(docksBox({ west: -77.1, south: 38.85, east: -77.0, north: 38.95 }), { west: -77.1, south: 38.85, east: -77.0, north: 38.95 });
  const big = docksBox({ west: -78, south: 38, east: -76, north: 40 });
  assert.ok(big.east - big.west <= MAX_SPAN_LON + 1e-9 && big.north - big.south <= MAX_SPAN_LAT + 1e-9);
  assert.equal((big.west + big.east) / 2, -77);
  const view = { west: -77.1, south: 38.85, east: -77.0, north: 38.95 };
  assert.equal(docksPath(view, 13, ["cabi"]), "/api/bikeshare/docks?bbox=-77.1%2C38.85%2C-77%2C38.95&operators=cabi");
  assert.equal(docksPath(view, 13, ["cabi", "other"]), "/api/bikeshare/docks?bbox=-77.1%2C38.85%2C-77%2C38.95&operators=cabi%2Cother");
  assert.equal(docksPath(view, 11.9, ["cabi"]), null, "zoomed out: no docks are asked for");
  assert.equal(docksPath(view, 14, []), null, "every service off: nothing is asked");
});

test("the answer is checked: bad rows are dropped, names filled, counts kept null when unknown", () => {
  const parsed = parseDocks(answer)!;
  assert.deepEqual(
    parsed.docks.map((d) => d.id),
    ["s1", "s2", "s3", "s4"],
  );
  assert.equal(parsed.docks[1].name, "Bikeshare dock");
  assert.equal(parsed.docks[3].classic, null);
  assert.equal(parsed.free_bikes.length, 1);
  assert.deepEqual(
    parsed.operators.map((o) => o.id),
    IDS,
  );
  // A dock with no operator is Capital Bikeshare's (a server from before v0.45.0); one with an operator keeps it.
  assert.equal(parsed.docks[0].operator, "cabi");
  assert.equal(parseDocks({ ...answer, docks: [{ ...answer.docks[0], operator: "pogoh" }] })!.docks[0].operator, "pogoh");
  assert.equal(parseDocks({ docks: [] }), null);
});

test("words: the counts with 0 said as 0, closed and unknown, the feed's time and the credit", () => {
  const parsed = parseDocks(answer)!;
  assert.deepEqual(dockCounts(parsed.docks[0]), ["5 classic", "2 e-bikes", "3 open docks"]);
  assert.deepEqual(dockCounts(parsed.docks[1]), ["0 classic", "0 e-bikes", "1 open dock"]);
  assert.deepEqual(dockCounts(parsed.docks[2]), ["Closed"]);
  assert.deepEqual(dockCounts(parsed.docks[3]), ["Bike and dock counts unknown"]);
  // A feed that counts its bikes and not their kinds (Reddy's).
  const unsorted = parseDocks({ ...answer, docks: [{ ...answer.docks[0], classic: null, ebikes: null, bikes: 7 }] })!;
  assert.deepEqual(dockCounts(unsorted.docks[0]), ["7 bikes", "3 open docks"]);
  const card = dockCard(parsed.docks[0], parsed);
  assert.equal(card[0], "Union Station");
  assert.deepEqual(card.slice(1, 4), ["5 classic", "2 e-bikes", "3 open docks"]);
  assert.match(card[4], /^As of \d{1,2}:\d{2} (am|pm)\.$/);
  assert.equal(card[5], "Source: Capital Bikeshare open data.");
  assert.match(dockCard(parsed.docks[0], { ...parsed, availability: "stale" })[4], /^Counts may be out of date: as of /);
  assert.equal(freeBikeCard(parsed.free_bikes[0], parsed.operators, parsed)[0], "Capital Bikeshare e-bike");
});

test("a dock with no counts whose place is from OpenStreetMap: its card still names its service", () => {
  const dock = { operator: "rva", id: "osm-node-1", name: "E Grace St & N 6th St", lon: -77.437, lat: 37.541, classic: null, ebikes: null, docks: null, closed: false };
  assert.deepEqual(dockCard(dock, { availability: "unknown", as_of: null, credit: ["OpenStreetMap"] }), ["E Grace St & N 6th St", "RVA Bike Share", "Bike and dock counts unknown", "Source: OpenStreetMap open data."]);
});

test("with no service named, the server answers for the one that serves the view", () => {
  assert.equal(docksPath({ west: -77.45, south: 37.53, east: -77.43, north: 37.55 }, 15), "/api/bikeshare/docks?bbox=-77.45%2C37.53%2C-77.43%2C37.55");
});

test("the section's status line", () => {
  const parsed = parseDocks(answer)!;
  assert.equal(docksStatus(parsed, true, 14, false), DOCKS_ALL_OFF);
  assert.equal(docksStatus(null, false, 10, true), DOCKS_ZOOM_IN);
  assert.equal(docksStatus(null, true, 14, true), DOCKS_UNAVAILABLE);
  assert.equal(docksStatus({ ...parsed, availability: "unavailable" } as DocksAnswer, true, 14, true), DOCKS_UNAVAILABLE);
  assert.equal(docksStatus(parsed, true, 14, true), "");
});

/** Every service on, or off: one switch shows them all. */
const every = (on: boolean) => Object.fromEntries(KNOWN_OPERATORS.map((o) => [o.id, on]));

test("choices: every service on by default, kept on the device; only licensed ones are asked for", () => {
  // Lime and Veo were left out (the owner, 2026-10-15): neither has usable terms. POGOH is CC BY 4.0 (2026-12-19).
  assert.deepEqual(
    KNOWN_OPERATORS.map((o) => o.id),
    IDS,
  );
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store), every(true));
  saveOperatorChoices(every(false), store);
  assert.deepEqual(JSON.parse(kept.get(OPERATORS_PREF_KEY)!), every(false));
  assert.deepEqual(operatorsToAsk(readOperatorChoices(KNOWN_OPERATORS, store), KNOWN_OPERATORS), []);
  // Switched off before POGOH came (v0.45.0): POGOH, with the same defaults, stays off with it, and on with it.
  kept.set(OPERATORS_PREF_KEY, JSON.stringify({ cabi: false }));
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store), every(false));
  kept.set(OPERATORS_PREF_KEY, JSON.stringify({ cabi: true }));
  assert.deepEqual(operatorsToAsk(readOperatorChoices(KNOWN_OPERATORS, store), KNOWN_OPERATORS), IDS);
  // With defaults of its own (off), a service added since keeps them, whatever the others' kept choice.
  const ownSwitch = KNOWN_OPERATORS.map((o) => (o.id === "pogoh" ? { ...o, on_by_default: false } : o));
  assert.deepEqual(readOperatorChoices(ownSwitch, store), { ...every(true), pogoh: false });
  // A device that kept Lime or Veo switched on from before: the old choices are ignored.
  kept.set(OPERATORS_PREF_KEY, JSON.stringify({ cabi: true, lime: true, veo: true }));
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store), every(true));
  // A service the server says is not licensed is never asked for, even switched on.
  const other = { id: "other", name: "Other", initial: "O", colour: "#000000", licensed: false, on_by_default: false, docked: false };
  const told = mergeOperators(KNOWN_OPERATORS, [other]);
  assert.deepEqual(operatorsToAsk({ cabi: true, other: true }, told), ["cabi"]);
  assert.deepEqual(operatorsToAsk({ cabi: true, other: true }, mergeOperators(KNOWN_OPERATORS, [{ ...other, licensed: true }])), ["cabi", "other"]);
  kept.set(OPERATORS_PREF_KEY, "garbage");
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store), every(true));
  const throwing = {
    getItem: () => {
      throw new Error("blocked");
    },
    setItem: () => {
      throw new Error("blocked");
    },
  };
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, throwing), every(true));
  assert.doesNotThrow(() => saveOperatorChoices({ cabi: true }, throwing));
});

test("choices: off by default outside the bikeshare ride types, that choice kept apart (the owner, 2026-10-17)", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store, false), every(false));
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store, true), every(true));
  // A choice kept from before this change was made in the bikeshare ride types, and stays theirs.
  kept.set(OPERATORS_PREF_KEY, JSON.stringify({ cabi: true }));
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store, false), every(false));
  // Switched on outside them: kept for the other ride types only.
  saveOperatorChoices(every(true), store, false);
  assert.deepEqual(JSON.parse(kept.get(OTHER_RIDES_PREF_KEY)!), every(true));
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store, false), every(true));
  saveOperatorChoices(every(false), store, true);
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store, false), every(true));
  assert.deepEqual(readOperatorChoices(KNOWN_OPERATORS, store, true), every(false));
});

test("the operators: on by default and licensed; drawn as the server's docks answer names them", () => {
  // The same names, initials and colours as tests/test_micromobility.py's test_the_endpoint_answers_the_view
  // holds GET /api/bikeshare/docks to.
  assert.deepEqual(
    Object.fromEntries(KNOWN_OPERATORS.map((o) => [o.id, [o.name, o.initial, o.colour, o.licensed, o.on_by_default]])),
    { cabi: ["Capital Bikeshare", "C", "#c8102e", true, true], pogoh: ["POGOH", "P", "#00416b", true, true], rva: ["RVA Bike Share", "R", "#5b21b6", true, true], indego: ["Indego", "I", "#0b6b3a", true, true],
      danville: ["Danville Rides", "D", "#1d4ed8", true, true], chestertown: ["Chestertown Bike Share", "T", "#9d174d", true, true], susquecycle: ["SusqueCycle", "S", "#0f766e", true, true], hershey: ["Hershey Bike Share", "H", "#78350f", true, true],
      lancaster: ["Bike It Lancaster", "L", "#9a3412", true, true], wyoways: ["WYOways", "W", "#3730a3", true, true], meadville: ["Meadville Bikeshare", "M", "#3f6212", true, true],
      citibike: ["Citi Bike", "C", "#003b70", true, true],
      wolfride: ["Wolf Ride", "W", "#990000", true, true],
      mover: ["Project MOVER", "M", "#0e7490", true, true],
      bluebikes: ["Bluebikes", "B", "#1d5fa8", true, true],
      newhaven: ["Ride New Haven", "N", "#4338ca", true, true],
      valleybike: ["ValleyBike", "V", "#166534", true, true],
      minuteman: ["Minuteman Bike Share", "M", "#7c2d12", true, true],
      port: ["Port Bikeshare", "P", "#155e75", true, true],
      portland: ["Portland Bikeshare", "P", "#1e40af", true, true],
      cdphp: ["CDPHP Cycle!", "C", "#b45309", true, true],
      ithaca: ["Ithaca Bikeshare", "I", "#6b21a8", true, true],
      reddy: ["Reddy Bikeshare", "R", "#b91c1c", true, true], },
  );
  // A live map to open, where we may not show the counts it has (Stephen, 2026-12-27).
  assert.deepEqual(KNOWN_OPERATORS.filter((o) => o.live_map).map((o) => [o.id, o.live_map]), [["rva", "https://rvabikes.com/map"]]);
  // The server's word wins over the list known here, and a service it adds is kept after them.
  const told = [
    { ...KNOWN_OPERATORS[1], colour: "#123456", initial: "G", on_by_default: false },
    { id: "new", name: "New", initial: "N", colour: "#000000", licensed: true, on_by_default: false, docked: true },
  ];
  const merged = mergeOperators(KNOWN_OPERATORS, told);
  assert.deepEqual(
    merged.map((o) => [o.id, o.initial, o.colour, o.on_by_default]),
    [
      ["cabi", "C", "#c8102e", true],
      ["pogoh", "G", "#123456", false],
      ["rva", "R", "#5b21b6", true],
      ["indego", "I", "#0b6b3a", true],
      ...KNOWN_OPERATORS.slice(4).map((o) => [o.id, o.initial, o.colour, true]),
      ["new", "N", "#000000", false],
    ],
  );
  assert.deepEqual(mergeOperators(KNOWN_OPERATORS, []), [...KNOWN_OPERATORS]);
});

test("POGOH's docks are drawn in its own navy, a white mark readable on it, and its count bubbles keep it", () => {
  const pogoh = KNOWN_OPERATORS.find((o) => o.id === "pogoh")!;
  assert.equal(pogoh.initial, "P");
  assert.ok(contrastRatio(pogoh.colour, "#ffffff") >= 4.5);
  const parsed = parseDocks({
    availability: "live",
    as_of: 1,
    docks: [
      { operator: "pogoh", id: "2", name: "Eliza Furnace Trail", lon: -79.95, lat: 40.43, classic: 7, ebikes: 3, docks: 4, closed: false },
      { id: "2", name: "Union Station", lon: -77, lat: 38.9, classic: 1, ebikes: 0, docks: 1, closed: false },
    ],
    free_bikes: [],
    operators: KNOWN_OPERATORS,
    credit: ["POGOH"],
  })!;
  const geo = docksGeoJson(parsed.docks, KNOWN_OPERATORS) as { features: Array<{ properties: { id: string; o: number } }> };
  // The same station id at two operators: two features, keyed by operator and id.
  assert.deepEqual(
    geo.features.map((f) => [f.properties.id, f.properties.o]),
    [
      ["pogoh:2", 1],
      ["cabi:2", 0],
    ],
  );
  assert.deepEqual(parsed.docks.map(dockKey), ["pogoh:2", "cabi:2"]);
  assert.deepEqual(dockColour(KNOWN_OPERATORS), ["match", ["get", "o"], 1, pogoh.colour, 2, "#5b21b6", 3, "#0b6b3a", ...KNOWN_OPERATORS.slice(4).flatMap((o, i) => [i + 4, o.colour]), "#c8102e"]);
  for (const o of KNOWN_OPERATORS) assert.ok(contrastRatio(o.colour, "#ffffff") >= 4.5, o.name);
  const layers = docksLayers(KNOWN_OPERATORS);
  const paint = (id: string) => layers.find((l) => l.id === id)!.paint as Record<string, unknown>;
  assert.deepEqual(paint(DOCK_CLUSTERS)["circle-color"], dockColour(KNOWN_OPERATORS));
  assert.deepEqual(paint(DOCK_POINTS)["circle-color"], ["case", ["get", "closed"], CLOSED_COLOUR, dockColour(KNOWN_OPERATORS)]);
  assert.deepEqual((docksSource({}) as { clusterProperties: unknown }).clusterProperties, { o: ["max", ["get", "o"]] });
});

test("free e-bike colours and the label signs keep a white mark readable (WCAG 3:1 for graphics, 4.5:1 here)", () => {
  for (const o of KNOWN_OPERATORS) assert.ok(contrastRatio(o.colour, "#ffffff") >= 4.5, `${o.id} ${o.colour}`);
  for (const [k, v] of Object.entries(SIGN_COLOURS)) assert.ok(contrastRatio(v, "#ffffff") >= 4.5, `${k} ${v}`);
  // Each operator's colour differs from the others'. Initials differ where two can share a view (tests/test_micromobility.py).
  assert.equal(new Set(KNOWN_OPERATORS.map((o) => o.colour)).size, KNOWN_OPERATORS.length);
});

test("the map: docks grouped below zoom 14, labelled with the three signs from 14, free e-bikes from 14 only", () => {
  const source = docksSource({}) as { cluster: boolean; clusterMaxZoom: number };
  assert.equal(source.cluster, true);
  assert.equal(source.clusterMaxZoom, DOCK_LABELS_ZOOM - 1);
  const layers = docksLayers();
  const labels = layers.find((l) => l.id === DOCK_LABELS)!;
  assert.equal(labels.minzoom, DOCK_LABELS_ZOOM);
  const field = JSON.stringify((labels.layout as Record<string, unknown>)["text-field"]);
  for (const icon of [BIKE_ICON, BOLT_ICON, SPACE_ICON]) assert.ok(field.includes(`["image","${icon}"]`), icon);
  assert.ok(field.includes('"Dock closed"'));
  assert.equal((labels.layout as Record<string, unknown>)["text-allow-overlap"], false, "colliding labels are thinned");
  assert.equal(layers.find((l) => l.id === FREE_POINTS)!.minzoom, DOCK_LABELS_ZOOM);
  const geo = docksGeoJson(parseDocks(answer)!.docks) as { features: Array<{ properties: Record<string, unknown> }> };
  assert.deepEqual(geo.features[1].properties, { id: "cabi:s2", o: 0, c: "0", e: "0", d: "1", closed: false, uncounted: false }, "0 is shown as 0");
  assert.equal(geo.features[3].properties.c, "?");
  // A system we have no counts of: its dots alone, no label of question marks; one count missing keeps its "?".
  const none = { id: "x", name: "X", lon: 0, lat: 0, classic: null, ebikes: null, docks: null, closed: false };
  const of = (over: object) => (docksGeoJson([{ ...none, ...over }] as never) as { features: Array<{ properties: Record<string, unknown> }> }).features[0].properties.uncounted;
  assert.deepEqual([of({}), of({ docks: 3 }), of({ closed: true })], [true, false, false]);
  assert.deepEqual(labels.filter, ["all", ["!", ["has", "point_count"]], ["!", ["get", "uncounted"]]]);
  const free = freeGeoJson([{ operator: "cabi", lon: 1, lat: 2 }], KNOWN_OPERATORS) as { features: Array<{ properties: Record<string, unknown> }> };
  assert.deepEqual(free.features[0].properties, { id: "0", op: "cabi", initial: "C" });
});

test("the signs are drawn: a white glyph on each colour", () => {
  const images = docksImages(KNOWN_OPERATORS, 2);
  assert.deepEqual(
    images.map(([id]) => id),
    [BIKE_ICON, BOLT_ICON, SPACE_ICON, BUBBLE_ICON, ...IDS.map((id) => `free-bike-${id}`)],
  );
  for (const [id, raster] of images) {
    let white = 0;
    let other = 0;
    for (let i = 0; i < raster.data.length; i += 4) {
      if (raster.data[i + 3] < 255) continue;
      if (raster.data[i] === 255 && raster.data[i + 1] === 255 && raster.data[i + 2] === 255) white += 1;
      else other += 1;
    }
    assert.ok(white > 10 && other > 10, `${id}: ${white} white, ${other} coloured`);
  }
});

test("each dock sits on a white bubble that holds the dot, under the dot, and is thinned with its label", () => {
  const layers = docksLayers();
  const ids = layers.map((l) => l.id);
  assert.ok(ids.indexOf(DOCK_LABELS) < ids.indexOf(DOCK_POINTS), "the dot is drawn on top of its bubble");
  const layout = layers.find((l) => l.id === DOCK_LABELS)!.layout as Record<string, unknown>;
  assert.equal(layout["icon-image"], BUBBLE_ICON);
  assert.equal(layout["icon-text-fit"], "both");
  const [, , , left] = layout["icon-text-fit-padding"] as number[];
  // The label starts 0.9em (12 px text) right of the dock; the bubble must reach past the dot's 7 px radius and 3 px ring.
  assert.ok(left >= 0.9 * 12 + 7 + 3, `left padding ${left}`);
  assert.notEqual(layout["text-optional"], true, "never a bubble without its counts");
  assert.equal(layout["icon-allow-overlap"], false);
  for (const id of [DOCK_POINTS, DOCK_CLUSTERS]) {
    const paint = layers.find((l) => l.id === id)!.paint as Record<string, unknown>;
    assert.equal(paint["circle-stroke-color"], "#ffffff");
    assert.ok((paint["circle-stroke-width"] as number) >= 3, `${id} has a thick white ring`);
  }
  // The grey edge reads against white roads and pale ground (3:1 for graphics); the counts are dark on white.
  assert.ok(contrastRatio(BUBBLE_EDGE, "#ffffff") >= 3);
  assert.ok(contrastRatio("#111827", "#ffffff") >= 4.5);
  const bubble = docksImages(KNOWN_OPERATORS, 2).find(([id]) => id === BUBBLE_ICON)![1] as { width: number; stretchX: Array<[number, number]> };
  const [[from, to]] = bubble.stretchX;
  assert.ok(from > 0 && to < bubble.width && from < to, "the corners are kept, the middle stretches");
});

test("App: shown whenever a licensed service is switched on, its default following the ride type", () => {
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /const bikeshareRide = usesBikeshare\(preset\) \|\| preset === "bikeshare-transit";/);
  assert.match(app, /const docksChoices = bikeshareRide \? docksChoicesByRide\.bikeshare : docksChoicesByRide\.other;/);
  assert.match(app, /saveOperatorChoices\(next, undefined, bikeshareRide\)/);
  assert.match(app, /operatorsToAsk\(docksChoices, docksOperators\)/);
  assert.match(app, /const docksActive = docksAsk\.length > 0;/);
  assert.match(app, /<BikeshareDocksOverlay\s+active=\{docksActive\}/);
  const sheets = readFileSync(new URL("../app/Sheets.tsx", import.meta.url), "utf8");
  assert.match(sheets, /<BikeshareSection \{\.\.\.bikeshare\} \/>/);
});

test("a closed dock's word on the map is in the page's language where the map's font has its letters", () => {
  const field = () => JSON.stringify((docksLayers().find((l) => l.id === DOCK_LABELS)!.layout as Record<string, unknown>)["text-field"]);
  try {
    setCatalogForTest("es", { "Dock closed": "Estación cerrada" });
    setLanguageForTest("es");
    assert.equal(closedLabel(), "Estación cerrada");
    assert.ok(field().includes('"Estación cerrada"'));
    setCatalogForTest("vi", { "Dock closed": "Trạm đã đóng" });
    setLanguageForTest("vi");
    assert.equal(closedLabel(), "Trạm đã đóng");
    setCatalogForTest("ru", { "Dock closed": "Станция закрыта" });
    setLanguageForTest("ru");
    assert.equal(closedLabel(), "Станция закрыта");
    // The font has no Ethiopic or CJK letters: English, not empty boxes.
    setCatalogForTest("am", { "Dock closed": "ጣቢያው ዝግ ነው" });
    setLanguageForTest("am");
    assert.equal(closedLabel(), "Dock closed");
    setCatalogForTest("zh", { "Dock closed": "站点已关闭" });
    setLanguageForTest("zh");
    assert.equal(closedLabel(), "Dock closed");
  } finally {
    setLanguageForTest("en");
  }
});

test("zoomed out, each service is named with its stations and its bikes, and the bikes left off where unknown", () => {
  const view = { west: -190, south: 38, east: -75, north: 41 };
  assert.equal(systemsPath(view, 9, ["cabi", "rva"]), "/api/bikeshare/systems?bbox=-180%2C38%2C-75%2C41&operators=cabi%2Crva");
  assert.equal(systemsPath(view, 12, ["cabi"]), null, "zoomed in: the docks");
  assert.equal(systemsPath(view, 9, []), null, "switched off");
  // On a phone, half covered by Go's sheet: clear of it and of the edges; no room at all: the whole map.
  assert.deepEqual(labelRoom(390, 844, { top: 60, left: 0, bottom: 420, right: 0 }), { left: 95, right: 295, top: 40, bottom: 349 });
  assert.deepEqual(labelRoom(150, 300, { top: 0, left: 0, bottom: 0, right: 0 }), { left: 0, right: 150, top: 0, bottom: 300 });
  assert.equal(parseSystems({ error: "x" }), null);
  const cabi = { operator: "cabi", name: "Capital Bikeshare", lon: -77, lat: 38.9, stations: 802, bikes: 4912, closed: false };
  const rva = { operator: "rva", name: "RVA Bike Share", lon: -77.4, lat: 37.5, stations: 18, bikes: null, closed: false };
  const systems = parseSystems({ systems: [cabi, rva, { ...rva, stations: 0 }, null] })!;
  const { features } = systemsGeoJson(systems) as { features: Array<{ properties: Record<string, unknown> }> };
  assert.deepEqual(features.map((f) => [f.properties.name, f.properties.counts]), [["Capital Bikeshare", "802 stations · 4,912 bikes"], ["RVA Bike Share", "18 stations"]]);
  assert.equal(systemCounts({ ...cabi, stations: 9, bikes: 1, closed: false }), "9 stations · 1 bike");
  assert.equal(systemCounts({ ...cabi, stations: 5, bikes: null, closed: true }), "Closed for the winter");
  const layers = docksLayers();
  assert.equal(layers.find((l) => l.id === SYSTEM_LABELS)!.maxzoom, DOCKS_MIN_ZOOM);
  for (const id of [DOCK_CLUSTERS, DOCK_CLUSTER_COUNT, DOCK_POINTS]) assert.equal(layers.find((l) => l.id === id)!.minzoom, DOCKS_MIN_ZOOM, `${id} takes over from the names`);
});

test("a service's counts are in the page's language where the map's font has its letters, else in English", () => {
  const system = { operator: "cabi", name: "Capital Bikeshare", lon: -77, lat: 38.9, stations: 802, bikes: 4912, closed: false };
  const onMap = () => (systemsGeoJson([system]) as { features: Array<{ properties: { counts: string } }> }).features[0].properties.counts;
  try {
    setCatalogForTest("fr", { "{n} stations": "{n} stations", "{n} bikes": "{n} vélos" });
    setLanguageForTest("fr");
    assert.match(onMap(), /^802 stations · 4\s912 vélos$/);
    setCatalogForTest("ko", { "{n} stations": "대여소 {n}곳", "{n} bikes": "자전거 {n}대" });
    setLanguageForTest("ko");
    assert.equal(onMap(), "802 stations · 4,912 bikes");
    assert.equal(systemCounts(system), "대여소 802곳 · 자전거 4,912대", "the card, in the page's own font");
  } finally {
    setLanguageForTest("en");
  }
});
