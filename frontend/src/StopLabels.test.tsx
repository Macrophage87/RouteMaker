// Stop names on the map and a stop's card when viewing a route (Stephen 2026-12-13: "add the functionality to press the
// stop and get more details. Also, the stop name should always show up on the map, both when viewing and on the ride").
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RideStopCard } from "./RideStopCard.tsx";
import type { LonLat } from "./lib/geo.ts";
import { STOP_LABEL_LAYER, STOP_LABEL_MAX, shortStopName, stopLabelFeatures, stopLabelLayer } from "./lib/stopLabels.ts";
import { DARK_PAINT } from "./lib/darkPaint.ts";
import { overlayLightPaint } from "./lib/mapFlavour.ts";

const stop = { point: [-77.01, 38.9] as LonLat, number: 2, name: "Grocery", details: "Milk\nEggs" };

test("viewing a route, a stop's card shows its name, details and distance along the route, with Close only", async () => {
  let closed = 0;
  const screen = await render(<RideStopCard stop={stop} next={false} rider={null} line={[]} place="Stop 2 · 4.3 mi from the start" onClose={() => (closed += 1)} />);
  const card = screen.dialog("Grocery");
  assert.match(screen.text(), /Stop 2 · 4\.3 mi from the start/);
  assert.equal(screen.get("region", "Stop details").textContent, "Milk\nEggs");
  // Nothing that changes the route: no Skip, Mark done or Make next.
  assert.deepEqual([...card.querySelectorAll("button")].map((b) => b.textContent), ["Close"]);
  await click(screen.button("Close"));
  assert.equal(closed, 1);
});

test("in Ride the card still offers Skip and Mark done", async () => {
  const noop = () => {};
  const screen = await render(<RideStopCard stop={stop} next rider={null} line={[]} onClose={noop} onSkip={noop} onDone={noop} />);
  assert.ok(screen.button("Skip"));
  assert.ok(screen.button("Mark done"));
  assert.match(screen.text(), /Stop 2 · next/);
});

test("the map's stop names: each named stop once, a long name cut at a word, a stop with no name left out", () => {
  const long = "Martin Luther King Jr Memorial Library Cafe";
  const data = stopLabelFeatures([
    { point: [-77, 38.9], name: "Union Market" },
    { point: [-77.1, 38.9], name: "  " },
    { point: [-77.2, 38.9], name: long },
  ]);
  assert.deepEqual(data.features.map((f) => f.properties.name), ["Union Market", "Martin Luther King Jr…"]);
  assert.ok(Array.from(shortStopName(long)).length <= STOP_LABEL_MAX);
  assert.equal(shortStopName("Grocery"), "Grocery");
  assert.deepEqual(stopLabelFeatures(null).features, []);
});

test("the names read clearly and give way to the street names: Atkinson, 15 px or more, 20 px in a ride, haloed, never over another label", () => {
  const view = stopLabelLayer(false);
  const ride = stopLabelLayer(true);
  assert.equal(view.type, "symbol");
  assert.match(String(view.layout["text-font"]), /Atkinson Hyperlegible/);
  assert.ok(view.layout["text-size"] >= 15);
  assert.equal(ride.layout["text-size"], 20);
  assert.equal(view.layout["text-allow-overlap"], false);
  assert.ok(view.paint["text-halo-width"] >= 2);
  // Dark text on white on the light map; light text on the dark map's halo, put back when it turns light.
  assert.equal(DARK_PAINT[STOP_LABEL_LAYER]["text-color"], "#ffffff");
  assert.equal(overlayLightPaint().find((l) => l.id === STOP_LABEL_LAYER)?.paint?.["text-color"], "#0f172a");
});
