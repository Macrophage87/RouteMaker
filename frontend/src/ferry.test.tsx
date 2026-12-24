// Ferries on scheduled transit, as the rider sees them: a trip's steps and marks, the boarding card, the corner window,
// a dock on the map and its card. An invented harbor; no ferry system is in service yet.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import type { StationTimes, TransitStep } from "./lib/api.ts";
import { onBoardLeg } from "./lib/onBoard.ts";
import { onwardOf } from "./lib/onward.ts";
import { routeUsesTransit } from "./lib/railClosures.ts";
import { hasTimetable, stationCardRows, timesLabel } from "./lib/stationTimes.ts";
import { fillTimetable, ferriesOnly, timetableLabel, timetableRows } from "./lib/stationTimetable.ts";
import { waitingCard } from "./lib/transitCard.ts";
import { drawOf, stepIcon } from "./lib/transit.ts";
import { legsSaid, legsText, lineMark } from "./lib/transitMarks.ts";
import { BUS_ICON, DOCK_ICON, attachTransitStops, busIcon, diamondIcon, dockIcon, setStopsFlavour, stopFeatures, type MapStop } from "./lib/transitStops.ts";
import { BoardingCard } from "./OnBoardCard.tsx";
import { RidePip } from "./RidePip.tsx";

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
  const legs = [{ mode: "ride", minutes: 5 }, { mode: "ferry", minutes: 10, system: "Harbor Ferry", lines: ["Point"] }];
  assert.equal(legsText(legs), "🚲 5 min · ⛴️Point 10 min");
  assert.equal(legsSaid(legs), "bike 5 minutes, Harbor Ferry Point 10 minutes");
});

test("a ferry's step and the time at its docks have the boat's icon, a train's keep the train's", () => {
  const trip = [step("walk"), step("enter"), BOAT, step("exit"), step("walk"), step("enter"), step("rail"), step("exit")];
  assert.deepEqual(trip.map((_, i) => stepIcon(trip, i)), ["user", "ferry", "ferry", "ferry", "user", "train", "train", "train"]);
  assert.equal(drawOf(BOAT), "transit");
  assert.equal(routeUsesTransit({ transit: { steps: [BOAT] } }), true);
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
