/**
 * The Layers sheet's bikeshare section with two services (v0.45.0): Capital Bikeshare and Pittsburgh's POGOH share
 * its one switch and its defaults; a service with defaults of its own would get a switch of its own inside.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { BikeshareSection } from "./lib/bikeshareSection.ts";
import { KNOWN_OPERATORS, readOperatorChoices } from "./lib/bikeshareDocks.ts";
import { click, render } from "./testSupport/render.ts";

const store = () => {
  const kept = new Map<string, string>();
  return { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
};

test("Layers: one switch shows Capital Bikeshare and POGOH, on by default in a bikeshare ride type, no list inside", async () => {
  const choices = readOperatorChoices(KNOWN_OPERATORS, store(), true);
  let changed: Record<string, boolean> | null = null;
  const screen = await render(<BikeshareSection operators={KNOWN_OPERATORS} choices={choices} onChange={(next) => (changed = next)} status="" />);
  const section = screen.get("checkbox", "Bikeshare and e-bikes");
  assert.equal(section.getAttribute("aria-checked"), "true");
  assert.doesNotMatch(screen.text(), /Some on/);
  await click(screen.button("Bikeshare and e-bikes layers"));
  assert.equal(screen.all("checkbox", "Capital Bikeshare").length, 0);
  assert.equal(screen.all("checkbox", "POGOH").length, 0);
  assert.match(screen.text(), /Capital Bikeshare and POGOH docks and e-bikes\. On by default in the bikeshare ride types\./);
  // Off turns both off.
  await click(section);
  assert.deepEqual(changed, { cabi: false, pogoh: false });
});

test("outside the bikeshare ride types both are off by default, and the switch turns both on", async () => {
  const choices = readOperatorChoices(KNOWN_OPERATORS, store(), false);
  assert.deepEqual(choices, { cabi: false, pogoh: false });
  let changed: Record<string, boolean> | null = null;
  const screen = await render(<BikeshareSection operators={KNOWN_OPERATORS} choices={choices} onChange={(next) => (changed = next)} status="" />);
  const section = screen.get("checkbox", "Bikeshare and e-bikes");
  assert.equal(section.getAttribute("aria-checked"), "false");
  await click(section);
  assert.deepEqual(changed, { cabi: true, pogoh: true });
});

test("a service with defaults of its own (POGOH off by default) gets its own switch inside, with its initial", async () => {
  const operators = KNOWN_OPERATORS.map((o) => (o.id === "pogoh" ? { ...o, on_by_default: false } : o));
  const choices = readOperatorChoices(operators, store(), true);
  assert.deepEqual(choices, { cabi: true, pogoh: false });
  let changed: Record<string, boolean> | null = null;
  const screen = await render(<BikeshareSection operators={operators} choices={choices} onChange={(next) => (changed = next)} status="" />);
  assert.match(screen.text(), /Some on/);
  await click(screen.button("Bikeshare and e-bikes layers"));
  const cabi = screen.get("checkbox", "Capital Bikeshare") as HTMLInputElement;
  const pogoh = screen.get("checkbox", "POGOH") as HTMLInputElement;
  assert.equal(cabi.checked, true);
  assert.equal(pogoh.checked, false);
  await click(pogoh);
  assert.deepEqual(changed, { cabi: true, pogoh: true });
});
