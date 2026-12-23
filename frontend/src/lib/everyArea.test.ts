// The page's half of "the same trip works in every map area" (tests/test_every_area.py, which fails on an area with
// no trip in fixtures/test-places.json). Each file runs in its own process, so the page here is as it opens: no
// GET /api/coverage yet. This hides App.tsx's own order at load.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { LonLat } from "./geo.ts";
import { namesCityOutside } from "./geocode.ts";
import { lightClock, solarDay } from "./lightTimes.ts";
import { decodePlan, encodePlan } from "./planHash.ts";
import { entryText } from "./report311Log.ts";
import { JURISDICTIONS } from "./report311Sites.ts";

type Place = { name: string; lon: number; lat: number; names: { city: string }; report311: keyof typeof JURISDICTIONS };
type Trip = { from: Place; to: Place; sunset: string };
const areas = (JSON.parse(readFileSync(new URL("../../../fixtures/test-places.json", import.meta.url), "utf8")) as { areas: Record<string, Trip> }).areas;

const LINK = "a link opened before coverage loads loses its points";
const CITY = "the search box says the map does not reach this city (due before the area is served)";
/** What is wrong, by check and area: each must fail until it is fixed, and then its row goes. */
const KNOWN: Record<string, string> = {
  "link virginia": LINK,
  "link western-md-pittsburgh": LINK,
  "link virginia-rest": LINK,
  "link west-virginia": LINK,
  "link maryland-delaware": LINK,
  "city virginia-rest": CITY,
  "city maryland-delaware": CITY,
  "311 maryland-delaware": "a report on a Delaware state road gives the road department as its place",
};

function check(name: string, area: string, run: () => void): void {
  const wrong = KNOWN[`${name} ${area}`];
  test(`${area}: ${name}${wrong ? ` (known: ${wrong})` : ""}`, () => {
    if (wrong) assert.throws(run, assert.AssertionError, `${name} ${area} is fixed: take its row out of KNOWN`);
    else run();
  });
}

for (const [area, { from, to, sunset }] of Object.entries(areas)) {
  check("link", area, () => {
    const points: LonLat[] = [[from.lon, from.lat], [to.lon, to.lat]];
    assert.deepEqual(decodePlan(encodePlan(points, "default")).points, points);
  });

  check("city", area, () => {
    for (const { names } of [from, to]) assert.equal(namesCityOutside(names.city), false, names.city);
  });

  check("311", area, () => {
    for (const place of [from, to]) {
      assert.match(JURISDICTIONS[place.report311]?.url ?? "", /^https:\/\//, `${place.name} has no 311 website`);
      const said = entryText({ id: "a", kind: "pothole", lat: place.lat, lon: place.lon, place: null, note: "", at: "2026-12-21", changed: "2026-12-21", rev: 0, where: place.report311, reported: null });
      assert.doesNotMatch(said, /state roads|VDOT/, place.name);
    }
  });

  check("sunset", area, () => {
    const at = solarDay(Date.parse("2026-12-21T17:00:00Z"), from.lat, from.lon).sunset;
    const [hours, minutes] = lightClock(at ?? 0).split(/[: ]/).map(Number);
    const [h, m] = sunset.split(":").map(Number);
    assert.ok(Math.abs((hours + 12) * 60 + minutes - (h * 60 + m)) < 3, `${lightClock(at ?? 0)}, not ${sunset}`);
  });
}
