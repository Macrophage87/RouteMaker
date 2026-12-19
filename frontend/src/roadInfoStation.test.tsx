// The road panel's nearby station (RoadInfoDialog.tsx StationTimesList), as the rider sees it: the same lines as the
// station's card on the map (railInteraction.ts, stationCard.test.tsx), the systems the map's toggles show, and no
// times for a station closed all day. Replaces the panel's source-text checks in lib/stationTimes.test.ts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render, spokenText } from "./testSupport/render.ts";
import { RoadInfoDialog } from "./RoadInfoDialog.tsx";
import { clearStationTimes } from "./lib/stationTimes.ts";
import type { RailVisibility, Station } from "./lib/railStations.ts";

const UNION: Station = { id: "metro-A99", name: "Union Station", point: [-77.0063, 38.8973], metro: ["red"], penn: true, elevators: [], osmElevators: [], entrances: [] };
const line = (system: string, mode: string, name: string, toward: string) => ({ system, mode, line: name, station: "Union Station", kind: "next", every_min: null, toward, time: "5:42 pm", at: null, today: true });
const TIMES = { service_day: "2026-12-18", source: "scheduled", lines: [line("Metro", "metro", "Red Line", "Glenmont"), line("MARC", "rail", "Penn Line", "Perryville")] };

async function panel(rail: RailVisibility, closed: string | null = null) {
  clearStationTimes();
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    // The station's times; the panel's other questions (the road, who is asking) have no answer here.
    return String(url).includes("/station-times") ? new Response(JSON.stringify(TIMES), { status: 200 }) : new Response("{}", { status: 503 });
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
