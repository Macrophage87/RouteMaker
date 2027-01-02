// A ride type's own settings on Plan's main page (the owner, 2027-01-01: "include that in the main page"), without
// opening Ride settings. Rendered and used as a rider would (testSupport/render.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, useState } from "react";
import { choose, click, press, render, type as typeIn } from "./testSupport/render.ts";
import { RideSection } from "./app/Planner.tsx";
import { startDials, type Dials } from "./lib/dials.ts";
import { METRES_PER_MILE } from "./lib/format.ts";
import { KEY_SETTLE_MS } from "./lib/settle.ts";
import type { PresetId } from "./lib/presets.ts";

async function plan(preset: PresetId, start: Dials = startDials(preset), props: { card?: boolean; typeCard?: boolean; hideTarget?: boolean; mph?: number | null } = {}) {
  const { mph: startMph, ...section } = props;
  const seen: { dials: Dials; mph: number | null } = { dials: start, mph: startMph ?? null };
  function Page() {
    const [dials, setDials] = useState(start);
    const [mph, setMph] = useState(seen.mph);
    seen.dials = dials;
    seen.mph = mph;
    const ridingSpeed = startMph === undefined ? undefined : { mph, saved: startMph, onChange: setMph };
    return <RideSection preset={preset} dials={dials} choosePreset={() => {}} commitDials={setDials} route={null} typeCard popout ridingSpeed={ridingSpeed} {...section} />;
  }
  const screen = await render(<Page />);
  // Ride settings is closed throughout: only what the page itself shows is looked at.
  const onPage = <T extends HTMLElement>(selector: string) => [...document.querySelectorAll<T>(selector)].filter((el) => !el.closest("dialog"));
  return { screen, seen, onPage };
}

/** Drags a slider to `value` and lets go. */
async function slide(el: HTMLElement, value: string) {
  await typeIn(el, value);
  await act(async () => void el.dispatchEvent(new window.Event("pointerup", { bubbles: true }) as unknown as Event));
}

test("Trailmaxxing's target distance is on the page, and sets the plan's target", async () => {
  const { screen, seen, onPage } = await plan("trailmaxxing");
  const [field, ...more] = onPage<HTMLInputElement>('input[type="text"]');
  assert.equal(more.length, 0);
  assert.equal(field.labels?.[0]?.textContent, "Target distance (miles)");
  await typeIn(field, "20");
  await press(field, "Enter");
  assert.equal(seen.dials.targetDistanceM, Math.round(20 * METRES_PER_MILE));
  assert.doesNotMatch(screen.button(/^Ride settings/).textContent ?? "", /20/, "not said again on the Ride settings line");
});

test("a target the planner cannot take is said in words under the field, and nothing is set", async () => {
  const { seen, onPage } = await plan("trailmaxxing");
  const [field] = onPage<HTMLInputElement>('input[type="text"]');
  await typeIn(field, "lots");
  await press(field, "Enter");
  assert.equal(field.getAttribute("aria-invalid"), "true");
  assert.match(onPage(".dial-rule")[0].textContent ?? "", /^Enter .*or leave it empty/);
  assert.equal(seen.dials.targetDistanceM, undefined);
});

test("Mountain Bike's hardest trail is on the page; lowering it says what it did to the preferred level", async () => {
  const { seen, onPage } = await plan("mountain-bike");
  const select = onPage<HTMLSelectElement>("select")[0];
  assert.equal(select.labels?.[0]?.querySelector(".setting-name")?.textContent, "Hardest trail");
  assert.deepEqual([...select.options].map((option) => option.textContent), ["Level 1 (green)", "Level 2 (blue)", "Level 3 (black)", "Level 4 (red)"]);
  assert.equal(select.selectedOptions[0].textContent, "Level 2 (blue)");
  await choose(select, "mtb-4");
  assert.equal(seen.dials.mtbLevel, 4);
  await choose(select, "easy-mtb");
  assert.equal(seen.dials.mtbLevel, 1);
  assert.match(onPage('[role="status"]')[0].textContent ?? "", /^Preferred trail level lowered to level 1/);
});

test("Mountain Bike set to Paved only says so, and a trail level can be picked again", async () => {
  const { seen, onPage } = await plan("mountain-bike", { ...startDials("mountain-bike"), paved: true, mtbLevel: 0 });
  const select = onPage<HTMLSelectElement>("select")[0];
  assert.equal(select.selectedOptions[0].textContent, "Paved only");
  await choose(select, "mtb-3");
  assert.equal(seen.dials.mtbLevel, 3);
  assert.equal(seen.dials.paved, undefined);
});

test("a target set is still on the Ride settings line while its field is not shown", async () => {
  const { screen } = await plan("trailmaxxing", { ...startDials("trailmaxxing"), targetDistanceM: 32187 }, { hideTarget: true });
  assert.match(screen.button(/^Ride settings/).textContent ?? "", /about 20\.0 mi/);
});

test("Mass Ride shows its size", async () => {
  const { onPage } = await plan("mass-ride");
  assert.equal(onPage<HTMLInputElement>('input[type="range"]')[0].getAttribute("aria-valuetext"), "500 riders");
});

test("Cargo shows its electric assist", async () => {
  const { seen, onPage } = await plan("cargo");
  await click(onPage('input[type="checkbox"]')[0]);
  assert.equal(seen.dials.assist, true);
});

test("Riding speed is on the page, at the ride type's own until moved, and back there is the ride type's own again", async () => {
  const { seen, onPage } = await plan("road-bike", startDials("road-bike"), { mph: null });
  const [slider, ...more] = onPage<HTMLInputElement>('input[type="range"]');
  assert.equal(more.length, 0);
  assert.equal(slider.labels?.[0]?.querySelector("span")?.textContent, "Riding speed");
  assert.equal(slider.value, "16");
  assert.equal(slider.getAttribute("aria-valuetext"), "Ride type's: 16 mph (26 km/h)");
  await slide(slider, "20");
  assert.equal(seen.mph, 20);
  assert.equal(slider.getAttribute("aria-valuetext"), "20 mph (32 km/h)");
  assert.match(onPage(".dial-ends")[0].textContent ?? "", /Ride type's: 16 mph/);
  await slide(slider, "16");
  assert.equal(seen.mph, null);
});

test("a speed the rider set shows, and arrow keys set it", async () => {
  const { seen, onPage } = await plan("cargo", startDials("cargo"), { mph: 18 });
  const slider = onPage<HTMLInputElement>('input[type="range"]')[0];
  assert.equal(slider.value, "18");
  await typeIn(slider, "19");
  await act(async () => {
    slider.dispatchEvent(new window.KeyboardEvent("keyup", { key: "ArrowRight", bubbles: true }) as unknown as Event);
    await new Promise((done) => setTimeout(done, KEY_SETTLE_MS + 50));
  });
  assert.equal(seen.mph, 19);
});

test("a key pressed just before the ride type changes sets the one it was pressed on, and is not shown on the next", async () => {
  const set: [string, number | null][] = [];
  const pick: { ride?: (id: PresetId) => void } = {};
  function Page() {
    const [preset, setPreset] = useState<PresetId>("road-bike");
    pick.ride = setPreset;
    return <RideSection preset={preset} dials={startDials(preset)} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard popout ridingSpeed={{ mph: null, saved: null, onChange: (mph) => set.push([preset, mph]) }} />;
  }
  await render(<Page />);
  const slider = () => document.querySelector<HTMLInputElement>('.ride-type-settings input[type="range"]')!;
  await typeIn(slider(), "17");
  await act(async () => void slider().dispatchEvent(new window.KeyboardEvent("keyup", { key: "ArrowRight", bubbles: true }) as unknown as Event));
  await act(async () => pick.ride?.("cargo"));
  assert.equal(slider().value, "9");
  await act(async () => void (await new Promise((done) => setTimeout(done, KEY_SETTLE_MS + 50))));
  assert.deepEqual(set, [["road-bike", 17]]);
});

test("signed in, a moved speed offers Make default in the line under the slider, and only then", async () => {
  const made: (number | null)[] = [];
  function Page() {
    const [mph, setMph] = useState<number | null>(null);
    const [saved, setSaved] = useState<number | null>(null);
    const onSave = (to: number | null) => {
      made.push(to);
      setSaved(to);
      setMph(to);
    };
    return <RideSection preset="road-bike" dials={startDials("road-bike")} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard popout ridingSpeed={{ mph, saved, onChange: setMph, onSave }} />;
  }
  await render(<Page />);
  const row = document.querySelector<HTMLElement>('.ride-type-settings [data-dial="speed"]')!;
  const slider = row.querySelector<HTMLInputElement>("input")!;
  const make = () => row.querySelector<HTMLButtonElement>(".dial-ends button");
  assert.equal(make(), null);
  await slide(slider, "20");
  assert.equal(make()?.textContent, "Make default for this ride type");
  assert.deepEqual(made, [], "moving it keeps nothing");
  await click(make()!);
  assert.deepEqual(made, [20]);
  assert.equal(make(), null);
  assert.match(row.querySelector(".dial-ends")?.textContent ?? "", /Default: 20 mph/);
  assert.equal(document.activeElement, slider, "the button is gone, so the focus is on the slider");
  await slide(slider, "16");
  await click(make()!);
  assert.deepEqual(made, [20, null], "back at the ride type's own, that is the default again");
});

test("signed out, a moved speed offers no Make default", async () => {
  const { seen, onPage } = await plan("road-bike", startDials("road-bike"), { mph: null });
  await slide(onPage('input[type="range"]')[0], "20");
  assert.equal(seen.mph, 20);
  assert.equal(onPage(".dial-ends button").length, 0);
});

test("Riding speed comes after the ride type's own settings", async () => {
  const { onPage } = await plan("trailmaxxing", startDials("trailmaxxing"), { mph: null });
  assert.deepEqual(onPage(".ride-type-settings input").map((el) => (el as HTMLInputElement).type), ["text", "range"]);
});

for (const preset of ["mass-ride", "bikeshare", "walk", "run"] as const) {
  test(`no riding speed on ${preset}, which keeps its own pace`, async () => {
    const { onPage } = await plan(preset, startDials(preset), { mph: null });
    assert.equal(onPage('[data-dial="speed"]').length, 0);
  });
}

for (const [why, preset, props] of [
  ["Everyday where no speed is offered", "default", {}],
  ["the folded ride card", "trailmaxxing", { card: true }],
  ["Go", "trailmaxxing", { typeCard: false }],
  ["Plan's Loop by distance box showing", "trailmaxxing", { hideTarget: true }],
] as const) {
  test(`nothing is added with ${why}`, async () => {
    const { onPage } = await plan(preset, startDials(preset), props);
    assert.equal(onPage("button").length > 0, true, "the section is there");
    assert.equal(onPage(".ride-type-settings").length, 0);
  });
}

test("Ride settings still holds them: Traffic, Hills, When, then the target distance", async () => {
  await plan("trailmaxxing");
  const names = [...document.querySelectorAll("dialog .dials label")].map((label) => label.textContent ?? "");
  const order = [/^Traffic/, /^Hills/, /^When/, /^Target distance/].map((name) => names.findIndex((text) => name.test(text)));
  assert.ok(order[0] >= 0);
  assert.deepEqual(order, [...order].sort((a, b) => a - b));
});

test("Mountain Bike on roads only has no trail to choose", async () => {
  const { onPage } = await plan("mountain-bike", { ...startDials("mountain-bike"), trailsOff: true });
  assert.equal(onPage(".ride-type-settings").length, 0);
});
