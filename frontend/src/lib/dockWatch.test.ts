// A share bike's planned docks watched with live counts (Stephen, 2026-12-12): lib/dockWatch.ts as plain functions,
// and the docks a Bikeshare or Bikeshare + transit trip plans (lib/rideTrip.ts shareDocks).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { BikesharePlan, RouteResponse, TransitPlan, TransitStep } from "./api.ts";
import type { DockInfo, DocksAnswer } from "./bikeshareDocks.ts";
import type { LonLat } from "./geo.ts";
import { loadLanguage, setLanguageForTest } from "./i18n.ts";
import { rideTripOf } from "./rideTrip.ts";
import {
  DOCK_WATCH_MS,
  dockOut,
  dockRunOut,
  dropoffFullSaid,
  findWatched,
  movedPickup,
  tripDockedAt,
  walkOnFrom,
  walkOnTo,
  pickupChangedSaid,
  pickupOutSaid,
  watchPath,
  watchedLeg,
  type ShareDocks,
  type WatchedDock,
} from "./dockWatch.ts";

await loadLanguage("es");

const M_PER_DEG = 111_195;
const LAT = 38.9;
const KX = M_PER_DEG * Math.cos((LAT * Math.PI) / 180);
const at = (east: number, north: number): LonLat => [-77.05 + east / KX, LAT + north / M_PER_DEG];

const PICKUP: WatchedDock = { at: at(0, 0), name: "4th & E St NW" };
const DROPOFF: WatchedDock = { at: at(1000, 0), name: "Union Station" };
const DOCKS: ShareDocks = { bike: "classic", pickup: PICKUP, dropoff: DROPOFF };

const info = (name: string, where: LonLat, counts: Partial<DockInfo> = {}): DockInfo => ({
  id: name,
  name,
  lon: where[0],
  lat: where[1],
  classic: 3,
  ebikes: 2,
  docks: 4,
  closed: false,
  ...counts,
});
const answer = (docks: DockInfo[], availability: DocksAnswer["availability"] = "live"): DocksAnswer => ({
  availability,
  as_of: null,
  docks,
  free_bikes: [],
  operators: [],
  credit: [],
});

test("looked at every minute, the server's feed cache", () => {
  assert.equal(DOCK_WATCH_MS, 60_000);
});

test("the pick-up is watched on the walk to it, the drop-off while riding to it, nothing after arrival", () => {
  assert.equal(watchedLeg(DOCKS, true, false), "pickup");
  assert.equal(watchedLeg(DOCKS, false, false), "dropoff");
  assert.equal(watchedLeg(DOCKS, false, true), null);
  assert.equal(watchedLeg(null, true, false), null);
  // An e-bike taken or left outside a dock: no dock to watch on that leg.
  assert.equal(watchedLeg({ ...DOCKS, pickup: null }, true, false), null);
  assert.equal(watchedLeg({ ...DOCKS, dropoff: null }, false, false), null);
});

test("the planned dock is found by its name near it, else the nearest right there", () => {
  const named = info("4th & E St NW", at(80, 0));
  const other = info("Other", at(10, 0));
  assert.equal(findWatched(PICKUP, [other, named]), named);
  assert.equal(findWatched(PICKUP, [other]), other);
  assert.equal(findWatched(PICKUP, [info("Far", at(60, 0))]), null);
  assert.equal(findWatched(PICKUP, [info("4th & E St NW", at(400, 0))]), null);
});

test("out: none of the planned kind to take, or no free slot, or closed; unknown is not told", () => {
  assert.equal(dockOut(info("a", PICKUP.at, { classic: 0 }), "pickup", "classic"), true);
  assert.equal(dockOut(info("a", PICKUP.at, { classic: 0 }), "pickup", "ebike"), false);
  assert.equal(dockOut(info("a", PICKUP.at, { ebikes: 0 }), "pickup", "ebike"), true);
  // Kinds not told apart: any bike counts for either.
  assert.equal(dockOut(info("a", PICKUP.at, { classic: null, ebikes: null, bikes: 1 }), "pickup", "ebike"), false);
  assert.equal(dockOut(info("a", PICKUP.at, { classic: null, ebikes: null, bikes: 0 }), "pickup", "classic"), true);
  assert.equal(dockOut(info("a", PICKUP.at, { docks: 0 }), "dropoff", "classic"), true);
  assert.equal(dockOut(info("a", PICKUP.at, { docks: 1 }), "dropoff", "classic"), false);
  assert.equal(dockOut(info("a", PICKUP.at, { classic: null }), "pickup", "classic"), false);
  assert.equal(dockOut(info("a", PICKUP.at, { classic: 5, closed: true }), "pickup", "classic"), true);
  assert.equal(dockOut(info("a", PICKUP.at, { docks: null, closed: true }), "dropoff", "classic"), true);
  assert.equal(dockOut(null, "pickup", "classic"), false);
});

test("one look: told once per dock; a failed look or a dock with bikes again says nothing", async () => {
  const told = new Set<string>();
  let asked = 0;
  const empty = async () => {
    asked += 1;
    return answer([info("4th & E St NW", PICKUP.at, { classic: 0 })]);
  };
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", told, empty), 0);
  // Told already: not asked again, not told again.
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", told, empty), null);
  assert.equal(asked, 1);
  // The drop-off is a dock of its own.
  assert.equal(await dockRunOut("dropoff", DROPOFF, "classic", told, async () => answer([info("Union Station", DROPOFF.at, { docks: 0 })])), 0);
  const fresh = new Set<string>();
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", fresh, async () => null), null);
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", fresh, async () => Promise.reject(new Error("offline"))), null);
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", fresh, async () => answer([info("4th & E St NW", PICKUP.at, { classic: 0 })], "unavailable")), null);
  // A stale feed's counts are old: not acted on.
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", fresh, async () => answer([info("4th & E St NW", PICKUP.at, { classic: 0 })], "stale")), null);
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", fresh, async () => answer([info("4th & E St NW", PICKUP.at, { classic: 2 })])), null);
  assert.equal(fresh.size, 0);
});

test("a party: fewer bikes or free slots than riders is short, said with what is left", async () => {
  assert.equal(dockOut(info("a", PICKUP.at, { classic: 3 }), "pickup", "classic", 4), true);
  assert.equal(dockOut(info("a", PICKUP.at, { classic: 4 }), "pickup", "classic", 4), false);
  assert.equal(dockOut(info("a", PICKUP.at, { docks: 1 }), "dropoff", "classic", 2), true);
  assert.equal(dockOut(info("a", PICKUP.at, { classic: null }), "pickup", "classic", 4), false);
  const told = new Set<string>();
  assert.equal(await dockRunOut("pickup", PICKUP, "classic", told, async () => answer([info("4th & E St NW", PICKUP.at, { classic: 2 })]), 4), 2);
  assert.equal(await dockRunOut("dropoff", DROPOFF, "classic", told, async () => answer([info("Union Station", DROPOFF.at, { docks: 3 })]), 4), 3);
  assert.equal(pickupOutSaid("4th & E St NW", "classic", 2), "Only 2 classic bikes available at 4th & E St NW now.");
  assert.equal(pickupOutSaid("4th & E St NW", "ebike", 1), "Only 1 e-bike available at 4th & E St NW now.");
  assert.equal(pickupChangedSaid("A", "classic", "B", 1), "Only 1 classic bike available at A now: changed to B.");
  assert.equal(dropoffFullSaid("Union Station", 3), "Only 3 free slots at Union Station now.");
});

test("the look asks the docks endpoint for a small box around the dock", () => {
  const path = watchPath(PICKUP)!;
  assert.match(path, /^\/api\/bikeshare\/docks\?bbox=/);
  assert.doesNotMatch(path, /operators=/, "whichever system is there");
});

test("the words, in English and through the catalog", () => {
  assert.equal(pickupOutSaid("4th & E St NW", "classic"), "No classic bikes at 4th & E St NW now.");
  assert.equal(pickupOutSaid("4th & E St NW", "ebike"), "No e-bikes at 4th & E St NW now.");
  assert.equal(pickupChangedSaid("4th & E St NW", "classic", "5th & F St NW"), "No classic bikes at 4th & E St NW now: changed to 5th & F St NW.");
  assert.equal(dropoffFullSaid("Union Station"), "No free slots at Union Station now.");
  setLanguageForTest("es");
  try {
    assert.notEqual(dropoffFullSaid("Union Station"), "No free slots at Union Station now.");
    assert.match(dropoffFullSaid("Union Station"), /Union Station/);
    assert.match(pickupChangedSaid("A", "ebike", "B"), /A.*B/);
  } finally {
    setLanguageForTest("en");
  }
});

test("a new start counts only where it is another dock", () => {
  assert.equal(movedPickup(PICKUP, { at: at(300, 0), name: "5th & F St NW" }), "5th & F St NW");
  assert.equal(movedPickup(PICKUP, { at: at(5, 0), name: "4th & E St NW" }), null);
  assert.equal(movedPickup(PICKUP, { at: at(300, 0), name: "4th & E St NW" }), null);
  assert.equal(movedPickup(PICKUP, { at: at(300, 0), name: null }), null);
  assert.equal(movedPickup(PICKUP, null), null);
});

// --- The docks a trip plans (lib/rideTrip.ts) -------------------------------------------------

function line(extra: Partial<RouteResponse>): RouteResponse {
  return {
    preset: "bikeshare",
    geometry: { type: "LineString", coordinates: [at(0, 0), at(500, 0), at(1000, 0)] },
    distance_m: 1000,
    duration_s: 300,
    attribution: [],
    description: [],
    bikeshare: null,
    transit: null,
    ...extra,
  } as unknown as RouteResponse;
}
const SHARE = {
  bike: "ebike",
  ending: "dock",
  start: { kind: "dock", name: "4th & E St NW", lon: at(0, 0)[0], lat: at(0, 0)[1], availability: "known", bikes_available: 5, docks_available: 3 },
  end: { kind: "dock", name: "Union Station", lon: at(1000, 0)[0], lat: at(1000, 0)[1], availability: "known", bikes_available: 2, docks_available: 9 },
  walk_start: { geometry: { type: "LineString", coordinates: [at(0, -400), at(0, 0)] }, distance_m: 400, duration_s: 300, to: "4th & E St NW" },
  walk_end: null,
} as unknown as BikesharePlan;

test("a Bikeshare trip watches its two docks with its own bike; not an e-bike outside a dock, nor a Rebalance Ride", () => {
  const trip = rideTripOf(line({ bikeshare: SHARE }), [])!;
  assert.deepEqual(trip.shareDocks, { bike: "ebike", pickup: { at: at(0, 0), name: "4th & E St NW" }, dropoff: { at: at(1000, 0), name: "Union Station" } });
  const free = rideTripOf(line({ bikeshare: { ...SHARE, start: { ...SHARE.start, kind: "free_bike" }, end: { ...SHARE.end, kind: "outside_dock" } } }), [])!;
  assert.deepEqual(free.shareDocks, { bike: "ebike", pickup: null, dropoff: null });
  assert.equal(rideTripOf(line({ bikeshare: { ...SHARE, rebalance: true } as BikesharePlan }), [])!.shareDocks, null);
});

const step_ = (s: Partial<TransitStep>): TransitStep =>
  ({ text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [], ...s }) as TransitStep;

test("a Bikeshare + transit trip watches the take step's dock and the dock its share bike rides to, for a classic bike", () => {
  const plan = {
    mode: "bikeshare-transit",
    key: "k",
    options: [],
    steps: [
      step_({ mode: "take", to: "4th & E St NW", coordinates: [at(0, -400), at(0, 0)] }),
      step_({ mode: "bikeshare", to: "Eastern Market", route_line: true }),
      step_({ mode: "enter" }),
      step_({ mode: "metro", to: "Federal Triangle", coordinates: [at(1000, 0), at(5000, 4000)] }),
    ],
    departure: null,
    credits: [],
    notes: [],
  } as unknown as TransitPlan;
  const trip = rideTripOf(line({ preset: "bikeshare-transit", transit: plan }), [at(0, -400), at(5000, 4000)])!;
  assert.deepEqual(trip.shareDocks, { bike: "classic", pickup: { at: at(0, 0), name: "4th & E St NW" }, dropoff: { at: at(1000, 0), name: "Eastern Market" } });
});

// --- The drop-off full: the bike leg ends at the new dock, the walk on from there ---------------------------

const NEW_DOCK: WatchedDock = { at: at(700, 200), name: "3rd & H St NE" };
const walkAnswer = (from: LonLat, to: LonLat, metres: number): RouteResponse =>
  line({
    preset: "walk",
    geometry: { type: "LineString", coordinates: [from, to] },
    distance_m: metres,
    duration_s: metres / 1.3,
    transit: { mode: "walk", key: "w", options: [], steps: [step_({ mode: "walk", route_line: true, turns: [] })], departure: null, credits: [], notes: [] } as unknown as TransitPlan,
  } as Partial<RouteResponse>);

test("a Bikeshare trip docked elsewhere: the finish names the new dock and the new walk's distance, the walk on is the new one, the new dock is watched", () => {
  const destination = at(1000, -300);
  const trip = rideTripOf(line({ bikeshare: { ...SHARE, walk_start: null, walk_end: { geometry: { type: "LineString", coordinates: [at(1000, 0), destination] }, distance_m: 300, duration_s: 240, to: "the finish" } } as BikesharePlan }), [])!;
  assert.match(trip.finish!.shown, /^Dock at Union Station\. Walk /);
  const on = walkOnTo(trip, trip.shareDocks!.dropoff!);
  assert.deepEqual(on.at, destination, "the walk on goes where the planned one did");
  const walk = walkOnFrom(walkAnswer(NEW_DOCK.at, destination, 600), on.to)!;
  const docked = tripDockedAt(trip, trip.shareDocks!.dropoff!, NEW_DOCK, walk, true);
  assert.equal(docked.finish!.shown, "Dock at 3rd & H St NE. Walk 0.4 mi (0.6 km) to the finish.");
  assert.doesNotMatch(docked.finish!.spoken, /Union Station/);
  assert.equal(docked.onward!.length, 1);
  assert.deepEqual(docked.onward![0].kind === "walk" && docked.onward![0].model.coordinates[0], NEW_DOCK.at, "the walk starts at the new dock");
  assert.deepEqual(docked.shareDocks!.dropoff, NEW_DOCK);
});

test("a Bikeshare trip with no walk after its dock: docked elsewhere, the walk to where the planned dock was is added", () => {
  const trip = rideTripOf(line({ bikeshare: { ...SHARE, walk_start: null } }), [])!;
  assert.equal(trip.onward!.length, 0);
  const on = walkOnTo(trip, trip.shareDocks!.dropoff!);
  assert.deepEqual(on.at, DROPOFF.at);
  const docked = tripDockedAt(trip, trip.shareDocks!.dropoff!, NEW_DOCK, walkOnFrom(walkAnswer(NEW_DOCK.at, DROPOFF.at, 400), on.to), true);
  assert.equal(docked.onward!.length, 1);
  assert.match(docked.finish!.shown, /^Dock at 3rd & H St NE\. Walk 0\.2 mi/);
});

test("a Bikeshare + transit trip docked elsewhere: the dock renamed in its finish, its walk to the station replaced, its train kept", () => {
  const plan = {
    mode: "bikeshare-transit",
    key: "k",
    options: [],
    steps: [
      step_({ mode: "bikeshare", to: "Eastern Market", route_line: true, text: "Ride the bikeshare bike 5 min and dock it at Eastern Market." }),
      step_({ mode: "walk", to: "Eastern Market station", text: "Walk 2 min to Eastern Market station.", coordinates: [at(1000, 0), at(1100, 0)] }),
      step_({ mode: "enter", text: "About 1 min into the station." }),
      step_({ mode: "metro", to: "Federal Triangle", text: "Board Orange.", coordinates: [at(1100, 0), at(5000, 4000)], stops: [{ name: "Eastern Market", point: at(1100, 0), after_s: 0 }, { name: "Federal Triangle", point: at(5000, 4000), after_s: 600 }] }),
    ],
    departure: null,
    credits: [],
    notes: [],
  } as unknown as TransitPlan;
  const trip = rideTripOf(line({ preset: "bikeshare-transit", transit: plan }), [at(0, 0), at(5000, 4000)])!;
  const was = trip.shareDocks!.dropoff!;
  const on = walkOnTo(trip, was);
  assert.deepEqual(on, { at: at(1100, 0), to: "Eastern Market station" });
  const docked = tripDockedAt(trip, was, NEW_DOCK, walkOnFrom(walkAnswer(NEW_DOCK.at, on.at, 500), on.to), false);
  assert.match(docked.finish!.shown, /^Dock at 3rd & H St NE\. Walk to Eastern Market station, 0\.3 mi \(0\.5 km\)\./);
  assert.doesNotMatch(docked.finish!.spoken, /2 min/, "the planned walk's minutes are not the new one's");
  assert.equal(docked.boardingNote, "Dock at 3rd & H St NE.");
  assert.equal(trip.onward!.length, 2, "planned: the walk to the station, then the train");
  assert.equal(docked.onward!.length, 2, "the walk replaced, the train kept");
  assert.equal(docked.onward![0].kind === "walk" && docked.onward![0].to, "Eastern Market station");
  assert.equal(docked.onward![docked.onward!.length - 1], trip.onward![trip.onward!.length - 1]);
});
