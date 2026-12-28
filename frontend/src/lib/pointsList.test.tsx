// The panel's points list, rendered as the rider sees it (testSupport/render.ts; MERGE-SEARCH re-check R16), and Plan's
// "Exact spot" box on a point the plan moved or one pinned (Stephen 2026-12-14: "there needs to be a mechanism to force a
// point"; for vias, "Exact spot to pin, given that there's now an override").
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, useState } from "react";
import { click, render, nameOf, shown } from "../testSupport/render.ts";
import { PointsList } from "./pointsList.ts";
import { placeArea, pointRows, type PointRow } from "./geocode.ts";
import { usePointMover } from "./pointMover.ts";
import { pointRowAt } from "./planKeys.ts";
import { VIA_MARKS, EXACT_INFO } from "./pointKinds.ts";
import { routeRequestBody } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { loadLanguage, setLanguageForTest } from "./i18n.ts";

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

test("in Spanish the points and Remove are named in Spanish", async () => {
  await loadLanguage("es");
  setLanguageForTest("es");
  try {
    const points: LonLat[] = [[-77, 38.9], [-77.01, 38.91], [-77.02, 38.92]];
    const screen = await render(<PointsList rows={pointRows(points, { name: () => undefined }, false, () => false)} onRemove={noop} removeRef={noop} />);
    assert.deepEqual([...screen.container.querySelectorAll(".point-name")].map((e) => e.textContent), ["Inicio", "Parada 1", "Final"]);
    assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Quitar", "Quitar", "Quitar"]);
  } finally {
    setLanguageForTest("en");
  }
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

test("Exact spot is a box only on a row the plan moved or one pinned, named for its point, with an (i) for its one sentence", async () => {
  // Start, two via points, a stop, the end: the plan moved the start and the second via; the end is pinned.
  const points: LonLat[] = [[-77.05, 38.889], VIA_MARKS.via([-77.03, 38.895]), VIA_MARKS.via([-77.025, 38.9]), [-77.02, 38.9], [-77.007, 38.898]];
  const rows = pointRows(points, { name: () => undefined }, false, VIA_MARKS.isVia);
  const exact = { isExact: (i: number) => i === 4, shown: (i: number) => i === 0 || i === 2 || i === 4, onToggle: noop };
  const screen = await render(<PointsList rows={rows} onRemove={noop} removeRef={noop} exact={exact} />);
  const boxes = screen.all("checkbox");
  // Two via points are numbered, so no two boxes (nor Removes) read the same.
  assert.deepEqual(boxes.map(nameOf), ["Exact spot, Start", "Exact spot, Via point 2", "Exact spot, End"]);
  assert.deepEqual(boxes.map((b) => (b as HTMLInputElement).checked), [false, false, true]);
  assert.ok(screen.button("Remove Via point 1") && screen.button("Remove Via point 2"));
  // The sentence is the box's description, shown under (i).
  const info = screen.get("button", "About Exact spot, Start");
  const sentence = document.getElementById(boxes[0].getAttribute("aria-describedby")!)!;
  assert.equal(sentence.textContent, EXACT_INFO);
  assert.equal(info.getAttribute("aria-controls"), sentence.id);
  assert.equal(info.getAttribute("aria-expanded"), "false");
  assert.ok(!shown(sentence), "hidden until (i) is pressed");
  await click(info);
  assert.equal(info.getAttribute("aria-expanded"), "true");
  assert.ok(shown(sentence));
});

test("Go (no exact prop) has no Exact spot box", async () => {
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
        isExact: (i) => VIA_MARKS.isExact(points[i]),
        shown: () => true,
        onToggle: (i) => setPoints(points.map((p, k) => (k === i ? VIA_MARKS.withExact(p, !VIA_MARKS.isExact(p)) : p))),
      }}
    />
  );
}

const sentExact = (points: readonly LonLat[]) => (JSON.parse(routeRequestBody(points, "default")) as { exact_points?: number[] }).exact_points;

test("ticking Exact spot sends exact_points by the points' places, right after stops are added, put in order or removed", async () => {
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
  // A via or a stop ticked is sent by its place too, and stays with its point when another is added before it.
  await click(screen.get("checkbox", "Exact spot, Stop 1"));
  assert.deepEqual(sentExact(now), [0, 1]);
  await act(async () => set([now[0], [-77.015, 38.905], now[1], now[2]]));
  assert.deepEqual(sentExact(now), [0, 2]);
});

test("a loop sends its last point too, a stop the route rides through; a Rebalance Ride, which sends its start alone, never a point beyond it", () => {
  const start = VIA_MARKS.exact([-77.05, 38.889]);
  const last = VIA_MARKS.exact([-77.02, 38.9]);
  const loop = JSON.parse(routeRequestBody([start, last], "default", { dials: { loop: true } as never })) as { exact_points?: number[] };
  assert.deepEqual(loop.exact_points, [0, 1]);
  assert.deepEqual((JSON.parse(routeRequestBody([start, last], "rebalance")) as { exact_points?: number[] }).exact_points, [0]);
});

test("a long run of via points, as a hilly loop's, folds into one line; a few stay as rows", async () => {
  const vias: LonLat[] = Array.from({ length: 12 }, (_, i) => VIA_MARKS.via([-77.05 - i / 1000, 38.92] as LonLat));
  const points: LonLat[] = [[-77.04, 38.9], ...vias, [-77.04, 38.9]];
  const list = (shown: LonLat[], warnings?: (string | null)[]) => (
    <PointsList rows={pointRows(shown, { name: () => undefined }, true, VIA_MARKS.isVia)} warnings={warnings} onRemove={(i) => removed.push(i)} removeRef={noop} />
  );
  const removed: number[] = [];
  const screen = await render(list(points));
  assert.equal(screen.container.querySelector("summary")?.textContent, "12 via points");
  assert.equal(screen.container.querySelector("details")?.open, false);
  assert.equal(screen.container.querySelector(".points")?.children.length, 3, "the start, the fold and the finish");
  // Each via is still there to take out, its own point.
  await click(screen.container.querySelectorAll("details li button")[4]);
  assert.deepEqual(removed, [5]);
  // Delete removes the point the focus is on, folded or after the fold, and nothing on the fold's own line.
  const remove = (n: number) => screen.container.querySelectorAll("button")[n];
  assert.deepEqual([remove(0), remove(5), remove(13)].map(pointRowAt), [0, 5, 13]);
  assert.equal(pointRowAt(screen.container.querySelector("summary")), null);
  // A via with its Exact spot box stands out of the fold.
  const shownOne = { isExact: () => true, shown: (i: number) => i === 1, onToggle: noop };
  await screen.rerender(<PointsList rows={pointRows(points, { name: () => undefined }, true, VIA_MARKS.isVia)} exact={shownOne} onRemove={noop} removeRef={noop} />);
  assert.equal(screen.container.querySelector("summary")?.textContent, "11 via points");
  await screen.rerender(list([points[0], ...vias.slice(0, 5), points[13]]));
  assert.equal(screen.container.querySelector("details"), null);
  assert.equal(screen.container.querySelectorAll("li").length, 7);
});

test("a stop below folded via points drags from its own row", async () => {
  const vias: LonLat[] = Array.from({ length: 12 }, (_, i) => VIA_MARKS.via([-77.05 - i / 1000, 38.92] as LonLat));
  const points: LonLat[] = [[-77.04, 38.9], ...vias, [-77.03, 38.91], [-77.02, 38.92], [-77.04, 38.9]];
  const moves: number[][] = [];
  function List() {
    const mover = usePointMover([13, 14], (from, to) => moves.push([from, to]), points);
    return <PointsList rows={pointRows(points, { name: () => undefined }, true, VIA_MARKS.isVia)} mover={mover} slots={[13, 14]} onRemove={noop} removeRef={noop} />;
  }
  const screen = await render(<List />);
  // The rows as laid out: the start, the fold, then the two stops at 100 and 150 and the finish.
  [...screen.container.querySelector(".points")!.children].forEach((row, i) => {
    row.getBoundingClientRect = () => ({ top: i * 50, height: 50 }) as DOMRect;
  });
  const grip = screen.container.querySelector<HTMLElement>(".point-grip")!;
  const drag = (type: string, clientY: number) => act(async () => void grip.dispatchEvent(new window.PointerEvent(type, { bubbles: true, clientY, pointerId: 1, button: 0 })));
  await drag("pointerdown", 125);
  await drag("pointermove", 145);
  assert.equal(screen.container.querySelector<HTMLElement>("li[data-point='14']")!.style.transform, "", "not past the next stop's middle yet");
  await drag("pointermove", 185);
  assert.match(screen.container.querySelector<HTMLElement>("li[data-point='14']")!.style.transform, /-50px/);
  await drag("pointerup", 185);
  assert.deepEqual(moves, [[0, 1]]);
});
