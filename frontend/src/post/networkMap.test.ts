// A Network and advocacy post's headline map: what it reads from the page and draws (post/networkMap.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { Window } from "happy-dom";
import { type NetworkSection, extentOf, markerLink, readNetworkData, shapeFeatures } from "./networkMap.ts";

const CALVERT: NetworkSection = {
  id: "calvert-st-nw-bridge",
  heading: "Calvert St NW bridge",
  marker: "1",
  at: [-77.05, 38.92],
  shape: { type: "LineString", coordinates: [[-77.06, 38.923], [-77.04, 38.922]] },
};
const CROSSING: NetworkSection = {
  id: "rhode-island-ave-nw-at-new-jersey-ave-nw",
  heading: "Rhode Island Ave NW at New Jersey Ave NW",
  marker: "A",
  at: [-77.015, 38.912],
  shape: { type: "Point", coordinates: [-77.015, 38.912] },
};

function page(data: string | null) {
  const window = new Window();
  if (data !== null) {
    const script = window.document.createElement("script");
    script.id = "network-data";
    script.type = "application/json";
    script.textContent = data;
    window.document.body.append(script);
  }
  return window.document as unknown as Document;
}

test("the page's sections are read, and a page without them or with broken data draws nothing", () => {
  assert.deepEqual(readNetworkData(page(JSON.stringify({ sections: [CALVERT, CROSSING] }))), [CALVERT, CROSSING]);
  assert.deepEqual(readNetworkData(page(null)), []);
  assert.deepEqual(readNetworkData(page("{not json")), []);
});

test("the map is fitted to every shape, points and lines together", () => {
  assert.deepEqual(extentOf([CALVERT, CROSSING]), [
    [-77.06, 38.912],
    [-77.015, 38.923],
  ]);
});

test("each shape names its section's anchor, which a click on it goes to", () => {
  const drawn = shapeFeatures([CALVERT, CROSSING]);
  assert.deepEqual(
    drawn.features.map((f) => [f.properties.id, f.geometry.type]),
    [
      ["calvert-st-nw-bridge", "LineString"],
      ["rhode-island-ave-nw-at-new-jersey-ave-nw", "Point"],
    ],
  );
});

test("a marker links to its section with its label, out of the keyboard's order and the screen reader's reading", () => {
  const link = markerLink(page(null), CALVERT);
  assert.equal(link.getAttribute("href"), "#calvert-st-nw-bridge");
  assert.equal(link.textContent, "1");
  assert.equal(link.title, "Calvert St NW bridge");
  assert.equal(link.tabIndex, -1);
  assert.equal(link.getAttribute("aria-hidden"), "true");
});

test("a crossing's marker is marked as a point's, which the city-wide map leaves out", () => {
  assert.match(markerLink(page(null), CROSSING).className, /\bpoint\b/);
  assert.doesNotMatch(markerLink(page(null), CALVERT).className, /\bpoint\b/);
});
