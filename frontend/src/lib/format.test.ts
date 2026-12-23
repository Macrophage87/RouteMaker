// The one formatter: US customary first, metric in brackets (OWNER-DECISIONS 85).
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  AVOID_MAX_SPAN_M,
  FEET_BELOW_M,
  FEET_PER_MILE,
  KM_PER_MILE,
  METRES_PER_FOOT,
  METRES_PER_MILE,
  SEEK_MAX_SPAN_M,
  formatClimb,
  formatDistance,
  formatDistanceOneUnit,
  formatDuration,
  formatExtra,
  formatFeet,
  formatMileMarker,
  formatMileMarkerUnits,
  formatPerMile,
  formatRoughDistance,
  formatRunMiles,
  formatSeconds,
  formatSpeed,
  kmFigure,
  milesFigure,
  unitsFirst,
} from "./format.ts";
import { LANGUAGES } from "./i18n.ts";
import { setUnitsForTest } from "./units.ts";

test("a distance is miles first, kilometres in brackets, to one place", () => {
  assert.equal(formatDistance(7600), "4.7 mi (7.6 km)");
  assert.equal(formatDistance(5480), "3.4 mi (5.5 km)");
  assert.equal(formatDistance(1609.344), "1.0 mi (1.6 km)");
  assert.equal(milesFigure(12_300), "7.6");
});

test("a cue sheet's mile marker is always tenths of a mile, kilometres in brackets, never feet", () => {
  assert.equal(formatMileMarker(0), "0.0 mi (0.0 km)");
  assert.equal(formatMileMarker(100), "0.1 mi (0.1 km)");
  assert.equal(formatMileMarker(20_000), "12.4 mi (20.0 km)");
  assert.equal(formatMileMarkerUnits(20_000), "mi (20.0 km)");
});

test("below a tenth of a mile a distance is feet, metres in brackets, to the nearest ten from a hundred", () => {
  assert.equal(FEET_BELOW_M, 160.9344);
  assert.equal(formatDistance(152), "500 ft (150 m)");
  assert.equal(formatDistance(160.9), "530 ft (160 m)");
  assert.equal(formatDistance(FEET_BELOW_M), "0.1 mi (0.2 km)");
  assert.equal(formatDistance(20), "66 ft (20 m)");
  assert.equal(formatDistance(0), "0 ft (0 m)");
});

test("a very long ride keeps its tenth of a mile", () => {
  assert.equal(formatDistance(647_400), "402.3 mi (647.4 km)");
  assert.equal(formatDistance(1_000_000), "621.4 mi (1000.0 km)");
});

test("a round limit or span is whole miles and kilometres", () => {
  assert.equal(formatRoughDistance(SEEK_MAX_SPAN_M), "31 mi (50 km)");
  assert.equal(formatRoughDistance(162_000), "101 mi (162 km)");
  assert.equal(formatRoughDistance(200_000), "124 mi (200 km)");
  assert.equal(formatRoughDistance(AVOID_MAX_SPAN_M), "16 mi (25 km)");
});

test("a climb is feet first, metres in brackets, rounded", () => {
  assert.equal(formatClimb(81), "266 ft (81 m)");
  assert.equal(formatClimb(31.3), "103 ft (31 m)");
  assert.equal(formatClimb(0), "0 ft (0 m)");
  assert.equal(formatClimb(0.2), "1 ft (0 m)");
});

test("a speed is mph first, km/h in brackets", () => {
  assert.equal(formatSpeed(19.3), "12 mph (19 km/h)");
  assert.equal(formatSpeed(9.66), "6 mph (10 km/h)");
  assert.equal(formatSpeed(0), "0 mph (0 km/h)");
});

test("duration reads as minutes, then hours and minutes", () => {
  assert.match(formatDuration(1296), /^22 min$/);
  assert.match(formatDuration(3900), /^1 h 05 min$/);
  assert.match(formatDuration(20), /^1 min$/);
  assert.match(formatDuration(5400), /^1 h 30 min$/);
  assert.match(formatDuration(3599), /^1 h 00 min$/);
});

test("nonsense in gives a dash, not NaN", () => {
  for (const f of [formatDistance, formatDuration, formatClimb, formatSpeed, formatRoughDistance]) {
    assert.equal(f(Number.NaN), "–");
    assert.equal(f(-1), "–");
    assert.equal(f(Number.POSITIVE_INFINITY), "–");
  }
});

test("a count of seconds is singular at one and carries its number", () => {
  assert.doesNotMatch(formatSeconds(1), /seconds/);
  assert.match(formatSeconds(1), /^1 \S+$/);
  for (const n of [2, 5, 60]) {
    assert.match(formatSeconds(n), new RegExp(`^${n} `));
    assert.notEqual(formatSeconds(n).replace(String(n), ""), formatSeconds(1).replace("1", ""), `${n}`);
  }
});

test("nothing in the app writes a unit but this module", async () => {
  // Metric first anywhere else would be the change undone (OWNER-DECISIONS 85).
  const { readdirSync, readFileSync, statSync } = await import("node:fs");
  const { join } = await import("node:path");
  const root = new URL("..", import.meta.url).pathname;
  const offenders: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) {
        // The language lists (src/i18n) hold this module's own unit words, translated (lib/i18n.ts).
        if (name !== "rail-data" && name !== "licences" && name !== "i18n") walk(path);
        continue;
      }
      // spokenFigures.ts is this module's figures in words for a screen reader, US units first as here. cueBench.ts is
      // a developer's tool, never on a rider's screen: its transcripts are in metres along the line and the bench's mph.
      if (!/\.(ts|tsx)$/.test(name) || /\.test\./.test(name) || name === "format.ts" || name === "spokenFigures.ts" || name === "cueBench.ts") continue;
      readFileSync(path, "utf8").split("\n").forEach((line, i) => {
        const code = line
          .replace(/\/\/.*$/, "")
          .replace(/^\s*\*.*$/, "")
          .replace(/\/\*\*.*\*\//, "")
          .replace(/\}mi\.gpx/, "}");
        // Spelled-out units and JSX text too (the units review, round 1: M16, M18, M19).
        if (/(\}|\d)\s*(km|mi|ft|m|mph|km\/h|kilomet(re|er)s?|metres?|meters?|miles?|feet|foot)\b/.test(code)) {
          offenders.push(`${path}:${i + 1}: ${line.trim()}`);
        }
      });
    }
  };
  walk(root);
  assert.deepEqual(offenders, []);
});

test("the conversion factors are this module's alone: no other copy of a mile, a foot or a kilometre to drift", async () => {
  const { readdirSync, readFileSync, statSync } = await import("node:fs");
  const { join } = await import("node:path");
  const root = new URL("..", import.meta.url).pathname;
  const offenders: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) {
        if (name !== "rail-data" && name !== "licences" && name !== "i18n") walk(path);
        continue;
      }
      if (!/\.(ts|tsx|js|mjs)$/.test(name) || /\.test\./.test(name) || name === "format.ts") continue;
      readFileSync(path, "utf8").split("\n").forEach((line, i) => {
        if (/\b(1609\.344|1\.609344|3\.28084|0\.3048|5280)\b/.test(line.replace(/\/\/.*$/, ""))) offenders.push(`${path}:${i + 1}: ${line.trim()}`);
      });
    }
  };
  walk(root);
  assert.deepEqual(offenders, []);
  assert.equal(kmFigure(7600), "7.6");
  assert.equal(FEET_PER_MILE, 5280);
  assert.ok(Math.abs(METRES_PER_FOOT * FEET_PER_MILE - METRES_PER_MILE) < 1e-9);
  assert.ok(Math.abs(KM_PER_MILE * 1000 - METRES_PER_MILE) < 1e-9);
});

test("the map's scale shows miles and feet over kilometres and metres", async () => {
  const { readFileSync } = await import("node:fs");
  const view = readFileSync(new URL("../MapView.tsx", import.meta.url), "utf8");
  const metric = view.indexOf('map.addControl(scale("metric"), "bottom-right")');
  const imperial = view.indexOf('map.addControl(scale("imperial"), "bottom-right")');
  // A bottom corner stacks upwards: the control added last is on top.
  assert.ok(metric > 0 && imperial > metric);
});

test("the hills slider's notes name their own limits", async () => {
  const { AVOID_NOTE, SEEK_NOTE } = await import("./dialsPanel.ts");
  assert.match(SEEK_NOTE(), /up to 31 mi \(50 km\) apart\.$/);
  assert.match(AVOID_NOTE(), /up to 16 mi \(25 km\) apart\.$/);
});

test("an extra distance reads miles first, with a sign, and nothing for what cannot be one", () => {
  assert.equal(formatExtra(1931.2), "+1.2 mi (1.9 km)");
  assert.equal(formatExtra(0), "+0.0 mi (0.0 km)");
  assert.equal(formatExtra(28968.2), "+18.0 mi (29.0 km)");
  assert.equal(formatExtra(-5), "–");
  assert.equal(formatPerMile(0.585), "0.6 mi (1.0 km)");
  assert.equal(formatPerMile(1.824), "1.8 mi (2.9 km)");
  assert.equal(formatPerMile(0.01), "0.1 mi (0.2 km)");
  assert.equal(formatPerMile(10), "10 mi (16 km)");
  assert.equal(formatPerMile(Number.NaN), "–");
  assert.equal(formatExtra(Number.NaN), "–");
});

test("a rule's range says miles or pounds first, metric in brackets (the a11y review's N3)", async () => {
  const { milesRange, poundsRange } = await import("./format.ts");
  assert.equal(milesRange(0.7, 621, 1_000, 1_000_000), "0.7 to 621 miles (1 to 1,000 km)");
  assert.equal(poundsRange(150, 309, 68, 140), "150 to 309 pounds (68 to 140 kg)");
});

test("a run for the map's explanations: a quarter mile in feet, not rounded to 0.3 mi; half a mile and up as a distance", () => {
  assert.equal(formatRunMiles(0.25), "1,320 ft (0.4 km)");
  assert.equal(formatRunMiles(0.5), "0.5 mi (0.8 km)");
  assert.equal(formatRunMiles(1), "1.0 mi (1.6 km)");
  assert.equal(formatRunMiles(2.5), formatDistance(2.5 * METRES_PER_MILE));
});


test("a set distance in feet: whole feet with a thousands comma, whole metres", () => {
  assert.equal(formatFeet(304.8), "1,000 ft (305 m)");
  assert.equal(formatFeet(15.24), "50 ft (15 m)");
});

test("spelled units follow the language in force, with the app's own figures (backlog 2026-11-12)", async () => {
  const { setLanguageForTest } = await import("./i18n.ts");
  try {
    setLanguageForTest("es");
    assert.equal(formatSeconds(5), "5 segundos");
    assert.equal(formatSeconds(1), "1 segundo");
  } finally {
    setLanguageForTest("en");
  }
  assert.equal(formatSeconds(5), "5 seconds");
});

test("Ride's To stop and To the end rows: the rider's first unit alone, so each stays one line", () => {
  assert.equal(formatDistanceOneUnit(37_600), "23.4 mi");
  assert.equal(formatDistanceOneUnit(100), "330 ft");
  setUnitsForTest("metric");
  try {
    assert.equal(formatDistanceOneUnit(37_600), "37.6 km");
    assert.equal(formatDistanceOneUnit(100), "100 m");
  } finally {
    setUnitsForTest("us");
  }
});

test("the server's distances are turned round for a metric rider in every language, and back", async () => {
  const figures: Record<string, string> = { mi: "0.4", mi_end: "1.2", km: "0.6", km_end: "1.9", ft: "300", m: "91" };
  const phrases = ["{mi} to {mi_end} mi ({km} to {km_end} km)", "at {mi} mi ({km} km)", "{mi} mi ({km} km), for {ft} ft ({m} m)"];
  try {
    for (const lang of LANGUAGES) {
      const server = lang === "en" ? {} : ((await import(`../i18n/server/${lang}.ts`)) as { SERVER: Record<string, string> }).SERVER;
      for (const phrase of phrases) {
        const said = (server[phrase] ?? phrase).replace(/\{(\w+)\}/g, (_, k: string) => figures[k]);
        setUnitsForTest("metric");
        const turned = unitsFirst(said);
        // Each metric figure comes before its US twin, and nothing else moves.
        for (const [us, metric] of [["0.4", "0.6"], ["1.2", "1.9"], ["300", "91"]]) if (said.includes(us)) assert.ok(turned.indexOf(metric) < turned.indexOf(us), `${lang}: ${turned}`);
        assert.equal([...turned].sort().join(""), [...said].sort().join(""), lang);
        setUnitsForTest("us");
        assert.equal(unitsFirst(turned), said, lang);
      }
    }
    setUnitsForTest("metric");
    assert.equal(unitsFirst("on Route 29 and 1.2 mi (1.9 km) on"), "on Route 29 and 1.9 km (1.2 mi) on");
    assert.equal(unitsFirst("300–500 ft (91–152 m), 12 mph (19 km/h)"), "91–152 m (300–500 ft), 19 km/h (12 mph)");
  } finally {
    setUnitsForTest("us");
  }
});
