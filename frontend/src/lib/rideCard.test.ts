import { test } from "node:test";
import assert from "node:assert/strict";
import { cardTitle } from "./rideCard.ts";
import { settingsShort } from "./rideSummary.ts";
import { startDials } from "./dials.ts";
import type { LonLat } from "./geo.ts";

const P = (n: number): LonLat => [-77 + n / 100, 38.9];
const NAMES = ["Union Station", "Bethesda Avenue", "Silver Spring", "Takoma Park"];
const nameOf = (point: LonLat) => NAMES[Math.round((point[0] + 77) * 100)];
const none = () => false;

test("the card's title says where the ride goes, and names a single stop", () => {
  assert.deepEqual(cardTitle([P(0), P(1)], nameOf, none, true, "loop"), { title: "Union Station loop", middle: "via Bethesda Avenue" });
  assert.deepEqual(cardTitle([P(0), P(1), P(2)], nameOf, none, true, "loop"), { title: "Union Station loop", middle: "2 stops" });
  assert.deepEqual(cardTitle([P(0), P(2)], nameOf, none, false, "one-way"), { title: "Union Station to Silver Spring", middle: "" });
  assert.deepEqual(cardTitle([P(0), P(1), P(2)], nameOf, none, false, "one-way"), { title: "Union Station to Silver Spring", middle: "via Bethesda Avenue" });
  assert.deepEqual(cardTitle([P(0), P(2)], nameOf, none, true, "out-and-back"), { title: "Union Station to Silver Spring and back", middle: "" });
  assert.deepEqual(cardTitle([], nameOf, none, false, "one-way"), { title: "Add a start", middle: "" });
});

test("the card counts via points apart from stops, and reads well where a place has no name of its own", () => {
  const via = (point: LonLat) => point[0] === P(2)[0];
  assert.deepEqual(cardTitle([P(0), P(1), P(2), P(3)], nameOf, via, true, "loop"), { title: "Union Station loop", middle: "2 stops, 1 via" });
  assert.equal(cardTitle([P(0), P(2), P(3)], nameOf, via, false, "one-way").middle, "1 via point", "said whole with no stop before it");
  assert.equal(cardTitle([P(0), P(1)], () => "near Eastern Market", none, true, "loop").title, "Loop from near Eastern Market");
  assert.equal(cardTitle([P(0), P(1)], () => undefined, none, false, "one-way").title, "A point on the map to a point on the map");
  assert.equal(cardTitle([P(0), P(1)], () => undefined, none, true, "loop").middle, "1 stop", "a stop with no name is counted");
});

test("the settings on the card: when, the hills, and how many more are set", () => {
  const dials = startDials("default");
  assert.equal(settingsShort("default", dials), "Now, hills 8%");
  assert.equal(settingsShort("default", { ...dials, loop: true }), "Now, hills 8%", "how the ride ends is said beside it");
});
