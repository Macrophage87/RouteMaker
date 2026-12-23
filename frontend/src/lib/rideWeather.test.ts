import { test } from "node:test";
import assert from "node:assert/strict";
import { headwind, leadLine, linePoints, rideWeather, ridingWind, windChill, winterLevel, type HourCell, type HoursReport, type LinePoint } from "./rideWeather.ts";

// 2026-12-03 2 PM Eastern, on the hour.
const START = Date.UTC(2026, 11, 3, 19, 0);
const H = 3600;

/** One cell's hours from 24 h before START to 48 h after, every value from `at(hour from START)`. */
function cell(at: (h: number) => Partial<Record<keyof HourCell, number | null>>): HourCell {
  const out: HourCell = { time: [], temp_f: [], dew_f: [], wind_mph: [], gust_mph: [], wind_from: [], rain_in: [], rain_pct: [], snow_in: [], code: [], vis_mi: [], wbgt_f: [], thunder_pct: [] };
  const base: Record<string, number | null> = { temp_f: 55, dew_f: 40, wind_mph: 5, gust_mph: 10, wind_from: 0, rain_in: 0, rain_pct: 0, snow_in: 0, code: 1, vis_mi: 10, wbgt_f: 60, thunder_pct: 0 };
  for (let h = -24; h < 48; h++) {
    out.time.push(START / 1000 + h * H);
    const v = { ...base, ...at(h) };
    for (const key of Object.keys(base)) (out[key as keyof HourCell] as (number | null)[]).push(v[key] ?? null);
  }
  return out;
}

/** A straight 30 km ride due north at 15 mph (6.7 m/s), points every 7.5 km, all in one cell. */
const PACE = 6.7;
const POINTS: LinePoint[] = [0, 7500, 15000, 22500, 30000].map((m) => ({ lon: -77, lat: 38.9 + m / 111_000, alongM: m, seconds: Math.round(m / PACE), bearing: 0 }));
const report = (c: HourCell): HoursReport => ({ cells: [c], at: POINTS.map(() => 0), checked: START / 1000, unchecked: [] });

test("wind chill: the NWS's own table, and the air where the formula does not apply", () => {
  assert.equal(Math.round(windChill(30, 10)), 21);
  assert.equal(Math.round(windChill(0, 15)), -19);
  assert.equal(windChill(60, 20), 60);
  assert.equal(windChill(30, 2), 30);
});

test("riding into the wind adds to it; with it behind, the rider's own speed is most of it", () => {
  // North at 15 mph into a 12 mph wind from the north, and away from it.
  const into = ridingWind(15, 0, 12, 0);
  const away = ridingWind(15, 180, 12, 0);
  assert.equal(Math.round(into), 35); // 1.5 x (15 + 8)
  assert.equal(Math.round(away), 11); // 1.5 x (15 - 8)
  assert.equal(Math.round(headwind(0, 12, 0)), 12);
  assert.equal(Math.round(headwind(180, 12, 0)), -12);
});

test("a hot afternoon leads with the NWS's WBGT, says what it does, and when it eases", () => {
  const sheet = rideWeather(report(cell((h) => ({ temp_f: 92, wbgt_f: h <= 3 ? 88 : 80, thunder_pct: h >= 3 ? 40 : 0 }))), POINTS, START, PACE);
  const [lead] = sheet.issues;
  assert.equal(lead.kind, "heat");
  assert.match(lead.text, /^Heat: WBGT 88°F \(high\) from the start$/);
  assert.match(lead.effect ?? "", /Heat illness/);
  assert.equal(sheet.strip?.title, "WBGT over the ride");
  assert.deepEqual(sheet.strip?.cells.map((c) => c.value), ["88°", "88°"].concat(sheet.strip!.cells.slice(2).map((c) => c.value)));
  assert.match(sheet.window ?? "", /^WBGT under 82°F leaving at /);
  assert.equal(leadLine(sheet)?.text, lead.text);
});

test("no verdict: an ordinary day has no line before Start, and nothing says ride or don't", () => {
  const sheet = rideWeather(report(cell(() => ({}))), POINTS, START, PACE);
  assert.equal(leadLine(sheet), null);
  for (const issue of sheet.issues) assert.doesNotMatch(issue.text, /don't ride|do not ride|no-go|unsafe/i);
});

test("a cold windy morning: hands and face from wind chill at riding speed, the body by effort, no frostbite at 6°F", () => {
  // 24°F, wind 12 mph from the north, the ride north into it.
  const sheet = rideWeather(report(cell(() => ({ temp_f: 24, dew_f: 10, wind_mph: 12, gust_mph: 20, wind_from: 0 }))), POINTS, START, PACE);
  const kinds = sheet.issues.map((i) => i.kind);
  assert.equal(kinds[0], "cold");
  assert.ok(!kinds.includes("frostbite"));
  assert.match(sheet.issues[0].text, /fingers and toes go numb|exposed skin stings/);
  assert.match(sheet.issues[0].effect ?? "", /^Wind chill at riding speed -?\d+°F/);
  assert.equal(sheet.issues.at(-1)?.kind, "body");
  assert.match(sheet.issues.at(-1)!.text, /Body warms once moving/);
  assert.equal(sheet.strip?.title, "Wind chill at riding speed");
});

test("frostbite only below freezing and at a 0°F wind chill at riding speed", () => {
  const sheet = rideWeather(report(cell(() => ({ temp_f: 5, wind_mph: 15, wind_from: 0 }))), POINTS, START, PACE);
  assert.equal(sheet.issues[0].kind, "frostbite");
});

test("rain then ice: ice outranks the rain that comes first, and the dry window is a fact", () => {
  // 37°F at the start, rain from the second hour, 33°F by the end; rain this morning too.
  const c = cell((h) => ({ temp_f: h < 1 ? 37 : 33, dew_f: 30, rain_in: h === -6 || h >= 1 ? 0.15 : 0, rain_pct: h >= 1 ? 80 : 10 }));
  const points = POINTS.map((p, i) => ({ ...p, seconds: i * 1800 }));
  const sheet = rideWeather({ ...report(c), at: points.map(() => 0) }, points, START, PACE);
  const kinds = sheet.issues.map((i) => i.kind);
  assert.equal(kinds[0], "ice");
  assert.match(sheet.issues[0].text, /^Ice possible from 3:00 PM: 33°F after rain, melt or frost$/);
  assert.match(sheet.issues[0].effect ?? "", /Black ice looks like wet pavement/);
  assert.ok(kinds.includes("rain") && kinds.includes("coldwet"));
  assert.ok(kinds.indexOf("coldwet") < kinds.indexOf("rain"));
  assert.equal(sheet.window, "Above 34°F until 3:00 PM");
});

test("no ice at 33°F on a dry day, nor at 36°F after rain", () => {
  const dry = rideWeather(report(cell(() => ({ temp_f: 33, dew_f: 20 }))), POINTS, START, PACE);
  assert.ok(!dry.issues.some((i) => i.kind === "ice"));
  const warm = rideWeather(report(cell((h) => ({ temp_f: 36, rain_in: h === -3 ? 0.2 : 0 }))), POINTS, START, PACE);
  assert.ok(!warm.issues.some((i) => i.kind === "ice"));
});

test("a thunderstorm on the route leads, and an NWS warning for it lends its link", () => {
  const alert = { id: "a", event: "Severe Thunderstorm Warning", severity: "Severe", onset: null, ends: null, area: null, instruction: null, url: "https://forecast.weather.gov/x" };
  const sheet = rideWeather(report(cell((h) => ({ code: h >= 1 ? 95 : 3, wbgt_f: 85 }))), POINTS, START, PACE, [alert]);
  assert.equal(sheet.issues[0].kind, "thunder");
  assert.equal(sheet.issues[0].alert?.url, alert.url);
  assert.equal(sheet.issues.filter((i) => i.kind === "alert").length, 0);
});

test("an NWS alert with nothing of ours to join keeps a line of its own, Severe first", () => {
  const alert = { id: "a", event: "Flash Flood Warning", severity: "Severe", onset: null, ends: null, area: null, instruction: null, url: "u" };
  const sheet = rideWeather(report(cell(() => ({ wbgt_f: 91 }))), POINTS, START, PACE, [alert]);
  assert.deepEqual(sheet.issues.slice(0, 2).map((i) => i.kind), ["alert", "heat"]);
});

test("Leaving later reads the hours at the later time", () => {
  const c = cell((h) => ({ wbgt_f: h >= 5 ? 89 : 70 }));
  assert.ok(!rideWeather(report(c), POINTS, START, PACE).issues.some((i) => i.kind === "heat"));
  assert.equal(rideWeather(report(c), POINTS, START + 5 * H * 1000, PACE).issues[0].kind, "heat");
});

test("points along the line carry its bearing and the seconds to them", () => {
  const line = [
    [-77, 38.9],
    [-77, 39.0],
    [-76.9, 39.0],
  ];
  const pts = linePoints(line, 5);
  assert.equal(pts[0].seconds, 0);
  assert.ok(Math.abs(pts[0].bearing) < 1 || Math.abs(pts[0].bearing - 360) < 1);
  assert.ok(Math.abs(pts.at(-1)!.bearing - 90) < 2);
  assert.equal(pts.at(-1)!.seconds, Math.round(pts.at(-1)!.alongM / 5));
});

test("a chance of rain all day is never called dry later (the 2026-12-03 review)", () => {
  const sheet = rideWeather(report(cell(() => ({ rain_pct: 60 }))), POINTS, START, PACE);
  assert.equal(sheet.issues[0].kind, "rain");
  assert.equal(sheet.window, null);
});

test("gusts from the start that rise later: the line and its window count from the first gusty hour, not the worst", () => {
  const sheet = rideWeather(report(cell((h) => ({ gust_mph: h < 0 ? 10 : h < 1 ? 30 : 40 }))), POINTS, START, PACE);
  const gusts = sheet.issues.find((i) => i.kind === "wind" && i.rank < 13)!;
  assert.match(gusts.text, /^Gusts to 40 mph \(64 km\/h\) from the start$/);
  assert.doesNotMatch(sheet.window ?? "", /until/);
});

test("a Severe NWS warning merged into our own minor line leads, with no easier window", () => {
  const warning = { id: "a", event: "Severe Thunderstorm Warning", severity: "Severe", headline: "", url: "https://alerts.weather.gov/a", onset: null, ends: null } as never;
  const sheet = rideWeather(report(cell(() => ({ thunder_pct: 30 }))), POINTS, START, PACE, [warning]);
  assert.equal(sheet.issues[0].kind, "thunder");
  assert.ok(sheet.issues[0].rank < 0 && sheet.issues[0].alert);
  assert.equal(sheet.window, null);
});

test("in a ride the first point is where the rider is: here and now, not the start", () => {
  const sheet = rideWeather(report(cell(() => ({ vis_mi: 0.1 }))), POINTS, START, PACE, [], true);
  assert.match(sheet.issues.find((i) => i.kind === "fog")!.text, /^Dense fog now, here$/);
});

test("an ordinary winter ride (cool fingers only) keeps the line before Start quiet; the sheet still says it", () => {
  const sheet = rideWeather(report(cell(() => ({ temp_f: 44, dew_f: 30, wind_mph: 5, wind_from: 0 }))), POINTS, START, PACE);
  assert.ok(sheet.issues.some((i) => i.kind === "cold"), "in the sheet");
  assert.equal(leadLine(sheet), null);
});

test("a Moderate NWS alert joined to a quiet line of ours still shows before Start", () => {
  const alert = { id: "c", event: "Cold Weather Advisory", severity: "Moderate", onset: null, ends: null, area: null, instruction: null, url: "u" };
  const sheet = rideWeather(report(cell(() => ({ temp_f: 44, dew_f: 30, wind_mph: 5, wind_from: 0 }))), POINTS, START, PACE, [alert]);
  const line = leadLine(sheet);
  assert.ok(line, "the alert is not dropped");
  assert.equal(sheet.issues[0].kind, "cold", "joined to our own line");
  assert.equal(sheet.issues[0].alert?.event, "Cold Weather Advisory");
});

test("tides in a ride under way: the pass time counts from the rider's place, and a high far from it is no line", () => {
  // The rider is 15 km along; the station is passed 7.5 km on, about 19 minutes later.
  const rest = POINTS.slice(2).map((p) => ({ ...p, seconds: Math.round((p.alongM - 15000) / PACE) }));
  const at = (events: { t: number; high: boolean }[]) => rideWeather({ ...report(cell(() => ({}))), at: rest.map(() => 0), tide: { station: "Washington", alongM: 22500, events } }, rest, START, PACE, [], true);
  const near = at([{ t: START / 1000 + 3600, high: true }]);
  const line = near.issues.find((i) => i.kind === "tide");
  assert.ok(line && line.rank === 15);
  assert.equal(line.at, START + Math.round((7500 / PACE) * 1000));
  assert.match(line.text, /^High tide \d+:\d\d [AP]M, near /);
  assert.ok(near.summary.some((r) => r.kind === "tide"));
  // A high three hours after passing: no line, still in the summary.
  const far = at([{ t: START / 1000 + 3 * 3600, high: true }]);
  assert.equal(far.issues.some((i) => i.kind === "tide"), false);
  assert.ok(far.summary.some((r) => r.kind === "tide"));
});

test("the winter level grows with how likely ice or snow is (the owner, 2026-12-06)", () => {
  const level = (at: Parameters<typeof cell>[0], alerts: Parameters<typeof rideWeather>[4] = []) => winterLevel(rideWeather(report(cell(at)), POINTS, START, PACE, alerts));
  // A mild dry day, and a cold dry one: no moisture, no ice.
  assert.equal(level(() => ({})), null);
  assert.equal(level(() => ({ temp_f: 25, dew_f: 5 })), null);
  // Rain six hours ago, now just above freezing: possible. At freezing: likely.
  assert.equal(level((h) => ({ temp_f: 34, rain_in: h === -6 ? 0.1 : 0 })), "possible");
  assert.equal(level((h) => ({ temp_f: 30, dew_f: 10, rain_in: h === -6 ? 0.1 : 0 })), "likely");
  // Snow on the ground on a mild afternoon: likely.
  assert.equal(level(() => ({ temp_f: 40, snow_in: 3 })), "likely");
  // Freezing rain (WMO 66) during the ride: expected.
  assert.equal(level((h) => ({ temp_f: 31, code: h === 1 ? 66 : 1 })), "expected");
});

test("an NWS winter storm or ice alert makes the winter level expected; a heat or flood alert does not", () => {
  const alert = (event: string) => [{ id: event, event, severity: "Moderate", headline: event, onset: null, ends: null, url: "https://example.org/a" }] as unknown as Parameters<typeof rideWeather>[4];
  const dry = report(cell(() => ({})));
  assert.equal(winterLevel(rideWeather(dry, POINTS, START, PACE, alert("Winter Storm Warning"))), "expected");
  assert.equal(winterLevel(rideWeather(dry, POINTS, START, PACE, alert("Freezing Rain Advisory"))), "expected");
  assert.equal(winterLevel(rideWeather(dry, POINTS, START, PACE, alert("Flood Watch"))), null);
  // A marine alert about ice on ships is not ice on the road (review 2026-12-06).
  assert.equal(winterLevel(rideWeather(dry, POINTS, START, PACE, alert("Freezing Spray Advisory"))), null);
  assert.equal(winterLevel(rideWeather(dry, POINTS, START, PACE, alert("Freezing Fog Advisory"))), "expected");
});

test("riders' fresh reports on the route read a winter level where the weather says nothing, and never lower it", () => {
  assert.equal(winterLevel({ issues: [] }), null);
  assert.equal(winterLevel({ issues: [] }, "possible"), "possible");
  assert.equal(winterLevel({ issues: [{ winter: "expected" } as never] }, "likely"), "expected");
  assert.equal(winterLevel({ issues: [{ winter: "possible" } as never] }, "likely"), "likely");
});

test("the card's reasons: new snow in the last day, and why black ice is possible (the owner, 2026-12-07)", () => {
  // 3 in of new snow over the night (an inch an hour, 10 to 8 hours before the start), 31°F, then melt is not it: frost.
  const snowy = cell((h) => ({ temp_f: 31, dew_f: 30, snow_in: 3 }));
  snowy.snowfall_in = snowy.time.map((_, k) => (k - 24 >= -10 && k - 24 < -7 ? 1 : 0));
  const sheet = rideWeather(report(snowy), POINTS, START, PACE);
  assert.equal(sheet.winterWhy[0], "3 in of snow fell in the last 24 hours.");
  assert.ok(sheet.winterWhy.includes("31°F with frost forming: black ice possible."));
  assert.ok(sheet.winterWhy.some((line) => /^Snow on the ground/.test(line)));
  // Rain this morning, now 33°F: the cause is the rain, and no snow is said.
  const wet = rideWeather(report(cell((h) => ({ temp_f: 33, dew_f: 25, rain_in: h === -6 ? 0.1 : 0 }))), POINTS, START, PACE);
  assert.deepEqual(wet.winterWhy, ["33°F after rain in the last 24 hours: black ice possible."]);
  // Rain yesterday afternoon, 20 hours before a 33°F start, still counts (24 hours since the review of 2026-12-09).
  const refreeze = rideWeather(report(cell((h) => ({ temp_f: 33, dew_f: 25, rain_in: h === -20 ? 0.1 : 0 }))), POINTS, START, PACE);
  assert.deepEqual(refreeze.winterWhy, ["33°F after rain in the last 24 hours: black ice possible."]);
  // A mild dry day: nothing to say.
  assert.deepEqual(rideWeather(report(cell(() => ({}))), POINTS, START, PACE).winterWhy, []);
});

test("an NWS winter alert is named among the reasons", () => {
  const alerts = [{ id: "w", event: "Winter Storm Warning", severity: "Moderate", headline: "w", onset: null, ends: null, url: "https://example.org/a" }] as unknown as Parameters<typeof rideWeather>[4];
  assert.deepEqual(rideWeather(report(cell(() => ({}))), POINTS, START, PACE, alerts).winterWhy, ["Winter Storm Warning"]);
});

test("an alert merged into the ice line is said once, by its cause and its name (review of #1555)", () => {
  const alerts = [{ id: "f", event: "Winter Weather Advisory", severity: "Moderate", headline: "f", onset: null, ends: null, url: "https://example.org/a" }] as unknown as Parameters<typeof rideWeather>[4];
  const sheet = rideWeather(report(cell((h) => ({ temp_f: 33, dew_f: 25, rain_in: h === -6 ? 0.1 : 0 }))), POINTS, START, PACE, alerts);
  assert.deepEqual(sheet.winterWhy, ["33°F after rain in the last 24 hours: black ice possible. (Winter Weather Advisory)"]);
});

test("snow forecast before a later start is not said to have fallen", () => {
  const snowy = cell(() => ({ temp_f: 40 }));
  snowy.snowfall_in = snowy.time.map((_, k) => (k - 24 >= 2 && k - 24 < 5 ? 1 : 0));
  const later = rideWeather(report(snowy), POINTS, START + 6 * H * 1000, PACE);
  assert.equal(later.winterWhy[0], "3 in of snow in the 24 hours before the start.");
});

test("rain in the day before leaving: standing water while it lies, soft dirt trails once the roads have dried (Stephen 2026-12-05)", () => {
  // 0.4 in this morning, the last of it in the hour to 9 AM.
  const wet = cell((h) => ({ rain_in: h >= -8 && h < -4 ? 0.1 : 0 }));
  const sheet = rideWeather(report(wet), POINTS, START, PACE);
  const line = sheet.issues.find((i) => i.kind === "wet");
  assert.ok(line && line.rank === 12, "before Start too");
  assert.match(line.text, /^Standing water likely: 0\.4 in of rain in the last day, ended 9:00 AM$/);
  assert.match(line.about ?? "", /fenders/);
  assert.deepEqual(sheet.summary.find((r) => r.kind === "past"), { kind: "past", label: "Rain in the last day", value: "0.4 in, ended 9:00 AM" });
  // The same rain on a drying day (0.05 in an hour of ET0): little lies, the dirt stays soft.
  const dried = { ...wet, et_in: wet.time.map(() => 0.05) };
  const after = rideWeather(report(dried), POINTS, START, PACE).issues.find((i) => i.kind === "wet");
  assert.ok(after && after.rank === 14);
  assert.match(after.text, /^Dirt trails may be soft: /);
  // Rain two days ago, or none: no line, and the summary says none.
  const dry = rideWeather(report(cell(() => ({}))), POINTS, START, PACE);
  assert.equal(dry.issues.some((i) => i.kind === "wet"), false);
  assert.equal(dry.summary.find((r) => r.kind === "past")?.value, "None");
});

test("the chart keeps the extreme WBGT line over the high one, two degrees apart (v0.35.1 review)", () => {
  const sheet = rideWeather(report(cell(() => ({ temp_f: 95, wbgt_f: 91 }))), POINTS, START, PACE);
  const wbgt = sheet.breaks.filter((b) => b.series === "wbgt").map((b) => b.label);
  assert.ok(wbgt.includes("extreme"));
  assert.equal(wbgt.includes("high"), false);
});

test("a wind with no direction on record is never called north", () => {
  const sheet = rideWeather(report(cell(() => ({ wind_mph: 8, gust_mph: 9, wind_from: null }))), POINTS, START, PACE);
  const wind = sheet.summary.find((r) => r.kind === "wind")?.value ?? "";
  assert.equal(/north|from the/.test(wind), false, wind);
});

test("a damp cell does not hide a soaked one further along (v0.35.1 re-check)", () => {
  // Start: a little rain, not dried. Later on the route: 0.3 in, all dried off by a sunny afternoon.
  const damp = cell((h) => ({ rain_in: h === -2 ? 0.05 : 0 }));
  const soaked = { ...cell((h) => ({ rain_in: h >= -20 && h < -17 ? 0.1 : 0 })), et_in: damp.time.map(() => 0.05) };
  const sheet = rideWeather({ cells: [damp, soaked], at: [0, 0, 1, 1, 1], checked: START / 1000, unchecked: [] }, POINTS, START, PACE);
  assert.match(sheet.issues.find((i) => i.kind === "wet")?.text ?? "", /^Dirt trails may be soft: 0\.3 in/);
});

test("an hour is called clear only when the hazard is gone at any level, not merely milder", () => {
  // The hazard at its worst on a ride leaving now, milder but still there on every later one.
  const windowOf = (now: Parameters<typeof cell>[0], later: Parameters<typeof cell>[0]) => rideWeather(report(cell((h) => (h < 3 ? now(h) : later(h)))), POINTS, START, PACE).window;
  assert.equal(windowOf(() => ({ temp_f: 95, wbgt_f: 91 }), () => ({ temp_f: 95, wbgt_f: 85 })), null);
  assert.equal(windowOf(() => ({ code: 95 }), () => ({ thunder_pct: 60 })), null);
  assert.equal(windowOf(() => ({ rain_in: 0.2, rain_pct: 90 }), () => ({ rain_in: 0.05, rain_pct: 80 })), null);
  assert.equal(windowOf(() => ({ temp_f: -10, wind_mph: 15 }), () => ({ temp_f: 5, wind_mph: 15 })), null);
  assert.equal(windowOf(() => ({ temp_f: 31, code: 66, rain_in: 0.05 }), () => ({ temp_f: 30 })), null);
  // Cold and wet, then a warmer rain: not dry.
  assert.equal(windowOf(() => ({ temp_f: 48, rain_in: 0.05 }), () => ({ temp_f: 55, rain_in: 0.05 })), null);
  // Gone altogether: the window is said.
  assert.match(windowOf(() => ({ code: 95 }), () => ({})) ?? "", /^No thunder leaving at /);
});

test("the hours before a hazard are called clear only when a milder one is not already there", () => {
  const long = POINTS.map((p, i) => ({ ...p, seconds: i * 3600 }));
  const windowOf = (at: Parameters<typeof cell>[0]) => rideWeather(report(cell(at)), long, START, PACE).window;
  assert.doesNotMatch(windowOf((h) => ({ rain_in: h >= 3 ? 0.2 : 0.05, rain_pct: 80 })) ?? "", /^Dry until/);
  assert.doesNotMatch(windowOf((h) => ({ code: h >= 3 ? 95 : 3, thunder_pct: 60 })) ?? "", /^No thunder until/);
  assert.match(windowOf((h) => ({ rain_in: h >= 3 ? 0.2 : 0 })) ?? "", /^Dry until/);
});

test("above 34°F is said only of air above it, not of a freezing hour with no moisture left", () => {
  // Rain 20 hours before the start: it no longer counts 5 hours on, and the air is still 30°F.
  assert.equal(rideWeather(report(cell((h) => ({ temp_f: 30, dew_f: 10, rain_in: h === -20 ? 0.1 : 0 }))), POINTS, START, PACE).window, null);
});

test("rain, its chance, gusts and storms are read from the hour the rider is in, stamped at its end", () => {
  // A ride of 8 minutes from 2:10 PM; Open-Meteo's value at 3:00 PM (h = 1) is the hour from 2 to 3 PM.
  const short = POINTS.slice(0, 2).map((p, i) => ({ ...p, seconds: i * 480 }));
  const at = (minutes: number, values: Parameters<typeof cell>[0]) => rideWeather({ ...report(cell(values)), at: [0, 0] }, short, START + minutes * 60_000, PACE);
  const has = (sheet: ReturnType<typeof at>, kind: string) => sheet.issues.some((i) => i.kind === kind);
  const now = at(10, (h) => (h === 1 ? { rain_in: 0.2, rain_pct: 90, gust_mph: 40 } : {}));
  assert.match(now.issues.find((i) => i.kind === "rain")?.text ?? "", /^Soaking rain from the start/);
  assert.equal(now.strip?.cells[0].value, "90%");
  assert.equal(now.summary.find((r) => r.kind === "rain")?.value, "90% chance, up to 0.2 in an hour");
  assert.ok(has(now, "wind"));
  assert.ok(has(at(10, (h) => (h === 1 ? { code: 95 } : {})), "thunder"));
  // Over by 2 PM: nothing of it on the ride.
  const over = at(10, (h) => (h === 0 ? { rain_in: 0.2, rain_pct: 90, gust_mph: 40, code: 95 } : {}));
  assert.ok(!has(over, "rain") && !has(over, "wind") && !has(over, "thunder"));
  // The NWS's chance of thunder is stamped at the hour's start.
  assert.ok(has(at(50, (h) => (h === 0 ? { thunder_pct: 60 } : {})), "thunder"));
  assert.ok(!has(at(50, (h) => (h === 1 ? { thunder_pct: 60 } : {})), "thunder"));
  // The air stays the nearest hour's.
  assert.equal(at(10, (h) => ({ temp_f: h === 0 ? 60 : 50 })).summary[0].value, "60°F");
  // Rain falling now on freezing air is ice now.
  assert.ok(has(at(10, (h) => ({ temp_f: 33, dew_f: 20, rain_in: h === 1 ? 0.05 : 0 })), "ice"));
});

test("snow still to fall is not said to have fallen", () => {
  const snowy = cell(() => ({ temp_f: 40 }));
  snowy.snowfall_in = snowy.time.map((_, k) => (k - 24 === 1 ? 1 : 0));
  assert.deepEqual(rideWeather(report(snowy), POINTS, START + 40 * 60_000, PACE).winterWhy, []);
});

test("snow is called snow, never rain", () => {
  const snowing = (h: number) => ({ temp_f: 25, dew_f: 15, code: h >= -3 ? 73 : 3, rain_pct: h >= -3 ? 90 : 0 });
  const c = cell(snowing);
  c.snowfall_in = c.time.map((_, k) => (k - 24 >= -3 ? 0.3 : 0));
  const sheet = rideWeather(report(c), POINTS, START, PACE);
  assert.ok(sheet.issues.some((i) => i.text === "Snow from the start, at the start"));
  for (const text of [...sheet.issues.map((i) => i.text), ...sheet.winterWhy]) assert.doesNotMatch(text, /rain|water/i);
  assert.deepEqual(sheet.summary.find((r) => r.kind === "rain"), { kind: "rain", label: "Snow", value: "90% chance" });
  // Ice still leads and still sets the plan's winter level, by its real cause.
  assert.match(sheet.issues[0].text, /^Ice possible from the start: 25°F after snow$/);
  assert.equal(winterLevel(sheet), "likely");
  // Snow with no chance given: no row, never "Dry".
  assert.equal(rideWeather(report(cell(() => ({ temp_f: 25, code: 73 }))), POINTS, START, PACE).summary.some((r) => r.kind === "rain"), false);
  // Only a chance, in freezing air.
  const chance = rideWeather(report(cell(() => ({ temp_f: 25, dew_f: 5, rain_pct: 40 }))), POINTS, START, PACE);
  assert.ok(chance.issues.some((i) => i.text === "Snow possible from the start (40%)"));
  assert.ok(!chance.issues.some((i) => i.kind === "rain"));
  // Just above freezing with no snow forecast, a chance is of rain.
  assert.ok(rideWeather(report(cell(() => ({ temp_f: 35, dew_f: 5, rain_pct: 40 }))), POINTS, START, PACE).issues.some((i) => i.kind === "rain"));
});

test("an hour when the rain has turned to snow is not called dry", () => {
  const c = cell((h) => (h < 3 ? { temp_f: 40, rain_in: 0.05, rain_pct: 90 } : { temp_f: 36, code: 73, rain_pct: 90 }));
  assert.equal(rideWeather(report(c), POINTS, START, PACE).window, null);
});
