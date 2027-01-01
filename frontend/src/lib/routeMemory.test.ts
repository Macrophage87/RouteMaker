import { test } from "node:test";
import assert from "node:assert/strict";
import { KEEP_MS, KEEP_ROUTES, RouteMemory } from "./routeMemory.ts";
import type { RouteResponse } from "./api.ts";

const route = (extra: object = {}) => ({ distance_m: 1, ...extra }) as unknown as RouteResponse;
// A Tuesday, 11:00 in Washington: off-peak until 16:00.
const NOON = Date.parse("2026-12-15T16:00:00Z");

test("the last few, the least lately used first to go", () => {
  const memory = new RouteMemory();
  for (let i = 0; i < KEEP_ROUTES; i += 1) memory.keep(`${i}`, "default", route(), NOON);
  assert.ok(memory.find("0", NOON));
  memory.keep("new", "default", route(), NOON);
  assert.ok(memory.find("0", NOON), "used since");
  assert.equal(memory.find("1", NOON), undefined);
  memory.forget();
  assert.equal(memory.find("0", NOON), undefined);
});

test("for half an hour from its planning, in the same ride time and day", () => {
  const at = (planned: number, asked: number) => {
    const memory = new RouteMemory();
    memory.keep("a", "default", route(), planned);
    return memory.find("a", asked) !== undefined;
  };
  assert.ok(at(NOON, NOON + KEEP_MS - 1));
  assert.ok(!at(NOON, NOON + KEEP_MS));
  const rush = Date.parse("2026-12-15T21:00:00Z");
  assert.ok(!at(rush - 60_000, rush), "the evening rush began");
  const midnight = Date.parse("2026-12-16T05:00:00Z");
  assert.ok(!at(midnight - 60_000, midnight), "another day's closures");
});

test("only whole answers that do not change by the minute", () => {
  const keeps = (preset: string, extra: object) => {
    const memory = new RouteMemory();
    memory.keep("a", preset as "default", route(extra), NOON);
    return memory.find("a", NOON) !== undefined;
  };
  assert.ok(keeps("default", { calm_search: { limited: "ceiling", later: "tok" }, avoid_search: null }));
  for (const extra of [
    { provisional: true },
    { offline: true },
    { unread_m: 40 },
    { calm_search: { limited: "time", later: "tok" } },
    { calm_search: { limited: null, seek: { limited: "table" } } },
    { hills_seek: { climb_seek: { limited: "time" } } },
    { loop: { fallback: "time" } },
    { avoid_search: { alternate: "time" } },
  ])
    assert.ok(!keeps("default", extra), JSON.stringify(extra));
  for (const preset of ["bikeshare", "rebalance", "bike-transit", "bikeshare-transit", "walk", "walk-transit", "run"]) assert.ok(!keeps(preset, {}), preset);
});
