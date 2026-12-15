// The stop card's map (Stephen 2026-12-13: "with either a dot or an arrow with distance for the rider"): where the rider
// shows on a map centred on the stop, and the words for it.
import assert from "node:assert/strict";
import test from "node:test";
import type { LonLat } from "./geo.ts";
import { firstLine, mercatorPx, nextStopButtonName, riderAwaySaid, riderOnCard, skippedSaid, stopCardLine, stopCardTitle, stopPinName } from "./rideStopSpot.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` metres east and `north` metres north of a stop at -77.05, 38.9. */
const at = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
const STOP = at(0);
// A phone's card map, 320 by 168 px, at the card's zoom (15): about 1.86 m a pixel at this latitude.
const W = 320;
const H = 168;

test("the map's pixels are MapLibre's: 512 px tiles, y growing south", () => {
  const z0 = mercatorPx([0, 0], 0);
  assert.deepEqual([Math.round(z0.x), Math.round(z0.y)], [256, 256]);
  const a = mercatorPx(STOP, 16);
  const b = mercatorPx(at(100, 100), 16);
  assert.ok(b.x > a.x && b.y < a.y, "east is right, north is up");
  // 100 m is about 108 px at zoom 16 here, and half that at 15.
  assert.ok(Math.abs(b.x - a.x - 108) < 2, `${b.x - a.x}`);
  assert.ok(Math.abs(mercatorPx(at(100), 15).x - mercatorPx(STOP, 15).x - 54) < 1);
});

test("the rider in the map's view is a dot where they are", () => {
  assert.deepEqual(riderOnCard(STOP, STOP, W, H), { kind: "dot", x: 160, y: 84 });
  const east = riderOnCard(STOP, at(100), W, H);
  assert.equal(east.kind, "dot");
  assert.ok(east.x > 210 && east.x < 220 && Math.abs(east.y - 84) < 0.5);
  const north = riderOnCard(STOP, at(0, 100), W, H);
  assert.equal(north.kind, "dot");
  assert.ok(north.y < 84 - 50, "above the stop");
});

test("out of the view the rider is an arrow on its edge, pointing their way, with the distance", () => {
  // 1 km west: on the left edge (22 px in), level with the stop, pointing west.
  const west = riderOnCard(STOP, at(-1000), W, H);
  assert.equal(west.kind, "arrow");
  if (west.kind !== "arrow") return;
  assert.ok(Math.abs(west.x - 22) < 0.5 && Math.abs(west.y - 84) < 0.5, `${west.x},${west.y}`);
  assert.ok(Math.abs(west.angle - 270) < 0.5);
  assert.ok(Math.abs(west.metres - 1000) < 5);
  // 2 km south-east: on the bottom edge (the map is wider than tall), toward the bottom right, pointing south-east.
  const se = riderOnCard(STOP, at(1414, -1414), W, H);
  assert.equal(se.kind, "arrow");
  if (se.kind !== "arrow") return;
  assert.ok(Math.abs(se.y - (H - 22)) < 0.5 && se.x > 160, `${se.x},${se.y}`);
  assert.ok(Math.abs(se.angle - 135) < 1);
  // Just past the inset edge is an arrow; just inside it is a dot.
  assert.equal(riderOnCard(STOP, at(0, 120), W, H).kind, "arrow", "120 m north: past the 62 px half-height");
  assert.equal(riderOnCard(STOP, at(0, 100), W, H).kind, "dot");
});

test("the card's words: the Next button, a pin, the heading, the arrow's sentence and Skip's note", () => {
  assert.equal(nextStopButtonName("Union Market", "0.8 mi"), "Next stop: Union Market, 0.8 mi. Open stop");
  assert.equal(stopPinName("Stop 2, Union Market"), "Stop 2, Union Market. Open stop");
  assert.equal(stopCardTitle({ number: 2, name: "Union Market" }), "Union Market");
  assert.equal(stopCardTitle({ number: 2 }), "Stop 2");
  assert.equal(stopCardLine({ number: 2, name: "Union Market" }, true), "Stop 2 · next");
  assert.equal(stopCardLine({ number: 3, name: "Union Market" }, false), "Stop 3");
  // A stop with no name is "Stop 2" in its heading already: not said again under it (the 2026-12-13 review).
  assert.equal(stopCardLine({ number: 2 }, true), "Next stop");
  assert.equal(stopCardLine({ number: 3 }, false), null);
  assert.equal(riderAwaySaid(STOP, at(-700, -700)), "You are 0.6 mi (1.0 km) southwest");
  assert.equal(skippedSaid({ number: 2, name: "Union Market" }), "Skipped Union Market.");
  assert.equal(skippedSaid({ number: 2 }), "Skipped stop 2.");
});

test("coming up on a stop, the voice says its details' first line with words only (the v0.41.0 review)", () => {
  assert.equal(firstLine("Milk\nBread\nEggs"), "Milk");
  assert.equal(firstLine("\n  \r\n  Back door, ring twice  \r\nCode 1234"), "Back door, ring twice");
  assert.equal(firstLine("   "), "");
});
