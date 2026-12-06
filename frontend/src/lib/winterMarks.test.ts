import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement as h } from "react";
import { WinterMarks } from "../app/WinterMarks.ts";
import { render } from "../testSupport/render.ts";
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

test("mounted, the reports in view are drawn on the map as badges by level", async () => {
  const sources = new Map<string, { features: { properties: { level: number } }[] }>();
  const layers = new Map<string, Record<string, unknown>>();
  const images = new Set<string>();
  const map = {
    getBounds: () => ({ getWest: () => -77.1, getEast: () => -77.0, getSouth: () => 38.85, getNorth: () => 38.95 }),
    on: () => {},
    off: () => {},
    hasImage: (id: string) => images.has(id),
    addImage: (id: string) => void images.add(id),
    getSource: () => undefined,
    addSource: (id: string, source: { data: never }) => void sources.set(id, source.data),
    getLayer: (id: string) => layers.get(id),
    addLayer: (layer: { id: string }) => void layers.set(layer.id, layer),
    setLayoutProperty: () => {},
  };
  const real = globalThis.fetch;
  globalThis.fetch = (async () => new Response(JSON.stringify({ reports: MARKS }), { status: 200 })) as typeof fetch;
  try {
    await render(h(WinterMarks, { getMap: () => map as never }));
    for (let i = 0; i < 20 && !layers.has(WINTER_MARKS_LAYER); i += 1) await new Promise((r) => setTimeout(r, 10));
  } finally {
    globalThis.fetch = real;
  }
  assert.deepEqual([...images].sort(), [1, 2, 3, 4, 5].map((n) => `winter-report-${n}`));
  assert.deepEqual(sources.get(WINTER_MARKS_SOURCE)?.features.map((f) => f.properties.level), [5, 2]);
  assert.ok(layers.has(WINTER_MARKS_LAYER));
});
