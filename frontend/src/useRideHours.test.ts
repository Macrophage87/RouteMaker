// The ride weather hours asked of the server, with the line's denser samples for the tide check (Stephen 2026-12-05:
// "Add tides, which matters for some rides close to the coast, but these are minor").
import { test } from "node:test";
import assert from "node:assert/strict";
import { fetchHours } from "./useRideHours.ts";
import { shorePoints, type LinePoint } from "./lib/rideWeather.ts";

const POINTS: LinePoint[] = [{ lon: -77.05, lat: 38.95, alongM: 0, seconds: 0, bearing: 0 }];

test("shore samples go with the points, and the tide's station is read as metres along the line", async () => {
  // About 11 km north to south.
  const line = [
    [-77.02, 38.97],
    [-77.02, 38.87],
  ];
  const shore = shorePoints(line);
  assert.ok(shore.length > 20 && shore.length <= 300);
  assert.ok(shore.every((p, i) => i === 0 || p.alongM > shore[i - 1].alongM));
  let sent: { points?: unknown; shore?: number[][] } = {};
  const post = (async (_url: string, init: { body: string }) => {
    sent = JSON.parse(init.body);
    return new Response(JSON.stringify({ cells: [], at: [0], checked: 1, unchecked: [], tide: { station: "Washington", at: 3, events: [{ t: 5, high: true }, { t: "x" }] } }));
  }) as unknown as typeof fetch;
  const report = await fetchHours("https://example.test", POINTS, post, 1000, shore);
  assert.equal(sent.shore?.length, shore.length);
  assert.equal(report?.tide?.alongM, shore[3].alongM);
  assert.equal(report?.tide?.station, "Washington");
});

test("without shore samples nothing extra is sent and there is no tide", async () => {
  let sent: Record<string, unknown> = {};
  const post = (async (_url: string, init: { body: string }) => {
    sent = JSON.parse(init.body);
    return new Response(JSON.stringify({ cells: [], at: [0], checked: 1, unchecked: [] }));
  }) as unknown as typeof fetch;
  const report = await fetchHours("https://example.test", POINTS, post);
  assert.deepEqual(Object.keys(sent), ["points"]); // JSON leaves an undefined shore out
  assert.equal(report?.tide, null);
});
