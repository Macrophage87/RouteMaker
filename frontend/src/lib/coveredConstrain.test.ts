// How far the map may be moved, with a phone's sheet over its bottom or not (lib/coveredConstrain.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { MIN_SHOWN_PX, constrainAbovePanel, shownCover, type ConstrainView } from "./coveredConstrain.ts";

const world = (z: number) => 512 * 2 ** z;
const xOf = (lng: number, z: number) => ((180 + lng) / 360) * world(z);
const yOf = (lat: number, z: number) => ((180 - (180 / Math.PI) * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))) / 360) * world(z);
const near = (a: number, b: number) => assert.ok(Math.abs(a - b) < 1e-6, `${a} is not ${b}`);

// A map 800 px high, with a panel over its bottom `covered` px.
const view = (covered: number): ConstrainView => ({ bounds: [-78, 38, -76, 40], minZoom: 7, maxZoom: 20, height: 800, covered });

test("a centre inside the bounds stays put, at any zoom", () => {
  for (const zoom of [7, 12, 20]) {
    assert.deepEqual(constrainAbovePanel({ lng: -77, lat: 39 }, zoom, view(0)), { center: { lng: -77, lat: 39 }, zoom });
  }
});

test("every edge can be brought to the map's middle, and no further, even zoomed all the way out", () => {
  for (const zoom of [7, 10, 14]) {
    for (const [asked, edge] of [
      [{ lng: -85, lat: 39 }, { lng: -78, lat: 39 }],
      [{ lng: -70, lat: 39 }, { lng: -76, lat: 39 }],
      [{ lng: -77, lat: 45 }, { lng: -77, lat: 40 }],
      [{ lng: -77, lat: 30 }, { lng: -77, lat: 38 }],
    ]) {
      const out = constrainAbovePanel(asked, zoom, view(0));
      near(out.center.lng, edge.lng);
      near(out.center.lat, edge.lat);
      assert.equal(out.zoom, zoom, "the zoom asked for is kept");
      assert.deepEqual(constrainAbovePanel(edge, zoom, view(0)).center, edge, "the edge itself is not moved");
    }
  }
});

test("the zoom stays between the map's own limits", () => {
  assert.equal(constrainAbovePanel({ lng: -77, lat: 39 }, 3, view(0)).zoom, 7);
  assert.equal(constrainAbovePanel({ lng: -77, lat: 39 }, 25, view(0)).zoom, 20);
});

test("with a sheet, the edges stop at the middle of the part above it", () => {
  const z = 10;
  // The map's centre is at y 400; the 400 px above the sheet have their middle at y 200.
  near(yOf(constrainAbovePanel({ lng: -77, lat: 30 }, z, view(400)).center.lat, z) - 200, yOf(38, z));
  near(yOf(constrainAbovePanel({ lng: -77, lat: 45 }, z, view(400)).center.lat, z) - 200, yOf(40, z));
});

test("padding moves the centre point: a frame above the sheet is held by its own middle", () => {
  const z = 10;
  // The frame Plan uses on a phone: the centre point is at y 175, already above the sheet's middle (200).
  const out = constrainAbovePanel({ lng: -77, lat: 30 }, z, { ...view(400), padding: { top: 40, bottom: 490 } });
  near(out.center.lat, 38);
  // A ride's view, the rider low on the screen and no sheet: the rider's own place is what is held.
  near(constrainAbovePanel({ lng: -77, lat: 30 }, z, { ...view(0), padding: { top: 300, bottom: 0 } }).center.lat, 38);
});

test("a turned map with a sheet: up the screen is the way the map faces", () => {
  const z = 10;
  // Facing east, the part above the sheet is 200 px east of the centre.
  const out = constrainAbovePanel({ lng: -70, lat: 39 }, z, { ...view(400), bearing: 90 });
  near(xOf(out.center.lng, z) + 200, xOf(-76, z));
  near(out.center.lat, 39);
});

test("the cover never hides the whole map", () => {
  assert.equal(shownCover(900, 800), 800 - MIN_SHOWN_PX);
  assert.equal(shownCover(-5, 800), 0);
  assert.equal(shownCover(300, 800), 300);
});
