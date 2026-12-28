/** The embedded map, drawn by its own page script on a map that keeps what it is given (testSupport/fakeMap.mjs). */
import { register } from "node:module";
import { test } from "node:test";
import assert from "node:assert/strict";
import "../testSupport/render.ts";

register("../testSupport/appHooks.mjs", import.meta.url);

test("the route is fitted clear of the zoom buttons: a finish pin at the right edge is not under them", async () => {
  document.body.innerHTML = '<div id="embed-map"></div><script id="embed-data" type="application/json">{"line":[[-77.05,38.9],[-77.03,38.95]],"stops":[],"picture":""}</script>';
  const { start } = await import("./embedMap.ts");
  const { maps } = (await import("../testSupport/fakeMap.mjs" as string)) as { maps: any[] };
  start();
  const { right } = maps.at(-1).options.fitBoundsOptions.padding;
  // The buttons take the last 39 px, and half of a pin is 13.
  assert.ok(right >= 39 + 13, `${right} px`);
});
