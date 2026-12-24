// Ferries on scheduled transit, as the rider sees them: a trip's steps and marks, the boarding card, the corner window,
// a dock on the map and its card. An invented harbor; no ferry system is in service yet.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import type { StationTimes, TransitPlan, TransitStep } from "./lib/api.ts";
import { onBoardLeg } from "./lib/onBoard.ts";
import { onwardOf } from "./lib/onward.ts";
import { routeUsesTransit } from "./lib/railClosures.ts";
import { hasTimetable, stationCardRows, timesLabel } from "./lib/stationTimes.ts";
import { fillTimetable, ferriesOnly, timetableLabel, timetableRows } from "./lib/stationTimetable.ts";
import { waitingCard } from "./lib/transitCard.ts";
import { drawOf, stepIcon } from "./lib/transit.ts";
import { legName, lineMark } from "./lib/transitMarks.ts";
import { BUS_ICON, DOCK_ICON, attachTransitStops, busIcon, diamondIcon, dockIcon, setStopsFlavour, stopFeatures, type MapStop } from "./lib/transitStops.ts";
import { BoardingCard } from "./OnBoardCard.tsx";
import { LegRows } from "./LegRows.tsx";
import { TransitSummary } from "./TransitSummary.tsx";
import { ICON_PATHS, type IconName } from "./lib/iconPaths.ts";
import { RidePip } from "./RidePip.tsx";

/** An icon's drawing as the browser reads it. */
function svgOf(name: IconName): string {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.innerHTML = ICON_PATHS[name];
  return svg.innerHTML;
}

const ALL_RAIL = { metro: true, marc: true };
const step = (mode: TransitStep["mode"], more: Partial<TransitStep> = {}): TransitStep =>
  ({ mode, text: "", seconds: 600, wait_s: 0, distance_m: null, coordinates: [], lines: [], system: null, to: null, with_bike: true, ...more }) as unknown as TransitStep;
const BOAT = step("ferry", {
  system: "Harbor Ferry",
  lines: ["Point"],
  to: "Island",
  toward: "Far Island",
  stops: [
    { name: "Harbor", point: [-74, 40.7], after_s: 0 },
    { name: "Island", point: [-74.05, 40.65], after_s: 600 },
  ] as TransitStep["stops"],
  coordinates: [[-74, 40.7], [-74.05, 40.65]],
});
const DOCK: MapStop = { system: "Harbor Ferry", name: "Pier 1", lon: -74, lat: 40.7, bus: false, ferry: true };

test("a ferry's mark is a boat and its line, said with its system; a line named as its system shows the boat alone", () => {
  assert.deepEqual(lineMark("Harbor Ferry", "Point", "ferry"), { mark: "⛴️Point", spoken: "Harbor Ferry Point" });
  assert.deepEqual(lineMark("Staten Island Ferry", "Staten Island Ferry", "ferry"), { mark: "⛴️", spoken: "Staten Island Ferry" });
  assert.deepEqual(legName({ mode: "ferry", system: "Harbor Ferry", lines: ["Point"] }), { shown: "⛴️ Harbor Ferry Point", said: "Harbor Ferry Point" });
  assert.deepEqual(legName({ mode: "ferry", system: "Staten Island Ferry", lines: ["Staten Island Ferry"] }), { shown: "⛴️ Staten Island Ferry", said: "Staten Island Ferry" });
});

test("a ferry's step and the time at its docks have the boat's icon, a train's keep the train's", () => {
  const trip = [step("walk"), step("enter"), BOAT, step("exit"), step("walk"), step("enter"), step("rail"), step("exit")];
  assert.deepEqual(trip.map((_, i) => stepIcon(trip, i)), ["walk", "ferry", "ferry", "ferry", "walk", "train", "train", "train"]);
  assert.equal(drawOf(BOAT), "transit");
  assert.equal(routeUsesTransit({ transit: { steps: [BOAT] } }), true);
});

test("Go: a ferry is a row of its own, an option by its name, and its docks are no station", async () => {
  const trip = [step("ride", { to: "Harbor", seconds: 300 }), step("enter", { seconds: 120, elevator: false }), { ...BOAT, seconds: 1500, wait_s: 300, every_min: 10, source: "scheduled" as const }, step("exit", { seconds: 120, elevator: false }), step("ride", { seconds: 240 })];
  const option = { key: "f", label: "f", total_s: 2580, minutes: 43, direct: false, chosen: true, busy_m: 0, legs: [{ mode: "ride", minutes: 7 }, { mode: "ferry", system: "Harbor Ferry", lines: ["Point"], minutes: 30 }, { mode: "ride", minutes: 6 }] };
  const plan = { mode: "bike-transit", summary: "About 43 min door to door.", scheduled: true, steps: trip, options: [option, { ...option, key: "d", chosen: false, direct: true, label: "Ride the whole way", legs: [] }], notes: [], note_kinds: [], live: null, departure: null, credits: [] } as unknown as TransitPlan;
  const words = (selector: string) => [...document.querySelectorAll(selector)].map((e) => (e.textContent ?? "").replace(/\s+/g, " ").trim());
  const rows = await render(<LegRows route={{ transit: plan, distance_m: 1500 }} />);
  assert.deepEqual(words(".leg-rows > li"), ["Ride to Harbor 5 min", "Harbor Ferry Point to Island every 10 min scheduled Toward Far Island", "Ride to your destination 4 min"]);
  assert.equal(document.querySelectorAll(".leg-rows > li svg")[1].innerHTML, svgOf("ferry"));
  await rows.unmount();
  const sheet = await render(<TransitSummary plan={plan} preset="bike-transit" go />);
  assert.deepEqual(words(".step-rows > li"), ["Ride 5 min", "Time to board 2 min", "Wait for the Harbor Ferry Point 5 min", "Harbor Ferry Point 25 min1 stopIsland · get off", "Time to get off 2 min", "Ride 4 min"]);
  assert.equal(document.querySelector(".transit-option .fact")?.textContent, "⛴️ Harbor Ferry Point");
  assert.match(sheet.text(), /Train, bus or ferry/);
  assert.match(sheet.text(), /Frequent service: average wait shown\./);
  assert.doesNotMatch(sheet.text(), /station|elevator/i);
});

test("waiting for a ferry says Next ferry, with no train or rack words", async () => {
  const leg = onBoardLeg(BOAT);
  assert.ok(leg);
  const screen = await render(<BoardingCard leg={leg} departure={{ departs: "10:30 am", departs_at: new Date(Date.now() + 600_000).toISOString() }} />);
  assert.match(screen.container.textContent ?? "", /Next ferry/);
  assert.doesNotMatch(screen.container.textContent ?? "", /train|bus|rack/i);
});

test("the corner window draws the boat", async () => {
  const leg = onBoardLeg(BOAT);
  assert.ok(leg);
  await render(<RidePip card={waitingCard(leg, null)} />);
  assert.ok(document.querySelector('.ride-pip-arrow[data-arrow="ferry"] polyline'));
});

test("the walk off a ferry does not start in a station, as the walk off a train does", () => {
  const walk = step("walk", { to: "Home", coordinates: [[-74.05, 40.65], [-74.06, 40.65]] });
  const off = (mode: TransitStep["mode"]) => JSON.stringify(onwardOf([step("ride"), { ...BOAT, mode }, walk], 0)[1]);
  assert.equal(off("ferry"), off("bus"));
});

test("a dock is drawn as a boat of its own shape, from the rail layer, on either map", () => {
  const { data, stations } = stopFeatures([DOCK, { ...DOCK, name: "Depot", lon: -74.1, ferry: undefined }], []);
  assert.deepEqual(data.features.map((f) => [f.properties.icon === DOCK_ICON, f.properties.bus]), [[true, false], [false, false]]);
  assert.equal(stations.get(data.features[0].properties.id)?.ferry, true);
  for (const dark of [false, true]) {
    const dock = dockIcon(2, dark);
    assert.notDeepEqual([...dock.data], [...busIcon(2, dark).data]);
    assert.notEqual(dock.data.length, diamondIcon(2, dark).data.length);
    assert.equal(new Set(Array.from({ length: dock.data.length / 4 }, (_, i) => dock.data[i * 4 + 3])).has(255), true);
  }
  assert.notDeepEqual([...dockIcon(2, true).data], [...dockIcon(2, false).data]);
});

test("a dock beside a station the map draws itself stays on the map", () => {
  const near = { id: "metro-1", name: "Harbor", point: [-74, 40.7], metro: ["red"], penn: false, elevators: [], osmElevators: [], entrances: [] };
  assert.equal(stopFeatures([DOCK], [near as never]).data.features.length, 1);
});

test("two operators' docks at one point are one mark, its card naming both; faded only if neither takes a bike", () => {
  const both = stopFeatures([{ ...DOCK, bike: "no" }, { ...DOCK, system: "Bay Boats", bike: "yes" }], []);
  assert.equal(both.data.features.length, 1);
  assert.equal(both.data.features[0].properties.faded, false);
  assert.equal([...both.stations.values()][0].system, "Harbor Ferry · No bikes, Bay Boats");
  const twice = stopFeatures([DOCK, { ...DOCK, name: "Pier 1 North" }, { ...DOCK, system: "Harbor" }, { ...DOCK, system: "Harbor" }], []);
  assert.equal([...twice.stations.values()][0].system, "Harbor Ferry, Harbor");
  const ruled = { ...DOCK, rule: "No bikes weekdays 7-9 am, or on Sundays" };
  const once = [...stopFeatures([ruled, { ...ruled, name: "Pier 1 North" }], []).stations.values()][0].system ?? "";
  assert.equal(once.split("No bikes").length, 2, "a rule with a comma in it is said once");
  const none = stopFeatures([{ ...DOCK, bike: "no" }, { ...DOCK, system: "Bay Boats", bike: "no" }], []);
  assert.equal(none.data.features[0].properties.faded, true);
});

test("the map gets the dock's icon with its first dock, and redraws it for a dark map", async () => {
  const images = new Set<string>();
  const updated: string[] = [];
  const map = {
    getSource: () => undefined, addSource() {}, addLayer() {}, getLayer: () => undefined,
    hasImage: (id: string) => images.has(id), addImage: (id: string) => void images.add(id), updateImage: (id: string) => void updated.push(id),
    setLayoutProperty() {}, setPaintProperty() {}, getZoom: () => 12,
    getBounds: () => ({ getWest: () => 0, getSouth: () => 0, getEast: () => 1, getNorth: () => 1 }), on() {},
  };
  attachTransitStops(map, { rail: () => ALL_RAIL, stations: [], pixelRatio: 1, fetchImpl: async () => new Response(JSON.stringify({ stops: [DOCK] })) });
  assert.deepEqual([images.has(BUS_ICON), images.has(DOCK_ICON)], [true, false]);
  for (let i = 0; i < 100 && !images.has(DOCK_ICON); i += 1) await new Promise((resolve) => setTimeout(resolve, 5));
  assert.ok(images.has(DOCK_ICON));
  setStopsFlavour(map, 1, true);
  assert.ok(updated.includes(DOCK_ICON));
});

test("a dock's card lists Ferries, its next each way, and a Timetable of today's ferries", () => {
  const line = { system: "Harbor Ferry", line: "Point", mode: "ferry", kind: "next", every_min: null, toward: "Island", time: "5:42 pm", today: true, color: "#00839c", credit: "Harbor Ferry GTFS" };
  const times = { lines: [{ ...line, departures: [{ time: "5:42 pm", toward: "Island" }, { time: "6:10 pm", toward: "Island" }] }] } as unknown as StationTimes;
  assert.equal(timesLabel({ ferry: true }), "Ferries");
  assert.equal(timesLabel({ bus: true }), "Buses");
  assert.equal(timesLabel({}), "Trains");
  assert.equal(stationCardRows(times, ALL_RAIL)[0].shown, "⛴️Point to Island 5:42 pm, scheduled");
  const over = { lines: [{ ...line, kind: "none", time: null }] } as unknown as StationTimes;
  assert.match(stationCardRows(over, ALL_RAIL)[0].shown, /no more ferries today/);
  assert.equal(hasTimetable(times, ALL_RAIL), true);
  assert.equal(timetableRows(times, ALL_RAIL)[0].shown, "⛴️Point to Island: 5:42, 6:10 pm");
  assert.equal(timetableLabel(ferriesOnly(times)), "Today's ferries");
  const list = document.createElement("ul");
  fillTimetable(list, [], ferriesOnly(times));
  assert.equal(list.textContent, "No more ferries today.");
});
