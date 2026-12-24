// Go's sheet before a ride, as the rider works it (the owner, 2026-12-24): the start row opens the start box, the
// routes last used and the two ways to a whole route; More holds the rest; one control per feature at any time.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, cloneElement, useState, type ReactNode } from "react";
import { click, nameOf, press, render, shown, type } from "../testSupport/render.ts";
import { GoAddStop, GoSheet, type GoPlaces } from "./Go.tsx";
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
type Over = { places?: GoPlaces; route?: ReactNode; notice?: string | null; startMissing?: boolean; destinationWaiting?: boolean; onStartPick?: () => void; onUndo?: () => void; onRedo?: () => void; onLeave?: () => void; onStartHere?: () => void };
const sheet = (over: Over = {}) => (
  <GoSheet
    size="half" onSize={noop} pointCount={over.route ? 2 : 0} geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined}
    onPick={noop} places={over.places ?? places()} rides={null} notice={over.notice ?? null} route={over.route ?? null}
    startLine={over.startMissing ? "Location off." : "Start: your current location"} startMissing={over.startMissing ?? false}
    onStartPick={over.onStartPick ?? noop} startRoutes={() => <p>The routes</p>} destinationWaiting={over.destinationWaiting}
    onUndo={over.onUndo} onRedo={over.onRedo} onLeave={over.onLeave ?? noop} onStartHere={over.onStartHere}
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

test("the start row is one button, described as Change start, that opens the box, the two tiles, then the routes", async () => {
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
  for (const [a, b] of [[input, load], [load, featured], [featured, routes]]) assert.ok(a.compareDocumentPosition(b) & 4, "in that order");
  await click(load);
  assert.equal(loads, 1);
  await click(row);
  assert.equal(row.getAttribute("aria-expanded"), "false");
  assert.doesNotMatch([...box.childNodes].map((n) => n.textContent).join(""), /The routes/, "the routes are read only while open");
});

test("signed in, Load route is beside the start, once: the opened row has Featured routes and the list", async () => {
  let loads = 0;
  const signedIn = places({ signedIn: true, favorites: [], onSavedRoutes: () => loads++ });
  const screen = await render(sheet({ places: signedIn }));
  await click(screen.button("Load route"));
  assert.equal(loads, 1);
  await click(screen.button(START));
  assert.equal(screen.all("button", "Load route").length, 1);
  assert.ok(screen.get("link", "Featured routes"));
  assert.match(screen.text(), /The routes/);
  // With the location off the row is words, and open: the pair is in it.
  await screen.rerender(sheet({ places: signedIn, startMissing: true }));
  assert.equal(screen.all("button", "Load route").length, 1);
});

test("a press under an open box leaves the box its focus until it lands, then takes it", async () => {
  let loads = 0;
  const screen = await render(sheet({ places: places({ onSavedRoutes: () => loads++ }) }));
  await click(screen.button(START));
  const box = screen.get("combobox", "Start from") as HTMLInputElement;
  box.focus();
  const load = screen.button("Load route");
  assert.equal(load.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true })), false, "the browser moves no focus");
  await click(load);
  assert.equal(loads, 1);
  assert.equal(document.activeElement, load);
});

test("the routes' room is kept while they are read, and is as many as were last there", async () => {
  let read: (rows: number | null) => void = noop;
  const page = sheet({ places: places({ signedIn: true, favorites: [] }) });
  const screen = await render(cloneElement(page, { startRoutes: (onRead: (rows: number | null) => void) => ((read = onRead), <p>The routes</p>) }));
  const room = () => document.querySelector<HTMLElement>(".go-start-routes")!.style.getPropertyValue("--rows");
  await click(screen.button(START));
  assert.equal(room(), "3");
  read(1);
  assert.equal(room(), "3", "the same until it shuts");
  await click(screen.button(START));
  await click(screen.button(START));
  assert.equal(room(), "1");
  for (const none of [null, 0]) {
    await act(async () => read(none));
    assert.equal(room(), "0", "no gap where nothing comes");
    await click(screen.button(START));
    await click(screen.button(START));
    assert.equal(room(), none === null ? "1" : "0");
  }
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
  assert.doesNotMatch(off.text(), /The routes/, "no list pushes Where to? off the screen");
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

test("with a route on screen: the route and the X, no Where to?, no start row, no places", async () => {
  let left = 0;
  const screen = await render(sheet({ route: <p>The route</p>, onLeave: () => left++ }));
  assert.equal(screen.all("button", START).length, 0);
  assert.equal(screen.all("combobox").length, 0);
  assert.deepEqual([...document.querySelectorAll("button")].filter(shown).map(nameOf).slice(1), ["New destination"], "after the handle");
  await click(screen.button("New destination"));
  assert.equal(left, 1);
  await screen.rerender(sheet());
  assert.equal(screen.all("button", "New destination").length, 0);
  assert.ok(screen.get("combobox", "Where to?"));
});

test("Undo and Redo show only while they have something to do; just after an X, Undo alone", async () => {
  const did: string[] = [];
  const [onUndo, onRedo] = [() => void did.push("undo"), () => void did.push("redo")];
  const screen = await render(sheet({ route: <p>The route</p> }));
  assert.equal(screen.all("button", /^(Undo|Redo)$/).length, 0);
  await screen.rerender(sheet({ route: <p>The route</p>, onUndo, onRedo }));
  await click(screen.button("Undo"));
  await click(screen.button("Redo"));
  assert.deepEqual(did, ["undo", "redo"]);
  await screen.rerender(sheet({ onUndo }));
  assert.ok(screen.button("Undo"));
  assert.equal(screen.all("button", /^(Redo|New destination)$/).length, 0);
});

test("a start typed in goes back to the location from the start box", async () => {
  let here = 0;
  const screen = await render(sheet({ onStartHere: () => here++ }));
  await click(screen.button(START));
  const box = screen.get("combobox", "Start from");
  await click(box);
  await press(box, "ArrowDown");
  await click(screen.get("option", /^Your location/));
  assert.equal(here, 1);
  assert.equal(screen.button(START).getAttribute("aria-expanded"), "false");
});

test("a start row left open is shut once a route has come and gone", async () => {
  const screen = await render(sheet());
  await click(screen.button(START));
  await screen.rerender(sheet({ route: <p>The route</p> }));
  await screen.rerender(sheet());
  assert.equal(screen.button(START).getAttribute("aria-expanded"), "false");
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

test("+ Stop, named Add a stop, opens its box with the focus in it; a pick or Escape puts it away with the focus back", async () => {
  const picked: string[] = [];
  const screen = await render(<GoAddStop geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined} onPick={(place) => picked.push(place.name)} full={false} orderShown={false} ordering={false} onBestOrder={noop} />);
  const add = screen.button("Add a stop");
  assert.equal(add.textContent, "Stop");
  assert.equal(screen.all("combobox").length, 0);
  await click(add);
  assert.equal(document.activeElement, screen.get("combobox"));
  await press(screen.get("combobox"), "Escape");
  if (screen.all("combobox").length) await press(screen.get("combobox"), "Escape");
  assert.equal(document.activeElement, add);
  await click(add);
  await pickDupont(screen.get("combobox"));
  assert.deepEqual(picked, ["Dupont Circle"]);
  assert.equal(document.activeElement, add);
  assert.equal(screen.all("combobox").length, 0);
});
