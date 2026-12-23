// Show more in the Eat sheet, when the count of all that match is not known and more are loaded as the list grows.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "../testSupport/render.ts";
import { FoodFinder } from "./foodFinder.ts";
import type { FoodResult } from "./food.ts";

const found = (n: number): FoodResult[] =>
  Array.from({ length: n }, (_, i) => ({ place: { id: `n${i}`, lon: -77, lat: 38.9, kind: "r", name: `Place ${i}`, cuisine: ["pizza"] }, fromCentreM: 100 * i }));

test("more found while the rider reads on keeps the rows shown; another search starts at the first few again", async () => {
  const list = (n: number, total: number, search: number) => (
    <FoodFinder query="pizza" onQuery={() => {}} onSearch={() => {}} busy={false} status="" results={found(n)} total={total} searchNumber={search} onMore={() => {}} canAddStop={false} onShow={() => {}} onAddStop={() => {}} />
  );
  const screen = await render(list(10, 26, 1));
  const rows = () => document.querySelectorAll(".food-list li").length;
  assert.equal(rows(), 4);
  await click(screen.button("Show 6 more"));
  assert.equal(rows(), 10);
  await screen.rerender(list(20, 61, 1));
  assert.equal(rows(), 20);
  await screen.rerender(list(10, 61, 2));
  assert.equal(rows(), 4);
});
