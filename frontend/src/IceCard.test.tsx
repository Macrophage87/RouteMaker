import { test } from "node:test";
import assert from "node:assert/strict";
import { IceCard } from "./IceCard.tsx";
import { click, render } from "./testSupport/render.ts";

/** An answer planned for ice with this many steep descents and bridges still on it. */
function spots(descents: number, bridges: number) {
  const one = (kind: "descent" | "bridge") => ({ kind, from_m: 0, to_m: 50, grade_pct: null });
  return { ice: { level: "likely" as const, spots: [...Array.from({ length: descents }, () => one("descent")), ...Array.from({ length: bridges }, () => one("bridge"))] } };
}

test("the card says the route is adjusted, what that means and what is still on it", async () => {
  const screen = await render(<IceCard on route={spots(1, 2)} onToggle={() => {}} />);
  const text = screen.text();
  assert.match(text, /Route adjusted for possible ice or snow/);
  assert.match(text, /avoids steep downhills and bridges where it can/);
  assert.match(text, /Still on this route: steep downhills 1, bridges 2\./);
  assert.equal(screen.get("switch", /Adjust for ice and snow/).getAttribute("aria-checked"), "true");
});

test("one press turns the adjusting off", async () => {
  const turned: boolean[] = [];
  const screen = await render(<IceCard on route={spots(0, 0)} onToggle={(on) => turned.push(on)} />);
  assert.doesNotMatch(screen.text(), /Still on this route/);
  await click(screen.get("switch", /Adjust for ice and snow/));
  assert.deepEqual(turned, [false]);
});

test("switched off, the card says the route is not adjusted, and one press turns it back on", async () => {
  const turned: boolean[] = [];
  const off = await render(<IceCard on={false} route={null} onToggle={(on) => turned.push(on)} />);
  assert.match(off.text(), /Possible ice or snow: route not adjusted/);
  assert.doesNotMatch(off.text(), /avoids steep downhills/);
  assert.equal(off.get("switch", /Adjust for ice and snow/).getAttribute("aria-checked"), "false");
  await click(off.get("switch", /Adjust for ice and snow/));
  assert.deepEqual(turned, [true]);
});

test("no verdict: the card never says whether to ride", async () => {
  const screen = await render(<IceCard on route={spots(3, 3)} onToggle={() => {}} />);
  assert.doesNotMatch(screen.text(), /don't ride|do not ride|unsafe|safe to/i);
});

test("a route that was not planned for ice says so, with the switch still on", async () => {
  const screen = await render(<IceCard on adjusted={false} route={null} onToggle={() => {}} />);
  assert.match(screen.text(), /Possible ice or snow: route not adjusted/);
  assert.equal(screen.get("switch", /Adjust for ice and snow/).getAttribute("aria-checked"), "true");
});

test("riders' current reports on the route are counted on the card", async () => {
  const route = { ice: { level: "likely" as const, spots: [{ kind: "report" as const, from_m: 400, to_m: 400, grade_pct: null, level: 3, days_ago: 0 }, { kind: "report" as const, from_m: 900, to_m: 900, grade_pct: null, level: null, days_ago: null }] } };
  const screen = await render(<IceCard on route={route} onToggle={() => {}} />);
  assert.match(screen.text(), /Riders reported snow or ice on this route: 1\./);
});
