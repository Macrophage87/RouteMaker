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

test("the card says the route is adjusted and how strongly, in two lines and no more (the owner: \"Trim the ice card.\")", async () => {
  const screen = await render(<IceCard mode="full" route={spots(1, 2)} onMode={() => {}} />);
  const text = screen.text();
  assert.match(text, /Route adjusted for possible ice or snow/);
  assert.match(text, /Strength: medium\./);
  assert.doesNotMatch(text, /avoids steep downhills|Still on this route|Riders reported/);
  assert.ok(screen.get("group", "Adjust for ice and snow"));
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

test("a plan asked for ice whose route choice did not price it (a Mass Ride, a climb search) says not adjusted", async () => {
  const route = { ice: { ...spots(1, 1).ice, applied: false } };
  const screen = await render(<IceCard mode="full" route={route} onMode={() => {}} />);
  assert.match(screen.text(), /Possible ice or snow: route not adjusted/);
  assert.doesNotMatch(screen.text(), /Route adjusted|Strength/);
  const priced = await render(<IceCard mode="full" route={{ ice: { ...spots(1, 1).ice, applied: true } }} onMode={() => {}} />);
  assert.match(priced.text(), /Route adjusted for possible ice or snow/);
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

test("a walk weighed for ice says adjusted and how strongly, with no count of what is on it", async () => {
  const screen = await render(<IceCard mode="full" route={{ ice: { level: "possible", spots: null } }} onMode={() => {}} />);
  assert.match(screen.text(), /Route adjusted for possible ice or snow/);
  assert.match(screen.text(), /Strength: light\./);
  assert.doesNotMatch(screen.text(), /Still on this route/);
});

test("the card lists the readings behind it under the title (the owner: \"Add more description as to why that rating\")", async () => {
  const why = ["3 in of snow fell in the last 24 hours.", "31°F with frost forming: black ice possible."];
  const screen = await render(<IceCard mode="full" route={spots(0, 0)} why={why} onMode={() => {}} />);
  const text = screen.text();
  for (const line of why) assert.ok(text.includes(line), line);
  assert.ok(text.indexOf(why[0]) > text.indexOf("Route adjusted") && text.indexOf(why[1]) < text.indexOf("Strength"));
  await screen.unmount();
});

test("a loaded route not planned for the ice: not adjusted, Full, Reduced and Off with Off pressed (the owner: \"Adjust for ice should do the full reduced off\")", async () => {
  const adjusted: IceMode[] = [];
  const picked: IceMode[] = [];
  // Off reads as pressed whatever mode the rider chose: the loaded line shown is not adjusted.
  const screen = await render(<IceCard mode="full" route={null} onMode={(mode) => picked.push(mode)} onAdjust={(mode) => adjusted.push(mode)} />);
  assert.match(screen.text(), /Possible ice or snow: route not adjusted/);
  assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Full", "Reduced", "Off"]);
  assert.equal(screen.button("Off").getAttribute("aria-pressed"), "true");
  assert.equal(screen.button("Full").getAttribute("aria-pressed"), "false");
  assert.equal(screen.all("button", "Adjust for ice").length, 0);
  // Full picks the mode and plans it again for the ice.
  await click(screen.button("Full"));
  assert.deepEqual(picked, ["full"]);
  assert.deepEqual(adjusted, ["full"]);
  await click(screen.button("Reduced"));
  assert.deepEqual(picked, ["full", "reduced"]);
  assert.deepEqual(adjusted, ["full", "reduced"]);
  // Off, shown pressed, keeps the loaded line: no mode chosen for the visit, no plan again.
  await click(screen.button("Off"));
  assert.deepEqual(picked, ["full", "reduced"]);
  assert.deepEqual(adjusted, ["full", "reduced"]);
  // A saved answer priced at a lower level than today's still says not adjusted, with no strength.
  const lower = await render(<IceCard mode="full" route={spots(0, 0, "slight")} onMode={() => {}} onAdjust={() => {}} />);
  assert.doesNotMatch(lower.text(), /Route adjusted|Strength/);
});

test("without onAdjust the card keeps Full, Reduced and Off, the mode pressed; Off is passed on (an ice-adjusted loaded route's Off brings its line back)", async () => {
  const picked: IceMode[] = [];
  const screen = await render(<IceCard mode="full" route={spots(0, 0)} onMode={(mode) => picked.push(mode)} />);
  assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Full", "Reduced", "Off"]);
  assert.equal(screen.button("Full").getAttribute("aria-pressed"), "true");
  await click(screen.button("Off"));
  assert.deepEqual(picked, ["off"]);
});
