// A transit trip kept checked while it is ridden (Stephen, 2026-11-02: "periodically check to see if there's any
// changes such as delays and the like. Make adjustments if not on the best route").
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { BOARDING_MS, CHECKED_PRESETS, LATE_TOLD_S, SWITCH_MIN_S, TRIP_CHECK_MS, TRIP_GONE_SAID, checkedTripOf, lateSaid, switchSaid, switchTo, tripChecked, tripVerdict } from "./tripCheck.ts";

const ORANGE = "Ride, Metro to Federal Triangle (Orange Line), ride";
const BLUE = "Ride, Metro to Federal Triangle (Blue Line), ride";
const RIDE = "Ride the whole way";
const option = (label: string, totalS: number, chosen = false) => ({ key: label, label, total_s: totalS, minutes: Math.round(totalS / 60), direct: label === RIDE, chosen });
const NOW = 1_000_000;
// The wiring (App.tsx, RideMode.tsx), read as source.
const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");

test("only the trips with transit are checked: Walk has none", () => {
  assert.deepEqual(CHECKED_PRESETS, ["bike-transit", "bikeshare-transit", "walk-transit"]);
  assert.equal(tripChecked("walk"), false);
  assert.equal(tripChecked("bike-transit"), true);
  assert.equal(tripChecked(null), false);
});

test("the trip ridden is its plan's key; its arrival is read at the first check", () => {
  assert.deepEqual(checkedTripOf({ key: KEYED(ORANGE), options: [opt(ORANGE, 1800, true)] }), { key: KEYED(ORANGE), arrivesAt: null, parks: false });
  assert.deepEqual(checkedTripOf({ key: "k-park", options: [opt(ORANGE, 1800), PARKED(1200, true)] }), { key: "k-park", arrivesAt: null, parks: true });
});

const KEYED = (label: string) => `k-${label}`;
const opt = (label: string, totalS: number, chosen = false) => ({ ...option(label, totalS, chosen), key: KEYED(label) });

const PARKED = (totalS: number, chosen = false) => ({ ...opt("Ride, MARC to Union Station, walk", totalS, chosen), key: "k-park", parked_at: "Penn Station", parked_note: "No bikes on this train: park yours at Penn Station." });

test("a ride with the bike is never changed to a trip that parks it, however much quicker", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  assert.equal(tripVerdict(trip, { options: [PARKED(600), opt(ORANGE, 1800, true)] }, NOW)?.kind, "same");
  // The next best that takes the bike is still changed to.
  const next = tripVerdict(trip, { options: [PARKED(600), opt(BLUE, 1500), opt(ORANGE, 1800, true)] }, NOW);
  assert.deepEqual(next, { kind: "switch", key: KEYED(BLUE), label: BLUE, savedS: 300 });
});

test("the ride's own trip gone: changed to the best that takes the bike, never to one that parks it", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  assert.deepEqual(tripVerdict(trip, { options: [PARKED(600, true), opt(RIDE, 3000)], asked_gone: true }, NOW), { kind: "gone" });
  const other = tripVerdict(trip, { options: [PARKED(600, true), opt(BLUE, 2400)], asked_gone: true }, NOW);
  assert.deepEqual(other, { kind: "switch", key: KEYED(BLUE), label: BLUE, savedS: null });
});

test("a ride that parks the bike may change to another that does", () => {
  const trip = { key: "k-old", arrivesAt: NOW + 1_800_000, parks: true };
  const quicker = tripVerdict(trip, { options: [PARKED(600), { ...PARKED(1800, true), key: "k-old" }] }, NOW);
  assert.equal(quicker?.kind === "switch" && quicker.key, "k-park");
  const gone = tripVerdict(trip, { options: [PARKED(600, true)], asked_gone: true }, NOW);
  assert.equal(gone?.kind === "switch" && gone.key, "k-park");
});

test("the first check only reads the trip's arrival; never a delay", () => {
  const verdict = tripVerdict({ key: KEYED(ORANGE), arrivesAt: null }, { options: [opt(ORANGE, 1800, true)] }, NOW);
  assert.deepEqual(verdict, { kind: "same", arrivesAt: NOW + 1_800_000, key: KEYED(ORANGE) });
});

test("the best trip (the API's first) replaces the one ridden where it is quicker by enough; barely quicker, not", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  const quicker = tripVerdict(trip, { options: [opt(BLUE, 1500), opt(ORANGE, 1500 + SWITCH_MIN_S, true)] }, NOW);
  assert.deepEqual(quicker, { kind: "switch", key: KEYED(BLUE), label: BLUE, savedS: SWITCH_MIN_S });
  const barely = tripVerdict(trip, { options: [opt(BLUE, 1700), opt(ORANGE, 1760, true)] }, NOW);
  assert.equal(barely?.kind, "same");
});

test("a trip the API says is gone is replaced by the best transit trip, however long; a label that changes is not a trip gone", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  assert.deepEqual(tripVerdict(trip, { options: [opt(RIDE, 1200, true), opt(BLUE, 2400)], asked_gone: true }, NOW), { kind: "switch", key: KEYED(BLUE), label: BLUE, savedS: null });
  // The same trip (the API matched its stops and lines) under another label and key: kept, its new key taken.
  const relabelled = tripVerdict(trip, { options: [{ ...opt("Ride, Metro to Smithsonian (Orange Line), ride", 1800, true), key: "k-new" }] }, NOW);
  assert.deepEqual(relabelled, { kind: "same", arrivesAt: NOW + 1_800_000, key: "k-new" });
});

// The release review's S2: riding or walking the whole way, though quicker, never hid a delay or a trip gone.
test("riding or walking the whole way, though quicker, is never changed to: a delay on the train is still said", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  const walk = { ...opt("Walk the whole way", 1500), walk: true };
  const late = tripVerdict(trip, { options: [opt(RIDE, 1560), walk, opt(ORANGE, 2160, true)] }, NOW);
  assert.deepEqual(late, { kind: "late", arrivesAt: NOW + 2_160_000, key: KEYED(ORANGE) });
});

test("a trip gone with no other transit trip left is said gone, and nothing is changed to", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  assert.deepEqual(tripVerdict(trip, { options: [opt(RIDE, 1560, true)], asked_gone: true }, NOW), { kind: "gone" });
  assert.equal(TRIP_GONE_SAID, "Your trip is no longer running as planned.");
  // App says it once: the checks stop.
  // Gone, and the trip it would change to cannot be ridden from here: said gone too, the checks stop.
  assert.match(app, /if \(verdict\.savedS !== null\) return null;\s*tripCheck\.current = null;\s*return TRIP_GONE_SAID;/);
  assert.match(app, /if \(verdict\.kind === "gone"\) \{\s*(?:\/\/.*\s*)?tripCheck\.current = null;\s*return TRIP_GONE_SAID;/);
});

test("a delay on the trip still best is said once it is enough later than last said", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  const late = tripVerdict(trip, { options: [opt(ORANGE, 1800 + LATE_TOLD_S, true)] }, NOW);
  assert.deepEqual(late, { kind: "late", arrivesAt: NOW + (1800 + LATE_TOLD_S) * 1000, key: KEYED(ORANGE) });
  assert.equal(tripVerdict(trip, { options: [opt(ORANGE, 1900, true)] }, NOW)?.kind, "same");
  assert.equal(tripVerdict(trip, { options: [] }, NOW), null);
});

test("a quicker trip gone once asked for by its key is not changed to, check after check", () => {
  // The Orange Line trip's ride as routed misses its train: only an answer asking for it knows.
  const riding = { key: KEYED(BLUE), arrivesAt: null };
  const first = { options: [opt(ORANGE, 1500), opt(BLUE, 2400, true)] };
  const second = { options: [opt(BLUE, 2400, true)], asked_gone: true };
  for (let check = 0; check < 3; check += 1) {
    const verdict = tripVerdict(riding, first, NOW);
    assert.ok(verdict?.kind === "switch" && verdict.key === KEYED(ORANGE));
    assert.equal(switchTo(riding, verdict, second), null);
  }
});

test("the quicker trip answered is changed to, under the key and name it has now", () => {
  const riding = { key: KEYED(BLUE), arrivesAt: null };
  const verdict = { kind: "switch", key: KEYED(ORANGE), label: ORANGE, savedS: 900 } as const;
  assert.deepEqual(switchTo(riding, verdict, { options: [opt(ORANGE, 1500, true)], asked_gone: false }), verdict);
  const renamed = { ...opt("Ride, Metro to Smithsonian (Orange Line), ride", 1500, true), key: "k-new" };
  assert.deepEqual(switchTo(riding, verdict, { options: [renamed] }), { ...verdict, key: "k-new", label: renamed.label });
});

test("the rider's trip gone, and the one asked for in its place gone too: the trip answered is the one named", () => {
  const riding = { key: "k-old", arrivesAt: null };
  const verdict = { kind: "switch", key: KEYED(ORANGE), label: ORANGE, savedS: null } as const;
  const got = switchTo(riding, verdict, { options: [opt(BLUE, 2400, true)], asked_gone: true });
  assert.deepEqual(got, { kind: "switch", key: KEYED(BLUE), label: BLUE, savedS: null });
  // Riding the whole way, or leaving the bike at a station, is not a trip to change to.
  assert.deepEqual(switchTo(riding, verdict, { options: [opt(RIDE, 2400, true)], asked_gone: true }), { kind: "gone" });
  assert.deepEqual(switchTo(riding, verdict, { options: [PARKED(2400, true)], asked_gone: true }), { kind: "gone" });
  // Nor is the trip just found gone, offered again by its estimate.
  assert.deepEqual(switchTo({ key: KEYED(BLUE), arrivesAt: null }, verdict, { options: [opt(BLUE, 2400, true)], asked_gone: true }), { kind: "gone" });
  assert.equal(switchTo({ ...riding, parks: true }, verdict, { options: [PARKED(2400, true)], asked_gone: true })?.kind, "switch");
});

test("the change and the delay are said in words", () => {
  assert.equal(switchSaid({ kind: "switch", key: "b", label: BLUE, savedS: 300 }), `Changed to a quicker trip, about 5 min sooner: ${BLUE}.`);
  assert.equal(switchSaid({ kind: "switch", key: "r", label: RIDE, savedS: null }), `Changed to: ${RIDE}. Your trip was no longer running as planned.`);
  assert.equal(lateSaid(NOW, () => "8:42 am"), "Delays on the way: now arriving about 8:42 am.");
});

// The wiring (App.tsx, RideMode.tsx): asked with the trip's key, checked again after each answer, and a change only
// to a trip that still has its transit after its line.

test("App asks with the trip's own key, re-checks the ride after every answer, and changes only to a trip with transit", () => {
  assert.match(app, /transitOption: key \} \}\)/);
  assert.match(app, /const result = await ask\(checking\.trip\.key\);\s*if \(!current\(\)/);
  assert.match(app, /const again = await ask\(verdict\.key\);\s*if \(!current\(\)/);
  assert.match(app, /onward\?\.some\(\(part\) => part\.kind === "transit"\)/);
  assert.match(app, /const current = \(\) => open\(\) && ridingNow\.current/);
});

test("the ride screen checks only before boarding, a share bike's only on the walk to its dock, and stops near the departure", () => {
  assert.match(ride, /const tripCheckOpen = !!onTripCheck && firstTransit >= 0 && toBoard && \(!trip\?\.shareBike \|\| walking\);/);
  assert.match(ride, /gate\.boardingSince === null \|\| Date\.now\(\) < gate\.boardingSince \+ gate\.waitS \* 1000 - BOARDING_MS/);
  assert.match(ride, /if \(!gate\.open \|\| ended\.current \|\| pausedRef\.current\) return false;/);
});

test("what a check says is shown as well as said (the release review's S2)", () => {
  assert.match(ride, /if \(said && open\(\)\) \{\s*notify\(said\);\s*showToast\(said\);/);
});

// The release review's S5: the owner's numbers as numbers, so a threshold moved fails here and not only where the cases
// are built from the constant.
test("a check every 2 minutes, a switch at 3 minutes saved, a delay said at 3 minutes, the last check a minute before boarding", () => {
  assert.equal(TRIP_CHECK_MS, 120_000);
  assert.equal(SWITCH_MIN_S, 180);
  assert.equal(LATE_TOLD_S, 180);
  assert.equal(BOARDING_MS, 60_000);
});

test("a trip 3 minutes quicker replaces the one ridden; 2 min 59 s quicker does not", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  const kept = tripVerdict(trip, { options: [opt(BLUE, 1500), opt(ORANGE, 1679, true)] }, NOW);
  assert.equal(kept?.kind, "same");
  const switched = tripVerdict(trip, { options: [opt(BLUE, 1500), opt(ORANGE, 1680, true)] }, NOW);
  assert.deepEqual(switched, { kind: "switch", key: KEYED(BLUE), label: BLUE, savedS: 180 });
});

test("a delay of 3 minutes is said; 2 min 59 s is not", () => {
  const trip = { key: KEYED(ORANGE), arrivesAt: NOW + 1_800_000 };
  assert.equal(tripVerdict(trip, { options: [opt(ORANGE, 1979, true)] }, NOW)?.kind, "same");
  assert.equal(tripVerdict(trip, { options: [opt(ORANGE, 1980, true)] }, NOW)?.kind, "late");
});
