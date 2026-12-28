// The weather lines in a ride's bottom panel (WeatherLines.tsx): a thunderstorm or gale coming shows there in a ride
// (Stephen 2026-12-04: "For thunder, there's a need for immediate action", "Gales too"), with Dismiss; before Start the
// weather sheet has them, so the route card's lines stay as they were.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { WeatherLines } from "./WeatherLines.tsx";
import { weatherNews, weatherSaid, type WeatherAlert, type WeatherReport } from "./lib/weather.ts";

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

test("two notices that read the same are one line, said once, the more severe kept; one that reads differently is its own", async () => {
  const now = Date.now();
  const alert = (id: string, over: Partial<WeatherAlert> = {}): WeatherAlert => ({ id, event: "Wind Advisory", severity: "Moderate", onset: null, ends: null, area: null, instruction: null, url: `https://forecast.weather.gov/${id}`, ...over });
  const report: WeatherReport = { ...REPORT, storm: null, gale: null, alerts: [alert("a"), alert("b", { severity: "Severe" }), alert("c", { event: "Flood Watch" })] };
  const screen = await render(<WeatherLines report={report} riding now={now} onDismiss={() => {}} />);
  const lines = [...screen.container.querySelectorAll(".weather-alert")];
  assert.deepEqual(lines.map((line) => line.querySelector(".note-text")!.textContent), ["Wind Advisory NWS notice", "Flood Watch NWS notice"]);
  assert.ok(lines[0].classList.contains("weather-severe"));
  assert.equal(weatherSaid(report, now).match(/Wind Advisory/g)?.length, 1);
  const said = { alerts: new Set<string>(), rain: "", storm: "", gale: "" } as never;
  assert.equal(weatherNews(report, said, now).filter((news) => /Wind Advisory/.test(news.text)).length, 1);
  assert.equal(weatherNews(report, said, now).length, 0, "nor again at the next check");
});
