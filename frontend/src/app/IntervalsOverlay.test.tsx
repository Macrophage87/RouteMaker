// The Intervals layer on the map from the map's squares: what is drawn follows the view, and the layers are not taken
// off and put back as it moves (they would blink).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { Map as MapLibreMap } from "maplibre-gl";
import { render } from "../testSupport/render.ts";
import { cellSite, viewMap, waitFor } from "../testSupport/cellSite.ts";
import { IntervalsOverlay, useIntervals } from "./IntervalsOverlay.tsx";
import { INTERVALS_ARROW_LAYER, INTERVALS_LINE_LAYER, INTERVALS_UNAVAILABLE, intervalsStatusText } from "../lib/intervals.ts";

const { site } = cellSite("intervals");
globalThis.fetch = site.fetch as typeof fetch;

const view = viewMap([-77.02, 38.9], 12);
const layers = new Map<string, string>();
const changes: string[] = [];
let drawn: string[] = [];
let source: object | undefined;
const setData = (data: { features: Array<{ properties: { id: string } }> }) => void (drawn = data.features.map((f) => f.properties.id));
const map = Object.assign(view, {
  getSource: () => source,
  addSource: (_: string, s: { data: never }) => {
    source = { setData };
    setData(s.data);
  },
  getLayer: (id: string) => layers.get(id),
  addLayer: (layer: { id: string }) => {
    layers.set(layer.id, "visible");
    changes.push(`+${layer.id}`);
  },
  removeLayer: (id: string) => {
    layers.delete(id);
    changes.push(`-${id}`);
  },
  setLayoutProperty: (id: string, _: string, value: string) => void layers.set(id, value),
});
const getMap = () => map as unknown as MapLibreMap;

function Intervals({ on }: { on: boolean }) {
  const { data, status } = useIntervals(getMap, on);
  return (
    <>
      <IntervalsOverlay getMap={getMap} on={on} data={data} />
      <p role="status">{intervalsStatusText(on, status)}</p>
    </>
  );
}

test("intervals: off fetches nothing; on draws those near the view, and follows it with its layers left in place", async () => {
  const screen = await render(<Intervals on={false} />);
  assert.equal(site.asked.length, 0);
  await screen.rerender(<Intervals on />);
  await waitFor(() => assert.ok(drawn.length > 0));
  assert.ok(site.asked.length <= 4, site.asked.join());
  assert.deepEqual(changes, [`+${INTERVALS_LINE_LAYER}`, `+${INTERVALS_ARROW_LAYER}`]);
  const near = drawn;
  view.move([-80, 40.44]);
  await waitFor(() => assert.notDeepEqual(drawn, near));
  assert.equal(changes.length, 2);
  await screen.rerender(<Intervals on={false} />);
  assert.deepEqual([drawn, [...layers.values()]], [[], ["none", "none"]]);
  await screen.rerender(<Intervals on />);
  await waitFor(() => assert.ok(drawn.length > 0 && [...layers.values()].every((v) => v === "visible")));
});

test("intervals: a place whose square cannot be had says so, with what was drawn left", async () => {
  const screen = await render(<Intervals on />);
  await waitFor(() => assert.ok(drawn.length > 0));
  site.down = "";
  view.move([-79.4, 37.4]);
  await waitFor(() => assert.equal(screen.text().trim(), INTERVALS_UNAVAILABLE));
  assert.ok(drawn.length > 0);
});
