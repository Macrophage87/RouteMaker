// The winter key on the map (the owner, 2026-12-11: "If there's winter weather, show a key directly on the map"):
// what the rider reads beside the map, rendered.
import { test } from "node:test";
import assert from "node:assert/strict";
import "../testSupport/render.ts";
import { winterKey } from "./WinterMarks.ts";
import type { WinterMark } from "../lib/winterMarks.ts";

const mark = (level: number): WinterMark => ({ lon: -77.03, lat: 38.9, level, days_ago: 0 }) as WinterMark;

test("nothing wintry drawn, no key", () => {
  assert.equal(winterKey([], false), null);
});

test("a row for each report level on the map, once each, in order", () => {
  const key = winterKey([mark(3), mark(1), mark(3)], false);
  assert.ok(key);
  assert.equal(key.getAttribute("aria-label"), "Snow and ice key");
  const rows = [...key.querySelectorAll("li")].map((li) => li.textContent);
  assert.deepEqual(rows, ["1Some snow or ice, easy to ride around", "3Needs studs or fat tires"]);
  assert.ok([...key.querySelectorAll("li > span:first-child")].every((s) => s.getAttribute("aria-hidden") === "true"), "the swatch is not read");
});

test("in a DC storm the key says what the plow marks mean", () => {
  const key = winterKey([], true);
  assert.ok(key);
  const words = [...key.querySelectorAll("li > span:last-child")].map((s) => s.textContent);
  assert.deepEqual(words, ["Not plowed yet", "Plowed"]);
});
