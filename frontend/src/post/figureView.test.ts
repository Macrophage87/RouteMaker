// A Network and advocacy post's figures drawn live from their data (post/figureView.ts), on the page as the server
// draws them (core/network_posts.py _figure): the Image / Interactive switch, and the numbers a tap shows.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, nameOf, press, renderHtml, shown } from "../testSupport/render.ts";
import { type BinnedView, type DrawMap, type FigureView, type GeoCollection, colorFor, enhanceFigure, paintedFeatures, parseCsv, readout } from "./figureView.ts";

let ids = 0;

/** A tap on an SVG bar, which has no click() of its own. */
async function tap(el: Element): Promise<void> {
  el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
}

/** A live figure as core/network_posts.py `_figure` draws it. */
function figureHtml(view: FigureView, data: string, alt = "Chart of trips before and after"): string {
  const id = `figure-data-${++ids}`;
  const json = JSON.stringify({ view, data });
  return (
    `<figure class="photo live" data-view="${id}">` +
    '<div class="view-switch" role="group" aria-label="Show the figure as" hidden>' +
    '<button type="button" aria-pressed="true">Interactive</button><button type="button" aria-pressed="false">Image</button></div>' +
    '<div class="figure-view" hidden></div>' +
    `<a href="/network/dc/figures/0123456789abcdef.png"><img src="/network/dc/figures/0123456789abcdef.png" alt="${alt}" width="800" height="600"></a>` +
    `<figcaption>Trips gained</figcaption><script id="${id}" type="application/json">${json}</script></figure>`
  );
}

const BARS: FigureView = {
  kind: "bars",
  category: "place",
  series: [
    { key: "before", label: "Before", color: "#9ca3af" },
    { key: "after", label: "After", color: "#15803d" },
  ],
};
const CSV = 'place,before,after\n"Florida Ave NW",12,30\nCalvert St NW bridge,"1,200",1500\n';

const AREAS: BinnedView = { kind: "areas", name: "ward", value: "stress", bins: [1, 2, 3], colors: ["#1a9850", "#fee08b", "#d73027"], labels: ["Calm", "Busy", "Very busy"], extra: ["trips"] };
const WARDS = JSON.stringify({
  type: "FeatureCollection",
  features: [{ type: "Feature", properties: { ward: "Ward 1", stress: 3, trips: 684 }, geometry: { type: "Polygon", coordinates: [[[-77, 38.9], [-77.01, 38.9], [-77.01, 38.91], [-77, 38.9]]] } }],
});

test("a live chart shows by default, the switch turns to the picture and back, and a tap on a bar shows its numbers", async () => {
  const screen = await renderHtml(figureHtml(BARS, "/network/dc/files/trips.csv"));
  const figure = screen.container.querySelector<HTMLElement>("figure")!;
  const img = screen.container.querySelector("img")!;
  // Before its script: the picture, and no switch.
  assert.equal(screen.all("button", "Interactive").length, 0);
  assert.ok(shown(img));

  assert.equal(await enhanceFigure(figure, { load: async (url) => (assert.equal(url, "/network/dc/files/trips.csv"), CSV) }), true);
  const live = screen.button("Interactive");
  const still = screen.button("Image");
  assert.equal(nameOf(live.parentElement!), "Show the figure as");
  assert.equal(live.getAttribute("aria-pressed"), "true");
  assert.equal(still.getAttribute("aria-pressed"), "false");
  assert.ok(!shown(img), "the picture is put away while the chart shows");
  assert.match(screen.text(), /Tap a bar for its numbers\./);
  assert.match(screen.text(), /Before.*After/);

  // Focus alone names the bar (its label) and leaves the line under the chart as it was, so nothing is read twice.
  screen.button(/^Florida Ave NW/).focus();
  assert.match(screen.text(), /Tap a bar for its numbers\./);
  // A tap on the row's blank space, away from its bars, chooses it.
  await tap(screen.button(/^Florida Ave NW/).querySelector("rect.hit")!);
  assert.match(screen.text(), /Florida Ave NW · Before: 12 · After: 30/);
  await press(screen.button(/^Calvert St NW bridge/), "Enter");
  assert.match(screen.text(), /Calvert St NW bridge · Before: 1,200 · After: 1,500/);

  await click(still);
  assert.ok(shown(img), "Image shows the picture");
  assert.equal(still.getAttribute("aria-pressed"), "true");
  assert.equal(live.getAttribute("aria-pressed"), "false");
  assert.equal(screen.all("button", /^Florida Ave NW/).length, 0, "and puts the chart away");
  assert.match(screen.text(), /Trips gained/, "the caption stays");

  await click(live);
  assert.ok(!shown(img));
  assert.equal(screen.all("button", /^Florida Ave NW/).length, 1);
});

test("a live map is named by the figure's alt text, has its legend, and a tap shows the area's numbers", async () => {
  const screen = await renderHtml(figureHtml({ ...AREAS }, "/network/dc/files/wards.geojson", "Map of the wards by stress"));
  let tap: ((text: string) => void) | null = null;
  let resized = 0;
  const drawMap: DrawMap = (host, data, view, show) => {
    assert.equal(data.features.length, 1);
    host.textContent = "(map)";
    // What figureMap.ts does on a tap: the feature's own properties through the view's readout.
    tap = () => show(readout(data.features[0].properties, view as BinnedView));
    return { resize: () => resized++ };
  };
  const figure = screen.container.querySelector<HTMLElement>("figure")!;
  assert.equal(await enhanceFigure(figure, { load: async () => WARDS, drawMap: async () => drawMap }), true);
  // A group, not an image: it holds the map's own buttons, which an image's would hide.
  assert.equal(screen.all("group", "Map of the wards by stress").length, 1);
  assert.equal(screen.all("img", "Map of the wards by stress").length, 0);
  assert.match(screen.text(), /Calm.*Busy.*Very busy/);
  assert.match(screen.text(), /Tap an area for its numbers\./);
  tap!("");
  assert.match(screen.text(), /Ward 1 · stress: 3 · trips: 684/);
  await click(screen.button("Image"));
  await click(screen.button("Interactive"));
  assert.ok(resized >= 2, "the map fits its box again when it comes back");
});

test("a map's numbers are also a folded list under it, one row an area or dot, for the keyboard and a screen reader", async () => {
  const view: BinnedView = { kind: "points", name: "stop", value: "trips", bins: [0, 100], colors: ["#a1d99b", "#15803d"] };
  const stops = JSON.stringify({
    type: "FeatureCollection",
    features: [
      { type: "Feature", properties: { stop: "Union Station", trips: 1200 }, geometry: { type: "Point", coordinates: [-77.006, 38.897] } },
      { type: "Feature", properties: { stop: "Nowhere", trips: 5 }, geometry: null },
      { type: "Feature", properties: { stop: "Eastern Market", trips: 40 }, geometry: { type: "Point", coordinates: [-76.996, 38.884] } },
    ],
  });
  const screen = await renderHtml(figureHtml(view, "/network/dc/files/stops.geojson", "Map of trips by stop"));
  const figure = screen.container.querySelector<HTMLElement>("figure")!;
  assert.equal(await enhanceFigure(figure, { load: async () => stops, drawMap: async () => () => ({ resize() {} }) }), true);
  const numbers = screen.container.querySelector("details")!;
  assert.equal(numbers.querySelector("summary")!.textContent, "Numbers");
  assert.equal(numbers.hasAttribute("open"), false, "folded until asked for");
  const rows = [...numbers.querySelectorAll("li")].map((li) => li.textContent);
  assert.deepEqual(rows, ["Union Station · trips: 1,200", "Eastern Market · trips: 40"], "only what the map draws");
  await click(screen.button("Image"));
  assert.ok(!shown(numbers), "put away with the map");
});

test("when the data does not load or holds nothing to draw, the picture stays and no switch shows", async () => {
  for (const load of [async () => { throw new Error("offline"); }, async () => "not json", async () => '{"type":"FeatureCollection","features":[]}']) {
    const screen = await renderHtml(figureHtml(AREAS, "/network/dc/files/wards.geojson"));
    const figure = screen.container.querySelector<HTMLElement>("figure")!;
    assert.equal(await enhanceFigure(figure, { load, drawMap: async () => () => ({ resize() {} }) }), false);
    assert.equal(screen.all("button").length, 0);
    assert.ok(shown(screen.container.querySelector("img")!));
    await screen.unmount();
  }
});

test("a value takes the color of the last bin it reaches, and a CSV keeps quoted commas", () => {
  const bins = [1, 2, 3];
  const colors = ["#a", "#b", "#c"];
  assert.deepEqual([0, 1, 1.5, 2, 3, 99, "2", null, "x"].map((v) => colorFor(v, bins, colors)), ["#a", "#a", "#a", "#b", "#c", "#c", "#b", "#9ca3af", "#9ca3af"]);
  assert.deepEqual(parseCsv('a,b\r\n"x, y","say ""hi"""\n\n'), [{ a: "x, y", b: 'say "hi"' }]);
});

test("a feature with no geometry is left out before the dots are sized, so each dot keeps its own size", () => {
  const point = (stop: string, trips: number | null, at: number[] | null): GeoCollection["features"][number] => ({
    type: "Feature",
    properties: { stop, trips },
    geometry: at && { type: "Point", coordinates: at },
  });
  const view: BinnedView = { kind: "points", name: "stop", value: "trips", size: "trips", bins: [0], colors: ["#15803d"] };
  const painted = paintedFeatures(
    { type: "FeatureCollection", features: [point("Nowhere", 400, null), point("Small", 1, [-77, 38.9]), point("Big", 4, [-77.01, 38.91])] },
    view,
  );
  assert.deepEqual(
    painted.features.map((f) => [f.properties?.stop, f.properties?.__i, f.properties?.__r]),
    [["Small", 0, 11.5], ["Big", 1, 18]],
  );
});
