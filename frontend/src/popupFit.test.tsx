// A map card taller than the map a phone's sheet leaves open (lib/popupFit.ts), with a layout stood in: each box's height
// is its words', held by the height the fitting gives it. How it looks was checked in a browser.
import { test } from "node:test";
import assert from "node:assert/strict";
import { fitPopup } from "./lib/popupFit.ts";
import { renderHtml } from "./testSupport/render.ts";

/** A card at `top` whose words are `words` px tall, 20 px of edges round them, over a map of 390 x 700. */
async function card(top: number, words: number) {
  const screen = await renderHtml('<div class="popup"><div class="maplibregl-popup-content"><div class="words"><div class="station-actions"><button>Start here</button></div></div><button>Close popup</button></div></div>');
  const element = screen.container.querySelector<HTMLElement>(".popup")!;
  const body = element.querySelector<HTMLElement>(".words")!;
  const size = { words, row: 52.4 };
  const held = () => Math.min(size.words, parseFloat(body.style.maxHeight) || Infinity);
  const box = (y: number, height: number) => ({ top: y, bottom: y + height, left: 50, right: 290, height, width: 240 }) as DOMRect;
  element.getBoundingClientRect = () => box(top, held() + 20);
  body.getBoundingClientRect = () => box(top + 10, held());
  const pans: [number, number][] = [];
  const container = document.createElement("div");
  container.getBoundingClientRect = () => ({ top: 0, left: 0, right: 390, bottom: 700, width: 390, height: 700 }) as DOMRect;
  const map = { getContainer: () => container, panBy: (by: [number, number]) => void pans.push(by) };
  // The panel covers the lower 330: the room is 64 to 340.
  const fit = (below = 420) => fitPopup(map, element, { top: 40, left: 30, right: 30, bottom: below }, true);
  // The buttons' row, as high as larger text makes it.
  const row = element.querySelector<HTMLElement>(".station-actions")!;
  row.getBoundingClientRect = () => box(top, size.row);
  return { fit, size, pans, body, row, height: () => held() + 20 };
}

test("a card taller than the open map is held to it, so its buttons are above the sheet", async () => {
  const c = await card(300, 500);
  c.fit();
  assert.equal(c.height(), 276, "the room's own height");
  assert.deepEqual(c.pans, [[0, 236]], "its top at the room's top");
  assert.equal(c.body.style.scrollPaddingBottom, "53px", "what is focused is scrolled clear of the buttons");
  c.size.row = 122;
  c.fit();
  assert.equal(c.body.style.scrollPaddingBottom, "122px");
  assert.equal(c.row.style.position, "");
});

test("buttons that would fill a held card scroll with its words, until there is room again", async () => {
  const c = await card(300, 500);
  c.size.row = 240;
  c.fit();
  assert.equal(c.row.style.position, "static");
  assert.equal(c.body.style.scrollPaddingBottom, "");
  c.size.row = 82;
  c.fit();
  assert.equal(c.row.style.position, "");
  assert.equal(c.body.style.scrollPaddingBottom, "82px");
});

test("a card that fits is left as it is, also once its words are fewer", async () => {
  const c = await card(100, 150);
  c.fit();
  assert.equal(c.body.style.maxHeight, "");
  assert.deepEqual(c.pans, []);
  c.size.words = 500;
  c.fit();
  assert.equal(c.height(), 276);
  c.size.words = 150;
  c.fit();
  assert.equal(c.body.style.scrollPaddingBottom, "");
  assert.equal(c.body.style.maxHeight, "");
  assert.equal(c.height(), 170);
});

test("where the open map is lower than a card can be held to, the card stays above the sheet and goes up beside the top buttons", async () => {
  const c = await card(300, 500);
  // The room is 64 to 160: 96, and the card is 140.
  c.fit(600);
  assert.equal(c.height(), 140);
  assert.deepEqual(c.pans, [[0, 280]], "its foot at the room's foot, its top at 20");
});
