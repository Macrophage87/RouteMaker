import { test } from "node:test";
import assert from "node:assert/strict";
import { BASE_RETRY_MAX_MS, baseMapRetry } from "./baseMapRetry.ts";
import type { TilePlace } from "./stressProtocol.ts";

/** A map whose base map answers or not, and its clock. `asked`: when the file, or how many tiles, were asked for. */
function phone() {
  let now = 0;
  let due: { run: () => void; at: number } | null = null;
  const asked: { at: number; what: string | number }[] = [];
  const source = { url: "file", setUrl: (url: string) => void asked.push({ at: now, what: url }) };
  const map = { getSource: () => source, refreshTiles: (_: string, tiles: TilePlace[]) => void asked.push({ at: now, what: tiles.length }) };
  const retry = baseMapRetry(map, "base", { now: () => now, set: (run, ms) => (due = { run, at: now + ms }), clear: () => (due = null) });
  return {
    retry,
    asked,
    waiting: () => due !== null,
    lose: (x?: number) => retry.add({ sourceId: "base", ...(x === undefined ? {} : { tile: { tileID: { canonical: { z: 14, x, y: 1 } } } }) }),
    /** Lets the clock run; `lost` is called after each asking, as when the signal is still gone. */
    run(ms: number, lost?: () => void) {
      const end = now + ms;
      while (due && due.at <= end) {
        const { run, at } = due;
        [now, due] = [Math.max(now, at), null];
        const before = asked.length;
        run();
        if (asked.length > before) lost?.();
      }
      now = end;
    },
  };
}

test("nothing lost: online and in view again ask for nothing, and no timer runs; another source's loss is not the base map's", () => {
  const p = phone();
  p.retry.wake();
  p.retry.add({ sourceId: "stress", tile: { tileID: { canonical: { z: 1, x: 1, y: 1 } } } });
  assert.equal(p.waiting(), false);
  p.run(600_000);
  assert.deepEqual(p.asked, []);
});

test("the file lost with no word from the phone is asked for after 5 s, then ever less often, to once a minute", () => {
  const p = phone();
  p.lose();
  p.run(300_000, () => p.lose());
  assert.deepEqual(p.asked.map((a) => a.at / 1000), [5, 15, 35, 75, 135, 195, 255]);
  assert.ok(p.asked.every((a) => a.what === "file"));
  p.run(BASE_RETRY_MAX_MS);
  assert.equal(p.waiting(), false, "it came: no more");
});

test("back online the lost tiles are asked for at once, each once; a signal that comes and goes asks at most every 2 s", () => {
  const p = phone();
  p.run(10_000);
  for (const x of [1, 2, 2, 3]) p.lose(x);
  p.retry.wake();
  p.run(0);
  assert.deepEqual(p.asked, [{ at: 10_000, what: 3 }]);
  // Ten times a second for ten seconds, the same tile lost each time.
  for (let i = 0; i < 100; i += 1) {
    p.lose(1);
    p.retry.wake();
    p.run(100);
  }
  assert.ok(p.asked.length <= 6, `${p.asked.length} askings`);
  assert.ok(p.asked.slice(1).every((a) => a.what === 1));
});

test("the map closed: nothing is asked for later", () => {
  const p = phone();
  p.lose();
  p.retry.stop();
  p.run(600_000);
  assert.deepEqual(p.asked, []);
});
