import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { arrivalClock } from "./arrival.ts";
import { clockOf, wallClockAt, wallClockOf } from "./departure.ts";
import type { LonLat } from "./geo.ts";
import { hoursText } from "./openingHours.ts";
import { clockRange } from "./lightTimes.ts";
import { whenAt } from "./rideTime.ts";
import { startMs, startShort, wallClock } from "./startTime.ts";
import { lateSaid } from "./tripCheck.ts";
import { CENTRAL, clockIn, EASTERN, endZone, setTrip, startZone, zoneAt, zoneNamed, zoneOfIso } from "./zones.ts";

const DC: LonLat = [-77.0366, 38.8977];
const PENSACOLA: LonLat = [-87.2169, 30.4213];
const TALLAHASSEE: LonLat = [-84.2807, 30.4383];
const NASHVILLE: LonLat = [-86.7816, 36.1627];
const SUMMER = Date.parse("2027-07-06T12:00:00Z");

const device = process.env.TZ;
afterEach(() => {
  process.env.TZ = device;
  setTrip(null);
});

test("a place keeps its own side of the line, in the states the line splits", () => {
  const eastern: Record<string, LonLat> = {
    Washington: DC, Tallahassee: TALLAHASSEE, Louisville: [-85.7585, 38.2527], Indianapolis: [-86.1581, 39.7684], Knoxville: [-83.9207, 35.9606],
    Chattanooga: [-85.3097, 35.0456], Columbus: [-84.9877, 32.461], "Port St. Joe": [-85.3, 29.812],
  };
  const central: Record<string, LonLat> = {
    Pensacola: PENSACOLA, "Panama City": [-85.6602, 30.1588], "Bowling Green": [-86.4436, 36.9685], Evansville: [-87.5711, 37.9716], Nashville: NASHVILLE,
    Gary: [-87.3464, 41.5934], "Phenix City": [-85.0008, 32.471], Wewahitchka: [-85.2, 30.1127], "St. Louis": [-90.1994, 38.627],
  };
  for (const [name, at] of Object.entries(eastern)) assert.equal(zoneAt(at), EASTERN, name);
  for (const [name, at] of Object.entries(central)) assert.equal(zoneAt(at), CENTRAL, name);
});

test("an Eastern trip on an Eastern phone reads as it always did, with no zone named", () => {
  setTrip([DC, [-77.1, 38.99]]);
  assert.equal(arrivalClock(SUMMER, 600, "en-US"), "8:10 AM");
  assert.equal(clockOf("2027-07-06T08:00:00-04:00", "en-US"), "8:00 AM");
  assert.equal(wallClockOf("7:42 am", "en-US"), "7:42 AM");
  // Late in a minute too.
  assert.equal(clockIn(SUMMER + 45_000, EASTERN, "en-US"), "8:00 AM");
  assert.equal(startShort(startMs("2027-07-06T08:00")!, "en-US"), "Tue, Jul 6, 8:00 AM");
});

test("a Central trip on a Central phone names no zone either", () => {
  process.env.TZ = "America/Chicago";
  setTrip([PENSACOLA, [-87.3, 30.5]]);
  assert.equal(arrivalClock(SUMMER, 600, "en-US"), "7:10 AM");
  assert.equal(wallClock(SUMMER), "2027-07-06T07:00");
  assert.equal(startMs("2027-07-06T07:00"), SUMMER);
});

test("on a device in another zone, the place's time is named", () => {
  setTrip([PENSACOLA, [-87.3, 30.5]]);
  assert.equal(arrivalClock(SUMMER, 600, "en-US"), "7:10 AM CT");
  assert.equal(startShort(SUMMER, "en-US"), "Tue, Jul 6, 7:00 AM CT");
  process.env.TZ = "America/Los_Angeles";
  setTrip([DC, [-77.1, 38.99]]);
  assert.equal(arrivalClock(SUMMER, 600, "en-US"), "8:10 AM ET");
});

test("a trip across the line: leaving in the start's zone, arriving in the end's, both named", () => {
  setTrip([TALLAHASSEE, [-85.5, 30.5], PENSACOLA]);
  assert.deepEqual([startZone(), endZone()], [EASTERN, CENTRAL]);
  assert.equal(clockIn(SUMMER, undefined, "en-US"), "8:00 AM ET");
  assert.equal(arrivalClock(SUMMER, 3600, "en-US"), "8:00 AM CT");
  // There and back again crosses it too.
  setTrip([TALLAHASSEE, [-85.5, 30.5], TALLAHASSEE]);
  assert.equal(arrivalClock(SUMMER, 0, "en-US"), "8:00 AM ET");
});

test("a departure is read by its own offset, in summer and in winter", () => {
  assert.equal(zoneOfIso("2027-07-06T07:00:00-05:00"), CENTRAL);
  assert.equal(zoneOfIso("2027-01-06T07:00:00-05:00"), EASTERN);
  assert.equal(zoneOfIso("2027-01-06T07:00:00-06:00"), CENTRAL);
  assert.equal(zoneOfIso("2027-01-06T07:00:00Z"), null);
  assert.equal(clockOf("2027-07-06T07:00:00-05:00", "en-US"), "7:00 AM CT");
  assert.equal(zoneNamed("2027-07-06T07:00:00-05:00"), " CT");
  assert.equal(zoneNamed("2027-07-06T08:00:00-04:00"), "");
  assert.equal(wallClockAt("7:30 am", SUMMER, CENTRAL), SUMMER + 30 * 60_000);
  assert.equal(wallClockAt("7:30 am", SUMMER, EASTERN), SUMMER - 30 * 60_000);
});

test("both daylight-saving changes come at 2 AM on the place's own clock", () => {
  // 2027-03-14: 07:30 UTC is 3:30 AM in Washington, changed already, and 1:30 AM in Nashville, not yet.
  const spring = Date.parse("2027-03-14T07:30:00Z");
  assert.equal(wallClock(spring, EASTERN), "2027-03-14T03:30");
  assert.equal(wallClock(spring, CENTRAL), "2027-03-14T01:30");
  assert.equal(wallClock(spring + 3_600_000, CENTRAL), "2027-03-14T03:30");
  // 2027-11-07: 06:30 UTC is 1:30 AM in both for that one hour.
  const autumn = Date.parse("2027-11-07T06:30:00Z");
  assert.equal(wallClock(autumn, EASTERN), "2027-11-07T01:30");
  assert.equal(wallClock(autumn, CENTRAL), "2027-11-07T01:30");
  setTrip([NASHVILLE]);
  assert.equal(startMs("2027-11-07T01:30"), autumn, "the first of the two");
  assert.equal(startMs("2027-03-14T02:30"), spring + 3_600_000);
});

test("rush hour, night and opening hours go by the place's clock", () => {
  const at = new Date("2027-07-06T11:30:00Z"); // Tuesday: 7:30 in Washington, 6:30 in Nashville
  assert.equal(whenAt(at, EASTERN), "weekday_rush");
  assert.equal(whenAt(at, CENTRAL), "night");
  assert.equal(hoursText("Mo-Fr 07:00-17:00", at, EASTERN), "Open now · closes 5 PM");
  assert.equal(hoursText("Mo-Fr 07:00-17:00", at, CENTRAL), "Closed now · opens 7 AM CT");
});

test("with no points yet, a phone in Central time picks in Central; any other in Eastern", () => {
  for (const [zone, want] of [["America/Chicago", CENTRAL], ["America/New_York", EASTERN], ["America/Denver", EASTERN], ["America/Regina", EASTERN]] as const) {
    process.env.TZ = zone;
    setTrip([]);
    assert.deepEqual([startZone(), endZone()], [want, want], zone);
  }
});

test("a delay on the trip is said on the clock where it ends", () => {
  setTrip([TALLAHASSEE, PENSACOLA]);
  assert.match(lateSaid(SUMMER), /about 7:00\sam CT\.$/);
  setTrip([DC]);
  assert.match(lateSaid(SUMMER), /about 8:00\sam\.$/);
});

test("a range names its zone once, at its end, and both where they differ", () => {
  setTrip([PENSACOLA]);
  const said = ({ from, to }: { from: string; to: string }) => `${from} to ${to}`.replace(/\s/g, " ");
  assert.equal(said(clockRange(SUMMER, SUMMER + 8 * 3_600_000)), "7:00 AM to 3:00 PM CT");
  setTrip([TALLAHASSEE, PENSACOLA]);
  assert.equal(said(clockRange(SUMMER, SUMMER + 8 * 3_600_000, endZone())), "8:00 AM ET to 3:00 PM CT");
  setTrip([DC]);
  assert.equal(said(clockRange(SUMMER, SUMMER + 8 * 3_600_000)), "8:00 AM to 4:00 PM");
});
