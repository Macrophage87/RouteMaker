import { test } from "node:test";
import assert from "node:assert/strict";
import { archivedLink, dateFact, findRows, gpxRideTypes, gpxStartRide, keptFacts, loadRows, withTag, type Fact } from "./loadRows.ts";
import { setLanguageForTest, type Language } from "./i18n.ts";
import type { KeptRoute } from "./offlineRoutes.ts";
import type { SavedSummary } from "./savedRoutes.ts";

process.env.TZ = "America/New_York"; // A date is said in the rider's own zone: held, so the words are the same anywhere.
const NOW = Date.parse("2026-12-24T12:00:00Z");
const line = (facts: readonly Fact[]) => facts.map((f) => f.shown).join(" · ");
const dateSaid = (r: { created_at: string; opened_at?: string | null }, now: number) => dateFact(r, now)?.said ?? "";
const saved: SavedSummary = { id: 7, name: "Dupont to Glen Echo", source: "plan", distance_m: 16093, preset: "default", created_at: "2026-10-15T12:00:00Z", updated_at: "2026-10-15T12:00:00Z" };
const kept = { id: "#p=x", plan: "#p=x", title: "Union Station loop", distanceM: 8047, savedAt: 0, lastRide: false } as unknown as KeptRoute;
const named = (rows: readonly { name: string }[]) => rows.map((r) => r.name);

test("Load route's rows: saved routes first, then the ones kept on this device, each a name and one line in one unit", () => {
  const rows = loadRows([saved], [kept], false, [], NOW);
  assert.deepEqual(rows.map((r) => [r.kind, r.name]), [["saved", "Dupont to Glen Echo"], ["kept", "Union Station loop"]]);
  assert.deepEqual(rows[0].facts, [{ shown: "10.0 mi" }, { shown: "Oct 15", said: "Saved Oct 15" }]);
  assert.equal(line(keptFacts(kept)), "5.0 mi · On this device");
  assert.match(line(keptFacts({ ...kept, lastRide: true })), / · Last ride, on this device$/);
  assert.deepEqual(loadRows([], []), []);
});

test("a row's facts: the ride type unless Everyday, and GPX and Fixed as words", () => {
  const facts = (more: Partial<SavedSummary>) => loadRows([{ ...saved, ...more }], [], false, [], NOW)[0].facts.slice(1, -1);
  assert.deepEqual(facts({ figures: { sketch: null, climb_m: 100, quiet_pct: 91 } as never }), [{ shown: "↑328 ft", said: "328 ft climb" }, { shown: "91% quiet" }]);
  assert.equal(line(facts({ preset: "gravel" })), "Gravel");
  assert.equal(line(facts({ source: "gpx", fixed: true })), "GPX · Fixed");
});

test("the date is the one that orders the list, with its year only when it is not this one", () => {
  assert.equal(dateSaid(saved, NOW), "Saved Oct 15");
  assert.equal(dateSaid({ ...saved, opened_at: "2026-12-20T12:00:00Z" }, NOW), "Opened Dec 20");
  assert.equal(dateSaid({ ...saved, opened_at: "2026-10-01T12:00:00Z" }, NOW), "Saved Oct 15", "opened before it was last saved");
  assert.equal(dateSaid({ created_at: "2025-11-03T12:00:00Z" }, NOW), "Saved Nov 3, 2025");
  assert.equal(dateSaid({ created_at: "" }, NOW), "");
});

test("the search finds a route by name, tag, ride type, miles, month, year, GPX or a street on it", () => {
  const base = { ...saved, tags: [] as string[] };
  const rows = loadRows(
    [
      { ...base, id: 1, name: "W&OD to Ashburn", distance_m: 60_000, created_at: "2025-11-03T12:00:00Z" },
      { ...base, id: 2, name: "Long Commute", distance_m: 32_000, tags: ["Work"], created_at: "2026-10-02T12:00:00Z", figures: { sketch: null, streets: ["Matthew Henson Trail", "Rose Avenue"] } as never },
      { ...base, id: 3, name: "Sunday 20 mi loop", distance_m: 9_000, preset: "gravel", source: "gpx", created_at: "2026-06-02T12:00:00Z", opened_at: "2026-11-20T12:00:00Z" },
    ],
    [], false, [], NOW,
  );
  const find = (filter: string) => named(findRows(rows, filter).map((f) => f.row)).sort();
  assert.deepEqual(find("wod"), ["W&OD to Ashburn"], "punctuation does not count");
  assert.deepEqual(find("work"), ["Long Commute"]);
  assert.deepEqual(find("gravel"), ["Sunday 20 mi loop"]);
  assert.deepEqual(find("gpx"), ["Sunday 20 mi loop"]);
  assert.deepEqual(find("20 mi"), ["Long Commute", "Sunday 20 mi loop"], "within a tenth, or in the name");
  assert.deepEqual(find("20 miles"), ["Long Commute"]);
  assert.deepEqual(find("32km"), ["Long Commute"]);
  assert.deepEqual(find("25 mi"), []);
  assert.deepEqual(find("nov"), ["Sunday 20 mi loop", "W&OD to Ashburn"], "saved or opened then");
  assert.deepEqual(find("November 2025"), ["W&OD to Ashburn"]);
  assert.deepEqual(find("commute henson"), ["Long Commute"]);
  assert.equal(findRows(rows, "henson")[0].street, "Matthew Henson Trail");
  assert.equal(findRows(rows, "commute")[0].street, null, "found by its name: no street to say");
  assert.equal(findRows(rows, "").length, 3);
  assert.deepEqual(find("zanzibar"), []);
});

test("a distance typed is a whole figure: not the end of a longer one", () => {
  const base = { ...saved, distance_m: 1000 };
  const rows = loadRows(["120 mi epic", "2.5 mi lap", "1,025 mi tour", "25 min loop", "The 25 miles", "25-mile creek"].map((name, i) => ({ ...base, id: i + 1, name })), [], false, [], NOW);
  const find = (filter: string) => named(findRows(rows, filter).map((f) => f.row));
  assert.deepEqual(find("20 mi"), []);
  assert.deepEqual(find("25 mi"), ["The 25 miles", "25-mile creek"]);
  assert.deepEqual(find("5 mi"), []);
  assert.deepEqual(find("2.5 mi"), ["2.5 mi lap"]);
  assert.deepEqual(find("120 mi"), ["120 mi epic"]);
});

test("a figure alone finds the row that shows it", () => {
  const rows = loadRows([{ ...saved, id: 1, name: "A", distance_m: 23.4 * 1609.344 }, { ...saved, id: 2, name: "B", distance_m: 23.6 * 1609.344 }, { ...saved, id: 3, name: "v23.4 of it", distance_m: 900 }, { ...saved, id: 4, name: "Was 23.4", distance_m: 900 }], [], false, [], NOW);
  assert.deepEqual(named(findRows(rows, "23.4").map((f) => f.row)), ["A", "v23.4 of it", "Was 23.4"]);
  assert.deepEqual(named(findRows(rows, "3.4").map((f) => f.row)), []);
});

test("a road named by a distance is found as a road", () => {
  const on = (id: number, name: string, distance_m: number, streets: string[]) => ({ ...saved, id, name, distance_m, figures: { sketch: null, climb_m: null, quiet_pct: null, streets } });
  const rows = loadRows([on(1, "Farms", 50_000, ["Fern Road", "12 Mile Road"]), on(2, "Twelve", 12 * 1609.344, ["Fern Road", "12 Mile Road"]), on(3, "Other", 50_000, ["112 Mile Road"])], [], false, [], NOW);
  assert.deepEqual(findRows(rows, "12 mile road").map((f) => [f.row.name, f.street]), [["Farms", "12 Mile Road"], ["Twelve", "12 Mile Road"]]);
});

test("a month and year are found as the row writes them, in the language's own calendar", () => {
  // November 3, 2026: 12 Aban 1405, 2569 in the Buddhist era.
  const typed: [Language, string[], string[]][] = [
    ["fa", ["آبان", "آبان ۱۴۰۵", "1405"], ["نوامبر", "۱۴۰۴", "2026"]],
    ["ps", ["لړم", "۱۴۰۵"], ["2026"]],
    ["th", ["พ.ย.", "พฤศจิกายน 2569"], ["2026", "ธ.ค."]],
    ["ru", ["ноябрь", "ноября", "нояб. 2026"], ["октябрь"]],
    ["vi", ["thg 11", "tháng 11 2026"], ["tháng 1"]],
    ["ja", ["11月"], ["1月"]],
  ];
  try {
    for (const [language, finds, not] of typed) {
      setLanguageForTest(language);
      const rows = loadRows([{ ...saved, name: "A", created_at: "2026-11-03T12:00:00Z" }], [], false, [], NOW);
      for (const words of finds) assert.equal(findRows(rows, words).length, 1, `${language}: ${words}`);
      for (const words of not) assert.equal(findRows(rows, words).length, 0, `${language}: not ${words}`);
      // What the row itself shows, but the day, finds it. Japanese runs the two together.
      if (language !== "ja") assert.equal(findRows(rows, rows[0].facts.at(-1)!.shown.replace(/(^|\s)\p{Nd}{1,2}(?=\s|$)/u, "")).length, 1, language);
    }
    // The year is said where the calendar's own year is another one: January 2026 is 1404.
    setLanguageForTest("fa");
    assert.match(dateFact({ created_at: "2026-01-05T12:00:00Z" }, NOW)!.shown, /۱۴۰۴/);
  } finally {
    setLanguageForTest("en");
  }
});

test("a route from a server without streets is searched by the rest", () => {
  const rows = loadRows([{ ...saved, figures: { sketch: null, climb_m: 10, quiet_pct: 90 } as never }], [], false, [], NOW);
  assert.equal(findRows(rows, "henson").length, 0);
  assert.equal(findRows(rows, "dupont").length, 1);
});

test("Open GPX file offers every ride type but the transit ones, starting on the page's own", () => {
  const ids = gpxRideTypes().map((r) => r.id);
  assert.ok(ids.includes("default"));
  assert.ok(!ids.includes("bike-transit") && !ids.includes("bikeshare-transit"));
  assert.equal(gpxStartRide("trailmaxxing"), "trailmaxxing");
  assert.equal(gpxStartRide("bike-transit"), "default");
});

// ---- Tags and archive (the owner, 2026-11-07: "Put an 'archive' button on the view") ----

test("Load route lists the routes not archived, and Archived lists the archived alone, with what replaced one", () => {
  const base = { source: "plan" as const, distance_m: 1609, preset: "default", created_at: "2026-11-01T12:00:00Z", updated_at: "2026-11-01T12:00:00Z" };
  const rows3 = [
    { ...base, id: 2, name: "Commute 2", tags: ["Commute"] },
    { ...base, id: 1, name: "Commute", tags: ["Commute", "Trail"], archived_at: "2026-11-06T12:00:00Z", replaced_by: 2 },
    { ...base, id: 3, name: "Loop", tags: ["Loop"] },
  ];
  const live = loadRows(rows3, [kept]);
  assert.deepEqual(named(live), ["Commute 2", "Loop", "Union Station loop"]);
  const archived = loadRows(rows3, [kept], true);
  assert.deepEqual(named(archived), ["Commute"]);
  assert.ok(archived[0].kind === "saved" && archived[0].archived && archived[0].replacedBy === "Commute 2");
  // A tag chip keeps that tag's routes (not the kept ones, which have none); the search finds tags too.
  assert.deepEqual(named(withTag(live, "commute")), ["Commute 2"]);
  assert.equal(withTag(live, null).length, 3);
  assert.deepEqual(named(findRows(live, "loop").map((f) => f.row)), ["Loop", "Union Station loop"]);
  assert.deepEqual(named(findRows(live, "commute").map((f) => f.row)), ["Commute 2"]);
  assert.equal(archivedLink(6), "Archived (6)");
});

test("drafts are rows among the saved routes, the one last opened or made on top (the owner, 2026-11-09)", () => {
  const older: SavedSummary = { ...saved, id: 8, name: "Opened today", created_at: "2026-10-01T12:00:00Z", opened_at: "2026-11-09T09:00:00Z" };
  const draft = { id: "a".repeat(32), name: "Sandwich loop", source: "plan" as const, distance_m: 8047, preset: "default", created_at: "2026-11-08T12:00:00Z", expires_at: "2026-11-15T12:00:00Z" };
  const now = Date.parse("2026-11-09T12:00:00Z");
  const rows = loadRows([saved, older], [kept], false, [draft], now);
  assert.deepEqual(rows.map((r) => [r.kind, r.name]), [["saved", "Opened today"], ["draft", "Sandwich loop"], ["saved", "Dupont to Glen Echo"], ["kept", "Union Station loop"]]);
  assert.match(line(rows[1].facts), / · Draft, 6 days left$/);
  // The archived list holds no drafts.
  assert.deepEqual(loadRows([saved], [], true, [draft], now), []);
  // A tag leaves drafts out, as it does kept routes; the search finds them by name.
  assert.deepEqual(withTag(rows, "x"), []);
  assert.deepEqual(named(findRows(rows, "sandwich").map((f) => f.row)), ["Sandwich loop"]);
});
