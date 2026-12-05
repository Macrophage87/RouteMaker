import { test } from "node:test";
import assert from "node:assert/strict";
import { weatherCardLines } from "./weatherCard.ts";
import type { RideWeather } from "./rideWeather.ts";

const START = Date.UTC(2026, 11, 3, 19, 30);
const sheet: RideWeather = {
  issues: [
    { kind: "heat", rank: 4, at: START, text: "Heat: WBGT 88°F (high) from the start", alert: { id: "a", event: "Heat Advisory", severity: "Moderate", onset: null, ends: null, area: null, instruction: null, url: "u" } },
    { kind: "thunder", rank: 8, at: START + 3_600_000, text: "Thunderstorms possible from 3:30 PM (40%)" },
  ],
  strip: null,
  summary: [
    { kind: "temp", label: "Temperature", value: "91°F to 95°F" },
    { kind: "wind", label: "Wind", value: "6 mph from the south, gusts to 14 mph" },
  ],
  temps: [],
  breaks: [],
  window: "WBGT under 82°F leaving at 6:00 PM",
  startMs: START,
  endMs: START + 6_000_000,
  checked: START - 600_000,
};

test("the image: route name, leaving time, issues in rank order with the window after the lead, then the summary, checked, credits", () => {
  const lines = weatherCardLines(sheet, "Sligo Creek loop", false, START);
  assert.equal(lines.name, "Sligo Creek loop");
  assert.equal(lines.leaving, "Leaving today 2:30 PM");
  assert.deepEqual(
    lines.rows.map((r) => r.text),
    ["Heat: WBGT 88°F (high) from the start", "WBGT under 82°F leaving at 6:00 PM", "Thunderstorms possible from 3:30 PM (40%)", "Temperature: 91°F to 95°F", "Wind: 6 mph from the south, gusts to 14 mph"],
  );
  assert.equal(lines.rows[0].sub, "NWS Heat Advisory");
  assert.equal(lines.checked, "Checked 2:20 PM");
  assert.ok(lines.credits.some((c) => /Open-Meteo \(CC BY 4\.0\)/.test(c)));
  assert.ok(lines.credits.some((c) => /National Weather Service/.test(c)));
});

test("a ride under way: the rest of the ride, and nothing in the image places the rider", () => {
  const lines = weatherCardLines(sheet, null, true, START);
  assert.match(lines.leaving, /^Rest of the ride, 2:30 PM to /);
  const all = JSON.stringify(lines);
  assert.doesNotMatch(all, /-?\d+\.\d{3,}/); // no coordinates
  assert.doesNotMatch(all, /where you are|you are here/i);
});
