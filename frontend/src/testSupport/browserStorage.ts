// The browser's storage for tests of what is kept on the phone: IndexedDB, Cache Storage and localStorage in memory,
// with only what the app's modules call. Import it before them: some look for IndexedDB as they load.

type Row = Record<string, unknown>;
/** `full`: the store whose writes are taken and then dropped, as when a transaction ends on a phone with no room left. */
export const phone: { full: string | null } = { full: null };
const databases = new Map<string, Map<string, { keyPath?: string; rows: Map<string, Row> }>>();

/** An IndexedDB request: `run` now, its result told after the caller has set onsuccess. */
function request(run: () => unknown) {
  const asked = { result: run(), onsuccess: null as null | (() => void) };
  setImmediate(() => asked.onsuccess?.());
  return asked;
}

interface Range {
  lower: string;
  upper: string;
}

function objectStore(name: string, { keyPath, rows }: { keyPath?: string; rows: Map<string, Row> }) {
  const keys = (range?: Range) => [...rows.keys()].filter((key) => !range || (key >= range.lower && key <= range.upper)).sort();
  return {
    get: (key: string) => request(() => structuredClone(rows.get(key))),
    getAll: (range?: Range) => request(() => keys(range).map((key) => structuredClone(rows.get(key)))),
    getAllKeys: (range?: Range) => request(() => keys(range)),
    count: () => request(() => rows.size),
    put: (row: Row, key?: string) => request(() => void (phone.full === name || rows.set(String(keyPath ? row[keyPath] : key), structuredClone(row)))),
    delete: (key: string) => request(() => void rows.delete(key)),
    clear: () => request(() => rows.clear()),
  };
}

const indexedDb = {
  open(name: string) {
    const stores = databases.get(name) ?? new Map();
    const made = !databases.has(name);
    databases.set(name, stores);
    const opened = {
      result: {
        createObjectStore: (store: string, { keyPath }: { keyPath?: string } = {}) => void stores.set(store, { keyPath, rows: new Map() }),
        transaction: (store: string) => {
          const tx = { objectStore: () => objectStore(store, stores.get(store)), oncomplete: null as null | (() => void) };
          setImmediate(() => tx.oncomplete?.());
          return tx;
        },
      },
      onupgradeneeded: null as null | (() => void),
      onsuccess: null as null | (() => void),
    };
    setImmediate(() => {
      if (made) opened.onupgradeneeded?.();
      opened.onsuccess?.();
    });
    return opened;
  },
};

const absolute = (url: string | { url: string }) => new URL(typeof url === "string" ? url : url.url, "http://localhost/").href;
const buckets = new Map<string, Map<string, Response>>();
const cacheStorage = {
  has: async (name: string) => buckets.has(name),
  delete: async (name: string) => buckets.delete(name),
  open: async (name: string) => {
    const kept = buckets.get(name) ?? new Map<string, Response>();
    buckets.set(name, kept);
    return {
      match: async (url: string) => kept.get(absolute(url))?.clone(),
      put: async (url: string, response: Response) => void kept.set(absolute(url), response),
      delete: async (url: string) => kept.delete(absolute(url)),
      keys: async () => [...kept.keys()].map((url) => ({ url })),
    };
  },
};

const items = new Map<string, string>();
const local = { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => void items.set(k, v), removeItem: (k: string) => void items.delete(k) };

for (const [name, value] of Object.entries({ indexedDB: indexedDb, IDBKeyRange: { bound: (lower: string, upper: string) => ({ lower, upper }) }, caches: cacheStorage, localStorage: local }))
  Object.defineProperty(globalThis, name, { configurable: true, value });

/** Everything in one store of a database, as kept. */
export function rowsOf<T>(database: string, store: string): T[] {
  return [...(databases.get(database)?.get(store)?.rows.values() ?? [])] as T[];
}

/** Put a row there as an older version of the app would have left it. */
export function putRow(database: string, store: string, row: object): void {
  const kept = databases.get(database)?.get(store);
  if (kept) kept.rows.set(String((row as Row)[kept.keyPath!]), structuredClone(row as Row));
}
