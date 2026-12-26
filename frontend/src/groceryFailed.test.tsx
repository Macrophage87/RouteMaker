/** Go's Eat, its Grocery chip, with the place search down: no restaurants under "grocery", and the line that says why. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { openApp } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const FOOD = [{ id: "n1", x: -77.032, y: 38.901, k: "r", n: "Alta Strada" }];

test("a failed grocery search shows its message, not the restaurants with Ride here", async () => {
  const page = await openApp({
    mode: "go",
    answer: (path) => {
      if (path === "/assets/cells-test.json") return { zoom: 0, layers: { food: { count: 1, cells: { "0/0": "food.json" } } } };
      if (path.endsWith("/food.json")) return { at: ["0|n1"], rows: FOOD };
      return null;
    },
  });
  const sheet = () => page.container.querySelector("#sheet-food")!;
  const list = () => sheet().querySelector(".food-list");
  await click(page.button("Eat"));
  await page.until(() => list() && /Alta Strada/.test(list()!.textContent!));
  await click([...sheet().querySelectorAll(".food-chips button")].find((b) => b.textContent === "Grocery")!);
  const status = sheet().querySelector(".food-status")!;
  await page.until(() => /grocery store search is unavailable/.test(status.textContent!));
  assert.equal(list()?.textContent, undefined, "no restaurants under grocery");
  assert.ok(!status.classList.contains("visually-hidden"), "shown, not only heard");
  await page.unmount();
});
