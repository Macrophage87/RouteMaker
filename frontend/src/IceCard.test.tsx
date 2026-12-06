import { test } from "node:test";
import assert from "node:assert/strict";
import { IceCard } from "./IceCard.tsx";
import { click, render } from "./testSupport/render.ts";
import type { IceLevel, IceMode } from "./lib/winterRoute.ts";

/** An answer planned for ice with this many steep descents and bridges still on it. */
function spots(descents: number, bridges: number, level: IceLevel = "likely") {
  const one = (kind: "descent" | "bridge") => ({ kind, from_m: 0, to_m: 50, grade_pct: null });
  return { ice: { level, spots: [...Array.from({ length: descents }, () => one("descent")), ...Array.from({ length: bridges }, () => one("bridge"))] } };
}

test("the card says the route is adjusted, how strongly, what that means and what is still on it", async () => {
  const screen = await render(<IceCard mode="full" route={spots(1, 2)} onMode={() => {}} />);
  const text = screen.text();
  assert.match(text, /Route adjusted for possible ice or snow/);
  assert.match(text, /Strength: medium\./);
  assert.match(text, /avoids steep downhills and bridges where it can/);
  assert.match(text, /Still on this route: steep downhills 1, bridges 2\./);
  assert.equal(screen.get("button", "Full").getAttribute("aria-pressed"), "true");
  assert.equal(screen.get("button", "Reduced").getAttribute("aria-pressed"), "false");
});

test("the strength follows the level the route was planned at", async () => {
  const said: string[] = [];
  for (const level of ["slight", "possible", "likely", "expected"] as const) {
    const screen = await render(<IceCard mode="full" route={spots(0, 0, level)} onMode={() => {}} />);
    said.push(/Strength: ([a-z ]+)\./.exec(screen.text())?.[1] ?? "");
    await screen.unmount();
  }
  assert.deepEqual(said, ["very light", "light", "medium", "strong"]);
});

test("one press reduces the adjusting, and one turns it off", async () => {
  const picked: IceMode[] = [];
  const screen = await render(<IceCard mode="full" route={spots(0, 0)} onMode={(mode) => picked.push(mode)} />);
  assert.doesNotMatch(screen.text(), /Still on this route/);
  await click(screen.get("button", "Reduced"));
  await click(screen.get("button", "Off"));
  assert.deepEqual(picked, ["reduced", "off"]);
});

test("switched off, the card says the route is not adjusted, and one press turns it back on", async () => {
  const picked: IceMode[] = [];
  const off = await render(<IceCard mode="off" route={spots(1, 1)} onMode={(mode) => picked.push(mode)} />);
  assert.match(off.text(), /Possible ice or snow: route not adjusted/);
  assert.doesNotMatch(off.text(), /avoids steep downhills|Strength/);
  assert.equal(off.get("button", "Off").getAttribute("aria-pressed"), "true");
  await click(off.get("button", "Full"));
  assert.deepEqual(picked, ["full"]);
});

test("no verdict: the card never says whether to ride", async () => {
  const screen = await render(<IceCard mode="full" route={spots(3, 3)} onMode={() => {}} />);
  assert.doesNotMatch(screen.text(), /don't ride|do not ride|unsafe|safe to/i);
});

test("a route that was not planned for ice says so, with the control still on full", async () => {
  const screen = await render(<IceCard mode="full" route={null} onMode={() => {}} />);
  assert.match(screen.text(), /Possible ice or snow: route not adjusted/);
  assert.equal(screen.get("button", "Full").getAttribute("aria-pressed"), "true");
});

test("riders' current reports on the route are counted on the card", async () => {
  const route = { ice: { level: "likely" as const, spots: [{ kind: "report" as const, from_m: 400, to_m: 400, grade_pct: null, level: 3, days_ago: 0 }, { kind: "report" as const, from_m: 900, to_m: 900, grade_pct: null, level: null, days_ago: null }] } };
  const screen = await render(<IceCard mode="full" route={route} onMode={() => {}} />);
  assert.match(screen.text(), /Riders reported snow or ice on this route: 1\./);
});

test("a walk weighed for ice says adjusted and how strongly, with no count of what is on it", async () => {
  const screen = await render(<IceCard mode="full" route={{ ice: { level: "possible", spots: null } }} onMode={() => {}} />);
  assert.match(screen.text(), /Route adjusted for possible ice or snow/);
  assert.match(screen.text(), /Strength: light\./);
  assert.doesNotMatch(screen.text(), /Still on this route/);
});
