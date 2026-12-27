import { test } from "node:test";
import assert from "node:assert/strict";
import "../testSupport/render.ts";
import { bikeshareCard } from "./bikeshareCard.ts";
import { KNOWN_OPERATORS } from "../lib/bikeshareDocks.ts";
import { stopCardElement } from "../lib/stopCard.ts";

const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8)";
const cardOf = (operator: string, name: string, seeDocks = () => undefined as void) =>
  stopCardElement(bikeshareCard({ operator, name, counts: "883 stations · 6,045 bikes", closed: false }, seeDocks), null, () => undefined);

test("a bikeshare's card: its name, its counts, its app's store page and its docks", (t) => {
  t.mock.getter(navigator, "userAgent", () => ANDROID);
  let seen = 0;
  const card = cardOf("cabi", "Capital Bikeshare", () => void (seen += 1));
  assert.equal(card.querySelector("strong")!.textContent, "Capital Bikeshare");
  assert.equal(card.querySelector("p")!.textContent, "883 stations · 6,045 bikes");
  const get = card.querySelector("a")!;
  assert.equal(get.textContent, "Get the Capital Bikeshare app");
  assert.equal(get.href, "https://play.google.com/store/apps/details?id=com.motivateco.capitalbikeshare", "the store, not the unlock scanner");
  const docks = card.querySelector("button")!;
  assert.equal(docks.textContent, "See docks");
  docks.click();
  assert.equal(seen, 1);
});

test("every bikeshare on the map has its app on its card", () => {
  for (const o of KNOWN_OPERATORS) assert.match(cardOf(o.id, o.name).querySelector("a")?.textContent ?? "", /^Get the .+ app$/, o.name);
});

test("closed for the winter, its card says so and offers no docks, which are off the map", () => {
  const card = stopCardElement(bikeshareCard({ operator: "wyoways", name: "WYOways", counts: "Closed for the winter", closed: true }, () => undefined), null, () => undefined);
  assert.equal(card.querySelector("p")!.textContent, "Closed for the winter");
  assert.equal(card.querySelector("a")!.textContent, "Get the Movatic app");
  assert.equal(card.querySelector("button"), null);
});
