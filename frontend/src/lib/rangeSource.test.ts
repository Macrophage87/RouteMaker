import assert from "node:assert/strict";
import { test, type TestContext } from "node:test";
import { EtagMismatch } from "pmtiles";
import { RangeSource, SILENCE_MS } from "./rangeSource.ts";

const FILE = Uint8Array.from({ length: 200 }, (_, i) => i);
/** A server of FILE; `body` answers in its place. `asked`: each request's address and range. */
function server(t: TestContext, body?: (signal: AbortSignal) => BodyInit | Promise<Response>, tag = '"v1"', status = 206) {
  const asked: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    const range = new Headers(init.headers).get("range")!;
    asked.push(`${url} ${range}`);
    const [from, to] = range.slice(6).split("-").map(Number);
    const answer = body?.(init.signal!);
    if (answer instanceof Promise) return answer;
    return new Response(answer ?? FILE.slice(from, to + 1), { status, headers: { ETag: tag } });
  });
  return asked;
}
const turn = () => new Promise((done) => setImmediate(done));

test("each range is asked for under an address of its own, so none waits for another in the browser's cache", async (t) => {
  const asked = server(t);
  const file = new RangeSource("/map");
  const [a, b] = await Promise.all([file.getBytes(0, 4), file.getBytes(100, 2)]);
  assert.deepEqual([[...new Uint8Array(a.data)], [...new Uint8Array(b.data)], a.etag], [[0, 1, 2, 3], [100, 101], '"v1"']);
  assert.deepEqual(asked, ["/map?bytes=0-3 bytes=0-3", "/map?bytes=100-101 bytes=100-101"]);
});

test("a request that never answers fails after the silence limit, as a failure the map asks again for", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  server(t, (signal) => new Promise((_, lose) => signal.addEventListener("abort", () => lose(signal.reason))));
  const asked = new RangeSource("/map").getBytes(0, 4);
  const failed = assert.rejects(asked, { name: "TimeoutError" });
  t.mock.timers.tick(SILENCE_MS);
  await failed;
});

test("a slow answer that keeps coming is not cut; one that stops partway is", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let send!: ReadableStreamDefaultController;
  server(t, (signal) => new ReadableStream({ start: (to) => ((send = to), signal.addEventListener("abort", () => to.error(signal.reason))) }));
  const file = new RangeSource("/map");
  const drip = async (bytes: number[]) => {
    for (const byte of bytes) {
      await turn();
      t.mock.timers.tick(SILENCE_MS - 1);
      send.enqueue(Uint8Array.of(byte));
    }
    await turn();
  };
  const slow = file.getBytes(0, 4);
  await drip([7, 8, 9, 10]);
  send.close();
  assert.deepEqual([...new Uint8Array((await slow).data)], [7, 8, 9, 10]);
  const failed = assert.rejects(file.getBytes(0, 4), { name: "TimeoutError" });
  await drip([7]);
  t.mock.timers.tick(SILENCE_MS);
  await failed;
});

test("the map's own cancel stays one", async (t) => {
  server(t, (signal) => new Promise((_, lose) => signal.addEventListener("abort", () => lose(signal.reason))));
  const map = new AbortController();
  const failed = assert.rejects(new RangeSource("/map").getBytes(0, 4, map.signal), { name: "AbortError" });
  map.abort();
  await failed;
});

test("a file replaced since its header was read is said to be; a whole file or a refusal in place of a range is a failure", async (t) => {
  server(t, undefined, '"v2"');
  await assert.rejects(new RangeSource("/map").getBytes(0, 4, undefined, '"v1"'), EtagMismatch);
  t.mock.restoreAll();
  for (const status of [200, 403, 502]) {
    server(t, undefined, '"v1"', status);
    await assert.rejects(new RangeSource("/map").getBytes(0, 4), new RegExp(String(status)));
    t.mock.restoreAll();
  }
});
