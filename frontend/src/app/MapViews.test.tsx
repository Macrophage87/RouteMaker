// Layers' "Show on the map" as a rider sees it, over a stand-in for App's layers: the buttons, the fold, and Plan's
// Save layer settings and Edit saved layers with where the focus goes.
import assert from "node:assert/strict";
import { before, beforeEach, test } from "node:test";
import { act, useState } from "react";
import { LAYER_KEYS, builtInLayers, maps, rideLayers, type Layers } from "../lib/mapViews.ts";
import { usesBikeshare, type PresetId } from "../lib/presets.ts";
import { click, render, shown, type as typeIn, type Screen } from "../testSupport/render.ts";
import { ChooseLayers, PlanMaps, ViewButtons } from "./MapViews.tsx";
import { useMapViews, type MapViews } from "./useMapViews.ts";

const standard = builtInLayers("standard", "default");
let layers: Layers;
let views: MapViews;
let change: (next: Partial<Layers>) => void;
/** The ride type changed by a link or Undo; `pickRide`: by the rider. */
let ride: (preset: PresetId) => void;
let pickRide: (preset: PresetId) => void;
let remembered: Array<Partial<Layers>>;

function Page({ edit, start = standard, first = "default" }: { edit: boolean; start?: Layers; first?: PresetId }) {
  const [now, setNow] = useState(start);
  const [preset, setPreset] = useState<PresetId>(first);
  layers = now;
  change = (next) => setNow((was) => ({ ...was, ...next }));
  ride = setPreset;
  views = useMapViews({ chosen: "standard", mine: null }, now, preset, usesBikeshare(preset), (next, remember) => {
    if (remember) remembered.push(next);
    change(next);
  });
  pickRide = (to) => {
    views.ridePicked(to);
    setPreset(to);
  };
  return <ViewButtons views={views} edit={edit} open />;
}

// Plan's part is loaded on first use, and on a busy computer its code can take longer than frame() waits.
before(() => PlanMaps.load());
beforeEach(() => {
  remembered = [];
  maps.set([]);
  rideLayers.set({});
});

const frame = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 40)));
const names = (screen: Screen) => [...screen.container.querySelectorAll(".map-view")].map((b) => b.textContent);
const chosen = (screen: Screen) => screen.container.querySelector('[aria-pressed="true"]')?.textContent;
const on = () => LAYER_KEYS.filter((key) => layers[key]);

test("a tap sets every layer, stays on the button and says so; a switch then makes it My layers", async () => {
  const screen = await render(<Page edit={false} />);
  assert.deepEqual(names(screen), ["Ride type Everyday", "Simple", "Trails", "Training", "Sightseeing"]);
  assert.equal(chosen(screen), "Ride type Everyday");
  const training = screen.button("Training");
  training.focus();
  await click(training);
  assert.deepEqual(on(), ["stress", "water", "climbs", "intervals"]);
  assert.equal(chosen(screen), "Training");
  assert.equal(document.activeElement, training);
  assert.equal(screen.container.querySelector("[role=status]")!.textContent, "Training is on.");
  assert.deepEqual(remembered, [], "a view is not the rider's own switches");
  await act(async () => change({ survey: true }));
  assert.equal(chosen(screen), "My layers");
  assert.equal(remembered.length, 1);
  await click(screen.button("Ride type Everyday"));
  await click(screen.button("My layers"));
  assert.deepEqual(on(), ["stress", "water", "climbs", "intervals", "survey"]);
  // Go picks maps; it does not save or edit them.
  assert.equal(screen.container.querySelector(".map-view-actions"), null);
});

test("a ride type a link or Undo sets brings its layers while the ride type's button is chosen alone, and takes them away again", async () => {
  const screen = await render(<Page edit={false} />);
  await act(async () => ride("gravel"));
  assert.deepEqual(on(), ["stress", "water", "metro", "marc", "mtb", "topo"]);
  assert.equal(chosen(screen), "Ride type Gravel");
  await act(async () => ride("mountain-goat"));
  assert.deepEqual(on(), ["stress", "water", "metro", "marc", "climbs", "topo"]);
  await click(screen.button("Simple"));
  await act(async () => ride("gravel"));
  assert.deepEqual(on(), ["stress"]);
  await act(async () => change({ water: true, topo: true }));
  assert.equal(chosen(screen), "My layers");
  await act(async () => ride("default"));
  assert.deepEqual(on(), ["stress", "water", "topo"]);
  assert.equal(chosen(screen), "My layers");
});

test("a ride type the rider picks takes its layers on over My layers, which stays one tap away; Simple stays", async () => {
  const screen = await render(<Page edit={false} />);
  await act(async () => change({ campsites: true }));
  await act(async () => pickRide("gravel"));
  assert.deepEqual([chosen(screen), on()], ["Ride type Gravel", ["stress", "water", "metro", "marc", "mtb", "topo"]]);
  await click(screen.button("My layers"));
  assert.deepEqual(on(), ["stress", "water", "metro", "marc", "campsites"]);
  // The same ride type again (a slider, an own type on it) changes nothing, nor is it a pick of the next one.
  await act(async () => pickRide("gravel"));
  await act(async () => ride("walk"));
  assert.equal(chosen(screen), "My layers");
  await click(screen.button("Simple"));
  await act(async () => pickRide("mountain-bike"));
  assert.deepEqual([chosen(screen), on()], ["Simple", ["stress"]]);
});

test("Plan: layers used for a ride type are its default, said and focused; picking it again brings them over any view; Reset brings ours back", async () => {
  const screen = await render(<Page edit first="gravel" start={builtInLayers("standard", "gravel")} />);
  await frame();
  assert.equal(screen.all("button", "Save layer settings").length, 0, "already the default");
  await click(screen.button("Simple"));
  await click(screen.button("Save layer settings"));
  await frame();
  assert.equal(document.activeElement, screen.button("Use for Gravel"));
  assert.equal(screen.all("textbox", "Or save under a name").length, 0, "a name is for My layers alone");
  await click(screen.button("Cancel"));
  await act(async () => change({ campsites: true }));
  await click(screen.button("Save layer settings"));
  await frame();
  assert.ok(screen.get("textbox", "Or save under a name"));
  await click(screen.button("Use for Gravel"));
  await frame();
  assert.equal(chosen(screen), "Ride type Gravel");
  assert.equal(document.activeElement, screen.button("Ride type Gravel"));
  assert.match(screen.text(), /Saved for Gravel\./);
  assert.deepEqual(on(), ["stress", "campsites"]);
  assert.equal(screen.all("button", "Save layer settings").length, 0);
  // Another ride type has its own; Training stays chosen on it, but not on a ride type with a saved default.
  await act(async () => pickRide("tandem"));
  assert.deepEqual(on(), ["stress", "water", "metro", "marc"]);
  await click(screen.button("Training"));
  await act(async () => pickRide("gravel"));
  assert.deepEqual([chosen(screen), on()], ["Ride type Gravel", ["stress", "campsites"]]);
  await click(screen.button("Reset Gravel"));
  await frame();
  assert.deepEqual([chosen(screen), on()], ["Ride type Gravel", ["stress", "water", "metro", "marc", "mtb", "topo"]]);
  assert.match(screen.text(), /Gravel is reset\./);
  assert.equal(screen.all("button", "Reset Gravel").length, 0);
  assert.equal(document.activeElement, screen.button("Ride type Gravel"));
  assert.deepEqual(rideLayers.now(), {});
});

test("a ride type's name with emoji is read in words, on its button and in the form", async () => {
  const screen = await render(<Page edit first="bikeshare-transit" />);
  await frame();
  assert.equal(chosen(screen), "Ride type Bikeshare + 🚶🚆🚌Bikeshare plus walk, train or bus");
  await click(screen.button("Simple"));
  await click(screen.button("Save layer settings"));
  await click(screen.button("Use for Bikeshare plus walk, train or bus"));
  assert.ok(screen.button("Reset Bikeshare plus walk, train or bus"));
});

test("signing in: a view keeps its layers; My layers takes the account's", async () => {
  const screen = await render(<Page edit={false} />);
  await act(async () => {
    change({ topo: true });
    views.signedIn({ water: false, climbs: true, topo: true });
  });
  assert.deepEqual([chosen(screen), on()], ["Ride type Everyday", ["stress", "water", "metro", "marc"]]);
  await act(async () => change({ campsites: true }));
  remembered = [];
  await act(async () => views.signedIn({ water: false, climbs: true, topo: true }));
  assert.deepEqual([chosen(screen), on()], ["My layers", ["stress", "metro", "marc", "campsites", "climbs", "topo"]]);
  assert.deepEqual(remembered, [], "nothing to save back");
});

test("Plan: My layers is saved under a name, which is then chosen and focused; a view's name is refused; the same name replaces", async () => {
  const screen = await render(<Page edit />);
  await frame();
  assert.equal(screen.container.querySelector(".map-view-actions"), null, "nothing to save or edit");
  await act(async () => change({ campsites: true }));
  await click(screen.button("Save layer settings"));
  await frame();
  const box = () => screen.get("textbox", "Or save under a name") as HTMLInputElement;
  assert.equal(document.activeElement?.textContent, "Use for Everyday");
  await typeIn(box(), "Trails");
  await click(screen.button("Save"));
  assert.match(screen.text(), /That name is taken\./);
  await typeIn(box(), "Camping");
  await click(screen.button("Save"));
  await frame();
  assert.deepEqual(names(screen).slice(-2), ["Camping", "My layers"]);
  assert.equal(chosen(screen), "Camping");
  assert.equal(document.activeElement?.textContent, "Camping");
  await act(async () => change({ places: true }));
  assert.equal(chosen(screen), "My layers");
  await click(screen.button("Save layer settings"));
  await frame();
  await typeIn(box(), "camping");
  await click(screen.button("Replace Camping"));
  assert.equal(maps.now().length, 1);
  assert.equal(maps.now()[0].layers.places, true);
  // Cancel goes back to its button.
  await act(async () => change({ places: false }));
  await click(screen.button("Save layer settings"));
  await frame();
  await click(screen.button("Cancel"));
  await frame();
  assert.equal(document.activeElement, screen.button("Save layer settings"));
});

test("Plan: a saved set is renamed; deleted, the next one's Delete has the focus, its layers stay as My layers, and Undo brings it back", async () => {
  maps.set(["One", "Two", "Three"].map((name, i) => ({ id: `m${i}`, name, layers: { ...standard, places: i > 0, topo: i > 1 } })));
  const screen = await render(<Page edit />);
  await frame();
  await click(screen.button("Three"));
  await click(screen.button("Edit saved layers"));
  await frame();
  await click(screen.button("Rename Two"));
  await frame();
  await typeIn(screen.get("textbox", "Name") as HTMLInputElement, "three");
  await click(screen.button("Save"));
  assert.match(screen.text(), /That name is taken\./);
  await typeIn(screen.get("textbox", "Name") as HTMLInputElement, "Sunday");
  await click(screen.button("Save"));
  await frame();
  assert.equal(document.activeElement, screen.button("Rename Sunday"));
  await click(screen.button("Delete Sunday"));
  await frame();
  assert.equal(document.activeElement, screen.button("Delete Three"));
  await click(screen.button("Undo"));
  await frame();
  assert.deepEqual(maps.now().map((map) => map.name), ["One", "Sunday", "Three"]);
  assert.equal(document.activeElement, screen.button("Delete Sunday"));
  await click(screen.button("Delete Three"));
  await frame();
  assert.equal(chosen(screen), "My layers");
  assert.deepEqual(on(), ["stress", "water", "metro", "marc", "places", "topo"]);
  assert.equal(document.activeElement, screen.button("Delete Sunday"), "the last one gone: the one before");
  await click(screen.button("Delete Sunday"));
  await click(screen.button("Delete One"));
  await frame();
  assert.equal(document.activeElement, screen.container.querySelector("[role=group]"));
  assert.match(screen.text(), /Deleted One\./);
});

test("the chosen saved set deleted: My layers is back as it was, nothing kept as the rider's switches, and Undo chooses the map again", async () => {
  maps.set([{ id: "m1", name: "Camping", layers: { ...standard, water: false, topo: true } }]);
  const screen = await render(<Page edit />);
  await frame();
  await act(async () => change({ survey: true }));
  await click(screen.button("Camping"));
  remembered = [];
  await click(screen.button("Edit saved layers"));
  await frame();
  await click(screen.button("Delete Camping"));
  await frame();
  assert.equal(chosen(screen), "My layers");
  assert.deepEqual(on(), ["stress", "water", "metro", "marc", "survey"]);
  await click(screen.button("Undo"));
  await frame();
  assert.equal(chosen(screen), "Camping");
  assert.deepEqual(on(), ["stress", "metro", "marc", "topo"]);
  // Deleted on another device: the same, and nothing to save to the account.
  await act(async () => maps.set([]));
  assert.equal(chosen(screen), "My layers");
  assert.deepEqual(on(), ["stress", "water", "metro", "marc", "survey"]);
  assert.deepEqual(remembered, []);
});

test("at ten maps a new name asks for one to be deleted; the same name still replaces", async () => {
  maps.set(Array.from({ length: 10 }, (_, i) => ({ id: `m${i}`, name: `Map ${i}`, layers: { ...standard, stress: false, places: true } })));
  const screen = await render(<Page edit />);
  await frame();
  await act(async () => change({ campsites: true }));
  await click(screen.button("Save layer settings"));
  await frame();
  await typeIn(screen.get("textbox", "Or save under a name") as HTMLInputElement, "One more");
  await click(screen.button("Save"));
  assert.match(screen.text(), /Save up to 10\. Delete one first\./);
  assert.equal(maps.now().length, 10);
  assert.ok(await (async () => (await typeIn(screen.get("textbox", "Or save under a name") as HTMLInputElement, "map 3"), screen.button("Replace Map 3")))());
});

test("Choose layers is one closed row with how many are on; the Mass Ride map has the sections alone", async () => {
  const screen = await render(<ChooseLayers fold on={3}><p>Every switch</p></ChooseLayers>);
  const row = screen.button("Choose layers 3 on");
  assert.equal(row.getAttribute("aria-expanded"), "false");
  const inside = screen.container.querySelector("p")!;
  assert.equal(shown(inside), false);
  await click(row);
  assert.equal(row.getAttribute("aria-expanded"), "true");
  assert.equal(shown(inside), true);
  await screen.rerender(<ChooseLayers fold={false} on={3}><p>Every switch</p></ChooseLayers>);
  assert.equal(screen.container.querySelector("button"), null);
  assert.equal(shown(inside), true, "the same sections, still open where they were");
});

test("what was said of one ride type is not said again after another", async () => {
  const screen = await render(<Page edit first="gravel" />);
  await frame();
  await act(async () => change({ campsites: true }));
  await click(screen.button("Save layer settings"));
  await frame();
  await click(screen.button("Use for Gravel"));
  await frame();
  assert.match(screen.text(), /Saved for Gravel\./);
  await act(async () => pickRide("tandem"));
  await act(async () => pickRide("gravel"));
  assert.doesNotMatch(screen.text(), /Saved for Gravel\./);
  await click(screen.button("Ride type Gravel"));
  assert.match(screen.text(), /Gravel is on\./);
  await act(async () => pickRide("tandem"));
  assert.doesNotMatch(screen.text(), /is on\./);
});
