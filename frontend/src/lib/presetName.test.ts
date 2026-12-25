import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { PresetName } from "./presetName.ts";

test("a name with emoji shows them aria-hidden and is said in words; a plain name is plain text", () => {
  assert.equal(
    renderToStaticMarkup(h(PresetName, { id: "bikeshare-transit" })),
    '<span aria-hidden="true">Bikeshare + 🚶🚆🚌</span><span class="visually-hidden">Bikeshare plus walk, train or bus</span>',
  );
  assert.equal(
    renderToStaticMarkup(h(PresetName, { id: "bike-transit", suffix: " trip" })),
    '<span aria-hidden="true">Own Bike + 🚆🚌 trip</span><span class="visually-hidden">Own bike plus train or bus trip</span>',
  );
  assert.equal(
    renderToStaticMarkup(h(PresetName, { id: "bikeshare-transit:ebike" })),
    '<span aria-hidden="true">Bikeshare e-bike + 🚶🚆🚌</span><span class="visually-hidden">Bikeshare e-bike plus walk, train or bus</span>',
  );
  assert.equal(renderToStaticMarkup(h(PresetName, { id: "bikeshare:ebike" })), "Bikeshare e-bike");
  assert.equal(renderToStaticMarkup(h(PresetName, { id: "cargo" })), "Cargo");
});
