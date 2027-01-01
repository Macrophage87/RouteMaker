import { test } from "node:test";
import assert from "node:assert/strict";
import "../testSupport/render.ts";
import { bikeshareCard } from "./bikeshareCard.ts";
import { KNOWN_OPERATORS, systemCounts } from "../lib/bikeshareDocks.ts";
import { stopCardElement } from "../lib/stopCard.ts";

const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8)";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)";
const COMPUTER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)";
const cardOf = (operator: string, name: string, seeDocks = () => undefined as void, closed = false, feed = "live") => {
  const system = { operator, name, lon: -77, lat: 38.9, stations: 883, bikes: feed === "none" ? null : 6045, counts: feed, closed };
  return stopCardElement(bikeshareCard(system, systemCounts(system), seeDocks), null, () => undefined);
};
const linesOf = (card: HTMLElement) => [...card.querySelectorAll("p")].map((p) => p.textContent);

test("a bikeshare's card: its name, its counts, its app's store page and its docks", (t) => {
  let device = ANDROID;
  t.mock.getter(navigator, "userAgent", () => device);
  let seen = 0;
  const card = cardOf("cabi", "Capital Bikeshare", () => void (seen += 1));
  assert.equal(card.querySelector("strong")!.textContent, "Capital Bikeshare");
  assert.deepEqual(linesOf(card), ["883 stations · 6,045 bikes", "Live bike counts"]);
  const get = card.querySelector("a")!;
  assert.equal(get.textContent, "Get the Capital Bikeshare app (opens in a new tab)");
  assert.equal(get.href, "https://play.google.com/store/apps/details?id=com.motivateco.capitalbikeshare", "the store, not the unlock scanner");
  const docks = card.querySelector("button")!;
  assert.equal(docks.textContent, "See docks");
  docks.click();
  assert.equal(seen, 1);
  device = IPHONE;
  assert.equal(cardOf("cabi", "Capital Bikeshare").querySelector("a")!.href, "https://apps.apple.com/us/app/capital-bikeshare/id1233403073");
  assert.equal(cardOf("citibike", "Citi Bike").querySelector("a")!.href, "https://apps.apple.com/us/app/citi-bike/id641194843");
  assert.equal(cardOf("bluebikes", "Bluebikes").querySelector("a")!.href, "https://apps.apple.com/us/app/bluebikes/id1250203009");
  device = COMPUTER;
  assert.equal(cardOf("cabi", "Capital Bikeshare").querySelector("a")!.href, "https://capitalbikeshare.com/how-it-works");
});

test("a bikeshare with no live feed says that only its stations are shown; one that is late or down says so", () => {
  assert.deepEqual(linesOf(cardOf("rva", "RVA Bike Share", undefined, false, "none")), ["883 stations", "No live counts, stations only"]);
  assert.equal(linesOf(cardOf("cabi", "Capital Bikeshare", undefined, false, "stale"))[1], "Counts may be out of date");
  assert.equal(linesOf(cardOf("cabi", "Capital Bikeshare", undefined, false, "out"))[1], "Bike and dock counts unknown");
});

test("every bikeshare on the map has its app on its card", () => {
  for (const o of KNOWN_OPERATORS) assert.match(cardOf(o.id, o.name).querySelector("a")?.textContent ?? "", /^Get the .+ app \(/, o.name);
});

test("closed for the winter, its card says so and offers no docks, which are off the map", () => {
  const card = cardOf("wyoways", "WYOways", undefined, true);
  assert.deepEqual(linesOf(card), ["Closed for the winter"]);
  assert.equal(card.querySelector("a")!.textContent, "Get the Movatic app (opens in a new tab)");
  assert.equal(card.querySelector("button"), null);
});
