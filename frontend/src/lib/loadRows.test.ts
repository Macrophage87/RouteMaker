import { test } from "node:test";
import assert from "node:assert/strict";
import type { ImportNote } from "./gpxPlan.ts";
import type { PresetId } from "./presets.ts";
import { archivedLink, dateFact, findRows, foldTrips, gpxRideTypes, gpxStartRide, hideTrip, keptFacts, loadRows, moreOfTrip, withTag, type Fact } from "./loadRows.ts";
import { LANGUAGES, loadLanguage, setLanguageForTest, type Language } from "./i18n.ts";
import type { KeptRoute } from "./offlineRoutes.ts";
import type { Ends, SavedSummary } from "./savedRoutes.ts";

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
  assert.equal(line(facts({ preset: "bikeshare", ebike: true })), "Bikeshare e-bike");
  assert.equal(line(facts({ preset: "cargo", ebike: true })), "Cargo", "it has no e-bike type of its own");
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

test("a day is found with its month though the name has a word the month begins", () => {
  const found = (name: string, day: string, filter: string) => findRows(loadRows([{ ...saved, id: 1, name, created_at: `${day}T17:00:00Z` }], [], false, [], NOW), filter).length;
  assert.equal(found("December lights", "2026-12-20", "Dec 20"), 1);
  assert.equal(found("Market St", "2026-03-12", "Mar 12"), 1);
  assert.equal(found("Market St", "2026-03-11", "Mar 12"), 0);
  assert.equal(found("Market St", "2026-03-12", "Market 12"), 0, "Market is no month");
});

test("a day is found with its month, as the row writes it, and never alone", async () => {
  const days = ["2026-12-20", "2026-12-02", "2025-12-20", "2026-11-20"];
  const rows = () => loadRows(days.map((day, i) => ({ ...saved, id: i + 1, name: `Ride ${"ABCD"[i]}`, created_at: `${day}T17:00:00Z` })), [], false, [], NOW);
  const find = (filter: string) => named(findRows(rows(), filter).map((f) => f.row));
  assert.deepEqual(find("Dec 20"), ["Ride A", "Ride C"]);
  assert.deepEqual(find("20 december"), ["Ride A", "Ride C"]);
  assert.deepEqual(find("Dec 20, 2025"), ["Ride C"]);
  assert.deepEqual(find("Dec 2"), ["Ride B"]);
  assert.deepEqual(find("dec 3"), []);
  assert.deepEqual(find("20"), [], "a bare number is no date");
  try {
    for (const language of LANGUAGES) {
      await loadLanguage(language);
      setLanguageForTest(language);
      const shown = rows()[0].facts.at(-1)!.shown;
      assert.deepEqual(find(shown), ["Ride A", "Ride C"], `${language}: ${shown}`);
    }
  } finally {
    setLanguageForTest("en");
  }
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
  const file = (preset: PresetId | null, dials: object = {}, notes: ImportNote[] = []) => ({ preset, dials, notes });
  assert.equal(gpxStartRide("trailmaxxing", [file(null), file(null)]), "trailmaxxing", "files from elsewhere");
  assert.equal(gpxStartRide("trailmaxxing", [file("cargo"), file("cargo")]), "cargo");
  assert.equal(gpxStartRide("trailmaxxing", [file("cargo"), file(null)]), "trailmaxxing", "not one ride type for them all");
  // On these the file's own line is not followed: planned from the points, or for Rebalance the start alone.
  for (const id of ["rebalance", "bikeshare", "bike-transit", "bikeshare-transit"] as const) assert.equal(gpxStartRide("trailmaxxing", [file(id)]), "trailmaxxing", id);
  assert.equal(gpxStartRide("trailmaxxing", [file("cargo", { loop: true })]), "trailmaxxing", "a loop");
  assert.equal(gpxStartRide("trailmaxxing", [file("default", {}, [{ kind: "preset-gone", id: "rocket" }])]), "trailmaxxing", "no longer offered");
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

// ---- The routes of one trip (the owner, 2026-12-24: "I like the version idea") ----

const HOME: Ends[number] = [-77.03, 39.0];
const WORK: Ends[number] = [-77.04, 38.9];
/** This many metres east. */
const east = ([lon, lat]: Ends[number], m: number): Ends[number] => [lon + m / (111_320 * Math.cos((lat * Math.PI) / 180)), lat];
/** Saved routes in this order, the first the most recent. */
const ridden = (...list: [string, Ends | null | undefined][]) =>
  loadRows(list.map(([name, ends], i) => ({ ...saved, id: i + 1, name, created_at: new Date(NOW - i * 86_400_000).toISOString(), figures: { sketch: null, climb_m: null, quiet_pct: null, ends } })), [], false, [], NOW);
const trips = (rows: ReturnType<typeof ridden>) => foldTrips(rows).map(({ top, rest }) => [top.name, ...rest.map((r) => r.name)]);

test("routes with the same start and end are one trip, whatever their names, under the most recent", () => {
  assert.deepEqual(
    trips(ridden(["A", [HOME, WORK]], ["Museum", [HOME, east(WORK, 5000)]], ["B", [east(HOME, 390), WORK]], ["C", [HOME, east(WORK, 390)]], ["Far start", [east(HOME, 410), WORK]], ["Far end", [HOME, east(WORK, 410)]])),
    [["A", "B", "C"], ["Museum"], ["Far start"], ["Far end"]],
  );
});

test("a trip does not creep: each route is compared with the most recent alone", () => {
  assert.deepEqual(trips(ridden(["A", [HOME, WORK]], ["B", [east(HOME, 300), WORK]], ["B2", [east(HOME, 390), WORK]], ["C", [east(HOME, 600), WORK]], ["D", [east(HOME, 900), WORK]], ["D2", [east(HOME, 990), WORK]])), [["A", "B", "B2"], ["C", "D", "D2"]]);
});

test("the way back is another trip", () => {
  assert.deepEqual(trips(ridden(["There", [HOME, WORK]], ["Back", [WORK, HOME]], ["There 2", [HOME, WORK]], ["There 3", [HOME, WORK]])), [["There", "There 2", "There 3"], ["Back"]]);
  const near = east(HOME, 450);
  assert.deepEqual(trips(ridden(["Up", [HOME, near]], ["Down", [near, HOME]], ["Down 2", [near, HOME]], ["Down 3", [near, HOME]])), [["Up"], ["Down", "Down 2", "Down 3"]], "a short one too");
});

test("loops from one start are a trip only where their names match without version marks and brackets", () => {
  const loop: Ends = [HOME, east(HOME, 100)];
  assert.deepEqual(
    trips(ridden(["Lake loop v2 (gravel)", loop], ["Hills", loop], ["lake loop", loop], ["Lake Loop (copy)", loop], ["Lake loop", [WORK, WORK]], ["Lake loop", [HOME, WORK]], ["Lake loop 30", loop])),
    [["Lake loop v2 (gravel)", "lake loop", "Lake Loop (copy)"], ["Hills"], ["Lake loop"], ["Lake loop"], ["Lake loop 30"]],
  );
  assert.deepEqual(trips(ridden(["(copy)", loop], ["v2", loop], ["(old)", loop])), [["(copy)"], ["v2"], ["(old)"]], "a name of marks alone is itself");
});

test("a route whose ends are not known is on its own; a draft with them is one of its trip", () => {
  assert.deepEqual(trips(ridden(["A", null], ["A", null], ["A", undefined])), [["A"], ["A"], ["A"]]);
  const draft = { id: "a".repeat(32), name: "Draft", source: "plan" as const, distance_m: 8047, preset: "default", created_at: "2026-12-23T12:00:00Z", expires_at: "2026-12-30T12:00:00Z" };
  const route = { ...saved, figures: { sketch: null, climb_m: null, quiet_pct: null, ends: [HOME, WORK] as Ends } };
  const other = { ...route, id: 2, name: "Other" };
  assert.deepEqual(trips(loadRows([route, other], [kept], false, [{ ...draft, ends: [HOME, WORK] }], NOW)), [["Draft", route.name, "Other"], [kept.title]]);
  assert.deepEqual(trips(loadRows([route], [kept], false, [draft], NOW)), [["Draft"], [route.name], [kept.title]]);
});

test("routes made at the same moment keep the list's order", () => {
  const same = ["B", "A", "C"].map((name, i) => ({ ...saved, id: i + 1, name, figures: { sketch: null, climb_m: null, quiet_pct: null, ends: [HOME, WORK] as Ends } }));
  assert.deepEqual(trips(loadRows(same, [], false, [], NOW)), [["B", "A", "C"]]);
});

test("200 routes fold in well under a frame's work, none of them alike", () => {
  const rows = ridden(...Array.from({ length: 200 }, (_, i): [string, Ends] => [`R${i}`, [east(HOME, i * 500), i % 2 ? WORK : east(HOME, i * 500)]]));
  const start = performance.now();
  assert.equal(foldTrips(rows).length, 200);
  // About 10 ms here; room for a slow machine.
  assert.ok(performance.now() - start < 250, `${performance.now() - start} ms`);
});

test("two routes of one trip stay two rows, each in its own place; one that has left holds the place of the other two", () => {
  const rows = ridden(["A", [HOME, WORK]], ["Museum", null], ["B", [HOME, WORK]], ["Park", null], ["C", [HOME, WORK]]);
  assert.deepEqual(trips(rows.slice(0, 4)), [["A"], ["Museum"], ["B"], ["Park"]]);
  assert.deepEqual(foldTrips(rows, new Set([rows[0].key])).map(({ top, rest }) => [top.name, ...rest.map((r) => r.name)]), [["B", "C"], ["Museum"], ["Park"]]);
  assert.deepEqual(foldTrips(rows.slice(0, 4), new Set([rows[0].key])).map(({ top }) => top.name), ["Museum", "B", "Park"], "two rows from the start");
});

test("how many more of a trip, in each language: none is the English, and the button's words are in its full name", async () => {
  try {
    for (const language of LANGUAGES) {
      await loadLanguage(language);
      setLanguageForTest(language);
      for (const [short, full] of [[moreOfTrip(3), moreOfTrip(3, "Lake")], [hideTrip(), hideTrip("Lake")]]) {
        assert.ok(full.includes(short) && full.includes("Lake"), `${language}: ${short} / ${full}`);
        assert.equal(/more|hide/i.test(short), language === "en", `${language}: ${short}`);
      }
      assert.ok(moreOfTrip(3).includes("3"));
    }
    setLanguageForTest("en");
    assert.deepEqual([moreOfTrip(2), moreOfTrip(2, "A"), hideTrip(), hideTrip("A")], ["2 more, same start and end", "2 more, same start and end as A", "Hide", "Hide routes with the same start and end as A"]);
  } finally {
    setLanguageForTest("en");
  }
});
