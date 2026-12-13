// A junction's mark on the charts, as the rider sees it, rendered (testSupport/render.ts). The owner, 2026-12-12: "keep
// the true colors, basically LTS 3 and 3.5 get the triangle, LTS 4+ gets the diamond. I like the hollow." Filled where
// the raters set its level, hollow where the model estimated it; each in its level's stress colour.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { CrossingMarker, JunctionKey } from "./chartParts.tsx";
import { ratedDotFill } from "./lib/ratedDot.ts";

/** Each mark's name, shape and fill as drawn: the visible (last) path's fill, and whether it is hollow (white inside). */
function marks(root: Element) {
  return [...root.querySelectorAll(".junction-mark")].map((g) => {
    const paths = [...g.querySelectorAll("path")];
    const face = paths[paths.length - 1];
    return {
      name: g.getAttribute("aria-label"),
      shape: g.classList.contains("junction-mark-diamond") ? "diamond" : g.classList.contains("junction-mark-triangle") ? "triangle" : "?",
      fill: face.getAttribute("fill"),
      ring: face.getAttribute("stroke"),
    };
  });
}

test("a rated junction is a filled shape in its level's colour: a triangle at 3.5, a diamond at 4 and at Avoid", async () => {
  const screen = await render(
    <svg>
      <CrossingMarker severity="orange" rated={3.5} x={10} y={10} />
      <CrossingMarker severity="red" rated={4} x={30} y={10} />
      <CrossingMarker severity="red" rated={5} x={50} y={10} />
    </svg>,
  );
  assert.deepEqual(marks(screen.container), [
    { name: "LTS 3.5", shape: "triangle", fill: ratedDotFill(3.5), ring: "#1c1917" },
    { name: "LTS 4", shape: "diamond", fill: ratedDotFill(4), ring: "#1c1917" },
    { name: "Avoid", shape: "diamond", fill: ratedDotFill(5), ring: "#1c1917" },
  ]);
  assert.equal(screen.container.textContent, "", "colour and shape only: nothing written on the mark");
});

test("a filled mark has a white halo under its dark edge, so a dark fill (LTS 4.5) still shows on the dark chart", async () => {
  const screen = await render(
    <svg>
      <CrossingMarker severity="red" rated={4.5} x={10} y={10} />
    </svg>,
  );
  const [halo, face] = [...screen.container.querySelectorAll(".junction-mark path")];
  assert.equal(face.getAttribute("fill"), ratedDotFill(4.5));
  assert.equal(halo.getAttribute("d"), face.getAttribute("d"), "the halo follows the mark's own outline");
  assert.equal(halo.getAttribute("stroke"), "#ffffff");
  assert.equal(halo.getAttribute("fill"), "none");
  assert.ok(Number(halo.getAttribute("stroke-width")) > Number(face.getAttribute("stroke-width")), "wider than the edge, so it shows outside it");
});

test("an estimated junction is hollow: orange a triangle ringed in the LTS 3 colour, red a diamond in the LTS 4 colour", async () => {
  const screen = await render(
    <svg>
      <CrossingMarker severity="orange" x={10} y={10} />
      <CrossingMarker severity="red" x={30} y={10} />
      <CrossingMarker severity={null} x={50} y={10} />
    </svg>,
  );
  assert.deepEqual(marks(screen.container), [
    { name: "Estimated LTS 3 to 3.5", shape: "triangle", fill: "#ffffff", ring: ratedDotFill(3) },
    { name: "Estimated LTS 4 or more", shape: "diamond", fill: "#ffffff", ring: ratedDotFill(4) },
  ]);
  assert.equal(screen.container.querySelectorAll(".pc-dot").length, 1, "a busy road's junction keeps its plain dot");
});

test("the key says what the shapes and the fill mean, and shows only what the chart draws", async () => {
  const all = await render(
    <ul>
      <JunctionKey dot={false} />
    </ul>,
  );
  assert.deepEqual(
    [...all.container.querySelectorAll("li")].map((li) => li.textContent),
    ["LTS 3 to 3.5 junction (triangle)", "LTS 4 or more junction (diamond)", "Filled: rated by riders. Hollow: estimated."],
  );
  assert.deepEqual(
    marks(all.container).map((m) => `${m.shape} ${m.fill === "#ffffff" ? "hollow" : "filled"}`),
    ["triangle filled", "triangle hollow", "diamond filled", "diamond hollow"],
  );
  const estimatedTriangles = await render(
    <ul>
      <JunctionKey diamond={false} rated={false} dot={false} />
    </ul>,
  );
  assert.deepEqual(
    [...estimatedTriangles.container.querySelectorAll("li")].map((li) => li.textContent),
    ["LTS 3 to 3.5 junction (triangle)", "Filled: rated by riders. Hollow: estimated."],
  );
  assert.deepEqual(marks(estimatedTriangles.container).map((m) => m.fill), ["#ffffff"]);
});
