// What MapView does to the map, run against a stand-in map that records calls.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  BASEMAP_PATH_LABEL_LAYER,
  MASS_PATH_LABEL_FILTER,
  overlayLayerShown,
  coverageMaskLayers,
  COVERAGE_SOURCE_ID,
  addCoverageMask,
  addStressOverlay,
  coverageMask,
  facilitiesOnMap,
  fetchCoverage,
  focusBackTarget,
  hoverChanged,
  featureCardPress,
  mapClickAction,
  type FeatureCards,
  markerDeps,
  onLaneSwitch,
  pointerTarget,
  popupsOpen,
  OPEN_CARD_SELECTOR,
  pressGrab,
  runClick,
  runHover,
  capacityOnMap,
  setMassMode,
  setStressPalette,
  setStressVisibility,
  setStressWhen,
  watchForCapacity,
  watchForFacilities,
  watchZoom,
  watchCentre,
  type CentreMap,
  type Coverage,
  type FacilityMap,
  type OverlayMap,
  EMPTY_HAZARDS,
} from "./mapGlue.ts";
import { BASEMAP_SOURCE_ID, MASS_SOURCE_ID, STRESS_SOURCE_ID, massSource, stressSource } from "./mapStyle.ts";
import { HIGH_STRESS_LANE_MIN_TIER, MTB_AREA_LAYER_ID, ROAD_LABEL_LAYER_IDS, TRAIL_LABEL_LAYER_ID, drawnAt, isMtbLayerId, massRideOn, setAccessibility, setHighStressLanes, setMassRide, stressFilters, stressOverlayLayers } from "../stressStyle.js";
import { ROUTE_BOTTOM_LAYER, railLayers } from "./railLayer.ts";
import { HAZARD_SOURCE_ID, massLayerIds, massLayers } from "../massStyle.js";

// The Mass Ride map's layers (massStyle.js) are on the map always and drawn only in that mode.
const MASS_IDS = new Set<string>(massLayerIds());

function fakeMap(styleLayers: Array<{ id: string; type: string; source?: string; paint?: Record<string, unknown> }>) {
  const sources = new Map<string, unknown>();
  const added: Array<{ layer: { id: string; layout?: { visibility?: string } }; before: string | undefined }> = [];
  const layout: Array<[string, string, string]> = [];
  const map: OverlayMap = {
    getSource: (id) => sources.get(id),
    addSource: (id, source) => {
      sources.set(id, source);
    },
    getStyle: () => ({ layers: styleLayers }),
    addLayer: (layer, before) => {
      added.push({ layer: layer as (typeof added)[number]["layer"], before });
    },
    getLayer: (id) => added.find((a) => a.layer.id === id)?.layer,
    setLayoutProperty: (id, name, value) => {
      layout.push([id, name, value]);
    },
  };
  return { map, sources, added, layout };
}

const BASE = [
  { id: "water", type: "fill" },
  { id: "roads", type: "line" },
  { id: "road-labels", type: "symbol" },
  { id: "places", type: "symbol" },
];

test("the overlay is added exactly as stressOverlayLayers lists it, in its order", () => {
  const { map, added } = fakeMap(BASE);
  addStressOverlay(map, "https://example.test", true);
  const expected = stressOverlayLayers(STRESS_SOURCE_ID);
  assert.deepEqual(
    added.map((a) => a.layer.id),
    expected.map((l: { id: string }) => l.id),
  );
  for (const [i, layer] of expected.entries()) {
    const { layout, ...rest } = added[i].layer as Record<string, unknown>;
    // A layer's own layout (the Avoid label's) is kept, with the visibility added.
    const { layout: own, ...bare } = layer as Record<string, unknown>;
    assert.deepEqual(rest, bare, layer.id);
    assert.ok(layout);
    assert.deepEqual(layout, { ...(own as object), visibility: (layout as { visibility: string }).visibility });
  }
});

test("the overlay goes under the first label layer, all of it but the trails' names", () => {
  const { map, added } = fakeMap(BASE);
  addStressOverlay(map, "https://example.test", true);
  assert.ok(added.length > 0);
  for (const a of added) if (a.layer.id !== TRAIL_LABEL_LAYER_ID && a.layer.id !== MTB_AREA_LAYER_ID) assert.equal(a.before, "road-labels");
});

test("with the contours added first, the overlay still goes over the base map's roads, under its first label", () => {
  // 2026-12-20: topo lines on at load put their labels under the roads; the overlay went under them, out of sight.
  const base = (id: string, type: string) => ({ id, type, source: BASEMAP_SOURCE_ID });
  const layers = [
    base("water", "fill"),
    { id: "topo-100-line", type: "line", source: "topo-contours" },
    { id: "topo-100-label", type: "symbol", source: "topo-contours" },
    base("roads", "line"),
    base("buildings", "fill"),
    base("road-labels", "symbol"),
  ];
  const { map, added } = fakeMap(layers);
  addStressOverlay(map, "https://example.test", true);
  for (const a of added) if (a.layer.id !== TRAIL_LABEL_LAYER_ID && a.layer.id !== MTB_AREA_LAYER_ID) assert.equal(a.before, "road-labels", a.layer.id);
});

test("the trails' names go over the base map's labels, which give way to them, and under the app's own layers", () => {
  // The owner, 2026-11-04: "If anything more labeling on the longer distance trails" (stressStyle.js TRAIL_LABEL).
  const base = BASE.map((layer) => ({ ...layer, source: BASEMAP_SOURCE_ID }));
  const names = (layers: Array<{ id: string; type: string; source?: string }>) => {
    const { map, added } = fakeMap(layers);
    addStressOverlay(map, "https://example.test", true);
    // The mountain-bike trail areas' badges (2026-12-20) go with them, over the base map's labels, which give way to a badge.
    const trailNames = added.find((a) => a.layer.id === TRAIL_LABEL_LAYER_ID)!.before;
    assert.equal(added.find((a) => a.layer.id === MTB_AREA_LAYER_ID)!.before, trailNames);
    return trailNames;
  };
  assert.equal(names(base), undefined, "on top of a map of the base map's layers alone");
  assert.equal(names([...base, { id: "route-casing", type: "line" }, { id: "rail-names", type: "symbol" }]), "route-casing", "under a route up first");
  // In a ride the street names are lifted over the route (lib/rideLabelOrder.ts): the trail names still go under it.
  const streets = ROAD_LABEL_LAYER_IDS.map((id) => ({ id, type: "symbol", source: BASEMAP_SOURCE_ID }));
  const riding = [...base, { id: "route-casing", type: "line" }, ...streets, { id: "route-name", type: "symbol" }, { id: "rail-names", type: "symbol" }];
  assert.equal(names(riding), "route-casing", "under the route in a ride, not over the lifted street names");
});

test("the overlay is added with the toggle's visibility", () => {
  for (const [visible, visibility] of [
    [true, "visible"],
    [false, "none"],
  ] as const) {
    const { map, added } = fakeMap(BASE);
    addStressOverlay(map, "https://example.test", visible);
    for (const a of added) {
      // The mountain-bike trails follow their own layer switch, off by default (OWNER-DECISIONS 454).
      const expected = MASS_IDS.has(a.layer.id) || isMtbLayerId(a.layer.id) ? "none" : visibility;
      assert.equal(a.layer.layout?.visibility, expected, a.layer.id);
    }
  }
});

test("the overlay reads the stress source, and is added once", () => {
  const { map, sources, added } = fakeMap(BASE);
  assert.equal(addStressOverlay(map, "https://example.test", true), true);
  assert.deepEqual(sources.get(STRESS_SOURCE_ID), stressSource("https://example.test"));
  const count = added.length;
  assert.equal(addStressOverlay(map, "https://example.test", true), false);
  assert.equal(added.length, count);
});

test("the toggle sets every overlay layer that is on the map", () => {
  const { map, layout } = fakeMap(BASE);
  addStressOverlay(map, "https://example.test", true);
  for (const [visible, visibility] of [
    [false, "none"],
    [true, "visible"],
  ] as const) {
    layout.length = 0;
    setStressVisibility(map, visible);
    assert.deepEqual(
      layout,
      // The mountain-bike trails keep to their own layer switch, off here (OWNER-DECISIONS 454).
      stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => [l.id, "visibility", MASS_IDS.has(l.id) || isMtbLayerId(l.id) ? "none" : visibility]),
    );
  }
  const empty = fakeMap(BASE);
  setStressVisibility(empty.map, true);
  assert.equal(empty.layout.length, 0, "a layer not on the map was set");
});

test("the markers are placed again when markerReset changes, even with the same points", () => {
  // React re-runs an effect when any dependency is not Object.is the last.
  const changed = (a: readonly unknown[], b: readonly unknown[]) =>
    a.length !== b.length || a.some((v, i) => !Object.is(v, b[i]));
  const points: Array<[number, number]> = [
    [-77, 38.9],
    [-76.9, 38.95],
  ];
  assert.equal(changed(markerDeps(points, 0), markerDeps(points, 0)), false);
  assert.equal(changed(markerDeps(points, 0), markerDeps(points, 1)), true, "a put-back leaves the markers");
  assert.equal(changed(markerDeps(points, 0), markerDeps([...points], 0)), true, "new points leave the markers");
});

const EDITS = new Set(["line", "point"]);
type ClickState = { popupOpen: boolean; afterDrag: boolean; onStation: boolean; onLine: boolean };
const everyState = (f: (s: ClickState) => void) => {
  for (const popupOpen of [false, true])
    for (const afterDrag of [false, true])
      for (const onStation of [false, true])
        for (const onLine of [false, true]) f({ popupOpen, afterDrag, onStation, onLine });
};

test("a click that dismisses a via's Remove only dismisses it, on the line or off it", () => {
  for (const onLine of [false, true]) {
    for (const afterDrag of [false, true]) {
      assert.equal(mapClickAction({ popupOpen: true, afterDrag, onStation: false, onLine }), "close-popup");
    }
  }
});

test("no click edits the route while a popup (a via's Remove or a station's card) is open", () => {
  everyState((s) => {
    if (s.popupOpen) assert.ok(!EDITS.has(mapClickAction(s)), JSON.stringify(s));
  });
});

test("a click on a station with a popup open opens that station's card, on the line or off it", () => {
  for (const onLine of [false, true]) {
    assert.equal(mapClickAction({ popupOpen: true, afterDrag: false, onStation: true, onLine }), "station");
  }
});

test("the click at the end of a drag of the line adds nothing, and opens no card", () => {
  for (const onStation of [false, true]) {
    assert.equal(mapClickAction({ popupOpen: false, afterDrag: true, onStation, onLine: true }), "ignore");
    assert.equal(mapClickAction({ popupOpen: false, afterDrag: true, onStation, onLine: false }), "ignore");
  }
});

test("a click on a station opens its card and adds nothing, even where the line runs over it", () => {
  for (const onLine of [false, true]) {
    assert.equal(mapClickAction({ popupOpen: false, afterDrag: false, onStation: true, onLine }), "station");
  }
});

test("otherwise a click on the line is a via in that leg, and elsewhere a new point", () => {
  assert.equal(mapClickAction({ popupOpen: false, afterDrag: false, onStation: false, onLine: true }), "line");
  assert.equal(mapClickAction({ popupOpen: false, afterDrag: false, onStation: false, onLine: false }), "point");
});

test("a press is the line's near the line, a station included, unless a popup is open", () => {
  everyState((s) => {
    assert.equal(pointerTarget(s).grab, s.onLine && !s.popupOpen, JSON.stringify(s));
  });
});

test("tap = station, drag = line: on a station on the line a press grabs the line and a click opens the card", () => {
  // Owner, 2026-09-28: "A quick click/tap opens the station card; pressing and dragging grabs the route line."
  const s = { popupOpen: false, onStation: true, onLine: true };
  assert.equal(pointerTarget(s).grab, true);
  assert.equal(mapClickAction({ ...s, afterDrag: false }), "station");
  assert.equal(mapClickAction({ ...s, afterDrag: true }), "ignore", "the click after that press was dragged");
});

test("a hover shows a station's card on a station, the line's handle only off the stations", () => {
  everyState(({ popupOpen, onStation, onLine }) => {
    const { hover } = pointerTarget({ popupOpen, onStation, onLine });
    const expected = onStation ? "station" : onLine && !popupOpen ? "line" : "map";
    assert.equal(hover, expected, JSON.stringify({ popupOpen, onStation, onLine }));
  });
});

test("hover and press agree with the click: what is shown is what a click does, and a grab ends as the line or the station", () => {
  everyState((s) => {
    if (s.afterDrag) return;
    const target = pointerTarget(s);
    const click = mapClickAction(s);
    assert.equal(target.hover === "line", click === "line", JSON.stringify(s));
    assert.equal(target.hover === "station", click === "station", JSON.stringify(s));
    if (target.grab) assert.ok(click === "line" || click === "station", JSON.stringify(s));
  });
});

test("a popup counts as open while a via's Remove or a station's card is", () => {
  const card = (open: boolean) => ({ cardOpen: () => open });
  assert.equal(popupsOpen(null, null), false);
  assert.equal(popupsOpen(null, card(false)), false);
  assert.equal(popupsOpen({}, card(false)), true, "a via's Remove");
  assert.equal(popupsOpen(null, card(true)), true, "a station's card");
  assert.equal(popupsOpen({}, null), true);
});

test("any map card but a hover card counts as open, so the click that closes it does nothing else", () => {
  const map = (found: boolean) => ({ querySelector: (selector: string) => (selector === OPEN_CARD_SELECTOR && found ? {} : null) });
  assert.equal(popupsOpen(null, null, map(false)), false);
  assert.equal(popupsOpen(null, null, map(true)), true, "a closure or junction card");
  assert.equal(OPEN_CARD_SELECTOR, ".maplibregl-popup:not(.rail-hover)");
});

const STATION = { id: "st" };
const LINE = { at: [-77, 38.9] as const, leg: 0 };

test("a press on a station grabs the line only where the line runs, and never with a popup open", () => {
  assert.equal(pressGrab({ station: STATION, line: LINE }, false), LINE, "provisionally the line's");
  assert.equal(pressGrab({ station: STATION, line: null }, false), null, "a station off the line: the map's");
  assert.equal(pressGrab({ station: null, line: LINE }, false), LINE);
  assert.equal(pressGrab({ station: STATION, line: LINE }, true), null);
  assert.equal(pressGrab({ station: null, line: LINE }, true), null);
  assert.equal(pressGrab({ station: null, line: null }, false), null);
});

function clickLog(under: { station: typeof STATION | null; line: typeof LINE | null }, popupOpen: boolean, afterDrag = false, lineTapIsPoint = false) {
  const calls: string[] = [];
  const action = runClick(under, { popupOpen, afterDrag, lineTapIsPoint }, {
    closePopups: () => calls.push("close"),
    openCard: (s) => calls.push(`card:${s.id}`),
    lineDrop: () => calls.push("line"),
    addPoint: () => calls.push("point"),
  });
  return { action, calls };
}

test("a click with a popup open closes it and does nothing else, off a station", () => {
  for (const line of [null, LINE]) {
    assert.deepEqual(clickLog({ station: null, line }, true).calls, ["close"]);
  }
});

test("a click with a popup open on a station closes it and opens that station's card", () => {
  assert.deepEqual(clickLog({ station: STATION, line: LINE }, true).calls, ["close", "card:st"]);
});

test("a click on a station opens its card, closing any card first, and adds nothing", () => {
  for (const line of [null, LINE]) {
    assert.deepEqual(clickLog({ station: STATION, line }, false).calls, ["close", "card:st"]);
  }
});

test("a click on the line is a via, elsewhere a point, and the click after a drag is nothing", () => {
  assert.deepEqual(clickLog({ station: null, line: LINE }, false).calls, ["line"]);
  assert.deepEqual(clickLog({ station: null, line: null }, false).calls, ["point"]);
  for (const station of [null, STATION]) {
    for (const line of [null, LINE]) assert.deepEqual(clickLog({ station, line }, false, true).calls, []);
  }
});

test("Go (lineTapIsPoint): a click on the line is the map's, a point, like anywhere else; stations, popups and the click after a drag are as before (the owner, 2026-10-12)", () => {
  assert.equal(mapClickAction({ popupOpen: false, afterDrag: false, onStation: false, onLine: true, lineTapIsPoint: true }), "point");
  assert.deepEqual(clickLog({ station: null, line: LINE }, false, false, true).calls, ["point"]);
  assert.deepEqual(clickLog({ station: null, line: null }, false, false, true).calls, ["point"]);
  assert.deepEqual(clickLog({ station: STATION, line: LINE }, false, false, true).calls, ["close", "card:st"]);
  assert.deepEqual(clickLog({ station: null, line: LINE }, true, false, true).calls, ["close"]);
  for (const line of [null, LINE]) assert.deepEqual(clickLog({ station: null, line }, false, true, true).calls, []);
  // The drag is unchanged: a press near the line still picks it up.
  assert.equal(pressGrab({ station: null, line: LINE }, false), LINE);
  // MapView reads the flag at the click; App sets it in Go only.
  const mapView = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  assert.match(mapView, /const goPress = callbacks\.current\.pressSetsEnd === true;/);
  assert.match(mapView, /runClick\(under, \{ popupOpen: anyPopupOpen\(\) \|\| forCard, afterDrag: performance\.now\(\) < clickSuppressedUntil, lineTapIsPoint: goPress \}/);
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /onLineDrop=\{riding \|\| reviewing \|\| editsLocked \? ignore : insertOnLine\}\s*pressSetsEnd=\{goTapSetsEnd\(mode\)\}/);
});

/** A feature card stand-in: open or not, and the screen points its shown features are at. */
function card(open: boolean, at: Array<[number, number]> = []): FeatureCards {
  return { open: () => open, hits: (p) => at.some(([x, y]) => x === p.x && y === p.y) };
}

test("featureCardPress: a press on a card's feature is the card's, one that only closes a card is too, else the map's (review of #116)", () => {
  const water = card(false, [[10, 10]]);
  const climbs = card(false, [[20, 20]]);
  const federal = card(false);
  assert.equal(featureCardPress([water, climbs, federal], { x: 10, y: 10 }), "card");
  assert.equal(featureCardPress([water, climbs, federal], { x: 20, y: 20 }), "card", "any layer: a card added later counts the same");
  assert.equal(featureCardPress([water, climbs, federal], { x: 5, y: 5 }), null, "open map: the map's");
  assert.equal(featureCardPress([water, card(true), federal], { x: 5, y: 5 }), "close", "a press that only closes a card");
  assert.equal(featureCardPress([card(true, [[10, 10]])], { x: 10, y: 10 }), "card");
  assert.equal(featureCardPress([null, null, null], { x: 10, y: 10 }), null, "cards not yet on the map");
  assert.equal(featureCardPress([], { x: 10, y: 10 }), null);
});

test("Go: a press for a feature card goes to runClick as a popup press, so it adds nothing (it may close the via's Remove or a station card); a station still opens its card", () => {
  // MapView passes popupOpen: anyPopupOpen() || forCard; with forCard the click never reaches addPoint or lineDrop.
  for (const line of [null, LINE]) assert.deepEqual(clickLog({ station: null, line }, true, false, true).calls, ["close"]);
  assert.deepEqual(clickLog({ station: STATION, line: null }, true, false, true).calls, ["close", "card:st"]);
  const mapView = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  // One shared check, over every feature card layer, read before runClick: in Go every card's, in Plan the stops'
  // (water, restrooms, food, places, repair: their cards offer Ride here or Add as stop, lib/stopCard.ts).
  assert.match(mapView, /const stops = \[water, stopCards\(map\)\];\s*const forCard = featureCardPress\(goPress \? \[\.\.\.stops, climbCard, federal\] : stops, event\.point\) !== null;[\s\S]*?runClick\(/);
  // Each card module says whether a press is on one of its shown features, by the same lookup its click opens with.
  // The climb card is opened by MapView itself, before this check (climbInteraction.ts climbAt), and says so by the same lookup.
  const climbs = readFileSync(new URL("../climbInteraction.ts", import.meta.url), "utf8");
  assert.match(climbs, /hits: \(point: \{ x: number; y: number \}\) => climbAt\(point, true\) !== null,/);
  assert.match(mapView, /climbCard\?\.climbAt\(event\.point, goPress \|\| !under\.line\)/);
  for (const file of ["../waterInteraction.ts", "../federalInteraction.ts"]) {
    const source = readFileSync(new URL(file, import.meta.url), "utf8");
    assert.match(source, /hits: \(point: \{ x: number; y: number \}\) => at\(point\) !== undefined,/, file);
    assert.match(source, /const [a-z]+ = at\(event\.point\);/, file);
  }
});

function hoverLog(
  under: { station: typeof STATION | null; line: typeof LINE | null },
  popupOpen: boolean,
  shown: { handle: readonly [number, number] | null; cursor: string },
) {
  const calls: unknown[] = [];
  runHover(under, popupOpen, shown, {
    drawHandle: (at) => calls.push(["handle", at]),
    stationHover: (station, hint) => calls.push(["station", station?.id ?? null, hint]),
    setCursor: (cursor) => calls.push(["cursor", cursor]),
  });
  return calls;
}

test("the hover draws the handle, and writes the cursor, only when they change", () => {
  assert.deepEqual(hoverLog({ station: null, line: null }, false, { handle: null, cursor: "" }), [["station", null, false]]);
  assert.deepEqual(hoverLog({ station: null, line: LINE }, false, { handle: LINE.at, cursor: "pointer" }), [["station", null, false]]);
  assert.deepEqual(hoverLog({ station: null, line: LINE }, false, { handle: null, cursor: "" }), [
    ["handle", LINE.at],
    ["station", null, false],
    ["cursor", "pointer"],
  ]);
  assert.deepEqual(hoverLog({ station: null, line: null }, false, { handle: LINE.at, cursor: "pointer" }), [
    ["handle", null],
    ["station", null, false],
    ["cursor", ""],
  ]);
});

test("the hover over a mountain-bike trail or a climb a click would open takes the pointing hand, and leaving it takes it away", () => {
  const log = (card: boolean, cursor: string) => {
    const calls: unknown[][] = [];
    runHover({ station: null, line: null }, false, { handle: null, cursor }, {
      drawHandle: (at) => calls.push(["handle", at]),
      stationHover: () => {},
      setCursor: (next) => calls.push(["cursor", next]),
    }, card);
    return calls;
  };
  assert.deepEqual(log(true, ""), [["cursor", "pointer"]]);
  assert.deepEqual(log(true, "pointer"), []);
  assert.deepEqual(log(false, "pointer"), [["cursor", ""]]);
});

test("the hover over a station shows its card, never the handle, and hints the line where it runs there", () => {
  assert.deepEqual(hoverLog({ station: STATION, line: LINE }, false, { handle: LINE.at, cursor: "pointer" }), [
    ["handle", null],
    ["station", "st", true],
  ]);
  assert.deepEqual(hoverLog({ station: STATION, line: null }, false, { handle: null, cursor: "" }), [
    ["station", "st", false],
    ["cursor", "pointer"],
  ]);
  // A popup open: no line to drag, so no hint.
  assert.deepEqual(hoverLog({ station: STATION, line: LINE }, true, { handle: null, cursor: "pointer" }), [["station", "st", false]]);
});

test("with a popup open the line shows no handle", () => {
  assert.deepEqual(hoverLog({ station: null, line: LINE }, true, { handle: null, cursor: "" }), [["station", null, false]]);
});

test("the focus goes back where it was if that can take it, else to the fallback", () => {
  const usable = (e: string) => e !== "gone";
  assert.equal(focusBackTarget("button", usable, "canvas"), "button");
  assert.equal(focusBackTarget("gone", usable, "canvas"), "canvas");
  assert.equal(focusBackTarget(null, usable, "canvas"), "canvas");
});

test("the hover handle is drawn again only when it appears, goes or moves", () => {
  assert.equal(hoverChanged(null, null), false, "still nowhere near the line");
  assert.equal(hoverChanged([-77, 38.9], [-77, 38.9]), false, "the same spot");
  assert.equal(hoverChanged(null, [-77, 38.9]), true);
  assert.equal(hoverChanged([-77, 38.9], null), true);
  assert.equal(hoverChanged([-77, 38.9], [-77.001, 38.9]), true);
  assert.equal(hoverChanged([-77, 38.9], [-77, 38.901]), true);
});

// The coverage mask (owner request of 2026-09-27, "grey out all the parts of
// the map that don't have support").
const COVERAGE: Coverage = {
  type: "Feature",
  geometry: {
    type: "Polygon",
    coordinates: [
      [
        [-78, 38.2],
        [-76.02, 38.2],
        [-76.02, 39.72],
        [-78, 39.72],
        [-78, 38.2],
      ],
    ],
  },
  properties: {},
};

function signedArea(ring: number[][]): number {
  let sum = 0;
  for (let i = 0; i + 1 < ring.length; i += 1) sum += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1];
  return sum / 2;
}

test("the mask is the world with exactly the coverage cut out, and the edge is the coverage ring", () => {
  const mask = coverageMask(COVERAGE);
  const [fill, edge] = mask.features;
  const [outer, hole] = fill.geometry.coordinates;
  assert.equal(fill.geometry.coordinates.length, 2, "one outer ring, one hole");
  const lons = outer.map((p) => p[0]);
  const lats = outer.map((p) => p[1]);
  assert.deepEqual([Math.min(...lons), Math.max(...lons)], [-180, 180]);
  assert.ok(Math.min(...lats) <= -85 && Math.max(...lats) >= 85);
  const ring = COVERAGE.geometry.coordinates[0];
  assert.deepEqual([...hole].reverse(), ring, "the hole is the coverage ring");
  assert.ok(Math.sign(signedArea(outer)) !== Math.sign(signedArea(hole)), "a hole winds against its ring");
  assert.deepEqual(edge.geometry.coordinates, ring);
  assert.deepEqual(
    coverageMaskLayers().map((l) => [l.filter[2], mask.features.filter((f) => f.properties.part === l.filter[2]).length]),
    [
      ["mask", 1],
      ["edge", 1],
    ],
  );
});

// Stephen, 2026-12-27: "We obviously aren't biking here, but show the water".
const LAND = [[[[-80, 38.2], [-78, 38.2], [-78, 39.72], [-80, 39.72], [-80, 38.2]]]];
const LAND_EDGE = [[[-78, 38.2], [-78, 39.72]]];
const BY_THE_SEA: Coverage = { ...COVERAGE, properties: { beyond: { land: LAND, edge: LAND_EDGE } } };

test("where the API says which ground is land, only land is greyed out, and the edge drawn only there", () => {
  const { features } = coverageMask(BY_THE_SEA);
  const part = (name: string) => features.filter((f) => f.properties.part === name).map((f) => f.geometry.coordinates);
  assert.deepEqual(part("mask"), [LAND]);
  assert.deepEqual(part("edge"), LAND_EDGE);
  assert.deepEqual(part("sea"), [coverageMask(COVERAGE).features[0].geometry.coordinates], "the world but the coverage");
});

test("past the base map's tiles the sea and the land beyond take its water and land colors, under its land", () => {
  const { map, added } = fakeMap([
    { id: "background", type: "background" },
    { id: "earth", type: "fill", paint: { "fill-color": "#e2dfda" } },
    { id: "water", type: "fill", paint: { "fill-color": "#b0c8e0" } },
    { id: "road-labels", type: "symbol" },
  ]);
  addCoverageMask(map, BY_THE_SEA);
  assert.deepEqual(
    added.map((a) => [a.layer.id, a.before]),
    [["coverage-sea", "earth"], ["coverage-land", "earth"], ...coverageMaskLayers().map((l) => [l.id, "road-labels"])],
  );
  assert.deepEqual(added.slice(0, 2).map((a) => (a.layer as unknown as { paint: object }).paint), [{ "fill-color": "#b0c8e0" }, { "fill-color": "#e2dfda" }]);
});

test("the mask goes over the base map and under its labels, fill before edge, once", () => {
  const { map, added, sources } = fakeMap(BASE);
  assert.equal(addCoverageMask(map, COVERAGE), true);
  assert.deepEqual(
    added.map((a) => [a.layer.id, a.before]),
    coverageMaskLayers().map((l) => [l.id, "road-labels"]),
  );
  assert.ok(sources.get(COVERAGE_SOURCE_ID));
  assert.equal(addCoverageMask(map, COVERAGE), false);
  assert.equal(added.length, coverageMaskLayers().length);
});

test("the mask goes under the stress overlay when the overlay reached the map first", () => {
  const overlay = stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string; type: string }) => ({
    id: l.id,
    type: l.type,
  }));
  const { map, added } = fakeMap([BASE[0], BASE[1], ...overlay, BASE[2], BASE[3]]);
  addCoverageMask(map, COVERAGE);
  for (const a of added) assert.equal(a.before, overlay[0].id);
});

test("with the contours added first, the mask still goes under the base map's first label", () => {
  const base = (id: string, type: string) => ({ id, type, source: BASEMAP_SOURCE_ID });
  const { map, added } = fakeMap([
    base("water", "fill"),
    { id: "topo-100-label", type: "symbol", source: "topo-contours" },
    base("roads", "line"),
    base("road-labels", "symbol"),
  ]);
  addCoverageMask(map, COVERAGE);
  for (const a of added) assert.equal(a.before, "road-labels");
});

test("the coverage is read from the API, and anything else is no mask", async () => {
  const answer = (status: number, body: unknown) => async () =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  let asked = "";
  const good = await fetchCoverage("https://example.test", (async (url: string) => {
    asked = url;
    return answer(200, COVERAGE)();
  }) as typeof fetch);
  assert.equal(asked, "https://example.test/api/coverage");
  assert.deepEqual(good, COVERAGE);
  assert.equal(await fetchCoverage("o", answer(429, { error: "slow down" }) as typeof fetch), null);
  assert.equal(await fetchCoverage("o", answer(200, { type: "Feature", geometry: { type: "Point" } }) as typeof fetch), null);
  assert.equal(
    await fetchCoverage("o", (async () => {
      throw new Error("offline");
    }) as typeof fetch),
    null,
  );
});

type Feature = { properties?: Record<string, unknown> | null };

function facilityMap(withSource: boolean, featuresByCall: Feature[][]) {
  const listeners = new Set<() => void>();
  const queries: Array<{ id: string; options: unknown }> = [];
  const map: FacilityMap = {
    getSource: (id) => (withSource && id === STRESS_SOURCE_ID ? {} : undefined),
    querySourceFeatures: (id, options) => {
      queries.push({ id, options });
      return featuresByCall.shift() ?? [];
    },
    on: (_event, listener) => listeners.add(listener),
    off: (_event, listener) => listeners.delete(listener),
  };
  return { map, listeners, queries };
}

const kind = (facility: unknown): Feature => ({ properties: { facility } });

test("the facility legend lists the kinds the map has drawn, as it draws them, and stops once it has all", () => {
  const { map, listeners, queries } = facilityMap(true, [
    [],
    [kind("path"), kind("none"), kind("path")],
    [kind("path")],
    [kind("lane"), kind("protected")],
  ]);
  const reports: string[][] = [];
  watchForFacilities(map, (kinds) => reports.push([...kinds].sort()));
  const settle = () => [...listeners][0]();
  settle();
  assert.deepEqual(reports, [], "no facility data yet");
  settle();
  assert.deepEqual(reports, [["path"]], "'none' is not a kind the legend shows");
  settle();
  assert.equal(reports.length, 1, "nothing new, nothing reported");
  assert.equal(listeners.size, 1);
  settle();
  assert.deepEqual(reports.at(-1), ["lane", "path", "protected"]);
  assert.equal(listeners.size, 0, "every kind seen: the watch ends");
  assert.deepEqual(queries[0], {
    id: STRESS_SOURCE_ID,
    options: { sourceLayer: "stress", filter: ["has", "facility"] },
  });
});

test("before the stress overlay exists there is nothing to ask", () => {
  const { map, queries } = facilityMap(false, [[kind("path")]]);
  assert.equal(facilitiesOnMap(map).size, 0);
  assert.equal(queries.length, 0);
});

test("the zoom is reported at once and after every zoom", () => {
  let z = 8.4;
  const listeners: Array<(event?: { originalEvent?: unknown }) => void> = [];
  const seen: number[] = [];
  const byRider: boolean[] = [];
  watchZoom({ getZoom: () => z, on: (_event, listener) => listeners.push(listener) }, (value, rider) => {
    seen.push(value);
    byRider.push(rider);
  });
  assert.deepEqual(seen, [8.4]);
  z = 11.2;
  for (const listener of listeners) listener({ originalEvent: { type: "click" } });
  assert.deepEqual(seen, [8.4, 11.2]);
  // The app's own move (fitBounds, flyTo) has no input event: not the rider's.
  z = 14;
  for (const listener of listeners) listener({});
  assert.deepEqual(byRider, [false, true, false]);
});

test("each facility report is a new set, so React sees the change", () => {
  const { map, listeners } = facilityMap(true, [[kind("path")], [kind("lane")]]);
  const reports: ReadonlySet<string>[] = [];
  watchForFacilities(map, (kinds) => reports.push(kinds));
  [...listeners][0]();
  [...listeners][0]();
  assert.equal(reports.length, 2);
  assert.notEqual(reports[0], reports[1]);
  assert.deepEqual([...reports[0]], ["path"]);
});

test("the stress overlay and the coverage mask go under the rail stations and the route, whichever came first", () => {
  // MapView adds the route and the rail stations on load, and the stress
  // overlay only once its availability check answers: the overlay still has
  // to go under both, and under the base map's labels (merge of PUBLIC-TILES
  // with DRAG and METRO).
  const rail = railLayers().map((l: { id: string; type: string }) => ({ id: l.id, type: l.type }));
  const route = [
    { id: ROUTE_BOTTOM_LAYER, type: "line" },
    { id: "route-line", type: "line" },
  ];
  const style = [...BASE, ...rail, ...route];
  const order = (ids: string[], before: string | undefined) => (before === undefined ? style.length : ids.indexOf(before));
  const ids = style.map((l) => l.id);

  const { map, added } = fakeMap(style);
  addStressOverlay(map, "https://example.test", true);
  addCoverageMask(map, COVERAGE);
  for (const a of added) {
    const at = order(ids, a.before);
    assert.ok(at <= ids.indexOf("road-labels"), `${a.layer.id} goes in at ${a.before}`);
    for (const r of [...rail, ...route]) assert.ok(at < ids.indexOf(r.id), `${a.layer.id} over ${r.id}`);
  }
});

test("a coverage ring needs four positions, first and last the same; three is no mask", async () => {
  // MERGE-TILES re-check M12: the boundary was untested.
  const ring = (n: number) => {
    const all = [
      [-78, 38.2],
      [-76.02, 38.2],
      [-76.02, 39.72],
      [-78, 38.2],
    ];
    return { type: "Feature", geometry: { type: "Polygon", coordinates: [all.slice(4 - n)] } };
  };
  const serve = (body: unknown) => (async () => new Response(JSON.stringify(body), { status: 200 })) as typeof fetch;
  assert.notEqual(await fetchCoverage("o", serve(ring(4))), null);
  assert.equal(await fetchCoverage("o", serve(ring(3))), null);
});

test("the ride time changes the overlay's filters, the rails' widths and the drawing priority, and nothing else", async () => {
  const { setStressWhen } = await import("./mapGlue.ts");
  const { stressFilters, facilityWidthAt, stressLayers, stressCasingLayers, farLayers, spineLayers, FACILITIES: F } = await import("../stressStyle.js");
  const ids = stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => l.id);
  const filters: Record<string, unknown> = {};
  const paints: Record<string, unknown> = {};
  const layouts: Record<string, unknown> = {};
  const map = {
    getLayer: (id: string) => (ids.includes(id) ? {} : undefined),
    setFilter: (id: string, filter: unknown) => {
      filters[id] = filter;
    },
    setPaintProperty: (id: string, name: string, value: unknown) => {
      paints[`${id}.${name}`] = value;
    },
    setLayoutProperty: (id: string, name: string, value: unknown) => {
      layouts[`${id}.${name}`] = value;
    },
  } as unknown as OverlayMap;
  setStressWhen(map, "weekend");
  // The drawing priority on every tier's line and casing, for the ride time (a road closed to cars is a path).
  const { drawPriority } = await import("../stressStyle.js");
  const sorted = ids.filter((id: string) => /^stress-(casing-)?\d$/.test(id));
  // The zoomed-out look's too (2026-12-27): one closed to cars then is a main path, in its color and order.
  const far = (farLayers("s", "weekend") as Array<{ id: string; paint: Record<string, unknown>; layout: Record<string, unknown> }>);
  assert.deepEqual(layouts, Object.fromEntries([...sorted.map((id: string) => [`${id}.line-sort-key`, drawPriority("weekend")]), ...far.filter((l) => l.id.startsWith("stress")).map((l) => [`${l.id}.line-sort-key`, l.layout["line-sort-key"]])]));
  assert.deepEqual(filters, stressFilters("weekend"));
  // The tiers' widths too (2026-12-24): a road closed to cars then has a path's slimmer edge.
  const lines = [...stressLayers("s", "weekend"), ...stressCasingLayers("s", "weekend")] as Array<{ id: string; paint: Record<string, unknown> }>;
  // A busy street's line and edge as the overlay draws them, slimmer zoomed out where it only fills in (2026-12-27).
  const busy = new Map((stressOverlayLayers("s", "weekend") as typeof lines).filter((l) => /^stress-(casing-)?[345]$/.test(l.id)).map((l) => [l.id, l]));
  assert.deepEqual(
    paints,
    Object.fromEntries([
      ...lines.map((l) => [`${l.id}.line-width`, (busy.get(l.id) ?? l).paint["line-width"]]),
      ...far.flatMap((l) => ["line-width", "line-color"].map((name) => [`${l.id}.${name}`, l.paint[name]])),
      // The national routes, past the trails (2027-01-02).
      ...spineLayers("s").flatMap((l: { id: string; paint: Record<string, unknown> }) => ["line-width", "line-color"].map((name) => [`${l.id}.${name}`, l.paint[name]])),
      // Each rail's colour is set again too, the same (the light or dark map's, facilityColour).
      ...F.flatMap((f: { facility: string; color: string }) => [
        [`facility-${f.facility}.line-width`, facilityWidthAt(f, "weekend")],
        [`facility-${f.facility}-busy.line-width`, facilityWidthAt(f, "weekend")],
        [`facility-${f.facility}.line-color`, f.color],
        [`facility-${f.facility}-busy.line-color`, f.color],
      ]),
    ]),
  );
  assert.notDeepEqual(stressFilters("weekend"), stressFilters("weekday_rush"));
});

// ---- the "Show bike lanes on high-stress roads" switch on the map (OWNER-DECISIONS 275; the mutation review's F01-F03) ----

/** A stand-in map with every overlay layer, recording the filters set on it. */
function filterMap() {
  const ids = stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => l.id);
  const filters: Record<string, unknown> = {};
  let calls = 0;
  const map = {
    getLayer: (id: string) => (ids.includes(id) ? {} : undefined),
    setFilter: (id: string, filter: unknown) => {
      calls += 1;
      filters[id] = filter;
    },
    setPaintProperty: () => {},
    setLayoutProperty: () => {},
  } as unknown as OverlayMap;
  return { map, filters, calls: () => calls };
}

/** Whether a filter holds the painted-lane cut: a "<" on the tile's own tier at HIGH_STRESS_LANE_MIN_TIER. */
const hasLaneCut = (filter: unknown) =>
  JSON.stringify(filter).includes(JSON.stringify(["<", ["to-number", ["get", "tier"], 0], HIGH_STRESS_LANE_MIN_TIER]));

const WHENS_ALL = ["weekend", "weekday_rush", "weekday_offpeak"] as const;

test("a ride-time change keeps the lane switch: with it on, the painted rails are set with no tier cut; off, with the cut (F01)", () => {
  for (const when of WHENS_ALL) {
    try {
      setHighStressLanes(true, { remember: false });
      const on = filterMap();
      setStressWhen(on.map, when);
      assert.equal(hasLaneCut(on.filters["facility-lane"]), false, `${when}: the switch is on, every painted lane is drawn`);
    } finally {
      setHighStressLanes(false, { remember: false });
    }
    const off = filterMap();
    setStressWhen(off.map, when);
    assert.equal(hasLaneCut(off.filters["facility-lane"]), true, `${when}: off, the lanes on LTS 4 and Avoid are cut`);
  }
});

test("the lane switch's handler sets the filters again only once the map has loaded, for the ride time it shows (F02)", () => {
  const before = filterMap();
  onLaneSwitch(before.map, false, "weekend");
  assert.equal(before.calls(), 0, "not loaded: nothing to set");
  onLaneSwitch(null, true, "weekend");
  const loaded = filterMap();
  try {
    setHighStressLanes(true, { remember: false });
    onLaneSwitch(loaded.map, true, "weekend");
    assert.deepEqual(loaded.filters, stressFilters("weekend", true));
    assert.equal(hasLaneCut(loaded.filters["facility-lane"]), false);
  } finally {
    setHighStressLanes(false, { remember: false });
  }
  onLaneSwitch(loaded.map, true, "weekday_rush");
  assert.deepEqual(loaded.filters, stressFilters("weekday_rush", false));
  assert.equal(hasLaneCut(loaded.filters["facility-lane"]), true);
});

test("the lane cut is a clause of its own: the painted rails keep the ride time's drawn-at clause, in every ride time (F03)", () => {
  for (const when of WHENS_ALL) {
    const off = stressFilters(when, false)["facility-lane"] as unknown[];
    const on = stressFilters(when, true)["facility-lane"] as unknown[];
    assert.equal(off[0], "all");
    assert.deepEqual(off[1], drawnAt(when), `${when}: the ride time's part is kept`);
    assert.deepEqual(on[1], drawnAt(when));
    assert.deepEqual(off.slice(0, -1), on, `${when}: the cut is added after everything the switch-on filter has`);
    assert.equal(hasLaneCut(off.at(-1)), true);
  }
});

// ---- The Mass Ride map (OWNER-DECISIONS 325-327, 387) ----

test("a Mass Ride's map adds the capacity layers visible, from its own tiles, and every stress-map layer hidden (417, 417a)", () => {
  try {
    setMassRide(true);
    const { map, added, sources } = fakeMap(BASE);
    addStressOverlay(map, "https://example.test", true);
    for (const a of added) assert.equal(a.layer.layout?.visibility, MASS_IDS.has(a.layer.id) ? "visible" : "none", a.layer.id);
    // Trails, rails, the zoomed-out long trails and calm roads: all stress-map layers, all hidden.
    for (const id of ["stress-1", "stress-unknown", "facility-path", "facility-protected", "facility-lane", "stress-unpaved-1"]) {
      assert.equal(added.find((a) => a.layer.id === id)?.layer.layout?.visibility, "none", id);
    }
    // The capacity layers from the Mass Ride tiles; the rider-marked hazards' rails from their own GeoJSON (part 3).
    for (const a of added.filter((a) => MASS_IDS.has(a.layer.id))) {
      const expected = a.layer.id.startsWith("mass-hazard-") ? HAZARD_SOURCE_ID : MASS_SOURCE_ID;
      assert.equal((a.layer as { source?: string }).source, expected, a.layer.id);
    }
    assert.deepEqual(sources.get(MASS_SOURCE_ID), massSource("https://example.test"));
    assert.deepEqual(sources.get(HAZARD_SOURCE_ID), { type: "geojson", data: EMPTY_HAZARDS });
    const stress = added.find((a) => a.layer.id === "stress-3")!.layer as unknown as { filter: unknown[] };
    assert.deepEqual(stress.filter.at(-1), ["!", ["has", "rpm"]]);
  } finally {
    setMassRide(false);
  }
});

test("a layer shows by the switch and the mode: the capacity layers only in Mass Ride, the stress map's only out of it", () => {
  assert.equal(overlayLayerShown("mass-line-good", true, true), true);
  assert.equal(overlayLayerShown("mass-line-good", true, false), false);
  assert.equal(overlayLayerShown("stress-1", true, true), false);
  assert.equal(overlayLayerShown("facility-protected", true, true), false);
  assert.equal(overlayLayerShown("stress-1", true, false), true);
  for (const mass of [true, false]) for (const id of ["stress-1", "mass-line-good"]) assert.equal(overlayLayerShown(id, false, mass), false);
});

test("the Mass Ride tiles' source: its own path, its own widest zoom (z10), the stress tiles' closest", () => {
  const source = massSource("https://example.test");
  assert.match(source.tiles[0], /\/tiles\/mass\/\{z\}\/\{x\}\/\{y\}\.pbf$/);
  assert.equal(source.minzoom, 10);
  assert.equal(source.maxzoom, stressSource("https://example.test").maxzoom);
});

test("in Mass Ride mode the base map names no path (417a: no trail-name labels), and its own filter comes back after", () => {
  const original = ["in", "kind", "minor_road", "other", "path"];
  const filters: Record<string, unknown> = { [BASEMAP_PATH_LABEL_LAYER]: original };
  const layout: Record<string, string> = {};
  const map = {
    getLayer: (id: string) => (id === BASEMAP_PATH_LABEL_LAYER || id.startsWith("massride-dc") ? {} : undefined),
    getFilter: (id: string) => filters[id],
    setFilter: (id: string, filter: unknown) => {
      filters[id] = filter;
    },
    setPaintProperty: () => {},
    setLayoutProperty: (id: string, _name: string, value: string) => {
      layout[id] = value;
    },
  } as unknown as OverlayMap;
  try {
    setMassMode(map, true, "weekday_offpeak", true);
    assert.deepEqual(filters[BASEMAP_PATH_LABEL_LAYER], MASS_PATH_LABEL_FILTER);
    assert.ok(!(MASS_PATH_LABEL_FILTER as string[]).includes("path"));
    assert.equal(layout["massride-dc-mask"], "visible", "the grey outside DC shows in Mass Ride mode (418)");
    assert.equal(layout["massride-dc-edge"], "visible");
    setMassMode(map, false, "weekday_offpeak", true);
    assert.deepEqual(filters[BASEMAP_PATH_LABEL_LAYER], original);
    assert.equal(layout["massride-dc-mask"], "none");
    // The mask follows the mode, not the overlay switch: it says where Mass Ride planning works.
    setMassMode(map, true, "weekday_offpeak", false);
    assert.equal(layout["massride-dc-mask"], "visible");
    // A Mass Ride on a table with no capacity column (accessibility review S2): the stress map stays
    // (the mode off, so the base map's path labels come back), and the grey still shows: it follows the ride type.
    setMassMode(map, false, "weekday_offpeak", true, true);
    assert.deepEqual(filters[BASEMAP_PATH_LABEL_LAYER], original);
    assert.equal(layout["massride-dc-mask"], "visible");
    setMassMode(map, false, "weekday_offpeak", true, false);
    assert.equal(layout["massride-dc-mask"], "none");
  } finally {
    setMassRide(false);
  }
});

test("switching the mode sets every stress filter again and shows or hides the capacity layers, in place", () => {
  const ids = stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => l.id);
  const filters: Record<string, unknown> = {};
  const layout: Record<string, string> = {};
  const map = {
    getLayer: (id: string) => (ids.includes(id) ? {} : undefined),
    setFilter: (id: string, filter: unknown) => {
      filters[id] = filter;
    },
    setPaintProperty: () => {},
    setLayoutProperty: (id: string, _name: string, value: string) => {
      layout[id] = value;
    },
  } as unknown as OverlayMap;
  try {
    setMassMode(map, true, "weekday_offpeak", true);
    assert.equal(massRideOn(), true);
    assert.deepEqual(filters, stressFilters("weekday_offpeak", undefined, true));
    assert.equal(layout["mass-line-good"], "visible");
    assert.equal(layout["stress-3"], "none", "every stress-map layer is hidden in Mass Ride mode (417a)");
    assert.equal(layout["facility-protected"], "none");
    setMassMode(map, false, "weekday_offpeak", true);
    assert.equal(massRideOn(), false);
    assert.deepEqual(filters, stressFilters("weekday_offpeak", undefined, false));
    assert.equal(layout["mass-line-good"], "none");
    assert.equal(layout["stress-3"], "visible");
    // With the overlay switched off, nothing shows in either mode.
    setMassMode(map, true, "weekday_offpeak", false);
    assert.equal(layout["mass-line-good"], "none");
    assert.equal(layout["stress-3"], "none");
    // Before the map exists there is only the mode to remember.
    setMassMode(null, false, "weekday_offpeak", true);
    assert.equal(massRideOn(), false);
  } finally {
    setMassRide(false);
  }
});

test("the legend and panel know whether the tiles carry the capacity: from the first feature with an rpm, and the watch then ends", () => {
  const { map, listeners, queries } = facilityMap(true, [[], [{ properties: { rpm: 100 } }]]);
  assert.equal(capacityOnMap(map), false);
  assert.deepEqual(queries[0].options, { sourceLayer: "stress", filter: ["has", "rpm"] });
  const fresh = facilityMap(true, [[], [{ properties: { rpm: 100 } }]]);
  let seen = 0;
  watchForCapacity(fresh.map, () => (seen += 1));
  const settle = () => [...fresh.listeners][0]();
  settle();
  assert.equal(seen, 0, "a table built before the column: nothing is reported, the stress map stays");
  settle();
  assert.equal(seen, 1);
  assert.equal(fresh.listeners.size, 0);
  assert.equal(listeners.size, 0);
  assert.equal(capacityOnMap(facilityMap(false, [[{ properties: { rpm: 1 } }]]).map), false, "no overlay, nothing to ask");
});

test("the accessibility switch repaints the Mass Ride casings in place: a pixel wider each, the lines as they were", () => {
  const ids = stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => l.id);
  const widths: Record<string, unknown> = {};
  const map = {
    getLayer: (id: string) => (ids.includes(id) ? {} : undefined),
    setFilter: () => {},
    setPaintProperty: (id: string, name: string, value: unknown) => {
      if (name === "line-width") widths[id] = value;
    },
    setLayoutProperty: () => {},
  } as unknown as OverlayMap;
  type L = { id: string; type: string; paint: Record<string, unknown> };
  try {
    setAccessibility(true, { remember: false });
    setStressPalette(map);
    const strong = Object.fromEntries((massLayers(STRESS_SOURCE_ID, "stress", true) as L[]).filter((l) => l.type === "line").map((l) => [l.id, l.paint["line-width"]]));
    for (const id of massLayerIds().filter((i: string) => i !== "mass-avoid-label")) assert.deepEqual(widths[id], strong[id], id);
    const plain = Object.fromEntries((massLayers(STRESS_SOURCE_ID, "stress", false) as L[]).filter((l) => l.type === "line").map((l) => [l.id, l.paint["line-width"]]));
    assert.notDeepEqual(widths["mass-casing-good"], plain["mass-casing-good"]);
    assert.deepEqual(widths["mass-line-good"], plain["mass-line-good"], "the line's own width is the owner's, switch or not");
  } finally {
    setAccessibility(false, { remember: false });
  }
});

test("watchCentre: the crosshair follows the map's padded centre, until it is stopped (review UI-2)", () => {
  const listeners = new Map<string, Set<() => void>>();
  let centre = { lng: -77, lat: 38.9 };
  const map: CentreMap = {
    getCenter: () => centre,
    // A stand-in projection whose padding puts the centre 250 px above the middle of a 400 x 800 map.
    project: ([lng, lat]) => ({ x: 200 + (lng + 77) * 1000, y: 150 - (lat - 38.9) * 1000 }),
    on: (event, listener) => listeners.set(event, (listeners.get(event) ?? new Set()).add(listener)),
    off: (event, listener) => listeners.get(event)?.delete(listener),
  };
  const seen: Array<{ x: number; y: number }> = [];
  const stop = watchCentre(map, (pixel) => seen.push(pixel));
  assert.deepEqual(seen, [{ x: 200, y: 150 }]);
  centre = { lng: -76.99, lat: 38.9 };
  for (const listener of listeners.get("move") ?? []) listener();
  assert.equal(Math.round(seen.at(-1)!.x), 210);
  stop();
  assert.equal(listeners.get("move")?.size, 0);
  assert.equal(listeners.get("resize")?.size, 0);
});

// ---- A ride's focus (the owner, 2026-10-21: "A similar pass should happen when in a ride. Prioritize the path and wayfinding.") ----

test("in a ride the busy roads and their rails fade further; calm ways, mountain-bike levels and the rest stay", async () => {
  const { rideFocusFade, RIDE_BUSY_FADE } = await import("./mapGlue.ts");
  for (const id of ["stress-3", "stress-casing-4", "stress-5", "stress-ring-3", "facility-path-busy", "stress-half-3"]) assert.equal(rideFocusFade(id, true), RIDE_BUSY_FADE, id);
  for (const id of ["stress-1", "stress-casing-2", "facility-path", "stress-half-2", "stress-unknown", "mtb-level-3", "mtb-level-casing-4"]) assert.equal(rideFocusFade(id, true), 1, id);
  for (const id of ["stress-4", "facility-lane-busy"]) assert.equal(rideFocusFade(id, false), 1, `${id} outside a ride`);
});

test("a ride's start sets the overlay's fade again with its focus, and its end puts it back", async () => {
  const { setRideFocus, RIDE_BUSY_FADE } = await import("./mapGlue.ts");
  const layers = stressOverlayLayers(STRESS_SOURCE_ID) as Array<{ id: string; paint?: Record<string, unknown> }>;
  const ids = layers.map((l) => l.id);
  const own = (id: string) => layers.find((l) => l.id === id)!.paint?.["line-opacity"] ?? 1;
  const set: Record<string, unknown> = {};
  const map = { getLayer: (id: string) => (ids.includes(id) ? {} : undefined), setPaintProperty: (id: string, _n: string, v: unknown) => void (set[id] = v) };
  try {
    setRideFocus(map as never, true, null);
    assert.deepEqual(set["stress-1"], own("stress-1"), "a calm way keeps its own opacity");
    assert.equal(JSON.stringify(set["stress-4"]).includes(String(RIDE_BUSY_FADE)), true, JSON.stringify(set["stress-4"]));
  } finally {
    setRideFocus(map as never, false, null);
  }
  assert.deepEqual(set["stress-4"], own("stress-4"), "the busy roads back to their own");
});
