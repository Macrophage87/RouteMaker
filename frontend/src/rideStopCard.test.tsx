// A stop's card opened during a ride or Roam (app/mapOverlay.ts openStopCard, lib/popupFit.ts holdInRide): clear of the
// side buttons drawn over the map, and still clear of them as the map follows the rider. Against a stand-in map (the
// real one needs WebGL), with MapLibre's own popup; the DOM here has no layout, so the boxes are a 390 px phone's.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import * as maplibregl from "maplibre-gl";
import { renderHtml } from "./testSupport/render.ts";
import { closeStopCard, openStopCard, setStopCardFrame } from "./app/mapOverlay.ts";

const WIDTH = 390;
const HEIGHT = 844;
const CARD = { width: 252, height: 194 };
const rectOf = (left: number, top: number, right: number, bottom: number) => ({ left, top, right, bottom, width: right - left, height: bottom - top }) as DOMRect;
const WORDS = { title: "Marble Quarry", lines: ["Hiker-biker. Free. First come."], website: "https://example.org/" };

async function phone(riding: boolean) {
  const ride = `<div class="ride-middle"><button class="ride-compass"></button><div class="ride-rail"></div></div>`;
  const screen = await renderHtml(`<div class="map"></div>${riding ? ride : ""}`);
  const box = (selector: string, rect: DOMRect) => {
    const el = screen.container.querySelector<HTMLElement>(selector);
    if (el) el.getBoundingClientRect = () => rect;
    return el;
  };
  const container = box(".map", rectOf(0, 0, WIDTH, HEIGHT))!;
  box(".ride-middle", rectOf(0, 180, WIDTH, HEIGHT));
  box(".ride-compass", rectOf(12, 188, 60, 236));
  box(".ride-rail", rectOf(318, 188, 378, 828));
  const at = { x: 254, y: 572 };
  const moves = new Set<() => void>();
  const pans: unknown[] = [];
  const map = {
    on: (type: string, run: () => void) => (type === "move" && moves.add(run), map),
    off: (type: string, run: () => void) => (type === "move" && moves.delete(run), map),
    once: () => map,
    panBy: (by: unknown) => (pans.push(by), map),
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new maplibregl.Point(at.x, at.y),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: WIDTH, height: HEIGHT } },
  };
  setStopCardFrame({ padding: () => ({ top: 40, left: 30, bottom: 90, right: 30 }), instant: () => true });
  openStopCard(map as unknown as maplibregl.Map, [-77.49, 39.18], WORDS, null);
  const card = container.querySelector<HTMLElement>(".maplibregl-popup")!;
  // Where the card shows: centered over its place, then moved by its own `translate`.
  const shown = () => {
    const [x, y] = card.style.translate ? card.style.translate.split(" ").map(parseFloat) : [0, 0];
    const left = at.x - CARD.width / 2 + x;
    const top = at.y - 12 - CARD.height + (y ?? 0);
    return rectOf(left, top, left + CARD.width, top + CARD.height);
  };
  card.getBoundingClientRect = shown;
  /** The map moved under the rider: the place is at `x`, `y` now. */
  const move = (x: number, y: number) => {
    Object.assign(at, { x, y });
    for (const run of [...moves]) run();
  };
  return { card, shown, move, pans, moves };
}

afterEach(() => {
  closeStopCard();
  setStopCardFrame(null);
});

test("a stop's card in a ride opens left of the side buttons, and stays there as the map follows the rider", async () => {
  const { card, shown, move, pans } = await phone(true);
  assert.match(card.textContent ?? "", /Marble Quarry/);
  for (const [x, y] of [[254, 572], [247, 576], [195, 552], [300, 640], [20, 700], [330, 260]] as const) {
    move(x, y);
    const box = shown();
    assert.ok(box.right <= 310 && box.left >= 8, `at ${x}, ${y}: ${box.left} to ${box.right}`);
    assert.ok(box.top >= 236 && box.bottom <= HEIGHT, `at ${x}, ${y}: ${box.top} to ${box.bottom}`);
  }
  // Never by moving the map, which the next fix would put back on the rider.
  assert.deepEqual(pans, []);
});

test("a place ridden past takes its card off the map with it, and a closed card stops listening", async () => {
  const { card, shown, move, moves } = await phone(true);
  move(195, 1300);
  assert.ok(shown().top > HEIGHT);
  assert.ok(moves.size > 0);
  card.querySelector<HTMLElement>(".maplibregl-popup-close-button")!.click();
  assert.equal(moves.size, 0);
});

test("outside a ride the card stays on its place and the map is panned, as before", async () => {
  const { card, move, moves, pans } = await phone(false);
  assert.equal(pans.length, 1);
  move(254, 572);
  assert.equal(card.style.translate ?? "", "");
  assert.ok(moves.size <= 1, "only MapLibre's own");
});
