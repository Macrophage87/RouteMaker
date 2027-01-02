// The ride weather sheet as the rider sees it (Stephen 2026-12-03): the most urgent issue first, no verdict, Leaving
// default Now, one Share image button; and its line before Start. Nearly full screen, with every other part as a
// summary and a temperature chart (Stephen 2026-12-05).
import { test } from "node:test";
import assert from "node:assert/strict";
import { choose, click, render } from "./testSupport/render.ts";
import { WeatherSheet } from "./WeatherSheet.tsx";
import { WeatherLead } from "./WeatherLead.tsx";
import { setTrip } from "./lib/zones.ts";
import { setUnitsForTest } from "./lib/units.ts";
import type { HourCell, HoursReport, LinePoint } from "./lib/rideWeather.ts";
import type { WeatherAlert } from "./lib/weather.ts";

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

test("a cold, wet, windy ride leads with the most urgent issue and shows each of the rest as a line", async () => {
  const { screen } = await sheet(cell({ temp_f: 40, rain_in: 0.15, rain_pct: 90, wind_mph: 15, gust_mph: 30 }));
  const dialog = screen.dialog("Ride weather");
  assert.ok(dialog);
  const text = screen.text();
  assert.match(text, /Cold and wet: 40°F in the rain/);
  // The other issues each in plain sight as a line; each folds a short description (Stephen 2026-12-05).
  assert.match(text, /Gusts to 30 mph/);
  const folds = [...screen.container.ownerDocument.querySelectorAll("details.wx-issue")] as HTMLDetailsElement[];
  assert.ok(folds.length >= 2 && folds.every((d) => !d.open));
  assert.match(text, /Gusts push a bike sideways/);
  assert.doesNotMatch(text, /don't ride|no-go|unsafe/i);
  assert.ok(screen.button("Share image"));
});

test("Leaving starts at Now and offers later times", async () => {
  const { screen } = await sheet(cell({}));
  const leaving = screen.get("combobox", "Leaving") as HTMLSelectElement;
  assert.equal(leaving.value, "now");
  assert.ok(leaving.options.length > 10);
});

test("the later times' days are those where the ride starts, not the phone's", async () => {
  const device = process.env.TZ;
  process.env.TZ = "Pacific/Auckland";
  setTrip([[-86.7816, 36.1627]]); // Nashville
  try {
    const { screen } = await sheet(cell({}));
    const there = new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", weekday: "short" });
    const today = there.format(Date.now());
    const options = [...(screen.get("combobox", "Leaving") as HTMLSelectElement).options].slice(1);
    for (const option of options) {
      const day = there.format(Number(option.value));
      assert.equal(/^(?:Sun|Mon|Tue|Wed|Thu|Fri|Sat)/.exec(option.text.trim())?.[0] ?? today, day, option.text);
    }
    await screen.unmount();
  } finally {
    process.env.TZ = device;
    setTrip(null);
  }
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

test("a windy day that leads with gusts still shows the air, the feel, rain and a temperature chart", async () => {
  // The owner's screenshot, 2026-12-05: gusts led and nothing else showed.
  const { screen } = await sheet(cell({ temp_f: 45, gust_mph: 25, wind_mph: 12, wind_from: 315, rain_pct: 20 }));
  const text = screen.text();
  assert.match(text, /Gusts to 25 mph/);
  assert.match(text, /Temperature\s*45°F/);
  assert.match(text, /Wind chill at riding speed\s*-?\d+°F/);
  assert.match(text, /Rain\s*20% chance/);
  assert.match(text, /Wind\s*12 mph from the northwest, gusts to 25 mph/);
  assert.ok(screen.get("img", /^Temperature by the hour/));
});

test("the temperature chart follows the air through the ride", async () => {
  const c = cell({});
  const base = Math.floor(NOW / 1000 / HOUR) * HOUR;
  c.time.forEach((at, i) => {
    c.temp_f[i] = 50 + (at - base) / HOUR; // a degree warmer each hour
  });
  const { screen } = await sheet(c);
  const chart = screen.get("img", /Temperature by the hour/);
  assert.match(chart.getAttribute("aria-label") ?? "", /^Temperature by the hour: Ride \d+:\d\d [AP]M to \d+:\d\d [AP]M; Air: 50° \d+:\d\d [AP]M to 5\d° \d+:\d\d [AP]M/);
  // A ride under an hour reads one hour's cell or two, by the minute the test runs: a range or one figure.
  assert.match(screen.text(), /Temperature\s*5\d°F( to 5\d°F)?/);
});

test("the temperature chart has degrees on its side", async () => {
  // The owner's screenshot, 2026-12-10: "on the temperature chart there's no numbers on the Y axis".
  const { screen } = await sheet(cell({ temp_f: 40, wind_mph: 4 }));
  const chart = screen.get("img", /Temperature by the hour/);
  const marks = [...chart.querySelectorAll(".wx-chart-tick text")].map((n) => n.textContent ?? "");
  assert.ok(marks.length >= 2 && marks.length <= 4, marks.join(" | "));
  assert.ok(marks.every((m) => /^-?\d+°$/.test(m)), marks.join(" | "));
  const degrees = marks.map((m) => Number.parseInt(m, 10));
  assert.ok(degrees.some((d) => d <= 40) && degrees.some((d) => d >= 40), marks.join(" | "));
  // Even steps.
  const steps = new Set(degrees.slice(1).map((d, i) => d - degrees[i]));
  assert.equal(steps.size, 1, marks.join(" | "));
});

test("a flat day in Celsius still has a scale", async () => {
  setUnitsForTest("metric");
  try {
    const { screen } = await sheet(cell({ temp_f: 60 }));
    const marks = [...screen.get("img", /Temperature by the hour/).querySelectorAll(".wx-chart-tick text")].map((n) => n.textContent ?? "");
    assert.ok(marks.length >= 2, marks.join(" | "));
    assert.ok(marks.every((m) => /^-?\d+°$/.test(m)), marks.join(" | "));
  } finally {
    setUnitsForTest("us");
  }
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

test("on a cold day the chart adds wind chill at riding speed and the break points it comes near", async () => {
  const { screen } = await sheet(cell({ temp_f: 30, wind_mph: 10 }));
  const chart = screen.get("img", /Temperature by the hour/);
  assert.match(chart.getAttribute("aria-label") ?? "", /; Wind chill: /);
  const breaks = [...chart.querySelectorAll(".wx-chart-break text")].map((n) => n.textContent);
  assert.ok(breaks.some((b) => /Numb fingers|Cover face/.test(b ?? "")), breaks.join(" | "));
  assert.ok(!breaks.some((b) => /elevated|extreme/.test(b ?? "")));
});

test("on a hot day the chart adds WBGT and its NWS levels near it", async () => {
  const { screen } = await sheet(cell({ temp_f: 92, wbgt_f: 86 }));
  const chart = screen.get("img", /Temperature by the hour/);
  assert.match(chart.getAttribute("aria-label") ?? "", /; WBGT: 86°(;|$)/);
  const breaks = [...chart.querySelectorAll(".wx-chart-break text")].map((n) => n.textContent ?? "");
  assert.ok(breaks.some((b) => /82° elevated/.test(b)) && breaks.some((b) => /88° high/.test(b)), breaks.join(" | "));
  assert.doesNotMatch(chart.getAttribute("aria-label") ?? "", /Wind chill/);
});

test("a ride by tidal water: the high tide as a minor line, and the tide times in the summary", async () => {
  // A chance of rain leads; the tide, minor, folds its description below it.
  const c = cell({ rain_pct: 40 });
  const base = Math.floor(NOW / 1000 / HOUR) * HOUR;
  const report = { ...hours(c), tide: { station: "Washington", alongM: 10000, events: [{ t: base + HOUR, high: true }, { t: base + 7 * HOUR, high: false }] } };
  const screen = await render(<WeatherSheet open hours={report} failed={false} points={POINTS} paceMs={6.7} alerts={[]} onClose={() => {}} />);
  const text = screen.text();
  assert.match(text, /High tide \d+:\d\d [AP]M, near/);
  assert.match(text, /Low paths and roads can flood/);
  assert.match(text, /Tide\s*High \d+:\d\d [AP]M/);
  assert.match(text, /Tides: NOAA/);
});

test("the lead says what it does too, not only the folded lines below it (v0.35.1 review)", async () => {
  const { screen } = await sheet(cell({ rain_pct: 40 }));
  const lead = screen.container.querySelector(".wx-lead");
  assert.match(lead?.textContent ?? "", /Rain possible/);
  assert.match(lead?.textContent ?? "", /Wet paint, metal plates and leaves are slick/);
});

test("an NWS notice that is not the lead keeps its link inside its fold", async () => {
  const alert: WeatherAlert = { id: "a", event: "Air Quality Alert", severity: "Moderate", onset: null, ends: null, area: null, instruction: null, url: "https://alerts.weather.gov/x" };
  const screen = await render(<WeatherSheet open hours={hours(cell({ code: 95 }))} failed={false} points={POINTS} paceMs={6.7} alerts={[alert]} onClose={() => {}} />);
  const fold = [...screen.container.querySelectorAll("details.wx-issue")].find((d) => /Air Quality Alert/.test(d.textContent ?? ""));
  assert.ok(fold, "the alert is one of the folded lines");
  const link = fold.querySelector("a");
  assert.equal(link?.getAttribute("href"), "https://alerts.weather.gov/x");
  assert.match(link?.getAttribute("aria-label") ?? "", /Air Quality Alert/);
});

test("the chart's name says the hour the wind chill first reaches each break point", async () => {
  const { screen } = await sheet(cell({ temp_f: 28, wind_mph: 10 }));
  const label = screen.get("img", /Temperature by the hour/).getAttribute("aria-label") ?? "";
  assert.match(label, /(Numb fingers|Cover face) \d+°, \d+:\d\d [AP]M/);
});

test("rain in the last day shows in the summary, and standing water as a line", async () => {
  const c = cell({});
  const base = Math.floor(NOW / 1000 / HOUR) * HOUR;
  c.time.forEach((at, i) => {
    if (at > base - 6 * HOUR && at <= base - 2 * HOUR) c.rain_in[i] = 0.1;
  });
  const { screen } = await sheet(c);
  assert.match(screen.text(), /Standing water likely: 0\.4 in of rain in the last day, ended/);
  assert.match(screen.text(), /Rain in the last day\s*0\.4 in, ended \d+:\d\d [AP]M/);
});

test("a snowy ride says snow, in its lines and its summary, and never rain", async () => {
  const { screen } = await sheet(cell({ temp_f: 25, dew_f: 15, code: 73, rain_pct: 90 }));
  assert.match(screen.text(), /Snow from the start/);
  assert.match(screen.text(), /Snow\s*90% chance/);
  assert.doesNotMatch(screen.text(), /Rain possible|in the rain|Soaking rain/);
});
