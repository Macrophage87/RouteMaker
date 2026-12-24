/** Weather alerts the server could not check (`unchecked` in POST /api/weather/check) are said, in Go, Plan and Ride. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer } from "./testSupport/openApp.ts";
import { click, render } from "./testSupport/render.ts";
import { RideMode } from "./RideMode.tsx";
import { WeatherLines } from "./WeatherLines.tsx";
import type { LonLat } from "./lib/geo.ts";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";

const SAID = "Weather alerts may be missing";
const HOUR = 3600;
const hoursNow = () => {
  const start = Math.floor(Date.now() / 1000 / HOUR) * HOUR - 24 * HOUR;
  const time = Array.from({ length: 72 }, (_, i) => start + i * HOUR);
  const values = { temp_f: 55, dew_f: 40, wind_mph: 5, gust_mph: 10, wind_from: 0, rain_in: 0, rain_pct: 0, snow_in: 0, code: 1, vis_mi: 10, wbgt_f: 60, thunder_pct: 0 };
  return { time, ...Object.fromEntries(Object.entries(values).map(([key, v]) => [key, time.map(() => v)])) };
};
const weather = (unchecked: string[]): Answer => (path, body: any) => {
  if (path === "/api/weather/check") return { alerts: [], rain: null, storm: null, gale: null, unchecked };
  if (path === "/api/weather/hours") return { cells: [hoursNow()], at: body.points.map(() => 0), checked: Date.now() / 1000, unchecked: [] };
  return path === "/api/route" ? plannedRoute(body.points, { preset: body.preset }) : null;
};
const HASH = "#p=-77.03000,38.91000;-77.02000,38.92000&preset=default&v=2";
const times = (text: string) => text.split(SAID).length - 1;
const seen = (el: Element | null | undefined) => el?.textContent ?? "";

for (const mode of ["go", "plan"] as const) {
  test(`${mode}: alerts not checked are said by the route's weather line and in the sheet's sources; checked, nothing is`, async () => {
    const page = await openApp({ mode, hash: HASH, answer: weather(["alerts"]) });
    const lead = await page.until(() => page.all("button", /^Weather: /)[0]);
    await page.until(() => document.querySelector(".weather-lines"));
    assert.equal(times([...document.querySelectorAll(".weather-lines")].map(seen).join(" ")), 1, "one line, once");
    await click(lead);
    const sheet = await page.until(() => page.all("dialog", "Ride weather")[0]);
    assert.match(seen(sheet.querySelector(".wx-sources")), new RegExp(`Checked .* · ${SAID}`));
    await page.unmount();
    const fine = await openApp({ mode, hash: HASH, answer: weather([]) });
    const line = await fine.until(() => fine.all("button", /^Weather: /)[0]);
    await fine.wait(100);
    await click(line);
    await fine.until(() => fine.all("dialog", "Ride weather")[0]);
    assert.equal(times(fine.text()), 0);
    await fine.unmount();
  });
}

test("the whole check failing says it too, beside the weather line", async () => {
  const page = await openApp({ mode: "go", hash: HASH, answer: (path, body) => (path === "/api/weather/check" ? new Response("{}", { status: 503 }) : weather([])(path, body)) });
  await page.until(() => page.all("button", /^Weather: /)[0]);
  await page.until(() => times([...document.querySelectorAll(".weather-lines")].map(seen).join(" ")) === 1);
  await page.unmount();
});

const LINE: LonLat[] = Array.from({ length: 50 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);
const ROUTE = { geometry: { type: "LineString", coordinates: LINE }, distance_m: 2150, duration_s: 500, preset: "default", stress_spans: [{ from_m: 0, to_m: 2150, tier: 2, facility: null }], description: [], steps: [] } as unknown as RouteResponse;

test("ride: More's Weather says it in its sources; the panel over the map does not come up for it alone", async () => {
  const noop = () => {};
  const answer = weather(["alerts"]);
  const kept = globalThis.fetch;
  globalThis.fetch = (async (input: any, init: any) => {
    const got = await answer(new URL(String(input), "http://localhost/").pathname, init?.body ? JSON.parse(init.body) : null);
    return got ? new Response(JSON.stringify(got)) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() };
  const geoEnv = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: noop, getCurrentPosition: noop } };
  try {
    const { act } = await import("react");
    const screen = await render(
      <RideMode route={ROUTE} points={[LINE[0], LINE[LINE.length - 1]]} loop={false} preset="default" dials={startDials("default")} prefs={{ ...readRidePrefs(null), output: "neither" }}
        onPrefs={noop} follow onFollow={noop} headingUp={false} onHeadingUp={noop} textSize="normal" onTextSize={noop} onView={noop} onEnd={noop} geoEnv={geoEnv as never} />,
    );
    const wait = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 100)));
    await wait();
    assert.equal(times(screen.text()), 0);
    await click(screen.button(/^More/));
    await click(screen.button(/^(Ride )?[Ww]eather/));
    await wait();
    assert.match(seen(screen.dialog("Ride weather")?.querySelector(".wx-sources")), new RegExp(`Checked .* · ${SAID}`));
  } finally {
    globalThis.fetch = kept;
  }
});

test("with an alert found and others not checked, both are said", async () => {
  const alert = { id: "a", event: "Wind Advisory", severity: "Moderate" as const, onset: null, ends: null, area: null, instruction: null, url: "https://alerts.weather.gov/x" };
  const screen = await render(<WeatherLines report={{ alerts: [alert], rain: null, unchecked: ["alerts"], alongM: [0] }} riding={false} now={Date.now()} />);
  assert.match(screen.text(), new RegExp(`Wind Advisory.*${SAID}`));
});
