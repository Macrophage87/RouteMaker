import { test } from "node:test";
import assert from "node:assert/strict";
import { archivedLink, dateSaid, findRows, gpxRideTypes, gpxStartRide, keptLine, loadRows, withTag } from "./loadRows.ts";
import type { KeptRoute } from "./offlineRoutes.ts";
import type { SavedSummary } from "./savedRoutes.ts";

const NOW = Date.parse("2026-12-24T12:00:00Z");
const saved: SavedSummary = { id: 7, name: "Dupont to Glen Echo", source: "plan", distance_m: 16093, preset: "default", created_at: "2026-10-15T12:00:00Z", updated_at: "2026-10-15T12:00:00Z" };
const kept = { id: "#p=x", plan: "#p=x", title: "Union Station loop", distanceM: 8047, savedAt: 0, lastRide: false } as unknown as KeptRoute;
const named = (rows: readonly { name: string }[]) => rows.map((r) => r.name);

test("Load route's rows: saved routes first, then the ones kept on this device, each a name and one line in one unit", () => {
  const rows = loadRows([saved], [kept], false, [], NOW);
  assert.deepEqual(rows.map((r) => [r.kind, r.name]), [["saved", "Dupont to Glen Echo"], ["kept", "Union Station loop"]]);
  assert.match(rows[0].detail, /^10(\.0)? mi$/);
  assert.equal(rows[0].when, "Saved Oct 15");
  assert.match(keptLine(kept), /^5(\.0)? mi · On this device$/);
  assert.match(keptLine({ ...kept, lastRide: true }), / · Last ride, on this device$/);
  assert.deepEqual(loadRows([], []), []);
});

test("a row's facts: the ride type unless Everyday, and GPX and Fixed as words", () => {
  const facts = (more: Partial<SavedSummary>) => loadRows([{ ...saved, ...more }], [], false, [], NOW)[0].detail.replace(/^\S+ mi/, "");
  assert.equal(facts({ figures: { sketch: null, climb_m: 100, quiet_pct: 91 } as never }), " · 328 ft climb · 91% quiet");
  assert.equal(facts({ preset: "gravel" }), " · Gravel");
  assert.equal(facts({ source: "gpx", fixed: true }), " · GPX · Fixed");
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
  assert.match(rows[1].detail, / · Draft, 6 days left$/);
  // The archived list holds no drafts.
  assert.deepEqual(loadRows([saved], [], true, [draft], now), []);
  // A tag leaves drafts out, as it does kept routes; the search finds them by name.
  assert.deepEqual(withTag(rows, "x"), []);
  assert.deepEqual(named(findRows(rows, "sandwich").map((f) => f.row)), ["Sandwich loop"]);
});
