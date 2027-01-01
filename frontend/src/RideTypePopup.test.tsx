// Go's ride type button and its popup (the owner's pick, 2026-12-23), as the rider sees them: the commute types on one
// view, what makes no sense there left out, the one in use always there, and the rest a tap away.
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render, type as typeIn, type Screen } from "./testSupport/render.ts";
import { RideTypePopup, COMMUTE_RIDES, FUN_RIDES, GROUP_RIDES, type RideTypePopupProps } from "./RideTypePopup.tsx";
import { RideTypeButton } from "./app/PopupSheets.tsx";
import { rideStart, startDials } from "./lib/dials.ts";
import { reloadFavorites } from "./lib/favoriteRides.ts";
import { OWN_KEY, ownPlan, reloadOwn } from "./lib/ownRideTypes.ts";
import { RIDES, partsOf, type EbikeId, type PresetId, type RideId } from "./lib/presets.ts";
import { setRidePlaces, setRideSpot } from "./lib/ridePlaces.ts";

const WALKS: [number, number] = [-77.03, 38.91];
/** Bikeshare, a train and a bus within reach (on foot too), or not. */
function there(bikeshare: boolean, rail: boolean, bus: boolean) {
  const square = { [Math.floor(WALKS[1] / 0.02)]: [Math.floor(WALKS[0] / 0.02), 1] };
  const boxes = bikeshare ? [[-78, 38, -76, 40]] : [];
  setRidePlaces({ bikeshare: boxes, rebalance: boxes, transit: { step: 0.02, rail: rail ? square : {}, bus: bus ? square : {}, walk: rail || bus ? square : {} } });
  setRideSpot(() => WALKS);
}

beforeEach(() => {
  localStorage.clear();
  reloadFavorites();
  reloadOwn();
  setRidePlaces(null);
  setRideSpot(() => null);
});

const starred = (...ids: RideId[]) => {
  localStorage.setItem("routemaker.favorite-rides", JSON.stringify(ids));
  reloadFavorites();
};
const schoolRun = { preset: "novice" as PresetId, dials: { ...startDials("novice"), hills: -20 } };
const withOwn = () => {
  localStorage.setItem(OWN_KEY, JSON.stringify([{ id: "a1", name: "School run", plan: ownPlan(schoolRun.preset, schoolRun.dials) }]));
  reloadOwn();
};

async function popup(props: Partial<RideTypePopupProps> = {}) {
  const picked: string[] = [];
  const preset = props.preset ?? "default";
  const all: RideTypePopupProps = {
    preset,
    dials: startDials(preset),
    onPick: (id) => picked.push(id),
    onPickOwn: (own) => picked.push(`own:${own.id}`),
    goStartsOn: "default",
    open: true,
    more: false,
    onMore: (more) => picked.push(more ? "More rides" : "Commute"),
    searching: false,
    onSettings: () => picked.push("Settings"),
    ...props,
  };
  const screen = await render(<RideTypePopup {...all} />);
  return { screen, picked, again: (more: Partial<RideTypePopupProps>) => screen.rerender(<RideTypePopup {...all} {...more} />) };
}

/** The tiles' names, as they are heard, the chosen one starred. */
const tiles = (screen: Screen) =>
  [...screen.container.querySelectorAll("button[aria-pressed]:not(.ride-fav)")].map((b) => name(b) + (b.getAttribute("aria-pressed") === "true" ? "*" : ""));
const name = (b: Element) => {
  const copy = b.cloneNode(true) as Element;
  copy.querySelectorAll('[aria-hidden="true"]').forEach((el) => el.remove());
  return b.getAttribute("aria-label") ?? copy.textContent!.trim();
};
const heading = (screen: Screen) => [...screen.container.querySelectorAll("h3")].map((h) => h.textContent);

const FIRST = ["Everyday*", "Calm", "Direct", "E-bike", "Cargo", "Bikeshare", "Bikeshare e-bike", "Walk", "My bike with transit", "My e-bike with transit", "Bikeshare with transit", "Bikeshare e-bike with transit", "Walk with transit"];

test("in DC every commute type is on the first view, the one in use chosen, the transit ones said in words", async () => {
  there(true, true, true);
  const { screen } = await popup();
  assert.deepEqual(tiles(screen), FIRST);
  assert.deepEqual(heading(screen), ["With transit🚆🚌"]);
  assert.equal(screen.container.querySelectorAll(".info-tip").length, 0, "the (i) boxes are Plan's");
  assert.equal(screen.get("heading", "With transit").tagName, "H3", "the emoji are not read");
  assert.equal(screen.button("Everyday").querySelector(".ride-tile-tick")?.getAttribute("aria-hidden"), "true", "a tick, not color alone");
  for (const art of screen.container.querySelectorAll(".ride-art")) assert.equal(art.getAttribute("aria-hidden"), "true");
});

test("nothing known yet, or no place to judge by: every type shows", async () => {
  assert.deepEqual(tiles((await popup()).screen), FIRST);
  there(false, false, false);
  setRideSpot(() => null);
  assert.deepEqual(tiles((await popup()).screen), FIRST);
});

test("with no bikeshare its tiles are gone and the rest close up; only a bus near shows only the bus", async () => {
  there(false, false, true);
  const { screen } = await popup();
  assert.deepEqual(tiles(screen), ["Everyday*", "Calm", "Direct", "E-bike", "Cargo", "Walk", "My bike with transit", "My e-bike with transit", "Walk with transit"]);
  assert.deepEqual(heading(screen), ["With transit🚌"]);
  const shapes = [...screen.container.querySelectorAll("li")].map((li) => li.className.replace("ride-tile-at ", ""));
  assert.deepEqual(shapes, ["third", "third", "third", ...Array(6).fill("third")], "three rows of three");
});

test("a type and its e-bike are the same shape side by side, and every row takes the same share of the window", async () => {
  there(true, true, true);
  const { screen } = await popup();
  const shape = (label: string) => screen.button(label).parentElement!.className;
  for (const label of ["E-bike", "Cargo", "My bike with transit", "My e-bike with transit"]) assert.equal(shape(label), "ride-tile-at half", label);
  const rows = [...screen.container.querySelectorAll<HTMLElement>(".ride-popup > ul, .ride-popup > section")].map((el) => el.style.getPropertyValue("--rows"));
  assert.deepEqual(rows, ["3", "2"]);
});

test("with no transit its part is gone, heading and all", async () => {
  there(true, false, false);
  const { screen } = await popup();
  assert.deepEqual(tiles(screen), FIRST.slice(0, 8));
  assert.deepEqual(heading(screen), []);
});

test("the type in use shows, chosen, though it is not there or is not a commute type", async () => {
  there(false, false, false);
  assert.deepEqual(tiles((await popup({ preset: "bikeshare-transit" })).screen).at(-1), "Bikeshare plus walk, train or bus*");
  assert.deepEqual(tiles((await popup({ preset: "rebalance" })).screen).at(-1), "Rebalance Ride*");
  there(true, true, true);
  assert.ok(tiles((await popup({ preset: "mountain-goat" })).screen).includes("Mountain Goat*"));
  withOwn();
  const own = tiles((await popup(schoolRun)).screen);
  assert.ok(own.includes("School run*") && own.includes("Calm"), "the rider's own, not the type it is made from");
});

test("tiles keep their place while the popup is open, and what Go starts on and every starred type join the first view", async () => {
  there(true, true, true);
  starred("gravel", "cargo", "run");
  const { screen } = await popup({ goStartsOn: "road-bike" });
  assert.deepEqual(tiles(screen).slice(8, 11), ["Road Bike", "Gravel", "Run"], "every starred type, Cargo once");
  await act(async () => there(false, false, false));
  assert.ok(tiles(screen).includes("Bikeshare"), "open: nothing moves under the finger");
});

test("a tile picks; More rides and Settings are at the foot", async () => {
  const { screen, picked } = await popup();
  await click(screen.button("Calm"));
  await click(screen.button("My bike with transit"));
  await click(screen.button("More rides"));
  await click(screen.button("Settings"));
  assert.deepEqual(picked, ["novice", "bike-transit", "More rides", "Settings"]);
});

test("More rides: favorites, the rider's own, and every other type in its group, each with its star and its sentence", async () => {
  there(true, true, true);
  starred("gravel", "cargo");
  withOwn();
  const { screen, picked } = await popup({ more: true });
  assert.deepEqual(heading(screen), ["Favorites", "Mine", "Fun and training", "Groups and work"]);
  assert.deepEqual(tiles(screen), ["Gravel", "School run", "Road Bike", "Mountain Bike", "Mountain Goat", "Trailmaxxing", "Tandem", "Run", "Group Ride", "Mass Ride", "Rebalance Ride", "Rebalance e-bike"]);
  await click(screen.button("School run"));
  await click(screen.button("Commute"));
  assert.deepEqual(picked, ["own:a1", "Commute"]);
  const run = screen.button("Run");
  assert.equal(document.getElementById(run.getAttribute("aria-describedby")!)?.textContent, "A run on trails and paths, turn by turn.");
  await click(screen.button("Favorite Run"));
  assert.deepEqual(tiles(screen).slice(0, 2), ["Gravel", "Run"], "starred, it is with the favorites");
  assert.equal(screen.button("Create").tagName, "BUTTON");
});

test("with no bikeshare, More rides has no Rebalance Ride", async () => {
  there(false, true, true);
  assert.ok(!tiles((await popup({ more: true })).screen).some((t) => t.startsWith("Rebalance")));
});

test("each e-bike type is its own tile, chosen when it is the one in use, with a picture of its own", async () => {
  there(true, true, true);
  const inUse = (id: EbikeId) => ({ preset: partsOf(id).preset, dials: rideStart(id) });
  for (const [id, said, plain] of [
    ["bikeshare:ebike", "Bikeshare e-bike", "Bikeshare"],
    ["bike-transit:ebike", "My e-bike with transit", "My bike with transit"],
    ["bikeshare-transit:ebike", "Bikeshare e-bike with transit", "Bikeshare with transit"],
  ] as const) {
    const { screen, picked } = await popup(inUse(id));
    assert.deepEqual(tiles(screen).filter((t) => t.endsWith("*")), [`${said}*`]);
    const picture = (name: string) => screen.button(name).querySelector(".ride-art")!.innerHTML;
    assert.notEqual(picture(said), picture(plain), id);
    await click(screen.button(said));
    await click(screen.button(plain));
    assert.deepEqual(picked, [id, partsOf(id).preset]);
    await screen.unmount();
  }
  assert.ok(tiles((await popup(inUse("rebalance:ebike"))).screen).includes("Rebalance e-bike*"));
});

test("a starred e-bike type has its own star, apart from the regular one's", async () => {
  there(true, true, true);
  starred("rebalance:ebike");
  const { screen } = await popup({ more: true });
  assert.equal(screen.button("Favorite Rebalance e-bike").getAttribute("aria-pressed"), "true");
  assert.equal(screen.button("Favorite Rebalance Ride").getAttribute("aria-pressed"), "false");
});

test("Remove takes one of the rider's own away, and Undo puts it back", async () => {
  withOwn();
  const { screen } = await popup({ more: true });
  await click(screen.button("Remove School run"));
  assert.ok(!tiles(screen).includes("School run"));
  assert.match(screen.text(), /Removed School run\./);
  await click(screen.button("Undo"));
  assert.ok(tiles(screen).includes("School run"));
});

test("the search finds a type by its name or its old one, and hides what is not there", async () => {
  there(false, true, true);
  const { screen, picked } = await popup({ more: true, searching: true });
  const box = screen.container.querySelector("input")!;
  assert.equal(document.activeElement, box, "ready to type");
  for (const [words, found] of [["novice", "Calm"], ["nervous", "Calm"], ["cargo bike", "Cargo"], ["default", "Everyday"]]) {
    await typeIn(box, words);
    assert.ok(tiles(screen).some((t) => t.startsWith(found)), words);
  }
  await typeIn(box, "bikeshare");
  assert.ok(!tiles(screen).some((t) => /^(Bikeshare|Rebalance)/.test(t)));
  await typeIn(box, "cargo bike");
  await click(screen.button("Cargo"));
  assert.deepEqual(picked, ["cargo"]);
});

test("every ride type is in the popup, once", () => {
  assert.deepEqual([...COMMUTE_RIDES, ...FUN_RIDES, ...GROUP_RIDES].sort(), RIDES.map((p) => p.id).sort());
});

test("Go's button says the ride type in use, the rider's own name for it, or that its sliders were moved", async () => {
  const opened: HTMLElement[] = [];
  const screen = await render(<RideTypeButton ride="default" mine={null} changed={false} onOpen={(el) => opened.push(el)} />);
  const button = screen.button("Ride type Everyday");
  assert.equal(button.getAttribute("aria-haspopup"), "dialog");
  await click(button);
  assert.deepEqual(opened, [button]);
  await screen.rerender(<RideTypeButton ride="bike-transit" mine={null} changed onOpen={() => {}} />);
  assert.match(screen.text(), /\(changed\)/);
  screen.button("Ride type Own bike plus train or bus, settings changed from this ride type's start");
  await screen.rerender(<RideTypeButton ride="novice" mine="School run" changed onOpen={() => {}} />);
  screen.button("Ride type School run");
});
