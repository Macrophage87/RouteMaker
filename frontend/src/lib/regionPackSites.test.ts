// A downloaded area (lib/regionPack.ts) brings the closed sites' squares (lib/cellStore.ts), which the map draws with
// no signal, for the service worker to keep.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { cellSite, waitFor } from "../testSupport/cellSite.ts";
import { downloadPack, keepCurrent, type PackList, type PackStore } from "./regionPack.ts";

const items = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), removeItem: (k: string) => void items.delete(k) },
});

test("once an area is in, every closed site's square is asked for; those that fail do not fail it, and are asked for again when the maps are next checked", async (t) => {
  const { site } = cellSite("closed", "closed-gated", "food");
  const { layers } = await (await site.fetch("/assets/cells-test.json")).json();
  const squares = ["closed", "closed-gated"].flatMap((name) => Object.values(layers[name].cells as Record<string, string>).map((file) => `/assets/${file}`));
  const asked: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: string) => {
    if (url.includes("/cell-")) asked.push(url);
    return site.fetch(url);
  });
  const bytes = Buffer.from("a pack");
  const pack = { id: "dc", name: "DC", bytes: bytes.length, sha256: createHash("sha256").update(bytes).digest("hex"), url: "/offline-packs/b/dc.json.gz", area: null, replaces: [] };
  const list: PackList = { buildId: "b", packs: [pack], levelFactor: [1], levelFactors: null, box: null };
  const store: PackStore = { put: async () => undefined, get: async () => null, delete: async () => undefined };

  keepCurrent(list, undefined, store);
  site.down = "cell-closed-gated-";
  assert.equal(await downloadPack(pack, list, async () => new Response(bytes), store), "kept");
  await waitFor(() => assert.equal(asked.length, squares.length));
  assert.deepEqual(asked, squares);

  site.down = null;
  asked.length = 0;
  keepCurrent(list, undefined, store);
  await waitFor(() => assert.deepEqual(asked, squares.filter((url) => url.includes("-gated-"))));
});
