// Plan's ride type picker, as the rider sees it: rendered (testSupport/render.ts), not read as source. The tiles are Go's
// (RideTypePopup.test.tsx) since 2026-12-24.
import { before, test } from "node:test";
import assert from "node:assert/strict";
import { useState } from "react";
import { click, render, type as typeIn } from "./testSupport/render.ts";
import { RideTypePicker, RideTypeTiles } from "./RideTypePicker.tsx";
import { RideSection } from "./app/Planner.tsx";
import { rideStart, startDials, type Dials } from "./lib/dials.ts";
import { reloadFavorites } from "./lib/favoriteRides.ts";
import { RIDES, onFoot, partsOf, runs, type PresetId } from "./lib/presets.ts";
import { rideFactors, rideSpecials, rideWays, wayName } from "./lib/ridePriorities.ts";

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

/** The tiles' names in order, as seen. */
const tiles = (screen: { container: Element }) => [...screen.container.querySelectorAll(".ride-tile:not(.ride-tile-new) .ride-tile-name")].map((el) => el.textContent);

test("the rides people plan come first, the commute types under More rides, and between them every ride type once", async () => {
  const { screen, open } = await picker();
  await open();
  const first = tiles(screen);
  assert.deepEqual(first, ["Road Bike", "Gravel", "Mountain Bike", "Everyday", "Calm", "Trailmaxxing", "Mountain Goat", "Group Ride", "E-bike"]);
  await click(screen.button("More rides"));
  assert.deepEqual(screen.all("heading").map((h) => h.textContent), ["More rides", "Mine", "Fun and training", "Groups and work", "Commute", "With transit"]);
  assert.ok(screen.button("My bike with transit"));
  // Every ride type, and Cargo with passengers.
  assert.equal(first.length + tiles(screen).length, RIDES.length + 1);
  await click(screen.button("Ride type"));
  assert.deepEqual(tiles(screen), first, "back at the first view");
});

test("a starred commute type joins Plan's first view", async () => {
  localStorage.setItem("routemaker.favorite-rides", JSON.stringify(["cargo", "gravel"]));
  reloadFavorites();
  const { screen, open } = await picker();
  await open();
  assert.deepEqual(tiles(screen).slice(9), ["Cargo"], "Gravel once");
  localStorage.clear();
  reloadFavorites();
});

/** The open (i)'s cards: name, number, how far the bar is filled, line. */
const cards = (screen: { container: Element }) => [...screen.container.querySelectorAll(".ride-factors li")].map((li) => [...li.children].filter((el) => el.tagName !== "BUTTON").map((el) => (el.firstElementChild as HTMLElement | null)?.style.width.replace(/\.\d+/, "") || el.textContent));

test("a tile's (i) opens what its ride type weighs, a card per factor; Back gives the focus back, Use this picks", async () => {
  const { screen, chosen, open } = await picker();
  await open();
  await click(screen.button("About Road Bike"));
  assert.ok(screen.dialog("Road Bike"));
  assert.equal(document.activeElement?.textContent, "Road Bike");
  assert.deepEqual(cards(screen), [
    ["Avoiding traffic", "40 of 100", "40%", "Balanced"],
    ["Climb tolerance", "Up to 8%", "53%", "More than most riders."],
    ["Smooth pavement", "90 of 100", "90%", "Avoids gravel and dirt."],
    ["Turns at junctions", "30 sec", "50%", "Each turn counts as this much more. Sharp turns: 3× the extra."],
    ["Sharp bends", "Off", "0%", "Bends cost nothing extra."],
    ["Waiting at lights and stops", "3×", "60%", "Each minute counts as 3."],
  ]);
  assert.match(screen.text(), /Avoids winding trails\./);
  assert.equal(tiles(screen).length, 0, "in place of the tiles");
  await click(screen.button("Back"));
  assert.ok(screen.dialog("Ride type"));
  assert.equal(document.activeElement, screen.button("About Road Bike"));
  assert.equal(chosen.length, 0);
  await click(screen.button("More rides"));
  assert.equal(screen.container.querySelectorAll(".ride-tile-at .info-tip").length, tiles(screen).length, "every tile has one");
  await click(screen.button("About Cargo with passengers"));
  assert.deepEqual(cards(screen)[0].slice(0, 2), ["Avoiding traffic", "80 of 100"]);
  await click(screen.button("Back"));
  assert.ok(screen.dialog("More rides"), "back to the view it was on");
  await click(screen.button("About Cargo with passengers"));
  await click(screen.button("Use this"));
  assert.equal(chosen[0].preset, "cargo");
  assert.equal(chosen[0].dials.carrying, "people");
  assert.equal(screen.all("dialog").length, 0);
  await open();
  assert.ok(screen.dialog("Ride type"), "the next opening starts at the tiles");
});

test("every ride type's (i) has its cards or, on foot, what it does; the rider's own shows its own weights", () => {
  for (const { id } of RIDES) {
    const { preset } = partsOf(id);
    const dials = rideStart(id);
    const factors = rideFactors(preset, dials);
    assert.equal(factors.length, onFoot(preset) ? 0 : runs(preset) ? 2 : preset === "mass-ride" ? 4 : /bikeshare|transit|rebalance/.test(preset) ? 5 : 6, id);
    assert.ok(factors.every(({ share }) => share >= 0 && share <= 1), id);
    assert.equal(rideWays(preset, dials).length > 0, !onFoot(preset), id);
  }
  const mine = rideFactors("default", { ...startDials("default"), stress: 100, paved: true, waitWeight: 2.5 });
  assert.deepEqual(mine.map(({ value }) => value), ["100 of 100", "Up to 6%", "90 of 100", "15 sec", "Off", "2.5×"]);
  // A line the rider's dials make false is left out.
  const climbs = (stress: number) => rideFactors("mountain-goat", { ...startDials("mountain-goat"), stress })[1];
  assert.equal(climbs(40).line, "Will add up to 50% more distance to find the most climbing.");
  assert.equal(climbs(40).value, undefined, "words, no number");
  assert.equal(rideFactors("mountain-goat", { ...startDials("mountain-goat"), hills: 0 })[1].line, "Adds no distance to find climbs.");
  assert.equal(rideFactors("mountain-goat", { ...startDials("mountain-goat"), hills: -5 })[1].name, "Climb tolerance");
  assert.equal(climbs(100).line, "Climbs only choose between equally calm routes.");
  assert.deepEqual(rideSpecials("gravel", { ...startDials("gravel"), trailsOff: true }), ["Roads only, no trails."]);
  assert.ok(!rideSpecials("trailmaxxing", { ...startDials("trailmaxxing"), stress: 40 }).join().includes("target"));
  assert.ok(rideSpecials("bike-transit", startDials("bike-transit")).includes("Takes your bike aboard, or parks it if not allowed."));
  const seeking = RIDES.filter(({ id }) => rideFactors(partsOf(id).preset, rideStart(id)).some(({ climbs }) => climbs));
  assert.deepEqual(seeking.map(({ id }) => id), ["mountain-goat"], "Seeking climbs, in its own color");
  assert.equal(rideFactors("group-ride", startDials("group-ride"))[1].line, "Steeper climbs count extra.");
});

test("a tile's (i) shows what its ride type rides on, a picture each, and where to add MTB trails", async () => {
  const names = (preset: PresetId, dials = startDials(preset)) => rideWays(preset, dials).map(wayName);
  const usual = ["Roads", "Paths", "Gravel and dirt"];
  const easy = [...usual, "Easy MTB trails", "Unrated MTB trails"];
  assert.deepEqual(names("road-bike"), ["Roads", "Paths"]);
  assert.deepEqual(names("mass-ride"), ["Roads"]);
  assert.deepEqual(names("gravel"), easy);
  assert.deepEqual(names("mountain-goat"), easy);
  assert.deepEqual(names("mountain-bike"), [...easy, "Level 2 MTB trails"]);
  assert.deepEqual(names("mountain-bike", { ...startDials("mountain-bike"), mtbLevel: 1 }), [...usual, "Easy MTB trails"]);
  assert.deepEqual(names("default"), usual);
  assert.deepEqual(names("default", { ...startDials("default"), easyMtb: true }), easy);
  assert.deepEqual(names("cargo", { ...startDials("cargo"), easyMtb: true, assist: true }), usual, "the e-bike map has none");
  assert.deepEqual(names("gravel", { ...startDials("gravel"), paved: true }), ["Roads", "Paths"]);
  for (const id of ["ebike", "run", "bikeshare", "rebalance", "bike-transit", "bikeshare-transit"] as const) assert.deepEqual(names(id), usual, id);
  assert.deepEqual(names("gravel", { ...startDials("gravel"), trailsOff: true }), ["Roads"]);
  const { screen, open } = await picker();
  await open();
  await click(screen.button("About Everyday"));
  const row = screen.container.querySelector(".ride-ways")!;
  assert.deepEqual([...row.querySelectorAll("li")].map((li) => li.textContent), usual);
  assert.equal(row.querySelectorAll('li svg[aria-hidden="true"]').length, 3);
  assert.match(row.textContent!, /Add easy and unrated MTB trails in Change settings\./);
  await click(screen.button("Back"));
  await click(screen.button("About Gravel"));
  assert.equal(screen.container.querySelectorAll(".ride-ways .mtb-sign").length, 2);
  assert.doesNotMatch(screen.text(), /Add easy/);
  await click(screen.button("Back"));
  await click(screen.button("More rides"));
  await click(screen.button("About Run"));
  assert.match(screen.text(), /Runs on/);
});

test("the cards show what Use this gives: Paved only stays on", async () => {
  const { screen, chosen, open } = await picker("default", { ...startDials("default"), paved: true });
  await open();
  await click(screen.button("About Gravel"));
  assert.equal(cards(screen)[2][1], "90 of 100");
  await click(screen.button("Use this"));
  assert.equal(chosen[0].dials.paved, true);
});

test("Change settings picks the ride type and opens Ride settings on it, the focus there", async () => {
  function Plan() {
    const [ride, setRide] = useState({ preset: "default" as PresetId, dials: startDials("default") });
    return <RideSection preset={ride.preset} dials={ride.dials} choosePreset={(preset, dials) => setRide({ preset, dials })} commitDials={() => {}} route={null} typeCard popout />;
  }
  const screen = await render(<Plan />);
  await click(screen.button(/Change$/));
  await click(screen.button("About Mountain Goat"));
  await click(screen.button("Change settings"));
  assert.ok(screen.dialog("Ride settings: Mountain Goat"));
  assert.equal(document.activeElement?.textContent, "Ride settings: Mountain Goat");
  await click(screen.button(/Change$/));
  await click(screen.button("More rides"));
  await click(screen.button("About Mass Ride"));
  assert.ok(screen.button("Change settings"));
  await click(screen.button("Back"));
  await click(screen.button("About Walk"));
  assert.equal(screen.all("button", "Change settings").length, 0, "a walk has no weights to change");
  await screen.rerender(<RideSection preset="default" dials={startDials("default")} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard={false} popout />);
  assert.equal(screen.all("button", /Change$/).length, 0, "Go's Ride sheet lists the ride types itself");
});

test("Change settings on the ride type in use keeps the sliders the rider moved; on another it picks that one", async () => {
  const { screen, chosen, open } = await picker("default", { ...startDials("default"), stress: 90, hills: 40 });
  await open();
  await click(screen.button("About Everyday"));
  await click(screen.button("Change settings"));
  assert.equal(chosen.length, 0);
  assert.equal(screen.all("dialog").length, 0);
  await open();
  await click(screen.button("About Gravel"));
  await click(screen.button("Change settings"));
  assert.equal(chosen[0].preset, "gravel");
  await screen.unmount();
  // Cargo with passengers in use is not Cargo.
  const cargo = await picker("cargo", startDials("cargo", "people"));
  await cargo.open();
  await click(cargo.screen.button("More rides"));
  await click(cargo.screen.button("About Cargo"));
  await click(cargo.screen.button("Change settings"));
  assert.equal(cargo.chosen[0].dials.carrying, "cargo");
});

test("a tile chooses its ride type, closes the popup and gives the focus back", async () => {
  const { screen, chosen, open } = await picker();
  await open();
  await click(screen.button("Gravel"));
  assert.equal(chosen[0].preset, "gravel");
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
  assert.ok(screen.button("Direct"), "those under More rides too");
  await click(screen.button("Back to Ride type"));
  assert.ok(screen.dialog("Ride type"));
  await click(screen.button("What each does"));
  await click(screen.button("Calm"));
  assert.equal(chosen[0].preset, "novice");
});

test("Mountain Bike chosen starts as a loop from the start", async () => {
  const { screen, chosen, open } = await picker();
  await open();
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
  await click(inUse.screen.button("More rides"));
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
