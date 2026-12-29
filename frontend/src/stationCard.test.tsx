// A station's card on the map, as the rider sees it (railInteraction.ts): opened for a Metro station and for a stop of
// the transit layer's other systems (lib/transitStops.ts), against a stand-in map (the real one needs WebGL), with the
// card's own MapLibre popup. Replaces the card's source-text checks in lib/stationTimes.test.ts.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as maplibregl from "maplibre-gl";
import { click, renderHtml, spokenText } from "./testSupport/render.ts";
import { attachRailInteraction } from "./railInteraction.ts";
import { cachedStationTimes, clearStationTimes } from "./lib/stationTimes.ts";
import { stopFeatures, type MapStop } from "./lib/transitStops.ts";
import type { LonLat } from "./lib/geo.ts";
import type { Station, StationRole } from "./lib/railStations.ts";

const UNION: Station = { id: "metro-A99", name: "Union Station", point: [-77.0063, 38.8973], metro: ["red"], penn: false, elevators: [[-77.0062, 38.8972]], osmElevators: [], entrances: [] };
const SQUARE: Station = { id: "stop:r:-80.0046,40.4339", name: "Station Square", point: [-80.0046, 40.4339], metro: [], penn: false, elevators: [], osmElevators: [], entrances: [], system: "PRT Light Rail" };
const POLE: Station = { id: "stop:b:-77.12,39.05", name: "Rockville Pike & Edson Ln", point: [-77.12, 39.05], metro: [], penn: false, elevators: [], osmElevators: [], entrances: [], system: "Ride On", bus: true };

function standInMap(container: HTMLElement) {
  const map = {
    on: () => map,
    off: () => map,
    once: () => map,
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    getLayer: () => undefined,
    getZoom: () => 14,
    queryRenderedFeatures: () => [],
    project: () => new maplibregl.Point(100, 100),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 800, height: 600 } },
  };
  return map as unknown as maplibregl.Map;
}

async function openCard(
  station: Station,
  answer: unknown,
  status = 200,
  closedReason: (station: Station) => string | null = () => null,
  more: Partial<Parameters<typeof attachRailInteraction>[1]> & { pans?: unknown[] } = {},
) {
  clearStationTimes();
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(url);
    return typeof answer === "function" ? answer() : new Response(JSON.stringify(answer), { status });
  }) as typeof fetch;
  const screen = await renderHtml("");
  const placed: Array<{ role: StationRole; point: LonLat; name: string }> = [];
  const map = standInMap(screen.container) as unknown as Record<string, unknown>;
  // The card's pans into the room the panel leaves (lib/popupFit.ts), recorded.
  map.panBy = (by: unknown) => (more.pans?.push(by), map);
  const rail = attachRailInteraction(map as unknown as maplibregl.Map, {
    station: () => station,
    stations: [],
    pennColour: "#8a6500",
    visibility: () => ({ metro: true, marc: true }),
    pointCount: () => 1,
    closedReason,
    onStationPoint: (role, point, place) => placed.push({ role, point, name: place.name }),
    ...more,
  });
  rail.openCard({ hit: { id: station.id }, station });
  // The times' code loads with the first card (railInteraction.ts loadTimes), then they are asked for.
  for (let i = 0; i < 100 && asked.length === 0; i++) await new Promise((resolve) => setTimeout(resolve, 10));
  await new Promise((resolve) => setTimeout(resolve, 0));
  return { screen, asked, placed, rail };
}

const TIMES = (system: string, mode: string, line: string, toward: string) => ({
  service_day: "2026-12-18",
  source: "scheduled",
  lines: [{ system, mode, line, station: "x", kind: "next", every_min: null, toward, time: "5:42 pm", at: null, today: true }],
});

test("a Metro station's card says its lines, its times (emoji hidden, words said) and its elevator", async () => {
  const { screen, asked } = await openCard(UNION, { service_day: "2026-12-18", source: "scheduled", lines: [{ system: "Metro", mode: "metro", line: "Red Line", station: "Union Station", kind: "every", every_min: 8, toward: null, time: null, at: null, today: true }] });
  assert.deepEqual(asked, ["/api/transit/station-times?lon=-77.00630&lat=38.89730"]);
  const times = screen.get("list", "Trains");
  assert.equal(spokenText(times), "Red Line every 8 minutes, scheduled");
  assert.match(screen.text(), /Red line/);
  assert.match(screen.text(), /Bike way in: elevator\./);
  // Nothing new to press in the times.
  assert.equal(times.querySelectorAll("button, input").length, 0);
});

test("another system's station: named by its system, its times, and Start here puts the point on it", async () => {
  const { screen, asked, placed } = await openCard(SQUARE, TIMES("PRT Light Rail", "light-rail", "RED", "South Hills Village"));
  assert.deepEqual(asked, ["/api/transit/station-times?lon=-80.00460&lat=40.43390"]);
  assert.match(screen.text(), /Station Square\s*PRT Light Rail/);
  assert.equal(spokenText(screen.get("list", "Trains")), "PRT Light Rail RED to South Hills Village 5:42 pm, scheduled");
  // No ways in are known: nothing said about elevators.
  assert.doesNotMatch(screen.text(), /elevator|entrance/i);
  await click(screen.button("Start here"));
  assert.deepEqual(placed, [{ role: "start", point: SQUARE.point, name: "Station Square" }]);
});

// The owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those colors" (PRT's own feed's colours).
test("a T station's card has its lines' colour chips, as Metro's, and names each line plainly: Red Line", async () => {
  const station = stopCard({ system: "PRT Light Rail", name: "Steel Plaza", lon: -79.9966, lat: 40.4405, bus: false, colors: ["#FB1303", "#00E9FF", "#DBDBDB"] });
  const line = (name: string, color: string | null) => ({ system: "PRT Light Rail", mode: "light-rail", line: name, station: "x", kind: "every", every_min: 10, toward: null, time: null, at: null, today: true, color });
  const { screen } = await openCard(station, { service_day: "2026-12-18", source: "scheduled", lines: [line("Red Line", "#FB1303"), line("Silver Line", "#DBDBDB"), line("Monongahela Incline", null)] });
  assert.match(screen.text(), /Steel Plaza\s*PRT Light Rail/);
  const times = screen.get("list", "Trains");
  assert.deepEqual(
    [...times.querySelectorAll("li")].map(spokenText),
    ["Red Line every 10 minutes, scheduled", "Silver Line every 10 minutes, scheduled", "PRT Light Rail Monongahela Incline every 10 minutes, scheduled"],
  );
  assert.match(times.textContent ?? "", /Red Line: every 10 min/);
  assert.doesNotMatch(times.textContent ?? "", /PRT Light Rail Red|🚈 PRT Light Rail Silver/);
  // A chip per coloured line in the times; the station's own row has its three lines' chips.
  const chips = (root: Element) => [...root.querySelectorAll<HTMLElement>(".station-swatch")].map((chip) => chip.style.backgroundColor.toLowerCase());
  assert.deepEqual(chips(times), ["#fb1303", "#dbdbdb"]);
  assert.deepEqual(chips(screen.container).slice(0, 3), ["#fb1303", "#00e9ff", "#dbdbdb"]);
  // The chips are hidden from a screen reader: the line's name says it.
  assert.ok([...screen.container.querySelectorAll(".station-swatch")].every((chip) => chip.closest("[aria-hidden=true]")));
});

test("a bus stop's card asks for its buses and says them as buses", async () => {
  const { screen, asked } = await openCard(POLE, TIMES("Ride On", "bus", "46", "Medical Center"));
  assert.deepEqual(asked, ["/api/transit/station-times?lon=-77.12000&lat=39.05000&bus=1"]);
  assert.match(screen.text(), /Rockville Pike & Edson Ln\s*Ride On/);
  // A bus stop's times are its buses, not "Trains".
  assert.equal(spokenText(screen.get("list", "Buses")), "bus 46 to Medical Center 5:42 pm, scheduled");
  assert.equal(screen.all("list", "Trains").length, 0);
});

test("a dock's card asks for its ferries, its Timetable too; a train station at the same point still asks for trains", async () => {
  const dock = stopCard({ system: "Harbor Ferry", name: "Pier 1", lon: -74, lat: 40.7, bus: false, ferry: true });
  const { screen, asked } = await openCard(dock, TIMES("Harbor Ferry", "ferry", "Point", "Island"));
  assert.deepEqual(asked, ["/api/transit/station-times?lon=-74.00000&lat=40.70000&ferry=1"]);
  assert.equal(spokenText(screen.get("list", "Ferries")), "Harbor Ferry Point to Island 5:42 pm, scheduled");
  await click(screen.button("Timetable"));
  await until(() => asked.length === 2);
  assert.equal(asked[1], "/api/transit/station-times?lon=-74.00000&lat=40.70000&ferry=1&all=1");
  // The dock's kept answer is not the station's.
  assert.ok(cachedStationTimes(dock.point, undefined, false, true));
  assert.equal(cachedStationTimes(dock.point), undefined);
  const station = await openCard({ ...dock, id: "stop:r:-74,40.7", ferry: undefined }, TIMES("Shore Rail", "rail", "Shore", "Inland"));
  assert.deepEqual(station.asked, ["/api/transit/station-times?lon=-74.00000&lat=40.70000"]);
});

// The owner, 2026-12-20: "When pressing the bus stop, look up the live data" (core.live_arrivals, v0.46.0).
const ARRIVAL = (line: string, toward: string | null, minutes: number[], credit = "Data: Ride On") => ({ system: "Ride On", mode: "bus", line, toward, minutes, times: minutes.map(() => "5:40 pm"), color: null, credit });

test("a bus stop's card says its live buses marked live, keeps the timetable for a line with none, and credits the feed", async () => {
  const scheduled = TIMES("Ride On", "bus", "46", "Medical Center");
  const answer = {
    ...scheduled,
    lines: [...scheduled.lines, { ...scheduled.lines[0], line: "55", toward: "Germantown", credit: "Ride On GTFS (scheduled times)" }],
    arrivals: [ARRIVAL("46", "Medical Center", [0, 12]), ARRIVAL("46", null, [7])],
  };
  const { screen, asked } = await openCard(POLE, answer);
  // One request, as before: nothing new is asked for, and nothing new to press.
  assert.equal(asked.length, 1);
  const list = screen.get("list", "Buses");
  assert.equal(list.querySelectorAll("button, input").length, 0);
  const rows = [...list.querySelectorAll("li")].map(spokenText);
  // The time the feed gives no way for is the stop's one way's (its buses all go to Medical Center here).
  assert.deepEqual(rows, [
    "bus 46 to Medical Center now, 7 minutes, 12 minutes, live",
    "bus 55 to Germantown 5:42 pm, scheduled",
    "Data: Ride On",
    "Ride On GTFS (scheduled times)",
  ]);
  // Line 46's timetable row is not said twice.
  assert.doesNotMatch(spokenText(list), /Medical Center 5:42 pm/);
  assert.match(list.textContent ?? "", /🚌46 to Medical Center now, 7 min, 12 min · live/);
});

// An answer with no `arrivals` at all (an older server) is the bus-stop test above.
test("a line's way with no live times keeps its timetable time, beside the way that has them", async () => {
  const scheduled = TIMES("Ride On", "bus", "46", "Medical Center");
  const answer = {
    ...scheduled,
    lines: [...scheduled.lines, { ...scheduled.lines[0], toward: "Silver Spring", time: "5:50 pm" }],
    arrivals: [ARRIVAL("46", "Medical Center", [3])],
  };
  const { screen } = await openCard(POLE, answer);
  const rows = [...screen.get("list", "Buses").querySelectorAll("li")].map(spokenText);
  assert.deepEqual(rows, ["bus 46 to Medical Center 3 minutes, live", "bus 46 to Silver Spring 5:50 pm, scheduled", "Data: Ride On"]);
});

test("with two ways here, a live time the feed names no way for is said apart, and the timetable stays", async () => {
  const scheduled = TIMES("Ride On", "bus", "46", "Medical Center");
  const answer = {
    ...scheduled,
    lines: [...scheduled.lines, { ...scheduled.lines[0], toward: "Silver Spring", time: "5:50 pm" }],
    arrivals: [ARRIVAL("46", null, [4])],
  };
  const { screen } = await openCard(POLE, answer);
  const rows = [...screen.get("list", "Buses").querySelectorAll("li")].map(spokenText);
  assert.deepEqual(rows, ["bus 46: 4 minutes, live", "bus 46 to Medical Center 5:42 pm, scheduled", "bus 46 to Silver Spring 5:50 pm, scheduled", "Data: Ride On"]);
});

test("a live time is counted when the card is drawn, from the arrival's own time, not the minutes the server sent", async () => {
  const nowS = Date.now() / 1000;
  const arrival = { ...ARRIVAL("46", "Medical Center", [9, 20]), at: [nowS + 5 * 60 + 30, nowS + 16 * 60 + 30] };
  // A bus gone two minutes since the answer was made is left out.
  const gone = { ...ARRIVAL("46", "Medical Center", [0]), at: [nowS - 120] };
  const { screen } = await openCard(POLE, { ...TIMES("Ride On", "bus", "46", "Medical Center"), arrivals: [gone, arrival] });
  assert.equal(spokenText(screen.get("list", "Buses").querySelector("li")!), "bus 46 to Medical Center 5 minutes, 16 minutes, live");
});

test("live arrivals all past by the time the card is drawn leave it on the timetable", async () => {
  const gone = { ...ARRIVAL("46", "Medical Center", [1]), at: [Date.now() / 1000 - 300] };
  const { screen } = await openCard(POLE, { ...TIMES("Ride On", "bus", "46", "Medical Center"), arrivals: [gone] });
  assert.equal(spokenText(screen.get("list", "Buses")), "bus 46 to Medical Center 5:42 pm, scheduled");
});

test("live arrivals that cannot be read leave the card on the timetable", async () => {
  const scheduled = TIMES("Ride On", "bus", "46", "Medical Center");
  const { screen } = await openCard(POLE, { ...scheduled, arrivals: [{ system: "Ride On", line: "46", minutes: "soon" }, { ...ARRIVAL("46", null, []) }] });
  assert.equal(spokenText(screen.get("list", "Buses")), "bus 46 to Medical Center 5:42 pm, scheduled");
  assert.doesNotMatch(screen.text(), /\blive\b/);
});

test("a rail station's live arrivals keep its line's colour chip", async () => {
  const station = stopCard({ system: "PRT Light Rail", name: "Steel Plaza", lon: -79.9966, lat: 40.4405, bus: false, colors: ["#FB1303"] });
  const line = { system: "PRT Light Rail", mode: "light-rail", line: "Red Line", station: "x", kind: "every", every_min: 10, toward: null, time: null, at: null, today: true, color: "#FB1303" };
  const live = { system: "PRT Light Rail", mode: "light-rail", line: "Red Line", toward: "South Hills Village", minutes: [4], times: ["5:46 pm"], color: "#FB1303", credit: "Data: Pittsburgh Regional Transit" };
  const { screen } = await openCard(station, { service_day: "2026-12-18", source: "scheduled", lines: [line], arrivals: [live] });
  const times = screen.get("list", "Trains");
  assert.deepEqual([...times.querySelectorAll("li")].map(spokenText), ["Red Line to South Hills Village 4 minutes, live", "Data: Pittsburgh Regional Transit"]);
  assert.deepEqual([...times.querySelectorAll<HTMLElement>(".station-swatch")].map((chip) => chip.style.backgroundColor.toLowerCase()), ["#fb1303"]);
});

test("a card says its times are loading until they come, and a hover, which asks for none, never does", async () => {
  let answer: (response: Response) => void = () => undefined;
  const { screen, rail } = await openCard(SQUARE, () => new Promise<Response>((resolve) => (answer = resolve)));
  assert.equal(spokenText(screen.get("list", "Trains")), "Loading times…");
  answer(new Response(JSON.stringify(TIMES("PRT Light Rail", "light-rail", "Red Line", "Downtown"))));
  await until(() => !/Loading/.test(screen.text()));
  assert.equal(spokenText(screen.get("list", "Trains")), "PRT Light Rail Red Line to Downtown 5:42 pm, scheduled");
  rail.closeCard();
  clearStationTimes();
  rail.showHover({ hit: { id: SQUARE.id }, station: SQUARE });
  assert.match(screen.text(), /Station Square/);
  assert.doesNotMatch(screen.text(), /Loading/);
});

test("with no timetable (503) the card shows no times and still offers its actions", async () => {
  const { screen } = await openCard(SQUARE, {}, 503);
  assert.equal(screen.all("list", "Trains").length, 0);
  assert.ok(screen.button("Start here"));
});

test("a closed station keeps its closed words and says no times", async () => {
  const { screen } = await openCard(UNION, TIMES("Metro", "metro", "Red Line", "Glenmont"), 200, () => "no Metro service today");
  assert.match(screen.text(), /Union Station, closed: no Metro service today/);
  assert.equal(screen.all("list", "Trains").length, 0);
});

// The owner, 2026-12-18: stops where a bike may not board are shown too ("there's options that don't require bikes, like
// walk plus transit"), and a bus agency with no stated rule is "Bike rule unclear".
function stopCard(stop: MapStop): Station {
  const { stations } = stopFeatures([stop], []);
  return [...stations.values()][0];
}

test("a station systems share names each on a row with its own colours", async () => {
  const at = { name: "13th St", lon: -75.1625, lat: 39.9522, bus: false };
  const { stations } = stopFeatures([{ ...at, system: "SEPTA L", colors: ["#0097D6"] }, { ...at, system: "SEPTA Trolley", bike: "no", colors: ["#5A960A"], street: true }], []);
  const { screen } = await openCard([...stations.values()][0], TIMES("SEPTA L", "subway", "L1", "Frankford"));
  const rows = [...document.querySelectorAll(".station-lines")];
  assert.deepEqual(rows.map((row) => row.textContent), ["SEPTA L", "SEPTA Trolley · No bikes"]);
  assert.deepEqual(rows.map((row) => row.querySelectorAll(".station-swatch").length), [1, 1]);
  assert.match(screen.text(), /13th St/);
});

test("a stop where bikes may not board says No bikes; one whose agency states no rule says so; one that takes bikes says neither", async () => {
  const at = { name: "Public Square", lon: -77.72, lat: 39.64, bus: true };
  const barred = await openCard(stopCard({ ...at, system: "Washington County Transit", bike: "no" }), TIMES("Washington County Transit", "bus", "West End", "Public Square"));
  assert.match(barred.screen.text(), /Public Square\s*Washington County Transit · No bikes/);
  assert.equal(spokenText(barred.screen.get("list", "Buses")), "bus West End to Public Square 5:42 pm, scheduled");
  const unclear = await openCard(stopCard({ ...at, system: "WinTran", bike: "unclear" }), TIMES("WinTran", "bus", "Trolley", "Old Town"));
  assert.match(unclear.screen.text(), /WinTran · Bike rule unclear/);
  const racked = await openCard(stopCard({ ...at, system: "Ride On", bike: "yes" }), TIMES("Ride On", "bus", "46", "Medical Center"));
  assert.doesNotMatch(racked.screen.text(), /No bikes|Bike rule unclear/);
  assert.match(racked.screen.text(), /Public Square\s*Ride On/);
});

test("a station whose agency bars bikes at some hours says that rule on its card", async () => {
  const rule = "No bikes weekdays into Center City 6–9:30 am or out 4–6:30 pm.";
  const { screen } = await openCard(stopCard({ name: "Paoli", lon: -75.48, lat: 40.04, bus: false, system: "SEPTA Regional Rail", bike: "yes", rule }), TIMES("SEPTA Regional Rail", "rail", "Paoli/Thorndale Line", "Thorndale"));
  assert.match(screen.text(), /Paoli\s*\(?SEPTA Regional Rail · No bikes weekdays into Center City 6–9:30 am or out 4–6:30 pm\)?/);
});

test("a stop's card says its agency's credit under the times, in small text; Metro's timetable adds none", async () => {
  const credit = "Fairfax Connector GTFS (scheduled times). Visit fairfaxconnector.com for more information";
  const times = TIMES("Fairfax Connector", "bus", "401", "Tysons");
  const { screen } = await openCard(POLE, { ...times, lines: times.lines.map((l) => ({ ...l, credit })) });
  const list = screen.get("list", "Buses");
  // The last line of the times, in small text (the credit's class).
  const said = [...list.querySelectorAll("li")].at(-1)!;
  assert.equal(said.className, "station-credit");
  assert.equal(spokenText(said), credit);
  assert.match(spokenText(list), /^bus 401 to Tysons 5:42 pm, scheduled/);
  const metro = await openCard(UNION, { service_day: "2026-12-18", source: "scheduled", lines: [{ system: "Metro", mode: "metro", line: "Red Line", station: "Union Station", kind: "every", every_min: 8, toward: null, time: null, at: null, today: true, credit: "WMATA GTFS (scheduled times)" }] });
  assert.doesNotMatch(metro.screen.text(), /WMATA GTFS/);
});

test("live times that come with terms say so under them, with a link to the terms", async () => {
  const live = (credit: string, rider_terms: string | null) => ({ system: "LocalLink", mode: "bus", line: "22", toward: "Bayview", minutes: [4], times: ["5:42 pm"], credit, rider_terms });
  const times = TIMES("LocalLink", "bus", "22", "Bayview");
  const { screen } = await openCard(POLE, { ...times, lines: [], arrivals: [live("Data: MDOT MTA, Swiftly", "/about/acknowledgements.html#swiftly")] } as never);
  assert.match(spokenText(screen.get("list", "Buses")), /Data: MDOT MTA, Swiftly/);
  assert.equal(screen.get("link", "Using these times means you agree to Swiftly's terms.").getAttribute("href"), "/about/acknowledgements.html#swiftly");
  // During a ride the words are not a link: the page would replace the ride.
  const ride = await openCard(POLE, { ...times, lines: [], arrivals: [live("Data: MDOT MTA, Swiftly", "/about/acknowledgements.html#swiftly")] } as never, 200, () => null, { riding: () => true });
  assert.match(ride.screen.text(), /agree to Swiftly's terms/);
  assert.equal(ride.screen.container.querySelector(".station-credit a"), null);
  // Another agency's live times ask for nothing, and a link elsewhere is never drawn.
  for (const terms of [null, "https://example.com/"]) {
    const plain = await openCard(POLE, { ...times, lines: [], arrivals: [live("Data: Ride On", terms)] } as never);
    assert.match(plain.screen.text(), /Data: Ride On/);
    assert.equal(plain.screen.container.querySelector(".station-credit a"), null);
  }
});

test("a short tap on a bus stop's ring opens its card with any ride type, as a station's does", async () => {
  // The owner, 2026-12-20: "allow a short press to see busses like with the other transit".
  clearStationTimes();
  globalThis.fetch = (async () => new Response(JSON.stringify(TIMES("Ride On", "bus", "46", "Medical Center")), { status: 200 })) as typeof fetch;
  const screen = await renderHtml("");
  const map = standInMap(screen.container) as unknown as Record<string, unknown>;
  map.getLayer = () => ({});
  // The ring under the tap, found only where the tap asks the bus stops' layer.
  map.queryRenderedFeatures = (_box: unknown, options: { layers: string[] }) =>
    options.layers.includes("transit-bus-stops") ? [{ layer: { id: "transit-bus-stops" }, properties: { kind: "station", id: POLE.id } }] : [];
  const rail = attachRailInteraction(map as unknown as maplibregl.Map, {
    station: (id) => (id === POLE.id ? POLE : undefined),
    stations: [],
    pennColour: "#8a6500",
    visibility: () => ({ metro: true, marc: true }),
    pointCount: () => 1,
    onStationPoint: () => {},
  });
  const found = rail.stationAt({ x: 100, y: 100 });
  assert.equal(found?.station.name, "Rockville Pike & Edson Ln");
  rail.openCard(found!);
  await until(() => screen.all("list", "Buses").length === 1 && screen.get("list", "Buses").childElementCount > 0);
  assert.match(screen.text(), /Rockville Pike & Edson Ln\s*Ride On/);
  assert.match(spokenText(screen.get("list", "Buses")), /^bus 46 to Medical Center 5:42 pm/);
});

// The owner, 2026-12-19: "Add the timetables and next train for the commuter rail stops".
const PENN: Station = { id: "marc-penn", name: "Union Station", point: [-77.0063, 38.8973], metro: [], penn: true, elevators: [], osmElevators: [], entrances: [] };
const marcLine = (line: string, toward: string, time: string, departures?: { time: string; toward: string }[]) => ({
  system: "MARC",
  mode: "rail",
  line,
  station: "Union Station MARC",
  kind: "next",
  every_min: null,
  toward,
  time,
  at: null,
  today: true,
  ...(departures ? { departures: departures.map((d) => ({ ...d, at: "2026-12-18T00:00:00-05:00" })) } : {}),
});
const MARC_NOW = { service_day: "2026-12-18", source: "scheduled", lines: [marcLine("Penn Line", "Baltimore Penn Station MARC", "5:42 pm"), marcLine("Camden Line", "Camden Station MARC", "6:10 pm")] };
const MARC_DAY = {
  ...MARC_NOW,
  lines: [
    marcLine("Penn Line", "Baltimore Penn Station MARC", "5:42 pm", [
      { time: "5:42 pm", toward: "Baltimore Penn Station MARC" },
      { time: "6:05 pm", toward: "Perryville MARC" },
      { time: "6:30 pm", toward: "Baltimore Penn Station MARC" },
      { time: "11:40 pm", toward: "Baltimore Penn Station MARC" },
      { time: "12:20 am", toward: "Baltimore Penn Station MARC" },
    ]),
    marcLine("Camden Line", "Camden Station MARC", "6:10 pm", [{ time: "6:10 pm", toward: "Camden Station MARC" }]),
  ],
};

async function until(found: () => boolean) {
  for (let i = 0; i < 100 && !found(); i++) await new Promise((resolve) => setTimeout(resolve, 10));
}

test("a commuter station's card offers its Timetable, asks for today's trains only on press, and lists them by line and way", async () => {
  const { screen, asked } = await openCard(PENN, MARC_NOW);
  // The next trains as before, and nothing more asked for on opening.
  assert.equal(spokenText(screen.get("list", "Trains")), "MARC Penn Line to Baltimore Penn Station 5:42 pm, scheduledMARC Camden Line to Camden Station 6:10 pm, scheduled");
  assert.deepEqual(asked, ["/api/transit/station-times?lon=-77.00630&lat=38.89730"]);
  const button = screen.button("Timetable");
  assert.equal(button.getAttribute("aria-expanded"), "false");
  globalThis.fetch = (async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify(MARC_DAY), { status: 200 });
  }) as typeof fetch;
  await click(button);
  await until(() => screen.all("list", "Today's trains").length === 1);
  assert.equal(asked.at(-1), "/api/transit/station-times?lon=-77.00630&lat=38.89730&all=1");
  assert.equal(button.getAttribute("aria-expanded"), "true");
  const list = screen.get("list", "Today's trains");
  assert.equal(button.getAttribute("aria-controls"), list.id);
  assert.deepEqual(
    [...list.querySelectorAll("li")].map((li) => spokenText(li)),
    [
      "MARC Penn Line to Baltimore Penn Station: 5:42, 6:05 pm (Perryville), 6:30, 11:40 pm, 12:20 am",
      "MARC Camden Line to Camden Station: 6:10 pm",
    ],
  );
  // Shown short, the line in its mark; the list scrolls, so a keyboard reaches it.
  assert.match(list.textContent ?? "", /🚆Penn to Baltimore Penn Station: 5:42, 6:05 pm \(Perryville\), 6:30, 11:40 pm, 12:20 am/);
  assert.equal(list.getAttribute("tabindex"), "0");
  assert.equal(list.getAttribute("aria-busy"), null);
  // Closed again, and opened without asking twice.
  await click(button);
  await until(() => button.getAttribute("aria-expanded") === "false");
  assert.equal(screen.all("list", "Today's trains").length, 0);
  const count = asked.length;
  await click(button);
  await until(() => screen.all("list", "Today's trains").length === 1);
  assert.equal(asked.length, count);
});

test("no Timetable on a Metro station's or a bus stop's card; a timetable that cannot be read says so", async () => {
  const metro = await openCard(UNION, { service_day: "2026-12-18", source: "scheduled", lines: [{ system: "Metro", mode: "metro", line: "Red Line", station: "Union Station", kind: "next", every_min: null, toward: "Glenmont", time: "5:10 am", at: null, today: true }] });
  assert.equal(metro.screen.all("button", "Timetable").length, 0);
  const bus = await openCard(POLE, TIMES("Ride On", "bus", "46", "Medical Center"));
  assert.equal(bus.screen.all("button", "Timetable").length, 0);
  const { screen } = await openCard(PENN, MARC_NOW);
  globalThis.fetch = (async () => new Response("{}", { status: 503 })) as unknown as typeof fetch;
  await click(screen.button("Timetable"));
  await until(() => screen.all("list", "Today's trains").length === 1);
  assert.equal(spokenText(screen.get("list", "Today's trains")), "No timetable.");
});

test("a station the status check finds closed before its times come shows no times and no Timetable", async () => {
  const { screen, asked } = await openCard(PENN, MARC_NOW, 200, () => null, { statusNow: async () => () => "no MARC service today" });
  await until(() => asked.length === 1);
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.match(screen.text(), /Union Station, closed: no MARC service today/);
  assert.equal(screen.all("list", "Trains").length, 0);
  assert.equal(screen.all("button", "Timetable").length, 0);
});

// Were source-text checks in lib/popupFit.test.ts.
test("the station card is fitted into the map's room when it opens, when its times come and when its timetable opens", async () => {
  const pans: unknown[] = [];
  // A panel over the whole map's top: every card is panned down into the room below it.
  const { screen } = await openCard(PENN, MARC_NOW, 200, () => null, { pans, framePadding: () => ({ top: 400, left: 0, bottom: 0, right: 0 }) });
  // Once as it opens, once as it says they are loading, once more as its times come.
  assert.equal(pans.length, 3);
  globalThis.fetch = (async () => new Response(JSON.stringify(MARC_DAY), { status: 200 })) as unknown as typeof fetch;
  await click(screen.button("Timetable"));
  await until(() => screen.all("list", "Today's trains").length === 1);
  assert.equal(pans.length, 4);
});

test("Go with no route: a station card offers End here and puts the end on the station", async () => {
  const { screen, placed } = await openCard(UNION, {}, 503, () => null, { pointCount: () => 0, endFromHere: () => true });
  await click(screen.button("End here"));
  assert.deepEqual(placed.map((p) => p.role), ["end"]);
});
