import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement as h } from "react";
import { WinterMarks } from "../app/WinterMarks.ts";
import { render } from "../testSupport/render.ts";
import { WINTER_SENT_EVENT } from "./winterLevels.ts";
import { loadPlowStatus, plowFlakeIcon, plowLayerIds, PLOW_AREA_LAYER, PLOW_FLAKE_ICON, PLOW_FLAKE_LAYERS, PLOW_MIN_ZOOM, PLOW_SHADOW_LAYER, PLOW_SHADOW_BAND, PLOW_SHADOW_WIDTH, PLOW_SOURCE, type PlowStatus } from "./plowLines.ts";
import { CLOSURE_LINE_LAYERS } from "./closureMap.ts";
import { PALETTES, ringWidth, tiersFor } from "../stressStyle.js";
import { ROUTE_BOTTOM_LAYER } from "./railLayer.ts";
import { CHOICE_CASING_LAYER } from "./routeChoice.ts";
import { loadWinterMarks, winterMarkIcon, winterMarksGeoJson, winterMarkWords, WINTER_MARK_LOOK, WINTER_MARKS_LAYER, WINTER_MARKS_SOURCE, type WinterMark } from "./winterMarks.ts";

const MARKS: WinterMark[] = [
  { lon: -77.05, lat: 38.92, level: 5, days_ago: 2 },
  { lon: -77.03, lat: 38.9, level: 2, days_ago: 0 },
  { lon: -77.03, lat: 38.9, level: 1, days_ago: 1 },
];

test("each level's badge is bigger than the one before, and no two share a colour", () => {
  const icons = [1, 2, 3, 4, 5].map((level) => winterMarkIcon(level, 1));
  for (let i = 1; i < icons.length; i += 1) assert.ok(icons[i].width > icons[i - 1].width);
  assert.equal(new Set([1, 2, 3, 4, 5].map((level) => WINTER_MARK_LOOK[level].fill)).size, 5);
  // Each badge has its fill, its dark rim and a digit of another colour: more than two colours drawn.
  for (const icon of icons) {
    const colours = new Set<string>();
    for (let i = 0; i < icon.data.length; i += 4) if (icon.data[i + 3] === 255) colours.add(`${icon.data[i]},${icon.data[i + 1]},${icon.data[i + 2]}`);
    assert.ok(colours.size >= 3);
  }
});

test("a spot reported twice shows once, at its worst", () => {
  const found = winterMarksGeoJson(MARKS).features as { properties: { level: number } }[];
  assert.deepEqual(found.map((f) => f.properties.level), [5, 2]);
});

test("a press says the level in words and how old the report is", () => {
  assert.deepEqual(winterMarkWords(MARKS[0]), ["5: Impassable", "Reported 2 days ago."]);
  assert.deepEqual(winterMarkWords(MARKS[1]), ["2: Snow or ice, needs care", "Reported today."]);
  assert.equal(winterMarkWords(MARKS[2])[1], "Reported yesterday.");
});

test("the marks are asked for the box, and a failure is no marks rather than an error", async () => {
  const asked: string[] = [];
  const ok = (async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify({ reports: MARKS }), { status: 200 });
  }) as typeof fetch;
  const box = { west: -77.2, south: 38.8, east: -76.9, north: 39 };
  assert.deepEqual(await loadWinterMarks("https://x.test", box, ok), MARKS);
  assert.match(asked[0], /\/api\/winter-reports\?west=-77\.200&south=38\.800&east=-76\.900&north=39\.000$/);
  assert.equal(await loadWinterMarks("https://x.test", box, (async () => new Response("", { status: 500 })) as typeof fetch), null);
  assert.equal(await loadWinterMarks("https://x.test", box, (async () => Promise.reject(new Error("offline"))) as typeof fetch), null);
});

function standInMap() {
  const sources = new Map<string, { features: { properties: { level: number } }[] }>();
  const layers = new Map<string, Record<string, unknown>>();
  const images = new Set<string>();
  const shown = new Map<string, string>();
  const handlers = new Map<string, () => void>();
  // The winter key, added as a map control while anything wintry is drawn.
  const controls = new Set<{ onAdd: () => HTMLElement }>();
  let view = { west: -77.1, east: -77.0, south: 38.85, north: 38.95 };
  const map = {
    getBounds: () => ({ getWest: () => view.west, getEast: () => view.east, getSouth: () => view.south, getNorth: () => view.north }),
    on: (name: string, a: unknown, b?: unknown) => void (typeof a === "function" && b === undefined ? handlers.set(name, a as () => void) : undefined),
    off: () => {},
    hasImage: (id: string) => images.has(id),
    addImage: (id: string) => void images.add(id),
    getSource: () => undefined,
    addSource: (id: string, source: { data: never }) => void sources.set(id, source.data),
    getLayer: (id: string) => layers.get(id),
    getStyle: () => ({ layers: [...layers.values()] as { id: string }[] }),
    addLayer: (layer: { id: string }, before?: string) => void layers.set(layer.id, { ...layer, before }),
    setLayoutProperty: (id: string, _name: string, value: string) => void shown.set(id, value),
    addControl: (control: { onAdd: () => HTMLElement }) => void controls.add(control),
    removeControl: (control: { onAdd: () => HTMLElement }) => void controls.delete(control),
  };
  return { map, sources, layers, images, shown, controls, moveTo: (next: typeof view) => ((view = next), handlers.get("moveend")?.()) };
}

const NO_STORM: PlowStatus = { storm: false, plowed: [], areas: [], partial: [], partial_areas: [], unplowed: [], unplowed_areas: [] };
const STORM: PlowStatus = {
  storm: true,
  plowed: [[[-77.05, 38.9], [-77.04, 38.9]]],
  areas: [[[[-77.06, 38.91], [-77.05, 38.91], [-77.05, 38.92], [-77.06, 38.91]]]],
  partial: [[[-77.02, 38.9], [-77.02, 38.91]]],
  partial_areas: [],
  unplowed: [[[-77.03, 38.9], [-77.03, 38.91]]],
  unplowed_areas: [],
};

/** The server stood in: the reports, and DC's plow status as `plows` gives it now. `asked` is the reports asked; `plowAsked` the plow status. */
async function withReports<T>(run: (asked: string[], plowAsked: string[]) => Promise<T>, plows: () => PlowStatus = () => NO_STORM): Promise<T> {
  const real = globalThis.fetch;
  const asked: string[] = [];
  const plowAsked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    if (String(url).includes("/api/plowed-streets?")) {
      plowAsked.push(String(url));
      return new Response(JSON.stringify(plows()), { status: 200 });
    }
    asked.push(String(url));
    return new Response(JSON.stringify({ reports: MARKS }), { status: 200 });
  }) as typeof fetch;
  try {
    return await run(asked, plowAsked);
  } finally {
    globalThis.fetch = real;
  }
}
const settle = () => new Promise((r) => setTimeout(r, 30));

test("mounted, the reports in view are drawn on the map as badges by level, and gone when it is taken away", async () => {
  const stand = standInMap();
  await withReports(async () => {
    const screen = await render(h(WinterMarks, { getMap: () => stand.map as never }));
    for (let i = 0; i < 20 && !stand.layers.has(WINTER_MARKS_LAYER); i += 1) await settle();
    assert.deepEqual([...stand.images].sort(), [1, 2, 3, 4, 5].map((n) => `winter-report-${n}`));
    assert.deepEqual(stand.sources.get(WINTER_MARKS_SOURCE)?.features.map((f) => f.properties.level), [5, 2]);
    assert.equal(stand.shown.get(WINTER_MARKS_LAYER), "visible");
    await screen.unmount();
    assert.equal(stand.shown.get(WINTER_MARKS_LAYER), "none");
  });
});

test("a ride's map moving inside the box asked does not ask again; leaving it does, and so does a report just sent", async () => {
  const stand = standInMap();
  await withReports(async (asked) => {
    await render(h(WinterMarks, { getMap: () => stand.map as never }));
    await settle();
    assert.equal(asked.length, 1);
    stand.moveTo({ west: -77.11, east: -77.01, south: 38.86, north: 38.96 });
    await settle();
    assert.equal(asked.length, 1);
    stand.moveTo({ west: -76.6, east: -76.5, south: 39.2, north: 39.3 });
    await settle();
    assert.equal(asked.length, 2);
    window.dispatchEvent(new Event(WINTER_SENT_EVENT));
    await settle();
    assert.equal(asked.length, 3);
  });
});

test("in a DC snow storm every tracked street has a shadow under its stress colour, and white snowflakes over it denser the less it is plowed; hidden once the storm is over", async () => {
  const stand = standInMap();
  stand.layers.set(ROUTE_BOTTOM_LAYER, { id: ROUTE_BOTTOM_LAYER });
  stand.layers.set(CHOICE_CASING_LAYER, { id: CHOICE_CASING_LAYER });
  stand.layers.set(CLOSURE_LINE_LAYERS[0], { id: CLOSURE_LINE_LAYERS[0] });
  stand.layers.set("stress-1", { id: "stress-1" });
  let now = STORM;
  await withReports(async () => {
    const screen = await render(h(WinterMarks, { getMap: () => stand.map as never }));
    for (let i = 0; i < 20 && !stand.layers.has(PLOW_SHADOW_LAYER); i += 1) await settle();
    // The shadow under the stress colour; the flakes over it, under the closures, which sit under the street names.
    assert.equal(stand.layers.get(PLOW_SHADOW_LAYER)?.before, "stress-1");
    assert.equal(stand.layers.get(PLOW_SHADOW_LAYER)?.filter, undefined, "every tracked street has the shadow");
    // The shadow shows beside the widest stress line at every zoom: "just a shadow means tracked and plowed".
    const widest = Math.max(...Object.keys(PALETTES).flatMap((palette) => [false, true].flatMap((strong) => tiersFor(palette, strong, false).map((tier: never) => ringWidth(tier)))));
    const stops = PLOW_SHADOW_WIDTH.slice(3) as number[];
    for (let i = 1; i < stops.length; i += 2) assert.ok((stops[i] - widest) / 2 >= PLOW_SHADOW_BAND, `zoom ${stops[i - 1]}: ${stops[i]} px beside ${widest}`);
    for (const id of plowLayerIds()) {
      assert.equal(stand.shown.get(id), "visible", id);
      if (id !== PLOW_SHADOW_LAYER) assert.equal(stand.layers.get(id)?.before, CLOSURE_LINE_LAYERS[0], id);
      // Zoomed out the flakes would bury the stress colours.
      assert.equal(stand.layers.get(id)?.minzoom, PLOW_MIN_ZOOM, id);
    }
    assert.ok(stand.images.has(PLOW_FLAKE_ICON));
    const states = (stand.sources.get(PLOW_SOURCE)?.features ?? []).map((f) => (f.properties as unknown as { state: string }).state);
    assert.deepEqual(states, ["plowed", "plowed", "partial", "unplowed"]);
    // Flakes per 100 px of street, by state: none plowed (only the shadow), a scatter partly plowed, dense not started.
    const per100 = (state: string) => PLOW_FLAKE_LAYERS.filter((l) => l.state === state).reduce((n, l) => n + 100 / l.spacing, 0);
    assert.equal(per100("plowed"), 0);
    assert.ok(per100("partial") > 0 && per100("unplowed") > 7 * per100("partial"));
    // Each layer's flakes at least an icon apart (11 px at zoom 16), so the stress colour shows between them.
    for (const layer of PLOW_FLAKE_LAYERS) assert.ok(layer.spacing >= 11, layer.id);
    const wash = (stand.layers.get(PLOW_AREA_LAYER)?.paint as Record<string, unknown[]>)["fill-opacity"];
    assert.ok((wash[3] as number) < (wash[5] as number) && (wash[5] as number) < (wash[6] as number), "an area's wash darker the less plowed");
    // The key on the map says what the marks mean (the owner, 2026-12-11).
    const key = [...stand.controls].map((c) => c.onAdd().textContent ?? "").join(" ");
    assert.match(key, /Not plowed yet/);
    assert.match(key, /Plowed/);
    now = NO_STORM;
    window.dispatchEvent(new Event(WINTER_SENT_EVENT));
    for (let i = 0; i < 20 && stand.shown.get(PLOW_SHADOW_LAYER) !== "none"; i += 1) await settle();
    for (const id of plowLayerIds()) assert.equal(stand.shown.get(id), "none", id);
    assert.ok(![...stand.controls].some((c) => /Plowed/.test(c.onAdd().textContent ?? "")), "the plow rows go with the storm");
    await screen.unmount();
  }, () => now);
});

test("the snowflake is white and dark slate, so it shows on both maps", () => {
  for (const icon of [plowFlakeIcon(2)]) {
    const colours = new Set<string>();
    for (let i = 0; i < icon.data.length; i += 4) if (icon.data[i + 3] === 255) colours.add(`${icon.data[i]},${icon.data[i + 1]},${icon.data[i + 2]}`);
    assert.ok(colours.has("255,255,255"));
    assert.ok(colours.has("51,65,85"));
  }
});

test("between storms the plow status is asked and nothing of it is drawn", async () => {
  const stand = standInMap();
  await withReports(async (_asked, plowAsked) => {
    await render(h(WinterMarks, { getMap: () => stand.map as never }));
    for (let i = 0; i < 20 && plowAsked.length === 0; i += 1) await settle();
    await settle();
    assert.equal(plowAsked.length, 1);
    assert.ok(![...stand.layers.keys()].some((id) => id.startsWith("plow-status")));
  });
});

test("a wide view answered for a narrower box is asked again once the view leaves that box", async () => {
  const stand = standInMap();
  await withReports(async (_asked, plowAsked) => {
    await render(h(WinterMarks, { getMap: () => stand.map as never }));
    for (let i = 0; i < 20 && plowAsked.length === 0; i += 1) await settle();
    await settle();
    // Inside the padded box asked, but past the narrower box answered.
    stand.moveTo({ west: -77.12, east: -77.02, south: 38.85, north: 38.95 });
    await settle();
    assert.equal(plowAsked.length, 2);
  }, () => ({ ...STORM, box: [-77.11, 38.84, -76.99, 38.96] }));
});

test("the plow status is asked for the box, keeps the box answered, and a failure is nothing rather than an error", async () => {
  const asked: string[] = [];
  const ok = (async (url: string) => {
    asked.push(String(url));
    return new Response(JSON.stringify({ ...STORM, box: [-77.1, 38.85, -77.0, 38.95] }), { status: 200 });
  }) as typeof fetch;
  const box = { west: -77.2, south: 38.8, east: -76.9, north: 39 };
  assert.deepEqual(await loadPlowStatus("https://x.test", box, ok), { ...STORM, box: [-77.1, 38.85, -77.0, 38.95] });
  assert.match(asked[0], /\/api\/plowed-streets\?west=-77\.200&south=38\.800&east=-76\.900&north=39\.000$/);
  assert.equal(await loadPlowStatus("https://x.test", box, (async () => new Response("", { status: 500 })) as typeof fetch), null);
  assert.equal(await loadPlowStatus("https://x.test", box, (async () => new Response("{}", { status: 200 })) as typeof fetch), null);
});
