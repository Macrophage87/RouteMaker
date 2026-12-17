// The stress help page (public/about/stress.html) names two of the chart's controls for a screen-reader user
// (accessibility review r5, SF2); lib/stressPage.test.ts checks the page quotes them. Here the chart is rendered on a
// made-up route and must still carry both names, so a rename breaks a test instead of misleading a blind rider.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { ElevationChart } from "./ElevationChart.tsx";
import type { RouteProfile, RouteResponse } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";

// The same names as lib/stressPage.test.ts CHART_CONTROL_NAMES.
const SLIDER = "Elevation and rolling stress along the route";
const TABLES = "Climbs and rolling stress as tables";

const LINE: LonLat[] = Array.from({ length: 100 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);
const PROFILE = { interval_m: 100, m: Array.from({ length: 45 }, (_, i) => i * 100), elevation_m: Array(45).fill(10), grade_pct: Array(45).fill(0), climbs: [], calm: { window_m: 1609, ratio: Array(45).fill(1.1), steps: [], bands: [2, 11], points: [], total_calm_m: 4840, rated_m: 4400 } } as unknown as RouteProfile;
const ROUTE = {
  geometry: { type: "LineString", coordinates: LINE },
  distance_m: 4400,
  duration_s: 900,
  stress_spans: [{ from_m: 0, to_m: 4400, tier: 2, facility: null }],
  description: [{ kind: "stretch", from_m: 0, to_m: 4400, street: "Side Street", tier: 2, text: "Part." }],
  profile: PROFILE,
} as unknown as RouteResponse;

test("Plan's chart with rolling stress names its slider and its tables as the stress help page says", async () => {
  const screen = await render(<ElevationChart route={ROUTE} profile={PROFILE} />);
  const labels = [...screen.container.querySelectorAll("[aria-label]")].map((el) => el.getAttribute("aria-label"));
  assert.ok(labels.includes(SLIDER), labels.join(" | "));
  const summaries = [...screen.container.querySelectorAll("summary")].map((el) => el.textContent?.trim());
  assert.ok(summaries.includes(TABLES), summaries.join(" | "));
});
