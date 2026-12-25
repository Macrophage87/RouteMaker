// Mountain Bike's "ATV trails" switch (the owner, 2026-12-24: "Have a switch, by default off to add atv trails too"),
// rendered as the rider meets it in Plan's Ride settings: a real checkbox, off at first, one line behind its (i); a
// press plans with the trails shared with ATVs. Not in Go, and not on another ride type.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RideSection } from "./app/Planner.tsx";
import { dialFields, startDials, type Dials } from "./lib/dials.ts";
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
