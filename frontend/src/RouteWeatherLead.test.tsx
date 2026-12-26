// The ride weather line in the route card (Stephen 2026-12-03): once the sheet's hours come, its one line takes the
// NWS alert and rain lines' place; before then, or where it cannot be worked out, the alert lines stay.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { WeatherLead } from "./WeatherLead.tsx";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import type { RouteResponse } from "./lib/api.ts";
import type { WeatherReport } from "./lib/weather.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

function route(): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
    distance_m: 4000,
    duration_s: 900,
    stress_spans: [{ from_m: 0, to_m: 4000, tier: 1, facility: null }],
    stress_m: { "1": 4000 },
    facility_m: { none: 4000 },
    attribution: [],
    description: [],
  } as unknown as RouteResponse;
}

const WEATHER: WeatherReport = {
  alerts: [{ id: "a1", event: "Wind Advisory", severity: "Moderate", onset: null, ends: null, area: "District of Columbia", instruction: null, url: "https://forecast.weather.gov/" }],
  rain: null,
  unchecked: [],
  alongM: [0, 4000],
};

function card(mode: "plan" | "go", withLead: boolean) {
  const noop = () => {};
  const actions: RouteActionsProps = {
    shown: route(), routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
    keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
    share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
  };
  const lead = withLead ? <WeatherLead line={{ text: "Gusts to 40 mph from 3:00 PM", more: 1 }} temp="48°F" urgent={false} onOpen={noop} /> : null;
  return render(
    <RouteSummary
      route={route()} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.9], [-77.0, 38.9]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="default" go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      weather={WEATHER} weatherLead={lead}
    />,
  );
}

for (const mode of ["plan", "go"] as const) {
  test(`${mode}: the weather line stands in the alert lines' place once it comes, and opens the sheet`, async () => {
    const before = await card(mode, false);
    assert.equal(before.all("link", /Wind Advisory/).length, 1);
    assert.equal(before.all("button", /Gusts to 40 mph/).length, 0);
    await before.unmount();
    const after = await card(mode, true);
    assert.equal(after.all("button", /Gusts to 40 mph/).length, 1, "one line, once");
    // "+1" is seen; a screen reader hears "1 more" (an aria-label on a plain span inside a button is not read).
    assert.equal(after.all("button", /Gusts to 40 mph.*1 more/).length, 1);
    // The alert's own shown line gives way (the sheet holds it, linked); a screen reader still hears it as it comes.
    assert.equal(after.all("link", /Wind Advisory/).length, 0);
    assert.equal(after.container.querySelectorAll(".weather-lines").length, 0);
  });
}
