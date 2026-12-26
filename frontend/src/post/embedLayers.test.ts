import assert from "node:assert/strict";
import { test } from "node:test";
import { Window } from "happy-dom";
import { stressKey } from "./embedLayers.ts";

test("the key says what each color on the map and the route means, calmest first", () => {
  const key = stressKey(new Window().document as unknown as Document);
  assert.deepEqual([...key.querySelectorAll("span")].map((item) => item.textContent), ["Off-road path", "1 calm", "2", "3", "4 busy", "Avoid"]);
  const colors = [...key.querySelectorAll("i")].map((swatch) => swatch.style.backgroundColor);
  assert.equal(new Set(colors).size, 6);
});
