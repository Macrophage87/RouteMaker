import { test } from "node:test";
import assert from "node:assert/strict";
import { IceCard } from "./IceCard.tsx";
import { click, render } from "./testSupport/render.ts";

test("the card says the route is adjusted, what that means and what is still on it", async () => {
  const screen = await render(<IceCard on counts={{ descents: 1, bridges: 2 }} onToggle={() => {}} />);
  const text = screen.text();
  assert.match(text, /Route adjusted for possible ice or snow/);
  assert.match(text, /avoids steep downhills and bridges where it can/);
  assert.match(text, /Still on this route: steep downhills 1, bridges 2\./);
  assert.equal(screen.get("switch", /Adjust for ice and snow/).getAttribute("aria-checked"), "true");
});

test("one press turns the adjusting off", async () => {
  const turned: boolean[] = [];
  const screen = await render(<IceCard on counts={{ descents: 0, bridges: 0 }} onToggle={(on) => turned.push(on)} />);
  assert.doesNotMatch(screen.text(), /Still on this route/);
  await click(screen.get("switch", /Adjust for ice and snow/));
  assert.deepEqual(turned, [false]);
});

test("switched off, the card says the route is not adjusted, and one press turns it back on", async () => {
  const turned: boolean[] = [];
  const off = await render(<IceCard on={false} counts={null} onToggle={(on) => turned.push(on)} />);
  assert.match(off.text(), /Possible ice or snow: route not adjusted/);
  assert.doesNotMatch(off.text(), /avoids steep downhills/);
  assert.equal(off.get("switch", /Adjust for ice and snow/).getAttribute("aria-checked"), "false");
  await click(off.get("switch", /Adjust for ice and snow/));
  assert.deepEqual(turned, [true]);
});

test("no verdict: the card never says whether to ride", async () => {
  const screen = await render(<IceCard on counts={{ descents: 3, bridges: 3 }} onToggle={() => {}} />);
  assert.doesNotMatch(screen.text(), /don't ride|do not ride|unsafe|safe to/i);
});
