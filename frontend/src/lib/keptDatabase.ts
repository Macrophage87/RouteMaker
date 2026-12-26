/**
 * A browser database held open for the page's life, and opened again once the connection is lost: iOS drops it after
 * the app is in the background ("Connection to Indexed Database server lost"), and every later read would fail.
 */

/** The errors of a connection that has gone: the transaction cannot start, or a request in it fails. */
const LOST: readonly string[] = ["InvalidStateError", "UnknownError"];

/** Runs `act` in a transaction on the store; run a second time on a new connection where the first was lost. */
export type WithStore = <T>(store: string, mode: IDBTransactionMode, act: (tx: IDBTransaction) => Promise<T>) => Promise<T>;

export function keptDatabase(name: string, create: (db: IDBDatabase) => void): WithStore {
  let opened: Promise<IDBDatabase> | null = null;
  const drop = (gone: Promise<IDBDatabase>) => {
    if (opened === gone) opened = null;
  };
  const open = (): Promise<IDBDatabase> => {
    if (typeof indexedDB === "undefined") return Promise.reject(new Error("no IndexedDB"));
    if (opened) return opened;
    const opening = new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open(name, 1);
      request.onupgradeneeded = () => create(request.result);
      request.onsuccess = () => {
        const db = request.result;
        db.onclose = () => drop(opening);
        db.onversionchange = () => {
          drop(opening);
          db.close();
        };
        resolve(db);
      };
      request.onerror = () => {
        drop(opening);
        reject(request.error);
      };
    });
    return (opened = opening);
  };
  return async (store, mode, act) => {
    const held = open();
    const db = await held;
    try {
      return await act(db.transaction(store, mode));
    } catch (error) {
      if (!LOST.includes((error as DOMException | null)?.name ?? "")) throw error;
      drop(held);
      return act((await open()).transaction(store, mode));
    }
  };
}

/** A request's result, as a promise. */
export function resultOf<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** Settles once a transaction is committed, or was not: a full disk can refuse it after its requests succeeded. */
export function doneOf(tx: IDBTransaction): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error ?? new DOMException("Not stored", "AbortError"));
  });
}
