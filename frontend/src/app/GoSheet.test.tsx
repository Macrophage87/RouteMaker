// Go's sheet before a ride, as the rider works it (the owner, 2026-12-24): the start row opens the start box, the
// routes last used and the two ways to a whole route; More holds the rest; one control per feature at any time.
import { test } from "node:test";
import assert from "node:assert/strict";
import { useState, type ReactNode } from "react";
import { click, nameOf, press, render, shown, type } from "../testSupport/render.ts";
import { GoSheet, type GoPlaces } from "./Go.tsx";
import { GeoGate } from "../lib/geocode.ts";
import { HOME_NOT_SET } from "../lib/myGo.ts";

const noop = () => {};
const DUPONT = { name: "Dupont Circle", label: "Dupont Circle, Washington", kind: "place", lon: -77.0434, lat: 38.9096 };
const HOME = { point: [-77.0434, 38.9096] as [number, number], label: "Dupont Circle" };

function places(over: Partial<GoPlaces> = {}): GoPlaces {
  return {
    homeReady: false, home: null, onHomePlace: noop, onClearHome: noop, homePicking: false, onPickHome: noop, signedIn: false, onHome: noop,
    favorites: null, onFavoritesOpen: noop, onFavorite: noop, onAddFavorite: noop, onRemoveFavorite: noop, onMoveFavorite: () => false,
    onFood: noop, onWater: noop, onRestroom: noop, onMetro: noop, onRepair: noop, onSights: noop, onSavedRoutes: noop, onRoam: noop,
    ...over,
  };
}
type Over = { places?: GoPlaces; route?: ReactNode; notice?: string | null; startMissing?: boolean; destinationWaiting?: boolean; onStartPick?: () => void };
const sheet = (over: Over = {}) => (
  <GoSheet
    size="half" onSize={noop} pointCount={over.route ? 2 : 0} geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined}
    onPick={noop} places={over.places ?? places()} rides={null} notice={over.notice ?? null} route={over.route ?? null}
    startLine={over.startMissing ? "Location off." : "Start: your current location"} startMissing={over.startMissing ?? false}
    onStartPick={over.onStartPick ?? noop} startRoutes={<p>The routes</p>} destinationWaiting={over.destinationWaiting}
  />
);
const START = "Start: your current location";
const tiles = (group: string) => {
  const box = document.querySelector(`[role="group"][aria-label="${group}"]`)!;
  return shown(box) ? [...box.querySelectorAll("button, a")].map(nameOf) : [];
};
const pickDupont = async (input: Element) => {
  const real = globalThis.fetch;
  globalThis.fetch = (async () => new Response(JSON.stringify({ results: [DUPONT], attribution: [] }), { headers: { "Content-Type": "application/json" } })) as typeof fetch;
  try {
    await type(input, "dupont");
    for (let i = 0; i < 100 && !input.closest(".place-search")?.querySelector('[role="option"]'); i++) await new Promise((r) => setTimeout(r, 20));
    await press(input, "ArrowDown");
    await press(input, "Enter");
  } finally {
    globalThis.fetch = real;
  }
};

test("the start row is one button, described as Change start, that opens the box, the routes, then the two tiles", async () => {
  let loads = 0;
  const screen = await render(sheet({ places: places({ onSavedRoutes: () => loads++ }) }));
  const row = screen.button(START);
  assert.equal(document.getElementById(row.getAttribute("aria-describedby")!)?.textContent, "Change start");
  assert.equal(row.getAttribute("aria-expanded"), "false");
  assert.equal(screen.all("combobox", "Start from").length, 0);
  assert.equal(screen.all("button", "Load route").length, 0);
  row.focus();
  await click(row);
  assert.equal(row.getAttribute("aria-expanded"), "true");
  assert.equal(document.activeElement, row, "the focus stays: the keyboard would cover the routes");
  const box = document.getElementById(row.getAttribute("aria-controls")!)!;
  const [input, routes, load, featured] = [screen.get("combobox", "Start from"), [...box.querySelectorAll("p")].find((p) => p.textContent === "The routes")!, screen.button("Load route"), screen.get("link", "Featured routes")];
  for (const [a, b] of [[input, routes], [routes, load], [load, featured]]) assert.ok(a.compareDocumentPosition(b) & 4, "in that order");
  await click(load);
  assert.equal(loads, 1);
  await click(row);
  assert.equal(row.getAttribute("aria-expanded"), "false");
  assert.doesNotMatch([...box.childNodes].map((n) => n.textContent).join(""), /The routes/, "the routes are read only while open");
});

test("Escape closes the start row with the focus back on it; words typed are cleared first", async () => {
  const screen = await render(sheet());
  await click(screen.button(START));
  const input = screen.get("combobox", "Start from") as HTMLInputElement;
  input.focus();
  await type(input, "du");
  for (let i = 0; i < 5 && input.value; i++) await press(input, "Escape");
  assert.equal(input.value, "");
  assert.equal(screen.button(START).getAttribute("aria-expanded"), "true");
  await press(input, "Escape");
  assert.equal(screen.button(START).getAttribute("aria-expanded"), "false");
  assert.equal(document.activeElement, screen.button(START));
});

test("a start picked closes the row with the focus on it, with the location off too", async () => {
  function Page() {
    const [missing, setMissing] = useState(true);
    return sheet({ startMissing: missing, onStartPick: () => setMissing(false) });
  }
  const off = await render(<Page />);
  assert.equal(off.all("button", /^Location off/).length, 0, "nothing to open: the box is");
  assert.ok(off.button("Load route"));
  assert.match(off.text(), /The routes/);
  await pickDupont(off.get("combobox", "Start from"));
  assert.equal(document.activeElement, off.button(START));
  assert.equal(off.all("combobox", "Start from").length, 0);
});

test("location off: a destination waiting puts its notice at the box and the focus in it; nothing waiting leaves it", async () => {
  const none = await render(sheet({ startMissing: true }));
  assert.equal(document.activeElement, document.body);
  await none.unmount();
  const screen = await render(sheet({ startMissing: true, notice: "To Union Station. Type a start.", destinationWaiting: true }));
  assert.equal(document.activeElement, screen.get("combobox", "Start from"));
  assert.equal(screen.text().split("To Union Station.").length - 1, 1, "said once");
});

test("More holds the rarer places, not a way to a route, on the first screen; Escape closes it", async () => {
  const pressed: string[] = [];
  const screen = await render(sheet({ places: places({ onMetro: () => pressed.push("Metro"), onRepair: () => pressed.push("Repair"), onSights: () => pressed.push("Places to see") }) }));
  assert.deepEqual(tiles("Places"), ["Home", "Eat", "Water", "Restroom", "More"]);
  assert.deepEqual(tiles("More places"), []);
  const more = screen.button("More");
  await click(more);
  assert.equal(more.getAttribute("aria-expanded"), "true");
  assert.deepEqual(tiles("More places"), ["Roam", "Metro", "Repair", "Places to see"]);
  for (const name of ["Metro", "Repair", "Places to see"]) await click(screen.button(name));
  assert.deepEqual(pressed, ["Metro", "Repair", "Places to see"]);
  screen.button("Repair").focus();
  await press(screen.button("Repair"), "Escape");
  assert.equal(more.getAttribute("aria-expanded"), "false");
  assert.deepEqual(tiles("More places"), []);
  assert.equal(document.activeElement, more);
});

test("with a route on screen the start row is gone, and Load route and Featured routes are in More", async () => {
  const screen = await render(sheet({ route: <p>The route</p>, places: places({ onRoam: null }) }));
  assert.equal(screen.all("button", START).length, 0);
  await click(screen.button("New destination"));
  await click(screen.button("More"));
  assert.deepEqual(tiles("More places"), ["Metro", "Repair", "Places to see", "Load route", "Featured routes"]);
  // Cleared: back on the start row, shut.
  await screen.rerender(sheet());
  assert.equal(screen.button(START).getAttribute("aria-expanded"), "false");
  assert.deepEqual(tiles("More places"), ["Roam", "Metro", "Repair", "Places to see"]);
});

test("a start row left open is shut once a route has come and gone", async () => {
  const screen = await render(sheet());
  await click(screen.button(START));
  await screen.rerender(sheet({ route: <p>The route</p> }));
  await screen.rerender(sheet());
  assert.equal(screen.button(START).getAttribute("aria-expanded"), "false");
});

test("New destination brings Where to? to the top of the sheet, and again when the keyboard shortens the page", async () => {
  const asked: unknown[] = [];
  const real = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = function (how) {
    if (this.closest(".go-new-body")) asked.push((how as ScrollIntoViewOptions).block);
  };
  try {
    const screen = await render(sheet({ route: <p>The route</p> }));
    await click(screen.button("New destination"));
    assert.deepEqual([...new Set(asked)], ["start"]);
    const opened = asked.length;
    window.dispatchEvent(new Event("resize"));
    assert.equal(asked.length, opened + 1);
    (document.activeElement as HTMLElement).blur();
    window.dispatchEvent(new Event("resize"));
    assert.equal(asked.length, opened + 1, "only while the rider is in it");
  } finally {
    HTMLElement.prototype.scrollIntoView = real;
  }
});

test("signed out: Home opens its sheet while there is none, with one line that says so; with a Home, More changes it", async () => {
  let rode = 0;
  const none = await render(sheet());
  const chip = none.button("Home");
  assert.equal(chip.getAttribute("aria-expanded"), "false");
  assert.equal(document.getElementById(chip.getAttribute("aria-describedby")!)?.textContent, HOME_NOT_SET);
  await click(chip);
  assert.equal(chip.getAttribute("aria-expanded"), "true");
  assert.equal(chip.getAttribute("aria-describedby"), null, "said only while shut");
  assert.ok(none.button("Pick on the map"));
  // Set from its sheet: the sheet closes and the focus is on Home, which now rides there.
  await none.rerender(sheet({ places: places({ homeReady: true, home: HOME, onHome: () => rode++ }) }));
  assert.equal(none.all("button", "Pick on the map").length, 0);
  assert.equal(document.activeElement, none.button("Home"));
  assert.equal(none.button("Home").getAttribute("aria-expanded"), null);
  await click(none.button("Home"));
  assert.equal(rode, 1);
  await click(none.button("More"));
  assert.deepEqual(tiles("More places"), ["Roam", "Metro", "Repair", "Places to see", "Change Home"]);
  await none.unmount();
  const signedIn = await render(sheet({ places: places({ homeReady: true, home: HOME, signedIn: true, favorites: [] }) }));
  assert.deepEqual(tiles("Places"), ["Favorites", "Eat", "Water", "Restroom", "More"]);
  await click(signedIn.button("More"));
  assert.deepEqual(tiles("More places"), ["Roam", "Metro", "Repair", "Places to see"], "Favorites' Edit changes Home");
});
