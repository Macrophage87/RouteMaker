// The panel's points list, rendered as the rider sees it (testSupport/render.ts; MERGE-SEARCH re-check R16), and Plan's
// "Exact spot" box on the start and the end (Stephen 2026-12-14: "there needs to be a mechanism to force a point").
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, useState } from "react";
import { click, render, nameOf, shown } from "../testSupport/render.ts";
import { PointsList } from "./pointsList.ts";
import { placeArea, type PointRow } from "./geocode.ts";
import { VIA_MARKS, EXACT_INFO } from "./pointKinds.ts";
import { routeRequestBody } from "./api.ts";
import type { LonLat } from "./geo.ts";

const ROWS: PointRow[] = [
  { role: "Start", place: { name: "Lincoln Memorial", label: "Lincoln Memorial, Washington" }, coords: "38.8893, -77.0502" },
  { role: "Stop 1", place: undefined, coords: "38.9000, -77.0200" },
  { role: "End", place: undefined, coords: "38.8978, -77.0074" },
];

const noop = () => {};

test("each row names its point's role, then its place with its area, or its coordinates", async () => {
  const screen = await render(<PointsList rows={ROWS} onRemove={noop} removeRef={noop} />);
  const rows = [...screen.container.querySelectorAll("li")].map((li) => li.textContent);
  assert.deepEqual(rows, ["StartLincoln MemorialWashingtonRemove", "Stop 138.9000, -77.0200Remove", "End38.8978, -77.0074Remove"]);
  // A named point's coordinates are in its title only (P10).
  assert.equal(screen.container.querySelector(".point-place")?.getAttribute("title"), "Lincoln Memorial, Washington (38.8893, -77.0502)");
});

test("a point's area is the rest of its label: its street or neighbourhood", () => {
  assert.equal(placeArea({ name: "Connecticut Avenue Northwest", label: "Connecticut Avenue Northwest, Dupont Circle, Washington" }), "Dupont Circle, Washington");
  assert.equal(placeArea({ name: "near Capitol Stones", label: "near Capitol Stones, Ward 3, Washington" }), "Ward 3, Washington");
  assert.equal(placeArea({ name: "Union Market", label: "Union Market" }), "");
  assert.equal(placeArea({ name: "Home", label: "1309 5th St NE, Washington" }), "1309 5th St NE, Washington");
});

test("each Remove button says which point it removes, removes its own point and hands its own button for the focus", async () => {
  // Round-1 mutants F13 and F14: every button removing point 0, or every button registered as point 0's.
  const removed: number[] = [];
  const refs = new Map<number, HTMLButtonElement | null>();
  const screen = await render(<PointsList rows={ROWS} onRemove={(i) => removed.push(i)} removeRef={(i, b) => refs.set(i, b)} />);
  const buttons = screen.all("button", /^Remove /);
  assert.deepEqual(buttons.map(nameOf), ["Remove Start", "Remove Stop 1", "Remove End"]);
  for (const button of buttons) await click(button);
  assert.deepEqual(removed, [0, 1, 2]);
  buttons.forEach((button, i) => assert.equal(refs.get(i), button));
});

test("the start's and the end's place is its own Change button, its shown words in its name; a stop's is plain text", async () => {
  const changed: number[] = [];
  const screen = await render(<PointsList rows={ROWS} onRemove={noop} removeRef={noop} onChange={(i) => changed.push(i)} changeable={(i) => i !== 1} />);
  const change = screen.all("button", /^Change /);
  assert.deepEqual(change.map(nameOf), ["Change Start: Lincoln Memorial", "Change End: 38.8978, -77.0074"]);
  assert.equal(screen.all("button", "Change").length, 0, "no separate Change link");
  await click(change[1]);
  assert.deepEqual(changed, [2]);
});

test("the point being changed shows its search box in its own row, in place of its place and Remove", async () => {
  const screen = await render(
    <PointsList rows={ROWS} onRemove={noop} removeRef={noop} onChange={noop} changeable={() => true} editor={{ index: 2, node: <div className="box">search</div> }} />,
  );
  assert.equal(screen.container.querySelectorAll("li")[2].textContent, "Endsearch");
  assert.deepEqual(screen.all("button", /^Remove /).map(nameOf), ["Remove Start", "Remove Stop 1"]);
});

// ---- Exact spot -------------------------------------------------------------------------------------------------

test("Exact spot is a box on the start's and the end's rows only, named for its point, with an (i) for its one sentence", async () => {
  const screen = await render(<PointsList rows={ROWS} onRemove={noop} removeRef={noop} exact={{ loop: false, isExact: (i) => i === 2, onToggle: noop }} />);
  const boxes = screen.all("checkbox");
  assert.deepEqual(boxes.map(nameOf), ["Exact spot, Start", "Exact spot, End"]);
  assert.deepEqual(boxes.map((b) => (b as HTMLInputElement).checked), [false, true]);
  const rows = [...screen.container.querySelectorAll("li")];
  assert.equal(rows[1].querySelector("input"), null, "no box on a stop");
  // The sentence is the box's description, shown under (i).
  const info = screen.all("button", "About Exact spot")[0];
  const sentence = document.getElementById(boxes[0].getAttribute("aria-describedby")!)!;
  assert.equal(sentence.textContent, EXACT_INFO);
  assert.equal(info.getAttribute("aria-controls"), sentence.id);
  assert.equal(info.getAttribute("aria-expanded"), "false");
  assert.ok(!shown(sentence), "hidden until (i) is pressed");
  await click(info);
  assert.equal(info.getAttribute("aria-expanded"), "true");
  assert.ok(shown(sentence));
});

test("a loop has no end row: Exact spot on its start alone; Go (no exact prop) has none", async () => {
  const loop = await render(<PointsList rows={ROWS} onRemove={noop} removeRef={noop} exact={{ loop: true, isExact: () => false, onToggle: noop }} />);
  assert.deepEqual(loop.all("checkbox").map(nameOf), ["Exact spot, Start"]);
  await loop.unmount();
  const go = await render(<PointsList rows={ROWS} onRemove={noop} removeRef={noop} />);
  assert.equal(go.all("checkbox").length, 0);
});

/** Plan's points with the box wired as Plan wires it (App.tsx toggleExact): a new pair, exact or not, in its place. */
function Harness({ start, onPoints }: { start: LonLat[]; onPoints: (points: LonLat[], set: (next: LonLat[]) => void) => void }) {
  const [points, setPoints] = useState(start);
  onPoints(points, setPoints);
  const rows: PointRow[] = points.map((p, i) => ({ role: i === 0 ? "Start" : i === points.length - 1 ? "End" : `Stop ${i}`, place: undefined, coords: `${p[1]}, ${p[0]}` }));
  return (
    <PointsList
      rows={rows}
      onRemove={noop}
      removeRef={noop}
      exact={{
        loop: false,
        isExact: (i) => VIA_MARKS.isExact(points[i]),
        onToggle: (i) => setPoints(points.map((p, k) => (k === i ? VIA_MARKS.withExact(p, !VIA_MARKS.isExact(p)) : p))),
      }}
    />
  );
}

const sentExact = (points: readonly LonLat[]) => (JSON.parse(routeRequestBody(points, "default")) as { exact_points?: number[] }).exact_points;

test("ticking Exact spot sends exact_points by the ends' places, right after stops are added, put in order or removed", async () => {
  let now: LonLat[] = [];
  let set: (next: LonLat[]) => void = noop;
  const a: LonLat = [-77.05, 38.889];
  const b: LonLat = [-77.02, 38.9];
  const c: LonLat = [-77.01, 38.91];
  const end: LonLat = [-77.007, 38.898];
  const screen = await render(<Harness start={[a, b, end]} onPoints={(p, s) => { now = p; set = s; }} />);
  assert.equal(sentExact(now), undefined, "none until ticked");
  await click(screen.get("checkbox", "Exact spot, End"));
  assert.equal((screen.get("checkbox", "Exact spot, End") as HTMLInputElement).checked, true);
  assert.deepEqual(sentExact(now), [2]);
  // A stop added before the end: the end is point 3 now.
  const [s0, s1, s2] = now;
  await act(async () => set([s0, s1, c, s2]));
  assert.deepEqual(sentExact(now), [3]);
  // The stops put in another order: the end stays exact.
  await act(async () => set([now[0], now[2], now[1], now[3]]));
  assert.deepEqual(sentExact(now), [3]);
  // The start ticked too, then a stop removed.
  await click(screen.get("checkbox", "Exact spot, Start"));
  assert.deepEqual(sentExact(now), [0, 3]);
  await act(async () => set([now[0], now[1], now[3]]));
  assert.deepEqual(sentExact(now), [0, 2]);
  // Unticked: the end is no longer sent.
  await click(screen.get("checkbox", "Exact spot, End"));
  assert.deepEqual(sentExact(now), [0]);
  // A stop marked exact is never sent: only the start and the end are asked for exactly.
  assert.deepEqual(sentExact([now[0], VIA_MARKS.exact([-77.03, 38.9]), now[1]]), [0]);
});

test("a loop sends its start alone; a Rebalance Ride, which sends its start alone, never an end beyond it", () => {
  const start = VIA_MARKS.exact([-77.05, 38.889]);
  const last = VIA_MARKS.exact([-77.02, 38.9]);
  const loop = JSON.parse(routeRequestBody([start, last], "default", { dials: { loop: true } as never })) as { exact_points?: number[] };
  assert.deepEqual(loop.exact_points, [0]);
  assert.deepEqual((JSON.parse(routeRequestBody([start, last], "rebalance")) as { exact_points?: number[] }).exact_points, [0]);
  // Given outright (a saved route's quiet requests), as given.
  assert.deepEqual((JSON.parse(routeRequestBody([[-77, 38.9], [-77.1, 38.9]], "default", { exact: [1] })) as { exact_points?: number[] }).exact_points, [1]);
});
