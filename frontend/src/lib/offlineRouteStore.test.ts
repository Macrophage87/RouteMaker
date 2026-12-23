// The kept routes' database (lib/offlineRouteStore.ts), over a stand-in IndexedDB.
import { test } from "node:test";
import assert from "node:assert/strict";
import { getKept, listKept } from "./offlineRouteStore.ts";

/** One record in every store; `lose` breaks the connections open now, as iOS does with the app in the background. */
function fakeIndexedDb() {
  const state = { opens: 0, live: [] as { broken: "" | "start" | "read"; onclose?: (() => void) | null }[] };
  const later = <T,>(result: T, error: Error | null = null) => {
    const request = { result, error, onsuccess: null as null | (() => void), onerror: null as null | (() => void) };
    queueMicrotask(() => (error ? request.onerror?.() : request.onsuccess?.()));
    return request;
  };
  const lost = (name: string) => new DOMException("Connection to Indexed Database server lost", name);
  const open = () => {
    state.opens += 1;
    const connection = {
      broken: "" as "" | "start" | "read",
      onclose: null as null | (() => void),
      close() {},
      transaction() {
        if (connection.broken === "start") throw lost("InvalidStateError");
        const error = connection.broken === "read" ? lost("UnknownError") : null;
        return { objectStore: () => ({ getAll: () => later([{ id: "#a" }], error), get: () => later({ id: "#a" }, error) }) };
      },
    };
    state.live.push(connection);
    return later(connection);
  };
  return { state, factory: { open } as unknown as IDBFactory };
}

test("kept routes are read again after the phone drops the database connection", async () => {
  const { state, factory } = fakeIndexedDb();
  const had = Object.getOwnPropertyDescriptor(globalThis, "indexedDB");
  Object.defineProperty(globalThis, "indexedDB", { configurable: true, value: factory });
  try {
    assert.equal((await listKept()).length, 1);
    assert.equal((await listKept()).length, 1);
    assert.equal(state.opens, 1, "one connection while it holds");
    state.live.at(-1)!.broken = "start";
    assert.equal((await listKept()).length, 1, "a read that cannot start");
    state.live.at(-1)!.broken = "read";
    assert.equal((await getKept("#a"))?.id, "#a", "a read that fails");
    assert.equal(state.opens, 3);
    state.live.at(-1)!.onclose?.();
    assert.equal((await listKept()).length, 1);
    assert.equal(state.opens, 4, "a connection the browser closed is not used again");
  } finally {
    if (had) Object.defineProperty(globalThis, "indexedDB", had);
    else delete (globalThis as { indexedDB?: unknown }).indexedDB;
  }
});
