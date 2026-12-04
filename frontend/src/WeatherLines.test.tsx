// The weather lines in a ride's bottom panel (WeatherLines.tsx): a thunderstorm or gale coming shows there in a ride
// (Stephen 2026-12-04: "For thunder, there's a need for immediate action", "Gales too"), with Dismiss; before Start the
// weather sheet has them, so the route card's lines stay as they were.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { WeatherLines } from "./WeatherLines.tsx";
import type { WeatherReport } from "./lib/weather.ts";

const REPORT: WeatherReport = {
  alerts: [],
  rain: null,
  storm: { index: 1, offset_s: 1800, starts_in_s: 1800, hail: true },
  gale: { index: 0, offset_s: 0, starts_in_s: 0, gust_mph: 50 },
  unchecked: [],
  alongM: [0, 8000],
};

test("in a ride a storm with hail and a gale show, each in one line, with Dismiss", async () => {
  const screen = await render(<WeatherLines report={REPORT} riding now={Date.now()} onDismiss={() => {}} />);
  assert.match(screen.text(), /Thunderstorm with hail in about 30 min, near mile 5\.0 \(8\.0 km\)\. Find shelter\./);
  assert.match(screen.text(), /Gusts to 50 mph.* within 15 min, where you are\./);
  assert.ok(screen.button("Dismiss weather"));
});

test("before Start the route card shows neither (the weather sheet has them)", async () => {
  const screen = await render(<WeatherLines report={REPORT} riding={false} now={Date.now()} />);
  assert.equal(screen.text(), "");
});
