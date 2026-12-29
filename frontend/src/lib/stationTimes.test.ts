import { test } from "node:test";
import assert from "node:assert/strict";
import type { StationLineTime, StationLive, StationTimes } from "./api.ts";
import {
  SCHEDULED_WORD,
  ARRIVALS_TTL_MS,
  TIMES_TTL_MS,
  cachedStationTimes,
  clearStationTimes,
  liveRows,
  requestStationTimes,
  stationCardRows,
  shownLines,
  stationTimeRows,
  stationTimesUrl,
} from "./stationTimes.ts";

const line = (over: Partial<StationLineTime>): StationLineTime => ({
  system: "Metro",
  line: "Red Line",
  station: "Union Station",
  kind: "every",
  every_min: 8,
  toward: null,
  time: null,
  at: null,
  today: true,
  ...over,
});

test("a frequent line says its interval, scheduled, with its emoji shown and words said", () => {
  const [row] = stationTimeRows([line({})]);
  assert.equal(row.shown, "🔴 Red Line: every 8 min, scheduled");
  assert.equal(row.spoken, "Red Line every 8 minutes, scheduled");
  const [light] = stationTimeRows([line({ system: "Light RailLink", line: "Light RailLink", every_min: 15 })]);
  assert.equal(light.shown, "🚈 Light RailLink: every 15 min, scheduled");
  const [subway] = stationTimeRows([line({ system: "Metro SubwayLink", line: "Metro SubwayLink", every_min: 1 })]);
  assert.equal(subway.spoken, "Metro SubwayLink every 1 minute, scheduled");
});

test("a commuter line says its next train each way on its own line, with the destination and time", () => {
  const rows = stationTimeRows([
    line({ system: "MARC", line: "Penn Line", kind: "next", every_min: null, toward: "Baltimore Penn Station", time: "5:42 pm" }),
    line({ system: "MARC", line: "Penn Line", kind: "next", every_min: null, toward: "Union Station MARC", time: "6:10 pm" }),
    line({ system: "VRE", line: "Manassas Line", kind: "next", every_min: null, toward: "Broad Run", time: "6:05 pm" }),
  ]);
  assert.deepEqual(
    rows.map((r) => r.shown),
    ["🚆Penn to Baltimore Penn Station 5:42 pm, scheduled", "🚆Penn to Union Station 6:10 pm, scheduled", "🚆Manassas to Broad Run 6:05 pm, scheduled"],
  );
  assert.equal(rows[0].spoken, "MARC Penn Line to Baltimore Penn Station 5:42 pm, scheduled");
  assert.equal(rows[2].spoken, "VRE Manassas Line to Broad Run 6:05 pm, scheduled");
});

test("no more trains is said plainly, and a line not running today says so", () => {
  const rows = stationTimeRows([
    line({ system: "MARC", line: "Penn Line", kind: "next", every_min: null, toward: "Perryville", time: "11:02 pm" }),
    line({ system: "MARC", line: "Penn Line", kind: "none", every_min: null, toward: "Union Station" }),
    line({ system: "MARC", line: "Camden Line", kind: "none", every_min: null, today: false }),
    line({ kind: "none", every_min: null, toward: "Glenmont" }),
  ]);
  assert.deepEqual(
    rows.map((r) => r.shown),
    [
      "🚆Penn to Perryville 11:02 pm, scheduled",
      "🚆Penn to Union Station: no more trains today",
      "🚆Camden: no trains today",
      "🔴 Red Line: to Glenmont: no more trains today",
    ],
  );
  assert.equal(rows[2].spoken, "MARC Camden Line: no trains today");
  // A time is never shown without the word.
  for (const row of rows) if (/\d:\d\d/.test(row.shown)) assert.ok(row.shown.endsWith(SCHEDULED_WORD));
});

test("the map's toggles decide which systems' lines a card shows", () => {
  const lines = [line({}), line({ system: "MARC", line: "Penn Line" }), line({ system: "VRE", line: "Manassas Line" })];
  assert.deepEqual(
    shownLines(lines, { metro: false, marc: true }).map((l) => l.system),
    ["MARC", "VRE"],
  );
  assert.deepEqual(
    shownLines(lines, { metro: true, marc: false }).map((l) => l.system),
    ["Metro", "VRE"],
  );
});

test("a station's times are asked for once a minute, and none where the server has no timetable", async () => {
  clearStationTimes();
  const asked: string[] = [];
  const answer = { service_day: "2026-10-12", source: "scheduled", lines: [line({})] };
  const ok = async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify(answer), { status: 200 });
  };
  const point: [number, number] = [-77.0063, 38.8973];
  assert.equal(stationTimesUrl(point), "/api/transit/station-times?lon=-77.00630&lat=38.89730");
  const first = await requestStationTimes(point, { fetchImpl: ok, nowMs: 0 });
  assert.equal(first?.lines.length, 1);
  await requestStationTimes(point, { fetchImpl: ok, nowMs: TIMES_TTL_MS - 1 });
  assert.equal(asked.length, 1);
  assert.equal(cachedStationTimes(point, TIMES_TTL_MS + 1), undefined);
  // 503 (no timetable): no times, remembered for the minute.
  const busy = async () => new Response("{}", { status: 503 });
  assert.equal(await requestStationTimes(point, { fetchImpl: busy, nowMs: TIMES_TTL_MS + 1 }), null);
  assert.equal(cachedStationTimes(point, TIMES_TTL_MS + 2), null);
  // A body that is not times is none.
  clearStationTimes();
  const odd = async () => new Response(JSON.stringify({ lines: [{ kind: "soon" }] }), { status: 200 });
  assert.equal(await requestStationTimes(point, { fetchImpl: odd, nowMs: 0 }), null);
  clearStationTimes();
});

test("times kept from ahead of the clock (a simulated ride's) are asked for again once it is back", async () => {
  clearStationTimes();
  const point: [number, number] = [-77.02, 38.9];
  let calls = 0;
  const none = async () => ((calls += 1), { ok: false, status: 503, json: async () => null }) as unknown as Response;
  await requestStationTimes(point, { fetchImpl: none, nowMs: 45 * 60_000 });
  await requestStationTimes(point, { fetchImpl: none, nowMs: 0 });
  assert.equal(calls, 2);
  clearStationTimes();
});

test("an answer with live arrivals is asked for again after 15 s, as the server lets the browser keep it", async () => {
  clearStationTimes();
  const asked: string[] = [];
  const answer = { service_day: "2026-10-12", source: "scheduled", lines: [line({})], arrivals: [{ system: "Ride On", line: "46", toward: null, minutes: [3], at: [1000], times: ["5:42 pm"], credit: "Data: Ride On" }] };
  const ok = async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify(answer), { status: 200 });
  };
  const point: [number, number] = [-77.12, 39.05];
  await requestStationTimes(point, { fetchImpl: ok, nowMs: 0, bus: true });
  assert.notEqual(cachedStationTimes(point, ARRIVALS_TTL_MS - 1, true), undefined);
  assert.equal(cachedStationTimes(point, ARRIVALS_TTL_MS + 1, true), undefined);
  await requestStationTimes(point, { fetchImpl: ok, nowMs: ARRIVALS_TTL_MS + 1, bus: true });
  assert.equal(asked.length, 2);
  clearStationTimes();
});

// The station's card is rendered in stationCard.test.tsx, the road panel's nearby station in roadInfoStation.test.tsx.

const LIVE: StationLive = {
  station: "Union Station",
  trains: [
    { line: "Red Line", toward: "Glenmont", minutes: [0], when: "boarding" },
    { line: "Red Line", toward: "Shady Grove", minutes: [1, 9], when: "1 min, 9 min" },
  ],
  elevators: [{ words: "Elevator out at Union Station: carry your bike on the stairs.", where: "Street to mezzanine" }],
  alerts: ["Red Line: Trains single tracking between Takoma and Silver Spring."],
  credit: "Data: WMATA",
  as_of: "2026-10-15T08:00:00-04:00",
};

test("a Metro line's live trains replace its timetable row, marked live, with WMATA's credit last", () => {
  const times: StationTimes = {
    service_day: "2026-10-15",
    source: "scheduled",
    lines: [line({}), line({ system: "MARC", line: "Penn Line", kind: "next", every_min: null, toward: "Perryville", time: "5:42 pm" })],
    live: LIVE,
  };
  const rows = stationCardRows(times, { metro: true, marc: true });
  assert.deepEqual(
    rows.map((r) => r.shown),
    [
      "⚠️ Elevator out at Union Station: carry your bike on the stairs.",
      "🔴 Red Line: to Glenmont boarding, live",
      "🔴 Red Line: to Shady Grove 1 min, 9 min, live",
      "🚆Penn to Perryville 5:42 pm, scheduled",
      "⚠️ Red Line: Trains single tracking between Takoma and Silver Spring.",
      "Data: WMATA",
    ],
  );
  assert.equal(rows[2].spoken, "Red Line to Shady Grove 1 minute, 9 minutes, live");
  // Every time is labelled: live or scheduled.
  for (const row of rows) if (/\d min|\d:\d\d/.test(row.shown) && !row.shown.startsWith("⚠️")) assert.match(row.shown, /(live|scheduled)$/);
});

test("with no live reading, or Metro hidden, the card is the timetable's", () => {
  const times: StationTimes = { service_day: "2026-10-15", source: "scheduled", lines: [line({})], live: null };
  assert.deepEqual(
    stationCardRows(times, { metro: true, marc: true }).map((r) => r.shown),
    ["🔴 Red Line: every 8 min, scheduled"],
  );
  assert.deepEqual(stationCardRows({ ...times, live: LIVE }, { metro: false, marc: true }), []);
  assert.deepEqual(liveRows(null), []);
  assert.deepEqual(stationCardRows(null, { metro: true, marc: true }), []);
});

test("one end from both tracks reads as one row's end (2026-11-08: live trains now come by track)", () => {
  const rows = liveRows({
    station: "Shady Grove",
    trains: [
      { line: "Red Line", toward: "Glenmont", track: "A15:1", minutes: [3], when: "3 min" },
      { line: "Red Line", toward: "Glenmont", track: "A15:2", minutes: [9], when: "9 min" },
    ],
    elevators: [],
    alerts: [],
    credit: "Data: WMATA",
    as_of: "2026-11-08T18:00:00",
  });
  assert.equal(rows[0].shown.match(/to Glenmont/g)?.length, 1);
  assert.match(rows[0].shown, /to Glenmont 3 min, 9 min/);
});

test("a request that never answers is waited for half a minute, then asked again", async () => {
  clearStationTimes();
  const point: [number, number] = [-77.01, 38.91];
  let asked = 0;
  const hung = () => ((asked += 1), new Promise<never>(() => {}));
  void requestStationTimes(point, { fetchImpl: hung, nowMs: 0 });
  void requestStationTimes(point, { fetchImpl: hung, nowMs: TIMES_TTL_MS - 1 });
  assert.equal(asked, 1, "shared");
  void requestStationTimes(point, { fetchImpl: hung, nowMs: TIMES_TTL_MS });
  assert.equal(asked, 2);
  clearStationTimes();
});
