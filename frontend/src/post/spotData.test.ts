// The rating examples help page's maps: which spots are drawn, and when (post/spotData.ts).
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { renderHtml } from "../testSupport/render.ts";
import { type Spot, extentOf, readSpot, spotFeatures, watchSpots } from "./spotData.ts";

const STREET: Spot = { lines: [[[-75.2, 40.3], [-75.1, 40.4]], [[-75.3, 40.35], [-75.2, 40.3]]] };
const JUNCTION: Spot = { point: [-80.1, 41.07] };
const host = (spot: unknown) => `<div class="spot-map" data-spot='${typeof spot === "string" ? spot : JSON.stringify(spot)}' hidden></div>`;

type Entry = { target: Element; isIntersecting: boolean };
let move: (entries: Entry[]) => void = () => {};
const watched = new Set<Element>();
const real = globalThis.IntersectionObserver;
class FakeObserver {
  constructor(callback: (entries: Entry[]) => void) {
    move = callback;
  }
  observe(el: Element) {
    watched.add(el);
  }
  unobserve(el: Element) {
    watched.delete(el);
  }
}
afterEach(() => {
  globalThis.IntersectionObserver = real;
  watched.clear();
});

async function page(...spots: unknown[]): Promise<HTMLElement[]> {
  globalThis.IntersectionObserver = FakeObserver as unknown as typeof IntersectionObserver;
  const screen = await renderHtml(spots.map(host).join(""));
  return [...screen.container.querySelectorAll<HTMLElement>(".spot-map")];
}

test("a street is fitted whole and a junction is a point", () => {
  assert.deepEqual(extentOf(STREET), [[-75.3, 40.3], [-75.1, 40.4]]);
  assert.deepEqual(extentOf(JUNCTION), [[-80.1, 41.07], [-80.1, 41.07]]);
  assert.deepEqual(spotFeatures(STREET).features.map((f) => f.geometry.type), ["LineString", "LineString"]);
  assert.deepEqual(spotFeatures(JUNCTION).features.map((f) => f.geometry.type), ["Point"]);
});

test("a map is drawn as it nears the screen and removed once past, and drawn again on the way back", async () => {
  const [street, junction] = await page(STREET, JUNCTION);
  const log: string[] = [];
  watchSpots(document, (el) => {
    const name = el === street ? "street" : "junction";
    log.push(`draw ${name}`);
    return () => log.push(`remove ${name}`);
  });
  assert.ok(!street!.hidden && !junction!.hidden);
  assert.deepEqual(log, []);
  move([{ target: street!, isIntersecting: true }, { target: junction!, isIntersecting: false }]);
  move([{ target: street!, isIntersecting: true }]);
  assert.deepEqual(log, ["draw street"]);
  move([{ target: street!, isIntersecting: false }, { target: junction!, isIntersecting: true }]);
  move([{ target: street!, isIntersecting: true }]);
  assert.deepEqual(log, ["draw street", "remove street", "draw junction", "draw street"]);
});

test("a broken spot, and one the browser can't draw, leave no empty box", async () => {
  const [broken, empty, street] = await page("{not json", { lines: [] }, STREET);
  assert.equal(readSpot(broken!), null);
  watchSpots(document, () => {
    throw new Error("no WebGL");
  });
  assert.ok(broken!.hidden && empty!.hidden);
  assert.deepEqual([...watched], [street]);
  move([{ target: street!, isIntersecting: true }]);
  assert.ok(street!.hidden);
  assert.equal(watched.size, 0);
});
