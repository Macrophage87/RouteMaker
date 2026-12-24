// The browser's Web Locks for tests (lib/offlineKeep.ts keptLocks).
import type { LockManagerLike } from "../lib/offlineKeep.ts";

/** Web Locks for one name: shared holders together, an exclusive one alone, granted in request order. */
export function fakeLockManager(): LockManagerLike {
  let shared = 0;
  let exclusive = false;
  const queue: { mode: "shared" | "exclusive"; start: () => void }[] = [];
  const pump = () => {
    while (queue.length) {
      const next = queue[0];
      if (next.mode === "exclusive" ? shared > 0 || exclusive : exclusive) return;
      if (next.mode === "exclusive") exclusive = true;
      else shared += 1;
      queue.shift();
      next.start();
    }
  };
  return {
    request<T>(_name: string, { mode }: { mode: "shared" | "exclusive" }, callback: () => Promise<T>): Promise<T> {
      return new Promise<T>((resolve, reject) => {
        queue.push({
          mode,
          start: () =>
            void callback()
              .then(resolve, reject)
              .finally(() => {
                if (mode === "exclusive") exclusive = false;
                else shared -= 1;
                pump();
              }),
        });
        pump();
      });
    },
  };
}
