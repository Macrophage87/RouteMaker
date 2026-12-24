// What Keep for offline fetches beside the tiles (lib/offlineKeep.ts), with its own walk along the route: the map's
// labels and icons, then the squares of the map data (lib/cellStore.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { cellSite } from "../testSupport/cellSite.ts";
import { setCorridorStyle } from "./corridorStore.ts";
import { keepRoute, setKeptDeps, type KeptStore } from "./offlineKeep.ts";

test("keeping a route asks for the labels and icons, then the squares along it, before any tile", async (t) => {
  t.mock.method(Math, "random", () => 0);
  const kept = new Set<string>();
  setKeptDeps({
    store: {
      listKeptOrThrow: async () => [],
      putKept: async () => undefined,
      rewriteKept: async () => undefined,
      hasTile: async (url: string) => kept.has(url),
      putTile: async (url: string) => void kept.add(url),
    } as unknown as KeptStore,
  });
  setCorridorStyle("/basemap/fonts/{fontstack}/{range}.pbf", "/basemap/sprites/v4/light", ["Atkinson"], () => "/tiles/stress/{z}/{x}/{y}.pbf");
  const { site } = cellSite("closed", "closed-gated", "food");
  const asked: string[] = [];
  const stop = new AbortController();
  t.mock.method(globalThis, "fetch", async (input: string | URL | Request) => {
    const url = String(input instanceof Request ? input.url : input);
    asked.push(url);
    if (url.includes("/assets/")) return site.fetch(url);
    // The tiles are next: enough.
    if (!/fonts|sprites/.test(url)) stop.abort();
    return new Response("x");
  });
  await keepRoute({ plan: "#a", title: "A", distanceM: 100, answer: null, line: [[-77.03, 38.9], [-77.03, 38.901]] }, stop.signal);
  const kinds = asked.map((url) => (/fonts|sprites/.test(url) ? "style" : url.includes("/assets/cells-") ? "manifest" : /cell-(.*)-\d+-\d+-/.exec(url)?.[1] ?? "tile"));
  assert.deepEqual(kinds.filter((kind, i) => kind !== kinds[i - 1]), ["style", "manifest", "closed", "closed-gated", "food", "tile"]);
});
