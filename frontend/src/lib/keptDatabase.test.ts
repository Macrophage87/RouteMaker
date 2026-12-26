// The browser database's writes (lib/keptDatabase.ts, lib/regionPack.ts indexedDbStore): stored only once committed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { indexedDbStore } from "./regionPack.ts";

/** A database whose requests succeed, and whose transaction then ends as `end` says. */
function database(end: (tx: any) => void) {
  const ask = (result: unknown, after?: () => void) => {
    const request: any = { result };
    setTimeout(() => {
      request.onsuccess?.();
      after?.();
    });
    return request;
  };
  const transaction = () => {
    const tx: any = { error: null };
    tx.objectStore = () => ({ put: () => ask("key", () => setTimeout(() => end(tx))) });
    return tx;
  };
  return { open: () => ask({ transaction }) };
}

test("a phone that runs out of room as the write is committed says so; one that commits it is done", async () => {
  let full = true;
  (globalThis as any).indexedDB = database((tx) => {
    if (!full) return tx.oncomplete?.();
    tx.error = new DOMException("full", "QuotaExceededError");
    tx.onabort?.();
  });
  await assert.rejects(indexedDbStore.put("a", new ArrayBuffer(1)), { name: "QuotaExceededError" });
  full = false;
  await indexedDbStore.put("a", new ArrayBuffer(1));
});
