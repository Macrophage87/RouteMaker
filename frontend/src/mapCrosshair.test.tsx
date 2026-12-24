/** The crosshair marks the map's centre for the keys that act there; a tap on the map focuses it too and shows none. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp } from "./testSupport/openApp.ts";
import { press } from "./testSupport/render.ts";

test("a tap that focuses the map draws no crosshair; the keyboard's focus, or a key on the map, does", async () => {
  const page = await openApp({ mode: "plan", answer: () => null });
  const canvas = page.map.getCanvas() as HTMLCanvasElement;
  const focused = async (visible: boolean) => {
    // The browser says whether a focus came by keyboard (:focus-visible); happy-dom does not.
    canvas.matches = ((selector: string) => (selector === ":focus-visible" ? visible : HTMLElement.prototype.matches.call(canvas, selector))) as typeof canvas.matches;
    canvas.dispatchEvent(new FocusEvent("focus"));
    await page.wait();
    return page.container.querySelector(".crosshair") !== null;
  };
  assert.equal(await focused(false), false, "a tap");
  await press(canvas, "ArrowUp");
  await page.wait();
  assert.ok(page.container.querySelector(".crosshair"), "then an arrow key");
  canvas.dispatchEvent(new FocusEvent("blur"));
  await page.wait();
  assert.equal(page.container.querySelector(".crosshair"), null, "focus gone");
  assert.equal(await focused(true), true, "Tab");
});
