// The road panel's nearby station (RoadInfoDialog.tsx StationTimesList), as the rider sees it: the same lines as the
// station's card on the map (railInteraction.ts, stationCard.test.tsx), the systems the map's toggles show, and no
// times for a station closed all day. Replaces the panel's source-text checks in lib/stationTimes.test.ts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render, spokenText } from "./testSupport/render.ts";
import { RoadInfoDialog } from "./RoadInfoDialog.tsx";
import { clearStationTimes } from "./lib/stationTimes.ts";
import type { RailVisibility, Station } from "./lib/railStations.ts";

const UNION: Station = { id: "metro-A99", name: "Union Station", point: [-77.0063, 38.8973], metro: ["red"], penn: true, elevators: [], osmElevators: [], entrances: [] };
const line = (system: string, mode: string, name: string, toward: string) => ({ system, mode, line: name, station: "Union Station", kind: "next", every_min: null, toward, time: "5:42 pm", at: null, today: true });
const TIMES = { service_day: "2026-12-18", source: "scheduled", lines: [line("Metro", "metro", "Red Line", "Glenmont"), line("MARC", "rail", "Penn Line", "Perryville")] };

async function panel(rail: RailVisibility, closed: string | null = null, arrivals: unknown[] = []) {
  clearStationTimes();
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    // The station's times; the panel's other questions (the road, who is asking) have no answer here.
    return String(url).includes("/station-times") ? new Response(JSON.stringify({ ...TIMES, arrivals }), { status: 200 }) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  const screen = await render(
    <RoadInfoDialog request={{ point: UNION.point, origin: "centre" }} massRide={false} station={UNION} rail={rail} stationClosed={() => closed} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />,
  );
  // The times come after the first paint.
  const { act } = await import("react");
  await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  return { screen, asked };
}

test("the road panel's nearby station says its lines now, as its card does", async () => {
  const { screen } = await panel({ metro: true, marc: true });
  assert.match(screen.text(), /Nearby station:\s*Union Station/);
  const said = spokenText(screen.get("list", "Trains"));
  assert.match(said, /Red Line/);
  assert.match(said, /Penn Line/);
});

test("the panel links the terms its live times come with, as the card does", async () => {
  const arrivals = [{ system: "Light RailLink", mode: "light-rail", line: "Light RailLink", toward: "Hunt Valley", minutes: [4], times: [], credit: "Data: MDOT MTA, Swiftly", rider_terms: "/about/acknowledgements.html#swiftly" }];
  const { screen } = await panel({ metro: true, marc: true }, null, arrivals);
  assert.match(spokenText(screen.get("list", "Trains")), /Data: MDOT MTA, Swiftly/);
  assert.equal(screen.get("link", "Using these times means you agree to Swiftly's terms.").getAttribute("href"), "/about/acknowledgements.html#swiftly");
});

test("the panel says a station's times are loading until they come, and not where a card has just fetched them", async () => {
  clearStationTimes();
  let answer: (response: Response) => void = () => undefined;
  globalThis.fetch = (async (url: string) => (String(url).includes("/station-times") ? new Promise<Response>((resolve) => (answer = resolve)) : new Response("{}", { status: 503 }))) as typeof fetch;
  const dialog = <RoadInfoDialog request={{ point: UNION.point, origin: "centre" }} massRide={false} station={UNION} rail={{ metro: true, marc: true }} stationClosed={() => null} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />;
  const screen = await render(dialog);
  assert.equal(spokenText(screen.get("list", "Trains")), "Loading times…");
  const { act } = await import("react");
  await act(async () => {
    answer(new Response(JSON.stringify(TIMES), { status: 200 }));
    await new Promise((resolve) => setTimeout(resolve, 10));
  });
  assert.match(spokenText(screen.get("list", "Trains")), /Red Line/);
  // Opened again: the list as first drawn already has the times.
  const said: string[] = [];
  const observer = new MutationObserver((records) => records.forEach((r) => r.addedNodes.forEach((n) => said.push(n.textContent ?? ""))));
  observer.observe(document.body, { childList: true, subtree: true });
  await render(dialog);
  observer.disconnect();
  assert.ok(said.some((words) => /Red Line/.test(words)));
  assert.ok(!said.some((words) => /Loading times/.test(words)));
});

test("the panel's times are the systems the map's toggles show", async () => {
  const { screen } = await panel({ metro: false, marc: true });
  const said = spokenText(screen.get("list", "Trains"));
  assert.match(said, /Penn Line/);
  assert.doesNotMatch(said, /Red Line/);
});

test("a station closed all day shows no times in the panel, and asks for none", async () => {
  const { screen, asked } = await panel({ metro: true, marc: true }, "no Metro service today");
  assert.equal(screen.all("list", "Trains").length, 0);
  assert.ok(!asked.some((url) => url.includes("/station-times")));
});

// The review of #1777: a rider without a pointer reaches a bus stop's card through the road panel too.
test("a bus stop nearby: the panel names it with its system, says its buses and the agency's credit", async () => {
  const { stationNearSpot } = await import("./lib/stationLinks.ts");
  const pole: Station = { id: "stop:b:-77.3,38.85", name: "Main St & 1st St", point: [-77.3, 38.85], metro: [], penn: false, elevators: [], osmElevators: [], entrances: [], system: "Fairfax Connector", bus: true };
  // Found near the spot while a rail switch is on; with both off it is not shown, so not offered.
  assert.equal(stationNearSpot([UNION, pole], { metro: true, marc: false }, [-77.3005, 38.8502], {})?.station, pole);
  assert.equal(stationNearSpot([UNION, pole], { metro: false, marc: false }, [-77.3005, 38.8502], {}), null);
  clearStationTimes();
  const asked: string[] = [];
  const credit = "Fairfax Connector GTFS (scheduled times). Visit fairfaxconnector.com for more information";
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    const times = { service_day: "2026-12-18", source: "scheduled", lines: [{ ...line("Fairfax Connector", "bus", "401", "Tysons"), credit }] };
    return String(url).includes("/station-times") ? new Response(JSON.stringify(times), { status: 200 }) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  const screen = await render(
    <RoadInfoDialog request={{ point: pole.point, origin: "centre" }} massRide={false} station={pole} rail={{ metro: true, marc: true }} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />,
  );
  const { act } = await import("react");
  await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  assert.match(screen.text(), /Nearby station:\s*Main St & 1st St \(Fairfax Connector\)/);
  assert.ok(asked.some((url) => url.includes("/station-times") && url.endsWith("&bus=1")));
  assert.match(spokenText(screen.get("list", "Buses")), /401 to Tysons/);
  assert.match(screen.text(), /Visit fairfaxconnector\.com for more information/);
});

test("a ferry dock nearby: the panel asks for its ferries, its Timetable too", async () => {
  const dock: Station = { id: "stop:f:-74,40.7", name: "Pier 1", point: [-74, 40.7], metro: [], penn: false, elevators: [], osmElevators: [], entrances: [], system: "Harbor Ferry", ferry: true };
  clearStationTimes();
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    if (!String(url).includes("/station-times")) return new Response("{}", { status: 503 });
    asked.push(String(url));
    return new Response(JSON.stringify({ service_day: "2026-12-18", source: "scheduled", lines: [line("Harbor Ferry", "ferry", "Point", "Island")] }), { status: 200 });
  }) as typeof fetch;
  const screen = await render(
    <RoadInfoDialog request={{ point: dock.point, origin: "centre" }} massRide={false} station={dock} rail={{ metro: true, marc: true }} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />,
  );
  const { act } = await import("react");
  await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  assert.match(spokenText(screen.get("list", "Ferries")), /to Island 5:42 pm/);
  await click(screen.button("Timetable"));
  for (let i = 0; i < 100 && screen.all("list", "Today's ferries").length === 0; i++) await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  assert.deepEqual(asked.map((url) => url.split("&").slice(2)), [["ferry=1"], ["ferry=1", "all=1"]]);
});

// The owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those colors". The panel's station, as its card.
test("a T station nearby: the panel's times have each line's colour chip and its plain name", async () => {
  const steel: Station = { id: "stop:r:-79.9966,40.4405", name: "Steel Plaza", point: [-79.9966, 40.4405], metro: [], penn: false, elevators: [], osmElevators: [], entrances: [], system: "PRT Light Rail", colors: ["#fb1303"] };
  clearStationTimes();
  globalThis.fetch = (async (url: string) => {
    const times = { service_day: "2026-12-18", source: "scheduled", lines: [{ ...line("PRT Light Rail", "light-rail", "Red Line", "South Hills Village"), color: "#FB1303" }] };
    return String(url).includes("/station-times") ? new Response(JSON.stringify(times), { status: 200 }) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  const screen = await render(
    <RoadInfoDialog request={{ point: steel.point, origin: "centre" }} massRide={false} station={steel} rail={{ metro: true, marc: true }} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />,
  );
  const { act } = await import("react");
  await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  const times = screen.get("list", "Trains");
  assert.equal(spokenText(times), "Red Line to South Hills Village 5:42 pm, scheduled");
  const chip = times.querySelector<HTMLElement>(".station-swatch");
  assert.equal(chip?.style.backgroundColor.toLowerCase(), "#fb1303");
  assert.ok(chip?.closest("[aria-hidden=true]"), "the name says it");
});

// The owner, 2026-12-19: "Add the timetables and next train for the commuter rail stops". The panel's station, as its card.
test("the panel's commuter station offers its Timetable: today's trains, asked for on press", async () => {
  const { screen, asked } = await panel({ metro: true, marc: true });
  assert.ok(!asked.some((url) => url.includes("all=1")));
  const button = screen.button("Timetable");
  assert.equal(button.getAttribute("aria-expanded"), "false");
  const day = {
    ...TIMES,
    lines: [
      line("Metro", "metro", "Red Line", "Glenmont"),
      { ...line("MARC", "rail", "Penn Line", "Perryville"), departures: ["5:42 pm", "6:30 pm", "7:15 am"].map((time) => ({ time, at: "2026-12-18T00:00:00-05:00", toward: "Perryville" })) },
    ],
  };
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    return new Response(JSON.stringify(day), { status: 200 });
  }) as typeof fetch;
  await click(button);
  const { act } = await import("react");
  for (let i = 0; i < 100 && screen.all("list", "Today's trains").length === 0; i++) await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  assert.ok(asked.some((url) => url.endsWith("&all=1")));
  assert.equal(button.getAttribute("aria-expanded"), "true");
  const list = screen.get("list", "Today's trains");
  assert.equal(spokenText(list), "MARC Penn Line to Perryville: 5:42, 6:30 pm, 7:15 am");
  assert.equal(list.getAttribute("tabindex"), "0");
  // The next trains are said as before.
  assert.match(spokenText(screen.get("list", "Trains")), /Penn Line to Perryville 5:42 pm/);
  await click(button);
  assert.equal(button.getAttribute("aria-expanded"), "false");
  assert.equal(screen.all("list", "Today's trains").length, 0);
});

test("no Timetable in the panel for a station with only Metro shown", async () => {
  const { screen } = await panel({ metro: true, marc: false });
  assert.equal(screen.all("button", "Timetable").length, 0);
});
