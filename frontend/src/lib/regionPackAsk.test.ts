// A phone that is asked before its downloaded area is updated (lib/regionPack.ts packUpdateWay "ask") still gets the
// closed sites' squares, which are not asked about.
import { test } from "node:test";
import assert from "node:assert/strict";
import { cellSite, waitFor } from "../testSupport/cellSite.ts";
import { packOffer, refreshKeptPacks, type PackStore } from "./regionPack.ts";

const items = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), removeItem: (k: string) => void items.delete(k) },
});

test("on a phone that does not say how it is connected, the check brings every closed site's square, and the area waits for the rider", async (t) => {
  const { site } = cellSite("closed", "closed-gated", "food");
  const { layers } = await (await site.fetch("/assets/cells-test.json")).json();
  const squares = ["closed", "closed-gated"].flatMap((name) => Object.values(layers[name].cells as Record<string, string>));
  t.mock.method(globalThis, "fetch", site.fetch);
  // An area kept by the version before the squares; the list has a newer one.
  items.set("routemaker.regionPacks", JSON.stringify([{ id: "dc", name: "DC", bytes: 6, sha256: "a".repeat(64), key: "dc", buildId: "a", savedAt: 1, levelFactor: [1], levelFactors: null, area: null }]));
  const list = { build_id: "b", level_factor: [1], packs: [{ id: "dc", name: "DC", bytes: 6, sha256: "b".repeat(64), url: "/offline-packs/b/dc.json.gz" }] };
  const store: PackStore = { put: async () => assert.fail("downloaded unasked"), get: async () => null, delete: async () => undefined };
  assert.deepEqual(await refreshKeptPacks(async () => Response.json(list), store, Date.now(), null, true), []);
  assert.equal(packOffer()?.packs.length, 1);
  await waitFor(() => assert.deepEqual(site.asked, squares));
});
