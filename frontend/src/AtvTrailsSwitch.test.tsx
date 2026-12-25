// Mountain Bike's "ATV trails" switch (the owner, 2026-12-24: "Have a switch, by default off to add atv trails too"),
// rendered as the rider meets it in Plan's Ride settings: a real checkbox, off at first, one line behind its (i); a
// press plans with the trails shared with ATVs. Not in Go, and not on another ride type.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { RideSection } from "./app/Planner.tsx";
import { dialFields, startDials, type Dials } from "./lib/dials.ts";
import { setAtvTrailsReady } from "./lib/atvTrails.ts";
import { trailNotRouted, type SegmentInfo } from "./lib/roadInfo.ts";
import type { PresetId } from "./lib/presets.ts";

async function open(preset: PresetId, plan: boolean, dials: Dials = startDials(preset)) {
  const commits: Dials[] = [];
  const screen = await render(
    <RideSection preset={preset} dials={dials} choosePreset={() => {}} commitDials={(next) => commits.push(next)} route={null} typeCard={plan} atvTrails={plan} popout />,
  );
  await click(screen.all("button", /^Ride settings.*Adjust$/).at(-1)!);
  const box = [...document.querySelectorAll<HTMLLabelElement>("label.toggle")]
    .filter((label) => label.textContent?.trim() === "ATV trails")
    .at(-1)
    ?.querySelector<HTMLInputElement>('input[type="checkbox"]');
  return { screen, box, commits };
}

test("Plan's Mountain Bike: off at first; its (i) says why; a press plans with the trails", async () => {
  const { screen, box, commits } = await open("mountain-bike", true);
  assert.ok(box, "a checkbox in its label");
  assert.equal(box.checked, false);
  const info = document.getElementById(box.getAttribute("aria-describedby")!)!;
  assert.equal(info.textContent, "Shared with ATVs and dirt bikes; a permit may be required.");
  assert.equal(info.hidden, true, "one line, behind its (i)");
  await click(screen.button("About ATV trails"));
  assert.equal(info.hidden, false);
  await click(box);
  assert.equal(commits.at(-1)?.atvTrails, true);
  assert.equal(dialFields(commits.at(-1)!).atv_trails, true);
  assert.equal(dialFields(startDials("mountain-bike")).atv_trails, undefined, "off is not sent");
});

test("on, a press turns it off again", async () => {
  const { box, commits } = await open("mountain-bike", true, { ...startDials("mountain-bike"), atvTrails: true });
  assert.equal(box?.checked, true);
  await click(box!);
  assert.equal(commits.at(-1)?.atvTrails, undefined);
});

const WAIT = "Starts with the next map update.";
/** GET /api/coverage's answers, in turn, as the switch asks again. */
function served(...said: (boolean | undefined)[]) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(url);
    const ring = [[-78, 38], [-76, 38], [-76, 40], [-78, 38]];
    return new Response(JSON.stringify({ type: "Feature", geometry: { type: "Polygon", coordinates: [ring] }, properties: { atv_trails: said[Math.min(asked.length, said.length) - 1] } }));
  }) as typeof fetch;
  return asked;
}

test("on a map too old for them, the switch says so in view; once the map is swapped, the next look does not", async () => {
  const asked = served(false, true);
  setAtvTrailsReady({ atv_trails: false });
  const first = await open("mountain-bike", true);
  assert.equal(first.screen.text().split(WAIT).length - 1, 1, "with the (i) closed");
  const said = first.box!.getAttribute("aria-describedby")!.split(" ").map((id) => document.getElementById(id)!.textContent);
  assert.deepEqual(said, [WAIT, "Shared with ATVs and dirt bikes; a permit may be required."]);
  assert.equal(asked.length, 1, "asked again as Ride settings opens, not before");
  // The same page, its settings closed and opened again after the swap.
  await click(first.screen.button("Done"));
  assert.equal(asked.length, 1);
  await click(first.screen.all("button", /^Ride settings.*Adjust$/).at(-1)!);
  assert.equal(asked.length, 2);
  assert.ok(!first.screen.text().includes(WAIT));
});

test("no such line on a map that has them, nor where that is not known; and nothing is asked", async () => {
  const asked = served(false);
  for (const properties of [{ atv_trails: true }, {}, null, { atv_trails: "no" }]) {
    await act(async () => setAtvTrailsReady(properties));
    const { screen, box } = await open("mountain-bike", true);
    assert.ok(box);
    assert.ok(!screen.text().includes(WAIT), JSON.stringify(properties));
  }
  assert.deepEqual(asked, []);
});

test("not in Go, nor on another ride type, nor with no trails", async () => {
  assert.equal((await open("mountain-bike", false)).box, undefined, "Go");
  assert.equal((await open("gravel", true)).box, undefined, "Gravel");
  assert.equal((await open("mountain-bike", true, { ...startDials("mountain-bike"), mtbLevel: 0 })).box, undefined, "no MTB trails");
});

test("Route through this trail, on a trail shared with ATVs: Mountain Bike's, with the switch on", () => {
  const atv = { mtb_trail: true, trail_open: "atv", trail_level: 2 } as SegmentInfo;
  assert.equal(trailNotRouted(atv, { rideType: "mountain-bike", mtbLevel: 2, atvTrails: true }), null);
  assert.match(trailNotRouted(atv, { rideType: "mountain-bike", mtbLevel: 4 }) ?? "", /ATV trails is off/);
  assert.match(trailNotRouted(atv, { rideType: "gravel", mtbLevel: null }) ?? "", /Only Mountain Bike routes with ATV trails on/);
});
