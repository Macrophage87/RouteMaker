// The Ride settings popup (the owner, 2026-11-20: "Have it pop out to all ride parameters"), with Waiting at lights
// and stops, Sharp turns and Fewer turns among the settings, the same in Go (2026-11-21: "just have the same control popout
// for both"); without it, the settings open under the line, without those three. Rendered and
// looked at as the rider sees it (testSupport/render.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, nameOf, render } from "./testSupport/render.ts";
import { RideSection } from "./app/Planner.tsx";
import { dialFields, fitDials, startDials, type Dials } from "./lib/dials.ts";
import { decodePlan, encodePlan } from "./lib/planHash.ts";
import { choose } from "./lib/rideTypeDialog.ts";
import { settingsSummary } from "./lib/rideSummary.ts";
import type { PresetId } from "./lib/presets.ts";

async function section(preset: PresetId, popout: boolean, dials: Dials = startDials(preset)) {
  const commits: Dials[] = [];
  const screen = await render(
    <RideSection preset={preset} dials={dials} choosePreset={() => {}} commitDials={(next) => commits.push(next)} route={null} typeCard={popout} popout={popout} />,
  );
  return { screen, commits };
}

/** A switch by the words of the label it sits in. */
function toggle(name: string): HTMLInputElement | undefined {
  return [...document.querySelectorAll<HTMLLabelElement>("label.toggle")].find((label) => label.textContent?.trim() === name)?.querySelector("input") ?? undefined;
}

function slider(name: string): HTMLInputElement | undefined {
  return [...document.querySelectorAll<HTMLInputElement>('input[type="range"]')].find((el) => nameOf(el) === name);
}

test("in Plan, Adjust opens every ride setting in a popup named for the ride type, and Done closes it", async () => {
  const { screen } = await section("fast", true);
  assert.equal(screen.all("dialog").length, 0, "closed at first");
  const adjust = screen.button(/^Ride settings.*Adjust$/);
  assert.equal(adjust.getAttribute("aria-haspopup"), "dialog");
  await click(adjust);
  const popup = screen.dialog("Ride settings: Direct");
  for (const name of ["Traffic", "Hills", "Waiting at lights and stops"]) assert.ok(slider(name), `${name} is in the popup`);
  assert.ok(slider("Turns at junctions"));
  assert.ok(toggle("Keep to roads, not trails"));
  await click(screen.button("Done"));
  assert.equal(popup.hasAttribute("open"), false, "Done closes it");
});

test("Waiting at lights starts at the ride type's own weight and only goes up from there", async () => {
  await section("trailmaxxing", true);
  const waits = slider("Waiting at lights and stops")!;
  assert.match(waits.getAttribute("aria-valuetext") ?? "", /^2x the expected /, "Trailmaxxing weighs its waits twice");
  assert.equal(waits.min, "2");
  assert.equal(waits.max, "5");
  await section("default", true);
  const own = [...document.querySelectorAll<HTMLInputElement>('input[type="range"]')].filter((el) => nameOf(el) === "Waiting at lights and stops");
  assert.match(own.at(-1)?.getAttribute("aria-valuetext") ?? "", /^1x the expected /, "Default's own is 1x");
});

// The defaults agreed on 2026-11-20: Direct at real time; Group Ride (a light splits the group) and Cargo Bike (a heavy
// restart, wide turns) at 2x.
test("each ride type's sliders start at its own weights", async () => {
  const starts = async (preset: Parameters<typeof section>[0], name: string) => {
    await section(preset, true);
    return [...document.querySelectorAll<HTMLInputElement>('input[type="range"]')].filter((el) => nameOf(el) === name).at(-1)?.getAttribute("aria-valuetext");
  };
  assert.match(await starts("fast", "Waiting at lights and stops") ?? "", /^1x the expected /);
  assert.match(await starts("group-ride", "Waiting at lights and stops") ?? "", /^2x the expected /);
  assert.match(await starts("cargo", "Waiting at lights and stops") ?? "", /^2x the expected /);
  assert.match(await starts("cargo", "Turns at junctions") ?? "", /^15 sec$/);
  assert.match(await starts("fast", "Turns at junctions") ?? "", /^15 sec$/);
  assert.equal(fitDials("cargo", { ...startDials("cargo"), waitWeight: 2, sharpTurnWeight: 2 }).waitWeight, undefined);
  assert.equal(fitDials("cargo", { ...startDials("cargo"), waitWeight: 2, sharpTurnWeight: 2 }).sharpTurnWeight, undefined);
});

test("moving Waiting at lights to 4x and Turns at junctions to 30 plan again with them", async () => {
  const { screen, commits } = await section("default", true);
  await click(screen.button(/Adjust$/));
  const waits = slider("Waiting at lights and stops")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(waits), "value")?.set?.call(waits, "4");
    waits.dispatchEvent(new window.Event("input", { bubbles: true }) as unknown as Event);
    waits.dispatchEvent(new window.Event("pointerup", { bubbles: true }) as unknown as Event);
  });
  assert.equal(commits.at(-1)?.waitWeight, 4);
  await move(slider("Turns at junctions")!, "30");
  assert.equal(commits.at(-1)?.turnSeconds, 30);
});

test("Without the popup, the settings open under the line, without Waiting at lights or Turns at junctions", async () => {
  const { screen } = await section("fast", false);
  const adjust = screen.button(/Adjust$/);
  assert.equal(adjust.getAttribute("aria-expanded"), "false");
  await click(adjust);
  assert.equal(screen.all("dialog").length, 0);
  assert.ok(slider("Traffic"));
  assert.equal(slider("Waiting at lights and stops"), undefined);
  assert.equal(slider("Turns at junctions"), undefined);
});

test("the settings ride in the link, the request and the line's words, and stay through a change of ride type", () => {
  const dials: Dials = { ...startDials("default"), waitWeight: 4, fewerTurns: true };
  const plan = decodePlan(`#${encodePlan([[-77.03, 38.9], [-77.0, 38.9]], "default", dials)}`.replace("##", "#"));
  assert.equal(plan.dials?.waitWeight, 4);
  assert.equal(plan.dials?.fewerTurns, true);
  // Sharp turns at 0 is a setting of its own (a sharp turn as a plain one), not an absent one.
  const flat: Dials = { ...startDials("road-bike"), sharpTurnWeight: 0 };
  const flatPlan = decodePlan(`#${encodePlan([[-77.03, 38.9], [-77.0, 38.9]], "road-bike", flat)}`.replace("##", "#"));
  assert.equal(flatPlan.dials?.sharpTurnWeight, 0);
  const fields = dialFields(dials);
  assert.equal(fields.wait_weight, 4);
  assert.equal(fields.fewer_turns, true);
  assert.match(settingsSummary("default", dials), /waits count 4x · fewer turns$/);
  // At or below a ride type's own weight the setting is that ride type's: not kept, not said.
  assert.equal(fitDials("road-bike", { ...dials, waitWeight: 3 }).waitWeight, undefined);
  assert.equal(fitDials("default", { ...dials, waitWeight: 9 }).waitWeight, 5);
  // Half steps (the owner, 2026-11-20: "maybe put some fractional levels too, like half").
  assert.equal(fitDials("default", { ...dials, waitWeight: 2.5 }).waitWeight, 2.5);
  assert.equal(fitDials("default", { ...dials, waitWeight: 2.3 }).waitWeight, 2.5);
  assert.match(settingsSummary("default", { ...dials, waitWeight: 2.5 }), /waits count 2.5x/);
  assert.doesNotMatch(settingsSummary("fast", startDials("fast")), /waits/);
  const fast = choose("fast", null, dials, null);
  assert.equal(fast.waitWeight, 4);
  assert.equal(fast.fewerTurns, true);
  assert.equal(choose("walk", null, dials, null).waitWeight, undefined, "nothing to weigh on foot");
});

async function move(input: HTMLInputElement, to: string): Promise<void> {
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value")?.set?.call(input, to);
    input.dispatchEvent(new window.Event("input", { bubbles: true }) as unknown as Event);
    input.dispatchEvent(new window.Event("pointerup", { bubbles: true }) as unknown as Event);
  });
}

// Bends too tight to ride at speed (Stephen, 2027-01-01).
test("Sharp bends starts off on every ride type, moves in half steps to 5, and plans again", async () => {
  const { commits } = await section("road-bike", true);
  const bends = slider("Sharp bends")!;
  assert.deepEqual([bends.value, bends.min, bends.max, bends.step], ["0", "0", "5", "0.5"]);
  await move(bends, "2.5");
  assert.equal(commits.at(-1)?.bendWeight, 2.5);
});

test("Sharp bends put back to off is not kept", async () => {
  const { commits, screen } = await section("default", true, { ...startDials("default"), bendWeight: 2.5 });
  await click(screen.button(/Adjust$/));
  await move(slider("Sharp bends")!, "0");
  assert.equal("bendWeight" in commits.at(-1)!, false);
});

test("a Mass Ride has no Sharp bends; its settings fold says nothing of one", async () => {
  await section("mass-ride", true);
  assert.equal(slider("Sharp bends"), undefined);
  assert.equal(fitDials("mass-ride", { ...startDials("mass-ride"), bendWeight: 3 }).bendWeight, undefined);
});

test("Sharp bends rides in the link, the request and the line's words, and through a change of ride type", () => {
  const dials: Dials = { ...startDials("default"), bendWeight: 2.5 };
  const link = encodePlan([[-77.03, 38.9], [-77.0, 38.9]], "default", dials);
  assert.match(link, /&bends=2\.5/);
  assert.equal(decodePlan(link).dials?.bendWeight, 2.5);
  assert.equal(dialFields(dials).bend_weight, 2.5);
  assert.equal("bend_weight" in dialFields(startDials("default")), false);
  assert.match(settingsSummary("default", dials), /sharp bends count 2\.5x/);
  assert.equal(choose("gravel", null, dials, "default").bendWeight, 2.5);
  assert.equal(choose("walk", null, dials, "default").bendWeight, undefined);
  assert.equal(fitDials("default", { ...dials, bendWeight: 9 }).bendWeight, 5);
});

// One slider for every turn (Stephen, 2027-01-01: "the turns slider should be for all turn tolerance").
test("Turns at junctions runs from 0 to 60 seconds, starting at the ride type's own", async () => {
  await section("road-bike", true);
  const road = slider("Turns at junctions")!;
  assert.deepEqual([road.value, road.min, road.max, road.step], ["30", "0", "60", "5"]);
  assert.equal(slider("Sharp turns"), undefined);
  assert.equal(toggle("Fewer turns"), undefined);
});

test("moving Turns at junctions takes the place of an older link's Fewer turns and Sharp turns", async () => {
  const commits: Dials[] = [];
  const old: Dials = { ...startDials("default"), fewerTurns: true, sharpTurnWeight: 3, waitWeight: 2 };
  const screen = await render(<RideSection preset="default" dials={old} choosePreset={() => {}} commitDials={(d) => commits.push(d)} route={null} typeCard popout />);
  await click(screen.button(/Adjust$/));
  const turns = slider("Turns at junctions")!;
  assert.equal(turns.value, "30", "Fewer turns counted a turn as 30 seconds");
  await move(turns, "0");
  const now = commits.at(-1)!;
  assert.deepEqual([now.turnSeconds, now.fewerTurns, now.sharpTurnWeight, now.waitWeight], [0, undefined, undefined, 2]);
  await move(turns, "15");
  assert.equal(commits.at(-1)?.turnSeconds, undefined, "the ride type's own is not kept");
});

test("Turns at junctions rides in the link, the request and the line's words; 0 included", () => {
  const dials: Dials = { ...startDials("road-bike"), turnSeconds: 0 };
  const reopened = (d: Dials) => decodePlan(`#${encodePlan([[-77.03, 38.9], [-77.0, 38.9]], "road-bike", d)}`.replace("##", "#")).dials;
  assert.equal(reopened(dials)?.turnSeconds, 0);
  assert.equal(dialFields(dials).turn_cost_s, 0);
  assert.match(settingsSummary("road-bike", dials), /turns count 0 sec/);
  assert.equal(reopened({ ...dials, turnSeconds: 30 })?.turnSeconds, undefined, "Road Bike's own");
  assert.equal(fitDials("default", { ...dials, turnSeconds: 99 }).turnSeconds, 60);
  assert.equal(choose("default", null, dials, null).turnSeconds, 0, "kept through a change of ride type");
  assert.equal(choose("walk", null, dials, null).turnSeconds, undefined);
});

test("a sharp-turn weight rides in the link, the request and the line's words; 0 included", () => {
  const dials: Dials = { ...startDials("road-bike"), sharpTurnWeight: 0, waitWeight: 5 };
  const plan = decodePlan(`#${encodePlan([[-77.03, 38.9], [-77.0, 38.9]], "road-bike", dials)}`.replace("##", "#"));
  assert.equal(plan.dials?.sharpTurnWeight, 0);
  assert.equal(dialFields(dials).sharp_turn_weight, 0);
  assert.match(settingsSummary("road-bike", dials), /sharp turns count 0x/);
  // The ride type's own weight is not kept or said; a weight out of range is brought back in.
  assert.equal(fitDials("road-bike", { ...dials, sharpTurnWeight: 3 }).sharpTurnWeight, undefined);
  assert.equal(fitDials("default", { ...dials, sharpTurnWeight: 9 }).sharpTurnWeight, 5);
  const half = { ...dials, sharpTurnWeight: 0.5 };
  assert.equal(decodePlan(`#${encodePlan([[-77.03, 38.9], [-77.0, 38.9]], "road-bike", half)}`.replace("##", "#")).dials?.sharpTurnWeight, 0.5);
  assert.match(settingsSummary("road-bike", half), /sharp turns count 0.5x/);
  assert.doesNotMatch(settingsSummary("road-bike", startDials("road-bike")), /sharp turns/);
  assert.equal(choose("default", null, dials, null).sharpTurnWeight, 0, "kept through a change of ride type");
  assert.equal(choose("walk", null, dials, null).sharpTurnWeight, undefined, "nothing to weigh on foot");
});

test("Go's Ride settings (no ride type button) open the same popup, Turns at junctions included", async () => {
  const dials: Dials = { ...startDials("default"), waitWeight: 3, sharpTurnWeight: 0 };
  const screen = await render(
    <RideSection preset="default" dials={dials} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard={false} popout />,
  );
  await click(screen.button(/Adjust$/));
  screen.dialog("Ride settings: Everyday");
  assert.match(slider("Waiting at lights and stops")?.getAttribute("aria-valuetext") ?? "", /^3x the expected /, "a link's weight is shown, not dropped");
  assert.ok(slider("Turns at junctions"));
});

// The owner, 2026-11-21: "what's the top what's the end ... For Traffic, we will probably have more of a narritive level
// for each. The others want an actual number."
test("the waits and turns sliders show their real numbers at each end; Traffic keeps its words", async () => {
  await section("default", true);
  const ends = (name: string) =>
    [...(slider(name)?.closest(".dial")?.querySelectorAll(".dial-ends span") ?? [])].map((el) => el.textContent).filter(Boolean);
  assert.deepEqual(ends("Waiting at lights and stops"), ["1x", "5x"]);
  assert.deepEqual(ends("Turns at junctions"), ["0 sec", "60 sec"]);
  assert.deepEqual(ends("Traffic"), ["Traffic tolerant", "Balanced", "Calm at any cost"]);
  assert.deepEqual(ends("Hills"), ["1%", "8%", "15%"]);
});

test("the popup closes with its section: Go's Ride sheet closed leaves no popup open behind it", async () => {
  const props = { preset: "default" as PresetId, dials: startDials("default"), choosePreset: () => {}, commitDials: () => {}, route: null, typeCard: false, popout: true };
  const screen = await render(<RideSection {...props} shown />);
  const adjust = screen.button(/Adjust$/);
  await click(adjust);
  const popup = screen.dialog("Ride settings: Everyday");
  assert.equal(popup.hasAttribute("open"), true);
  await screen.rerender(<RideSection {...props} shown={false} />);
  assert.equal(popup.hasAttribute("open"), false, "closed with the sheet");
  assert.equal(adjust.getAttribute("aria-expanded"), "false");
});
