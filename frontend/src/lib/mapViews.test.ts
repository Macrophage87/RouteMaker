// The map views' rules: what each view sets, which view the layers are, and what a page opens with.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  BUILT_IN, LAYER_KEYS, MAPS_MAX, afterChange, builtInLayers, keepView, mapNamed, parseMaps, readView, sameLayers, savedView, viewAtLoad, viewLayers, viewNameTaken, withMap,
  type Layers, type MyMap, type ViewState,
} from "./mapViews.ts";

const on = (layers: Partial<Layers>) => LAYER_KEYS.filter((key) => layers[key]);
const standard = builtInLayers("standard", "default");
const STANDARD: ViewState = { chosen: "standard", mine: null };
const saved: MyMap[] = [{ id: "a1", name: "Camping", layers: { ...standard, campsites: true, hologram: true } }];

test("each view's layers, everything else off", () => {
  assert.deepEqual(on(builtInLayers("standard", "default")), ["stress", "water", "metro", "marc"]);
  assert.deepEqual(on(builtInLayers("simple", "gravel")), ["stress"]);
  assert.deepEqual(on(builtInLayers("trails", "default")), ["stress", "water", "mtb", "topo"]);
  assert.deepEqual(on(builtInLayers("training", "default")), ["stress", "water", "climbs", "intervals"]);
  assert.deepEqual(on(builtInLayers("sightseeing", "default")), ["stress", "water", "metro", "marc", "places"]);
  for (const id of BUILT_IN) assert.deepEqual(Object.keys(builtInLayers(id, "default")), [...LAYER_KEYS], id);
});

test("Standard has the ride type's own layers", () => {
  assert.deepEqual(on(builtInLayers("standard", "gravel")), ["stress", "water", "metro", "marc", "mtb", "topo"]);
  assert.deepEqual(on(builtInLayers("standard", "mountain-goat")), ["stress", "water", "metro", "marc", "climbs", "topo"]);
});

test("a switch changed: the view it now is, else My map, which records it", () => {
  const camping = { ...standard, campsites: true };
  const changed = afterChange(camping, STANDARD, [], "default", false);
  assert.equal(changed.chosen, "mine");
  assert.deepEqual(on(changed.mine as Layers), ["stress", "water", "metro", "marc", "campsites"]);
  // Back by hand to Standard: Standard, and My map keeps what it had.
  assert.deepEqual(afterChange(standard, changed, [], "default", false), { chosen: "standard", mine: changed.mine });
  assert.equal(afterChange({ ...standard, places: true }, changed, [], "default", false).chosen, "sightseeing");
  assert.equal(afterChange(camping, STANDARD, saved, "default", false).chosen, savedView("a1"));
});

test("a layer this page does not know is ignored in matching, left alone on the map, and kept in My map and a saved map", () => {
  assert.equal("hologram" in viewLayers(savedView("a1"), null, saved, "default")!, false);
  assert.equal(parseMaps(JSON.parse(JSON.stringify(saved)))[0].layers.hologram, true);
  const mine = afterChange({ ...standard, survey: true }, { chosen: "mine", mine: { hologram: true } }, [], "default", false).mine!;
  assert.equal(mine.hologram, true);
  // A saved map from before a layer came says nothing of it.
  const old: MyMap[] = [{ id: "b2", name: "Old", layers: { stress: true, water: false } }];
  assert.ok(sameLayers({ ...builtInLayers("simple", "default"), survey: true }, viewLayers(savedView("b2"), null, old, "default")!));
});

test("bikeshare docks: a layer like the others, but not compared on a bikeshare ride", () => {
  const docks = { ...standard, docks: true };
  assert.equal(afterChange(docks, STANDARD, [], "default", false).chosen, "mine");
  assert.equal(afterChange(docks, STANDARD, [], "bikeshare", true).chosen, "standard");
  assert.equal(viewLayers("simple", null, [], "default")!.docks, false);
});

test("the first load since the views came changes no layer: Standard where they are Standard's, else My map", () => {
  assert.equal(viewAtLoad(null, [], standard, "default", false).chosen, "standard");
  const topo = { ...standard, topo: true };
  assert.deepEqual(viewAtLoad(null, [], topo, "default", false), { chosen: "mine", mine: topo, layers: topo });
  // Topo lines turned off by hand on Gravel stay off.
  assert.deepEqual(viewAtLoad(null, [], standard, "gravel", false), { chosen: "mine", mine: standard, layers: standard });
  // A new rider's link with Gravel: its own layers, as if chosen.
  assert.deepEqual(on(viewAtLoad(null, [], standard, "gravel", true).layers), ["stress", "water", "metro", "marc", "mtb", "topo"]);
});

test("docks a rider keeps on outside bikeshare survive a first load on a bikeshare link", () => {
  const docks = { ...standard, docks: true };
  assert.deepEqual(viewAtLoad(null, [], docks, "bikeshare", true), { chosen: "mine", mine: docks, layers: docks });
});

test("later loads open on the view kept, a saved map gone as My map or Standard", () => {
  assert.deepEqual(on(viewAtLoad({ chosen: "simple", mine: null }, [], standard, "default", false).layers), ["stress"]);
  const mine = { ...standard, water: false };
  assert.deepEqual(viewAtLoad({ chosen: "mine", mine }, [], standard, "gravel", false).layers, mine);
  assert.equal(viewAtLoad({ chosen: savedView("zz"), mine }, saved, standard, "default", false).chosen, "mine");
  assert.equal(viewAtLoad({ chosen: savedView("zz"), mine: null }, saved, standard, "default", false).chosen, "standard");
});

test("the view is kept on the device; anything else there is read as none", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
  assert.equal(readView(store), null);
  keepView({ chosen: "mine", mine: standard }, store);
  assert.deepEqual(readView(store), { chosen: "mine", mine: standard });
  for (const bad of ["{", "[]", '{"chosen":"party"}']) {
    kept.set("routemaker.mapView", bad);
    assert.equal(readView(store), null, bad);
  }
});

test("saved maps: a name replaced in its place, view names refused, and only what makes sense read back", () => {
  const list = withMap(saved, "  sunday   training ", standard, "c3");
  assert.deepEqual(list.map((map) => map.name), ["Camping", "sunday training"]);
  const again = withMap(list, "CAMPING", builtInLayers("simple", "default"), "d4");
  assert.deepEqual(again.map((map) => [map.id, map.name]), [["a1", "CAMPING"], ["c3", "sunday training"]]);
  assert.deepEqual(on(mapNamed(again, "camping")!.layers), ["stress"]);
  assert.ok(viewNameTaken("standard") && viewNameTaken(" my MAP ") && !viewNameTaken("Sunday"));
  assert.deepEqual(parseMaps([null, { id: "A!", name: "x", layers: standard }, { id: "a", name: " ", layers: standard }, { id: "a", name: "x", layers: {} }, { id: "a", name: "x", layers: { stress: "yes" } }]), []);
  assert.equal(parseMaps(Array.from({ length: 12 }, (_, i) => ({ id: `m${i}`, name: `Map ${i}`, layers: standard }))).length, MAPS_MAX);
});
