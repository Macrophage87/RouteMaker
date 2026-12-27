// The places-to-see signs: which places share one, which are named, and where a press on "+N" goes.
import { test } from "node:test";
import assert from "node:assert/strict";
import { PLACES_LAYER, PLACES_MIN_ZOOM, PLACES_SOURCE_ID, SIGN_GROUP, SPLIT_ZOOM, bestKnownFirst, groupSigns, offSign, placeSignLayers, signNamed, signSpacing, signZoom, signsByZoom, signsGeoJson, splitCamera } from "./placeSigns.ts";
import * as places from "./places.ts";
import type { SightPlace } from "./places.ts";

const place = (id: string, lon: number, lat: number, more: Partial<SightPlace> = {}) => ({ id, name: id, category: "historic", lon, lat, ...more }) as SightPlace;
/** Three on the Mall, some 300 m apart, and one across the river. */
const MALL = [place("a", -77.035, 38.8895), place("b", -77.0385, 38.8895, { wikis: 90 }), place("c", -77.0315, 38.8895, { website: "https://x.org/" }), place("far", -77.3, 38.7)];
const px = (p: SightPlace, z: number) => ((p.lon + 180) / 360) * 512 * 2 ** z;

test("the constants kept out of places.ts are its own", () => {
  assert.deepEqual([PLACES_LAYER, PLACES_SOURCE_ID, PLACES_MIN_ZOOM], [places.PLACES_LAYER, places.PLACES_SOURCE_ID, places.PLACES_MIN_ZOOM]);
});

test("the best known has the sign and counts the others close by; zoomed right in every place has its own", () => {
  const far = groupSigns(bestKnownFirst(MALL), 11);
  assert.deepEqual(far.map((s) => [s.place.id, s.others.map((o) => o.id)]), [["b", ["c", "a"]], ["far", []]]);
  const near = groupSigns(bestKnownFirst(MALL), SPLIT_ZOOM);
  assert.deepEqual(near.map((s) => s.place.id), ["b", "c", "a", "far"]);
  assert.ok(near.every((s) => s.others.length === 0));
});

test("with no wiki counts at all: a website, then hours, then the id decide, whatever the file's order", () => {
  const bare = MALL.map((p) => ({ ...p, wikis: undefined }));
  const order = bestKnownFirst(bare).map((p) => p.id);
  assert.deepEqual(order, ["c", "a", "b", "far"]);
  assert.deepEqual(bestKnownFirst([...bare].reverse()).map((p) => p.id), order);
});

test("every place is under exactly one sign, and no two signs are closer than the spacing", () => {
  // A 20 by 20 crowd, unevenly spread (fixed steps, no chance).
  const crowd = Array.from({ length: 400 }, (_, i) => place(`p${i}`, -77 + (i % 20) * 0.004 + ((i * 7) % 5) * 0.0007, 38.9 + Math.floor(i / 20) * 0.003, { wikis: (i * 13) % 29 }));
  for (const zoom of [7, 11, 13, 15]) {
    const signs = groupSigns(bestKnownFirst(crowd), zoom);
    const ids = signs.flatMap((s) => [s.place.id, ...s.others.map((o) => o.id)]);
    assert.equal(ids.length, 400);
    assert.equal(new Set(ids).size, 400);
    for (const [i, a] of signs.entries()) {
      for (const b of signs.slice(i + 1)) {
        const dy = (px({ ...a.place, lon: a.place.lat } as SightPlace, zoom) - px({ ...b.place, lon: b.place.lat } as SightPlace, zoom)) / Math.cos((38.93 * Math.PI) / 180);
        assert.ok(Math.hypot(px(a.place, zoom) - px(b.place, zoom), dy) > signSpacing(zoom) - 1, `${a.place.id} and ${b.place.id} at ${zoom}`);
      }
    }
  }
});

test("the signs change only with the whole zoom, and are worked out once for each", () => {
  const at = signsByZoom(MALL);
  assert.equal(at(11.1), at(11.9));
  assert.equal(signZoom(3), PLACES_MIN_ZOOM);
  assert.equal(signZoom(20), SPLIT_ZOOM);
});

test("the accessibility switch's larger signs stand further apart", () => {
  for (const zoom of [11, 13, 15]) assert.ok(signSpacing(zoom, true) > signSpacing(zoom));
});

test("names: the best known only from wide, any known place close in, all once split", () => {
  const [plain, known, best] = [place("p", 0, 0), place("k", 0, 0, { wikis: 5 }), place("b", 0, 0, { wikis: 40 })];
  const named = (zoom: number) => [plain, known, best].map((p) => signNamed(p, zoom));
  assert.deepEqual(named(11), [false, true, true]);
  assert.deepEqual(named(13), [false, false, true]);
  assert.deepEqual(named(15), [false, true, true]);
  assert.deepEqual(named(17), [true, true, true]);
});

test("a press on +N zooms to the first zoom where it splits, over all its places", () => {
  const at = signsByZoom(MALL);
  const sign = at(11).find((s) => s.place.id === "b")!;
  const to = splitCamera(sign, 11, at, { width: 390, height: 600 });
  assert.ok(at(to.zoom).find((s) => s.place.id === "b")!.others.length < sign.others.length);
  assert.equal(at(to.zoom - 1).find((s) => s.place.id === "b")!.others.length, sign.others.length);
  assert.ok(Math.abs(to.center[0] - -77.035) < 1e-6);
  // Two at one spot never split before the last zoom, which shows both.
  const same = signsByZoom([place("x", -77, 39), place("y", -77, 39)]);
  assert.equal(splitCamera(same(9)[0], 9, same, { width: 390, height: 600 }).zoom, SPLIT_ZOOM);
});

test("every kind of place has one of the four signs", () => {
  assert.deepEqual([...new Set(Object.values(SIGN_GROUP))].sort(), ["farm", "history", "museum", "nature"]);
  const { features } = signsGeoJson(groupSigns(bestKnownFirst(MALL), 11), 11, false) as { features: Array<{ properties: Record<string, unknown> }> };
  assert.deepEqual(features[0].properties, { id: "b", rank: 0, image: "place-history", more: "+2", name: "b" });
  assert.deepEqual(features[1].properties, { id: "far", rank: 3, image: "place-history" });
});

test("a name clears its own sign, which would otherwise always hide it", () => {
  for (const strong of [false, true]) {
    const [names, , signs] = placeSignLayers("signs", "src", false, strong);
    const size = names.layout["text-size"] as number;
    // MapLibre moves a name above or below its point 7/24 of its size closer.
    const edge = ((names.layout["text-radial-offset"] as number) - 7 / 24) * size - (names.layout["text-padding"] as number);
    assert.ok(edge >= 14 * (strong ? 1.25 : 1));
    assert.equal(signs.layout["icon-allow-overlap"], true);
  }
});

test("a press counts on the sign and on its tag, and how far outside is measured from them", () => {
  assert.equal(offSign(10, 10, "", false), 0);
  assert.equal(offSign(30, 0, "+20", false), 0);
  assert.equal(offSign(30, 0, "", false), 16);
  assert.equal(offSign(-20, 0, "+20", false), 6);
});
