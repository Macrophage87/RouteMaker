// Plan's ride type picker, as the rider sees it: rendered (testSupport/render.ts), not read as source. The tiles are Go's
// (RideTypePopup.test.tsx) since 2026-12-24.
import { before, test } from "node:test";
import assert from "node:assert/strict";
import { click, render, type as typeIn } from "./testSupport/render.ts";
import { RideTypePicker, RideTypeTiles } from "./RideTypePicker.tsx";
import { startDials, type Dials } from "./lib/dials.ts";
import type { PresetId } from "./lib/presets.ts";

before(() => RideTypeTiles.load());

async function picker(preset: PresetId = "default", dials: Dials = startDials(preset)) {
  const chosen: Array<{ preset: PresetId; dials: Dials }> = [];
  const screen = await render(<RideTypePicker preset={preset} dials={dials} onChoose={(p, d) => chosen.push({ preset: p, dials: d })} />);
  return { screen, chosen, open: () => click(screen.button(/Change$/)) };
}

test("one button shows the ride type in use, and Change opens Go's tiles on it", async () => {
  const { screen, open } = await picker("default");
  assert.equal(screen.all("dialog").length, 0, "closed at first");
  assert.equal(screen.button(/^Everyday.*Change$/).getAttribute("aria-haspopup"), "dialog");
  await open();
  assert.ok(screen.dialog("Ride type"));
  assert.equal(document.activeElement, screen.button("Everyday"));
  assert.equal(screen.button("Everyday").getAttribute("aria-pressed"), "true");
  assert.equal(screen.all("button", "Settings").length, 0, "Plan's settings have their own button");
});

test("a tile chooses its ride type, closes the popup and gives the focus back", async () => {
  const { screen, chosen, open } = await picker();
  await open();
  await click(screen.button("Direct"));
  assert.equal(chosen[0].preset, "fast");
  assert.equal(screen.all("dialog").length, 0);
  assert.equal(document.activeElement, screen.button(/Change$/));
});

test("What each does lists every ride type with its words, a line each; one chooses it, and Back goes to the tiles", async () => {
  const { screen, chosen, open } = await picker();
  await open();
  await click(screen.button("What each does"));
  assert.ok(screen.dialog("What each does"));
  const calm = screen.button("Calm");
  const about = document.getElementById(calm.getAttribute("aria-describedby")!)!;
  assert.deepEqual([...about.children].map((line) => line.textContent?.trim()), [
    "For riders new to traffic.",
    "Avoids heavy traffic, whatever the distance.",
    "Other busy streets only to skip a long detour.",
  ]);
  assert.ok(screen.button("Mountain Goat"), "those under More rides too");
  await click(screen.button("Back to Ride type"));
  assert.ok(screen.dialog("Ride type"));
  await click(screen.button("What each does"));
  await click(screen.button("Calm"));
  assert.equal(chosen[0].preset, "novice");
});

test("Mountain Bike chosen starts as a loop from the start", async () => {
  const { screen, chosen, open } = await picker();
  await open();
  await click(screen.button("More rides"));
  await click(screen.button("Mountain Bike"));
  assert.equal(chosen[0].preset, "mountain-bike");
  assert.equal(chosen[0].dials.loop, true);
});

test("More rides has Cargo with passengers, which then shows on the first view", async () => {
  const { screen, chosen, open } = await picker();
  await open();
  await click(screen.button("More rides"));
  await click(screen.button("Cargo with passengers"));
  assert.equal(chosen[0].preset, "cargo");
  assert.equal(chosen[0].dials.carrying, "people");
  assert.equal(screen.all("dialog").length, 0);
  await screen.unmount();
  const inUse = await picker("cargo", startDials("cargo", "people"));
  assert.match(inUse.screen.button(/Change$/).textContent ?? "", /^Cargo with passengers/);
  await inUse.open();
  assert.equal(inUse.screen.button("Cargo with passengers").getAttribute("aria-pressed"), "true");
  assert.equal(inUse.screen.button("Cargo").getAttribute("aria-pressed"), "false");
});

test("What each does and the search have Cargo with passengers beside Cargo, pressed only when in use", async () => {
  const { screen, chosen, open } = await picker("cargo", startDials("cargo", "people"));
  await open();
  await click(screen.button("What each does"));
  const card = screen.button("Cargo with passengers");
  assert.equal(document.getElementById(card.getAttribute("aria-describedby")!)?.textContent, "People or pets aboard: paths and protected lanes first.");
  assert.equal(card.getAttribute("aria-pressed"), "true");
  assert.equal(screen.button("Cargo").getAttribute("aria-pressed"), "false");
  await click(screen.button("Back to Ride type"));
  await click(screen.button("More rides"));
  await click(screen.button("Search ride types"));
  await typeIn(screen.get("searchbox", "Search ride types") as HTMLInputElement, "passengers");
  await click(screen.button("Cargo with passengers"));
  assert.equal(chosen[0].dials.carrying, "people");
});

test("More rides has the search, and each opening starts at the tiles", async () => {
  const { screen, open } = await picker();
  await open();
  await click(screen.button("More rides"));
  await click(screen.button("Search ride types"));
  await typeIn(screen.get("searchbox", "Search ride types") as HTMLInputElement, "goat");
  assert.ok(screen.button("Mountain Goat"));
  assert.equal(screen.all("button", "Gravel").length, 0);
  await click(screen.button("Close"));
  await open();
  assert.ok(screen.dialog("Ride type"));
});
