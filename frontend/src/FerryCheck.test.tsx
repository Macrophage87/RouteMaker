// "Avoid ferries" in Plan (the owner, 2027-01-02: "There should be an 'avoid ferries' check if it's a possibility"):
// there only on a trip a ferry has to do with, and gone everywhere else.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { FerryCheck } from "./FerryCheck.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials, type Dials } from "./lib/dials.ts";
import type { PresetId } from "./lib/presets.ts";

type Ferries = NonNullable<RouteResponse["ferries"]>;
const RIDES: Ferries = { count: 1, distance_m: 26_000, needed: false, left_out: false };

function answer(ferries: Ferries | null, avoid = false): RouteResponse {
  return { ferries, dials: { avoid_ferries: avoid } } as unknown as RouteResponse;
}

async function open(route: RouteResponse | null, { preset = "default" as PresetId, on = false } = {}) {
  const commits: Dials[] = [];
  const dials: Dials = on ? { ...startDials(preset), avoidFerries: true } : startDials(preset);
  const ui = (now: RouteResponse | null, its: Dials = dials) => <FerryCheck preset={preset} dials={its} route={now} onCommit={(d) => commits.push(d)} />;
  const screen = await render(ui(route));
  return { screen, commits, ui, box: () => screen.all("checkbox", "Avoid ferries")[0] as HTMLInputElement | undefined };
}

test("no box before a route, nor on a trip with no ferry", async () => {
  assert.equal((await open(null)).box(), undefined);
  const { screen, box } = await open(answer(null));
  assert.equal(box(), undefined);
  assert.equal(screen.text(), "");
});

test("a route on a ferry offers it, unticked, and a press asks for the way without", async () => {
  const { box, commits, screen } = await open(answer(RIDES));
  assert.equal(box()?.checked, false);
  assert.equal(screen.text(), "Avoid ferries", "nothing more is said");
  await click(box()!);
  assert.equal(commits[0].avoidFerries, true);
});

test("a ferry left out offers it too", async () => {
  assert.ok((await open(answer({ count: 0, distance_m: 0, needed: false, left_out: true }))).box());
});

test("while it is on the box stays, though the route has no ferry, and a press takes it off", async () => {
  const { box, commits } = await open(answer(null, true), { on: true });
  assert.equal(box()?.checked, true);
  await click(box()!);
  assert.equal("avoidFerries" in commits[0], false);
});

test("the box stays while the next route is planned, and goes once that has no ferry", async () => {
  const { screen, ui, box } = await open(answer(RIDES));
  await screen.rerender(ui(null));
  assert.ok(box());
  await screen.rerender(ui(answer(null)));
  assert.equal(box(), undefined);
});

test("with no way by land it says so, once the rider asked", async () => {
  const needed = { ...RIDES, needed: true };
  const line = "No way without a ferry.";
  const asked = await open(answer(needed, true), { on: true });
  assert.equal(asked.screen.text(), `Avoid ferries${line}`);
  const unasked = await open(answer(needed));
  assert.equal(unasked.screen.text(), "Avoid ferries");
  // The route on the screen is still the one from before the press.
  const waiting = await open(answer(needed), { on: true });
  assert.equal(waiting.screen.text(), "Avoid ferries");
});

test("only on a bike of the rider's own: no box on a walk or with transit", async () => {
  for (const preset of ["walk", "bike-transit"] as PresetId[]) assert.equal((await open(answer(RIDES), { preset })).box(), undefined, preset);
  assert.ok((await open(answer(RIDES), { preset: "road-bike" })).box());
});
