// The ride weather sheet as the rider sees it (Stephen 2026-12-03): the most urgent issue first, no verdict, Leaving
// default Now, the less important issues folded, one Share image button; and its line before Start.
import { test } from "node:test";
import assert from "node:assert/strict";
import { choose, click, render } from "./testSupport/render.ts";
import { WeatherSheet } from "./WeatherSheet.tsx";
import { WeatherLead } from "./WeatherLead.tsx";
import type { HourCell, HoursReport, LinePoint } from "./lib/rideWeather.ts";

const NOW = Date.now();
const HOUR = 3600;

function cell(values: Partial<Record<keyof HourCell, number>>): HourCell {
  const base: Record<string, number> = { temp_f: 55, dew_f: 40, wind_mph: 5, gust_mph: 10, wind_from: 0, rain_in: 0, rain_pct: 0, snow_in: 0, code: 1, vis_mi: 10, wbgt_f: 60, thunder_pct: 0, ...values };
  const start = Math.floor(NOW / 1000 / HOUR) * HOUR - 24 * HOUR;
  const out = { time: Array.from({ length: 72 }, (_, i) => start + i * HOUR) } as HourCell;
  for (const [key, v] of Object.entries(base)) (out as unknown as Record<string, number[]>)[key] = out.time.map(() => v);
  return out;
}

const POINTS: LinePoint[] = [0, 10000, 20000].map((m) => ({ lon: -77, lat: 38.9 + m / 111_000, alongM: m, seconds: Math.round(m / 6.7), bearing: 0 }));
const hours = (c: HourCell): HoursReport => ({ cells: [c], at: [0, 0, 0], checked: NOW / 1000, unchecked: [] });

async function sheet(c: HourCell, riding = false) {
  const closed: number[] = [];
  const screen = await render(<WeatherSheet open hours={hours(c)} failed={false} points={POINTS} paceMs={6.7} alerts={[]} riding={riding} onClose={() => closed.push(1)} />);
  return { screen, closed };
}

test("a cold, wet, windy ride leads with the most urgent issue and folds the rest", async () => {
  const { screen } = await sheet(cell({ temp_f: 40, rain_in: 0.15, rain_pct: 90, wind_mph: 15, gust_mph: 30 }));
  const dialog = screen.dialog("Ride weather");
  assert.ok(dialog);
  const text = screen.text();
  assert.match(text, /Cold and wet: 40°F in the rain/);
  // The rest behind one summary that names them; the first line is not repeated in it.
  assert.match(text, /\d more: [a-z ,]+/);
  assert.doesNotMatch(text, /don't ride|no-go|unsafe/i);
  assert.ok(screen.button("Share image"));
});

test("Leaving starts at Now and offers later times", async () => {
  const { screen } = await sheet(cell({}));
  const leaving = screen.get("combobox", "Leaving") as HTMLSelectElement;
  assert.equal(leaving.value, "now");
  assert.ok(leaving.options.length > 10);
});

test("a ride under way has no Leaving: the sheet is the rest of the ride", async () => {
  const riding = await sheet(cell({}), true);
  assert.equal(riding.screen.all("combobox", "Leaving").length, 0);
  assert.match(riding.screen.text(), /Rest of the ride/);
});

test("a day with nothing of note says so, and the sources stay", async () => {
  const { screen } = await sheet(cell({}));
  assert.match(screen.text(), /Nothing of note in the forecast/);
  assert.match(screen.text(), /Forecast: Open-Meteo \(CC BY 4\.0\)/);
});

test("the line before Start opens the sheet; the issue count is said", async () => {
  let opened = 0;
  const screen = await render(<WeatherLead line={{ text: "Heat: WBGT 88°F (high) from 3:00 PM", more: 2 }} temp="92°F" urgent={false} onOpen={() => opened++} />);
  const line = screen.button(/Heat: WBGT 88°F/);
  assert.match(line.textContent ?? "", /\+2/);
  await click(line);
  assert.equal(opened, 1);
});

test("on a quiet day the line is the air at the start, still one press from the sheet", async () => {
  const screen = await render(<WeatherLead line={null} temp="52°F" urgent={false} onOpen={() => {}} />);
  assert.ok(screen.button("Weather: 52°F at the start"));
});

test("the less important issues start folded", async () => {
  const { screen } = await sheet(cell({ temp_f: 40, rain_in: 0.15, rain_pct: 90, wind_mph: 15, gust_mph: 30 }));
  const fold = screen.container.ownerDocument.querySelector("details.wx-more") as HTMLDetailsElement;
  assert.ok(fold && !fold.open);
});

test("Close closes the sheet", async () => {
  const { screen, closed } = await sheet(cell({}));
  await click(screen.button("Close"));
  assert.equal(closed.length, 1);
});

test("a later Leaving reads the later hours", async () => {
  // Calm now; from three hours on, a soaking rain.
  const c = cell({});
  const soakFrom = Math.floor(NOW / 1000 / HOUR) * HOUR + 3 * HOUR;
  c.time.forEach((at, i) => {
    if (at >= soakFrom) c.rain_in[i] = 0.2;
  });
  const { screen } = await sheet(c);
  assert.doesNotMatch(screen.text(), /Soaking rain/);
  const leaving = screen.get("combobox", "Leaving") as HTMLSelectElement;
  await choose(leaving, leaving.options[leaving.options.length - 1].value);
  assert.match(screen.text(), /Soaking rain/);
});
