import { test } from "node:test";
import assert from "node:assert/strict";
import {
  GIVE_UP_S,
  MAX_ATTEMPTS,
  MAX_IN_FLIGHT,
  MAX_WAIT_S,
  NETWORK_TIMEOUT_MS,
  Queue,
  STRESS_PROTOCOL,
  backoffMs,
  failedTiles,
  fetchTile,
  httpUrl,
  loadTile,
  protocolUrl,
  registerStressProtocol,
  reloadAfterCheck,
  retryAfterS,
  retryable,
  stressLoader,
  stressProbe,
  stressTilesAnswer,
} from "./stressProtocol.ts";

const TILE = "https://example.test/tiles/stress/14/1/2.pbf";

function answers(...replies: Array<[number, string | null]>) {
  const asked: string[] = [];
  const get = (async (url: string) => {
    asked.push(url);
    const [status, retryAfter] = replies.shift() ?? [500, null];
    const headers = new Headers();
    if (retryAfter !== null) headers.set("Retry-After", retryAfter);
    return new Response(status === 200 ? new Uint8Array([1, 2, 3]) : null, { status, headers });
  }) as unknown as typeof fetch;
  return { get, asked };
}

/** A clock that the waits move, so the give-up is tested without sleeping. */
function clock() {
  let t = 0;
  const waits: number[] = [];
  return {
    now: () => t,
    wait: async (ms: number) => {
      waits.push(ms);
      t += ms;
    },
    waits,
  };
}

const MIDDLE = () => 0.5; // no stretch: 0.5 + 0.5

test("a tile the API asks to be fetched again is, after a growing wait", async () => {
  const { get, asked } = answers([429, "1"], [503, "1"], [503, "1"], [200, null]);
  const c = clock();
  const data = await fetchTile(TILE, { get, wait: c.wait, now: c.now, random: MIDDLE, queue: new Queue(2) });
  assert.deepEqual([...new Uint8Array(data)], [1, 2, 3]);
  assert.deepEqual(c.waits, [1000, 2000, 4000]);
  assert.deepEqual(asked, [TILE, TILE, TILE, TILE]);
});

test("the wait is the longer of Retry-After and the backoff, stretched 0.5-1.5 at random", () => {
  assert.equal(backoffMs(1, 1, () => 0), 500);
  assert.equal(backoffMs(1, 1, () => 1), 1500);
  assert.equal(backoffMs(1, 3, MIDDLE), 3000);
  assert.equal(backoffMs(3, 1, MIDDLE), 4000);
  assert.equal(backoffMs(10, 1, MIDDLE), MAX_WAIT_S * 1000);
});

test("it gives up after about GIVE_UP_S of refusals, not after a fixed few tries", async () => {
  const busy = answers(...Array.from({ length: 50 }, () => [503, "1"] as [number, string]));
  const c = clock();
  await assert.rejects(
    fetchTile(TILE, { get: busy.get, wait: c.wait, now: c.now, random: MIDDLE, queue: new Queue(2) }),
  );
  const waited = c.waits.reduce((a, b) => a + b, 0);
  assert.ok(waited <= GIVE_UP_S * 1000, `waited ${waited} ms`);
  assert.ok(waited >= (GIVE_UP_S - MAX_WAIT_S * 1.5) * 1000, `gave up early, after ${waited} ms`);
  assert.ok(busy.asked.length <= MAX_ATTEMPTS && busy.asked.length >= 5, `${busy.asked.length} requests`);
});

test("never more than MAX_ATTEMPTS requests, however short the waits", async () => {
  const busy = answers(...Array.from({ length: 50 }, () => [503, "0"] as [number, string]));
  await assert.rejects(
    fetchTile(TILE, { get: busy.get, wait: async () => {}, now: () => 0, random: () => 0, queue: new Queue(2) }),
  );
  assert.equal(busy.asked.length, MAX_ATTEMPTS);
});

test("what retrying cannot fix is not retried", async () => {
  for (const status of [400, 404, 500]) {
    const once = answers([status, "1"], [200, null]);
    await assert.rejects(fetchTile(TILE, { get: once.get, wait: async () => {}, queue: new Queue(2) }));
    assert.equal(once.asked.length, 1, `${status} is not asked again`);
  }
});

test("retryable: refusals always; a server that is down only with retryDown", () => {
  for (const status of [429, 503]) {
    assert.equal(retryable(status, true), true);
    assert.equal(retryable(status, false), true);
  }
  for (const status of [502, 504, null]) {
    assert.equal(retryable(status, true), true, `${status} is waited out`);
    assert.equal(retryable(status, false), false, `${status} fails at once without retryDown`);
  }
  for (const status of [400, 404, 500]) assert.equal(retryable(status, true), false);
});

test("a server that is down (502, 504, a failed request) is waited out like a 503", async () => {
  for (const status of [502, 504]) {
    const down = answers([status, null], [200, null]);
    const c = clock();
    const data = await fetchTile(TILE, { get: down.get, wait: c.wait, now: c.now, random: MIDDLE, queue: new Queue(2) });
    assert.equal(data.byteLength, 3);
    assert.equal(down.asked.length, 2, `${status} is asked again`);
    const once = answers([status, null], [200, null]);
    await assert.rejects(fetchTile(TILE, { get: once.get, wait: async () => {}, queue: new Queue(2), retryDown: false }));
    assert.equal(once.asked.length, 1, `${status} without retryDown is not asked again`);
  }
  let calls = 0;
  const restarting = (async () => {
    calls += 1;
    if (calls < 3) throw new TypeError("Failed to fetch");
    return new Response(new Uint8Array([1]), { status: 200 });
  }) as unknown as typeof fetch;
  const c = clock();
  const data = await fetchTile(TILE, { get: restarting, wait: c.wait, now: c.now, random: MIDDLE, queue: new Queue(2) });
  assert.equal(data.byteLength, 1);
  assert.equal(calls, 3);

  // Without retryDown, the request's own error comes through.
  const gone = (async () => {
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;
  await assert.rejects(fetchTile(TILE, { get: gone, queue: new Queue(2), retryDown: false }), TypeError);
});

test("a server that stays down is given up on after about GIVE_UP_S", async () => {
  const down = (async () => {
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;
  const c = clock();
  const queue = new Queue(2);
  await assert.rejects(fetchTile(TILE, { get: down, wait: c.wait, now: c.now, random: MIDDLE, queue }), /gave up/);
  assert.ok(c.now() <= GIVE_UP_S * 1000);
  assert.equal(queue.inFlight, 0, "every failed request gave its place up");
});

test("a cancelled request is not asked again", async () => {
  const controller = new AbortController();
  let calls = 0;
  const get = (async () => {
    calls += 1;
    controller.abort();
    throw new DOMException("aborted", "AbortError");
  }) as unknown as typeof fetch;
  await assert.rejects(
    fetchTile(TILE, { get, signal: controller.signal, wait: async () => {}, queue: new Queue(2) }),
    { name: "AbortError" },
  );
  assert.equal(calls, 1);
});

test("Retry-After is read as seconds, with a default and a ceiling", () => {
  assert.equal(retryAfterS("2"), 2);
  assert.equal(retryAfterS("600"), MAX_WAIT_S);
  assert.equal(retryAfterS(null), 1);
  assert.equal(retryAfterS("soon"), 1);
  assert.equal(retryAfterS("-1"), 1);
  assert.equal(retryAfterS(""), 1);
  assert.equal(retryAfterS("   "), 1);
});

test("a page has at most MAX_IN_FLIGHT tile requests out, and a refused tile gives its place up", async () => {
  const queue = new Queue(MAX_IN_FLIGHT);
  let out = 0;
  let most = 0;
  const releases: Array<() => void> = [];
  const get = (async () => {
    out += 1;
    most = Math.max(most, out);
    await new Promise<void>((resolve) => releases.push(resolve));
    out -= 1;
    return new Response(new Uint8Array([1]), { status: 200 });
  }) as unknown as typeof fetch;
  const all = Promise.all(Array.from({ length: 6 }, () => fetchTile(TILE, { get, queue })));
  for (let i = 0; i < 6; i += 1) {
    await new Promise((r) => setTimeout(r, 5));
    releases.shift()?.();
  }
  await all;
  assert.equal(most, MAX_IN_FLIGHT);
  assert.ok(MAX_IN_FLIGHT <= 2, "a page asks for no more than the API draws for it, and one more");
  assert.equal(queue.inFlight, 0);

  // While one tile waits out its backoff, the others go ahead.
  const q2 = new Queue(1);
  const refused = answers([503, "1"], [200, null]);
  const other = answers([200, null]);
  let resumeWait = () => {};
  const waiting = fetchTile(TILE, {
    get: refused.get,
    queue: q2,
    random: MIDDLE,
    wait: () => new Promise<void>((r) => (resumeWait = r)),
  });
  await new Promise((r) => setTimeout(r, 5));
  await fetchTile(TILE, { get: other.get, queue: q2 });
  resumeWait();
  await waiting;
  assert.equal(q2.inFlight, 0);
});

test("an abandoned tile stops waiting, and leaves the queue", async () => {
  const { get, asked } = answers([429, "3"], [200, null]);
  const abort = new AbortController();
  const pending = fetchTile(TILE, { get, signal: abort.signal, random: () => 0, queue: new Queue(2) });
  setTimeout(() => abort.abort(), 20);
  await assert.rejects(pending);
  assert.equal(asked.length, 1);

  const queue = new Queue(1);
  await queue.acquire();
  const gone = new AbortController();
  const queued = queue.acquire(gone.signal);
  gone.abort();
  await assert.rejects(queued);
  queue.release();
  assert.equal(queue.inFlight, 0, "the abandoned waiter did not take the slot");
});

test("the protocol's URL carries the real one; the loader fetches it with MapLibre's cancel", async () => {
  assert.equal(protocolUrl(TILE), `${STRESS_PROTOCOL}://${TILE}`);
  assert.equal(httpUrl(protocolUrl(TILE)), TILE);
  const added: Array<[string, (p: { url: string }, a: AbortController) => Promise<{ data: ArrayBuffer }>]> = [];
  const signals: Array<AbortSignal | undefined> = [];
  const asked: string[] = [];
  const get = (async (url: string, init?: RequestInit) => {
    asked.push(url);
    signals.push(init?.signal ?? undefined);
    return new Response(new Uint8Array([1, 2, 3]), { status: 200 });
  }) as unknown as typeof fetch;
  registerStressProtocol({ addProtocol: (name, loader) => void added.push([name, loader]) }, get);
  registerStressProtocol({ addProtocol: (name, loader) => void added.push([name, loader]) }, get);
  assert.equal(added.length, 1, "registered once");
  assert.equal(added[0][0], STRESS_PROTOCOL);
  const abort = new AbortController();
  const reply = await added[0][1]({ url: protocolUrl(TILE) }, abort);
  assert.equal(reply.data.byteLength, 3);
  assert.deepEqual(asked, [TILE]);
  // The request's signal is the attempt's own (it also carries the time limit).
  assert.equal(signals[0]?.aborted, false);
});

test("MapLibre's cancel reaches a request in flight, and it is not asked again", async () => {
  let calls = 0;
  let started: () => void = () => {};
  const inFlight = new Promise<void>((resolve) => (started = resolve));
  const hang = ((_url: string, init?: RequestInit) => {
    calls += 1;
    started();
    return new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(init.signal?.reason), { once: true });
    });
  }) as unknown as typeof fetch;
  const abort = new AbortController();
  const pending = fetchTile(TILE, { get: hang, signal: abort.signal, queue: new Queue(1), wait: async () => {} });
  await inFlight;
  abort.abort();
  await assert.rejects(pending, { name: "AbortError" });
  assert.equal(calls, 1);
});

test("fetchTile: a last attempt cut by the time limit fails as a timeout, not a cancel", async () => {
  const hang = ((_url: string, init?: RequestInit) =>
    new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(init.signal?.reason), { once: true });
    })) as unknown as typeof fetch;
  await assert.rejects(fetchTile(TILE, { get: hang, retryDown: false, timeoutMs: 20, queue: new Queue(1) }), { name: "TimeoutError" });
});

test("the page's own queue caps its tile requests at MAX_IN_FLIGHT", async () => {
  // No queue passed: the default, shared by every tile the page asks for.
  let out = 0;
  let most = 0;
  const releases: Array<() => void> = [];
  const get = (async () => {
    out += 1;
    most = Math.max(most, out);
    await new Promise<void>((resolve) => releases.push(resolve));
    out -= 1;
    return new Response(new Uint8Array([1]), { status: 200 });
  }) as unknown as typeof fetch;
  const all = Promise.all(Array.from({ length: 8 }, () => fetchTile(TILE, { get })));
  for (let i = 0; i < 8; i += 1) {
    await new Promise((r) => setTimeout(r, 5));
    releases.shift()?.();
  }
  await all;
  assert.equal(most, MAX_IN_FLIGHT);
});

test("the queue lets waiters in in the order they came", async () => {
  const queue = new Queue(1);
  await queue.acquire();
  const order: number[] = [];
  const waiters = [1, 2, 3].map((n) => queue.acquire().then(() => order.push(n)));
  for (let i = 0; i < 3; i += 1) {
    queue.release();
    await new Promise((r) => setTimeout(r, 1));
  }
  await Promise.all(waiters);
  assert.deepEqual(order, [1, 2, 3]);
});

test("the availability check waits out refusals, and fails only on what retrying cannot fix", async () => {
  const origin = "https://example.test";
  const busyThenOk = answers([503, "1"], [429, "1"], [200, null]);
  const c = clock();
  assert.equal(
    await stressTilesAnswer(origin, { get: busyThenOk.get, wait: c.wait, now: c.now, random: MIDDLE, queue: new Queue(2) }),
    true,
  );
  assert.equal(busyThenOk.asked.length, 3);
  assert.match(busyThenOk.asked[0], /^https:\/\/example\.test\/tiles\/stress\/12\/\d+\/\d+\.pbf$/);
  for (const status of [404, 502]) {
    const gone = answers([status, null]);
    assert.equal(await stressTilesAnswer(origin, { get: gone.get, queue: new Queue(2) }), false);
    assert.equal(gone.asked.length, 1);
  }
});

function probeHarness(answers: boolean[]) {
  const timers: Array<{ run: () => void; ms: number }> = [];
  const events: string[] = [];
  let gone = false;
  const check = stressProbe("https://example.test", 60_000, {
    answer: async () => answers.shift() ?? false,
    add: () => events.push("add"),
    reload: () => events.push("reload"),
    report: (a) => events.push(a),
    disposed: () => gone,
    setTimer: (run, ms) => {
      const timer = { run, ms };
      timers.push(timer);
      return timer;
    },
    clearTimer: (timer) => {
      timers.splice(timers.indexOf(timer as (typeof timers)[number]), 1);
    },
  });
  return { check, timers, events, dispose: () => (gone = true) };
}

test("MapView's check: the overlay goes on when the endpoint answers, and not when it does not", async () => {
  const up = probeHarness([true]);
  await up.check.probe();
  assert.deepEqual(up.events, ["add", "available"]);
  assert.equal(up.timers.length, 0);

  const down = probeHarness([false, true]);
  await down.check.probe();
  assert.deepEqual(down.events, ["unavailable"]);
  assert.deepEqual(down.timers.map((t) => t.ms), [60_000], "asked again a minute later");
  down.timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(down.events, ["unavailable", "add", "available"]);
});

test("a check already waiting is not doubled, a cancelled one never runs, a late answer is dropped", async () => {
  const h = probeHarness([false]);
  await h.check.probe();
  h.check.later(5_000);
  assert.equal(h.timers.length, 1, "the minute's recheck is already waiting");
  h.check.cancel();
  assert.equal(h.timers.length, 0);
  h.check.later(5_000);
  assert.deepEqual(h.timers.map((t) => t.ms), [5_000]);

  const late = probeHarness([true]);
  late.dispose();
  await late.check.probe();
  assert.deepEqual(late.events, []);
});

test("reloadAfterCheck: the tiles are asked for again only when a tile failed and the endpoint answers", () => {
  assert.equal(reloadAfterCheck(true, true, Infinity, 60_000), "reload");
  assert.equal(reloadAfterCheck(true, true, 60_000, 60_000), "reload");
  assert.equal(reloadAfterCheck(true, true, 59_999, 60_000), "wait", "not twice within the gap");
  assert.equal(reloadAfterCheck(true, false, Infinity, 60_000), "none");
  assert.equal(reloadAfterCheck(false, true, Infinity, 60_000), "none");
  assert.equal(reloadAfterCheck(false, false, Infinity, 60_000), "none");
});

test("a tile that keeps failing while the endpoint answers is reloaded at most once per recheck", async () => {
  let t = 0;
  const timers: Array<{ run: () => void; ms: number }> = [];
  const events: string[] = [];
  const check = stressProbe("https://example.test", 60_000, {
    answer: async () => true,
    add: () => {},
    reload: () => events.push(`reload@${t}`),
    report: () => {},
    disposed: () => false,
    now: () => t,
    setTimer: (run, ms) => {
      timers.push({ run, ms });
      return null;
    },
  });
  check.later(5_000);
  t = 5_000;
  timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(events, ["reload@5000"]);
  check.later(5_000); // the reloaded tile failed again
  t = 10_000;
  timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(events, ["reload@5000"], "not again five seconds later");
  assert.deepEqual(timers.map((x) => x.ms), [55_000], "but when the minute is up");
  t = 65_000;
  timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(events, ["reload@5000", "reload@65000"]);
  assert.equal(timers.length, 0);
});

test("tiles that failed while the server was down are asked for again when it is back, once", async () => {
  // A Plan tab left open across a restart: tiles fail, the check finds the endpoint down, then back.
  const h = probeHarness([true, false, true, true]);
  await h.check.probe();
  assert.deepEqual(h.events, ["add", "available"], "no reload at load");
  h.check.later(5_000);
  h.check.later(5_000);
  assert.deepEqual(h.timers.map((t) => t.ms), [5_000]);
  h.timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(h.events.slice(2), ["unavailable"], "still down: nothing to reload yet");
  assert.deepEqual(h.timers.map((t) => t.ms), [60_000]);
  h.timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(h.events.slice(3), ["add", "reload", "available"]);
  // The failure was answered; a later check with no new failure does not reload again.
  await h.check.probe();
  assert.deepEqual(h.events.slice(6), ["add", "available"]);
});

test("the availability check does not wait out a server that is down", async () => {
  let calls = 0;
  const down = (async () => {
    calls += 1;
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;
  assert.equal(await stressTilesAnswer("https://example.test", { get: down, queue: new Queue(2) }), false);
  assert.equal(calls, 1);
});

test("by default the check asks the tile endpoint itself, and a 404 leaves the overlay off", async () => {
  // MERGE-TILES re-check M19: a probe that answered yes without asking passed.
  const real = globalThis.fetch;
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(url);
    return new Response(null, { status: 404 });
  }) as typeof fetch;
  try {
    const events: string[] = [];
    const check = stressProbe("https://example.test", 60_000, {
      add: () => events.push("add"),
      report: (a) => events.push(a),
      disposed: () => false,
      setTimer: () => null,
    });
    await check.probe();
    assert.deepEqual(events, ["unavailable"]);
    assert.equal(asked.length, 1);
    assert.match(asked[0], /^https:\/\/example\.test\/tiles\/stress\/12\/\d+\/\d+\.pbf$/);
  } finally {
    globalThis.fetch = real;
  }
});

test("an outage longer than one recheck is asked about again, and again, until it answers", async () => {
  // Round-1 mutant F18: a timer that did not clear itself left the check
  // waiting on nothing after its first recheck.
  const h = probeHarness([false, false, false, true]);
  await h.check.probe();
  for (let round = 1; round <= 3; round += 1) {
    assert.deepEqual(h.timers.map((t) => t.ms), [60_000], `recheck ${round} is waiting`);
    h.timers.shift()!.run();
    await new Promise((r) => setTimeout(r, 0));
  }
  assert.deepEqual(h.events, ["unavailable", "unavailable", "unavailable", "add", "available"]);
  assert.equal(h.timers.length, 0);
});

/**
 * Ride mode's kept tiles (lib/corridorStore.ts), in Maps: `tiles` of the URL's own edit generation,
 * `stale` of an older one (given only with anyRev); `riding` says whether a ride is keeping them.
 */
function keptTiles(start: Record<string, number[]> = {}, stale: Record<string, number[]> = {}, riding = true) {
  const buffer = (bytes: number[]) => new Uint8Array(bytes).buffer;
  const tiles = new Map(Object.entries(start).map(([url, bytes]) => [url, buffer(bytes)]));
  const older = new Map(Object.entries(stale).map(([url, bytes]) => [url, buffer(bytes)]));
  const kept: string[] = [];
  const read: string[] = [];
  return {
    tiles,
    kept,
    read,
    offline: {
      riding: () => riding,
      kept: async (url: string, anyRev = false) => {
        read.push(anyRev ? `${url} any` : url);
        return tiles.get(url) ?? (anyRev ? older.get(url) ?? null : null);
      },
      keep: async (url: string, data: ArrayBuffer) => {
        kept.push(url);
        tiles.set(url, data);
        return true;
      },
    },
  };
}

function counted(answer: () => Promise<Response>) {
  const calls = { n: 0 };
  const get = (async () => {
    calls.n += 1;
    return answer();
  }) as unknown as typeof fetch;
  return { get, calls };
}

test("loadTile: during a ride a tile from the network is kept; outside one nothing is kept or read", async () => {
  const k = keptTiles();
  const { get } = counted(async () => new Response(new Uint8Array([7]), { status: 200 }));
  const data = await loadTile(TILE, new AbortController().signal, get, k.offline);
  assert.deepEqual([...new Uint8Array(data)], [7]);
  assert.deepEqual(k.kept, [TILE]);
  const off = keptTiles({}, {}, false);
  await loadTile(TILE, new AbortController().signal, get, off.offline);
  assert.deepEqual(off.kept, []);
  assert.deepEqual(off.read, []);
});

test("loadTile: during a ride a kept tile answers first, with no network asked", async () => {
  const k = keptTiles({ [TILE]: [4, 5] });
  const { get, calls } = counted(async () => new Response(new Uint8Array([9]), { status: 200 }));
  const data = await loadTile(TILE, new AbortController().signal, get, k.offline);
  assert.deepEqual([...new Uint8Array(data)], [4, 5]);
  assert.equal(calls.n, 0);
});

test("loadTile: no signal, an older kept tile answers; one never kept still fails", async () => {
  const k = keptTiles({}, { [TILE]: [4, 5] });
  const dead = (async () => {
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;
  const data = await loadTile(TILE, new AbortController().signal, dead, k.offline);
  assert.deepEqual([...new Uint8Array(data)], [4, 5]);
  assert.deepEqual(k.read, [TILE, `${TILE} any`], "its own generation first, then any after the failure");
  await assert.rejects(() => loadTile(`${TILE}?other`, new AbortController().signal, dead, k.offline));
  // Without the ride's tiles (no ride), a failure is a failure, as before. A server that is down is
  // asked again outside a ride, so the back-off runs on a clock the test moves (it took ~27 s real).
  let clock = 0;
  const waits: number[] = [];
  const retry = { now: () => clock, wait: async (ms: number) => { waits.push(ms); clock += ms; } };
  await assert.rejects(() => loadTile(TILE, new AbortController().signal, dead, undefined, NETWORK_TIMEOUT_MS, retry));
  assert.ok(waits.length > 0, "it was asked again before failing");
});

test("loadTile: during a ride a request that hangs is given up after the timeout for a kept tile", async () => {
  const k = keptTiles({}, { [TILE]: [6] });
  const hang = ((_url: string, init?: RequestInit) =>
    new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
    })) as unknown as typeof fetch;
  const started = Date.now();
  const data = await loadTile(TILE, new AbortController().signal, hang, k.offline, 30);
  assert.deepEqual([...new Uint8Array(data)], [6]);
  assert.ok(Date.now() - started < 2000);
  assert.equal(NETWORK_TIMEOUT_MS, 6000);
});

test("loadTile: a tile MapLibre cancelled is not answered from the kept tiles", async () => {
  const k = keptTiles({}, { [TILE]: [4] });
  const abort = new AbortController();
  const get = (async () => {
    abort.abort();
    throw new DOMException("aborted", "AbortError");
  }) as unknown as typeof fetch;
  await assert.rejects(() => loadTile(TILE, abort.signal, get, k.offline), { name: "AbortError" });
});

test("fetchTile: a request that never answers is cut and asked again, not left holding its queue slot", async () => {
  // The owner, 2026-11-22: the stress colours went and stayed gone, "flaky and irreproducible". One stalled
  // request held a slot of the page's queue (or the check at load) for good, and no tile came after it.
  let n = 0;
  const get = ((_url: string, init?: RequestInit) => {
    n += 1;
    if (n > 1) return Promise.resolve(new Response(new Uint8Array([7]), { status: 200 }));
    return new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
    });
  }) as unknown as typeof fetch;
  const queue = new Queue(1);
  const data = await fetchTile(TILE, { get, queue, timeoutMs: 20, wait: async () => {}, random: () => 0.5 });
  assert.deepEqual([...new Uint8Array(data)], [7]);
  assert.equal(n, 2, "asked again after the cut");
  assert.equal(queue.inFlight, 0, "the slot is free");
});

test("stressTilesAnswer: a check that never answers says unavailable rather than waiting for ever", async () => {
  const hang = ((_url: string, init?: RequestInit) =>
    new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
    })) as unknown as typeof fetch;
  assert.equal(await stressTilesAnswer("https://example.test", { get: hang, timeoutMs: 20, queue: new Queue(1) }), false);
});

test("stressLoader: an AbortError MapLibre did not ask for fails the tile, so it is asked for again", async () => {
  // MapLibre drops an AbortError as its own cancel and leaves the tile loading for good, which no reload reaches:
  // the stress colors stayed gone until the app was restarted (2026-12-17).
  const cut = (async () => {
    throw new DOMException("aborted", "AbortError");
  }) as unknown as typeof fetch;
  const load = stressLoader(cut, keptTiles({}, {}, true).offline);
  await assert.rejects(
    () => load({ url: protocolUrl(TILE) }, new AbortController()),
    (error: Error) => error.name !== "AbortError",
  );
  // MapLibre's own cancel is still a cancel.
  const abort = new AbortController();
  const cancelled = (async () => {
    abort.abort();
    throw new DOMException("aborted", "AbortError");
  }) as unknown as typeof fetch;
  await assert.rejects(() => stressLoader(cancelled)({ url: protocolUrl(TILE) }, abort), { name: "AbortError" });
});

test("loadTile: a ride's request that hangs, with no kept tile, fails as a timeout, not a cancel", async () => {
  const hang = ((_url: string, init?: RequestInit) =>
    new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(init.signal!.reason), { once: true });
    })) as unknown as typeof fetch;
  await assert.rejects(() => loadTile(TILE, new AbortController().signal, hang, keptTiles().offline, 20), { name: "TimeoutError" });
});

test("failedTiles: the failed tiles of its sources are asked for again by place, once", () => {
  const asked: Array<[string, Array<{ x: number; y: number; z: number }>]> = [];
  const sources = new Set(["stress", "mass"]);
  const map = { getSource: (id: string) => (sources.has(id) ? {} : undefined), refreshTiles: (id: string, tiles: Array<{ x: number; y: number; z: number }>) => void asked.push([id, tiles]) };
  const failed = failedTiles(map, ["stress", "mass"]);
  const tile = (x: number, y: number, z: number) => ({ tileID: { canonical: { x, y, z, key: 1 } } });
  assert.equal(failed.add({ sourceId: "stress", tile: tile(1, 2, 14) }), true);
  assert.equal(failed.add({ sourceId: "stress", tile: tile(1, 2, 14) }), true, "the same tile again");
  assert.equal(failed.add({ sourceId: "stress", tile: tile(3, 4, 14) }), true);
  assert.equal(failed.add({ sourceId: "mass", tile: tile(5, 6, 13) }), true);
  assert.equal(failed.add({ sourceId: "basemap", tile: tile(7, 8, 14) }), false, "another source's tile is not its business");
  assert.equal(failed.add({}), false, "nor an error with no source");
  assert.equal(failed.retry(), 3);
  assert.deepEqual(asked, [
    ["stress", [{ x: 1, y: 2, z: 14 }, { x: 3, y: 4, z: 14 }]],
    ["mass", [{ x: 5, y: 6, z: 13 }]],
  ]);
  assert.equal(failed.retry(), 0, "forgotten once asked for");
  // A source the map no longer has is not asked.
  sources.delete("stress");
  failed.add({ sourceId: "stress", tile: tile(1, 2, 14) });
  assert.equal(failed.retry(), 0);
  assert.equal(asked.length, 2);
});

test("wake: back in view or online, a failed tile or a missing endpoint is checked now, not in a minute", async () => {
  // A phone that slept or changed networks: the tiles failed and the check found the endpoint down.
  const h = probeHarness([true, false, true]);
  await h.check.probe();
  h.check.later(5_000);
  h.timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(h.events, ["add", "available", "unavailable"]);
  assert.deepEqual(h.timers.map((t) => t.ms), [60_000]);
  h.check.wake();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(h.events.slice(3), ["add", "reload", "available"], "checked and reloaded at once");
  assert.equal(h.timers.length, 0, "the minute's recheck was dropped");

  // A tile that failed again within the minute is reloaded on waking, not after the gap.
  const again = probeHarness([true, true, true]);
  again.check.later(5_000);
  again.timers.shift()!.run();
  await new Promise((r) => setTimeout(r, 0));
  again.check.later(5_000);
  again.check.wake();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(again.events.filter((e) => e === "reload"), ["reload", "reload"]);

  // Nothing failed: waking asks nothing.
  const fine = probeHarness([true]);
  await fine.check.probe();
  fine.check.wake();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(fine.events, ["add", "available"]);
});

test("wake: a check still waiting from before the phone slept cannot undo the newer one's answer", async () => {
  // The old check hangs through a network switch; waking checks again and finds the endpoint.
  const pending: Array<(a: boolean) => void> = [];
  const events: string[] = [];
  const timers: number[] = [];
  const check = stressProbe("https://example.test", 60_000, {
    answer: () => new Promise<boolean>((resolve) => pending.push(resolve)),
    add: () => events.push("add"),
    reload: () => events.push("reload"),
    report: (a) => events.push(a),
    disposed: () => false,
    setTimer: (_run, ms) => timers.push(ms),
    clearTimer: () => {},
  });
  check.later(5_000);
  void check.probe();
  check.wake();
  pending[1](true);
  await new Promise((r) => setTimeout(r, 0));
  pending[0](false);
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(events, ["add", "reload", "available"], "the late, older answer is dropped");
  assert.deepEqual(timers, [5_000], "no minute's recheck from the stale answer");
});

test("a waiter that got its place, and the waits between attempts, leave no cancel listener behind", async () => {
  let listeners = 0;
  const signal = new AbortController().signal;
  const add = signal.addEventListener.bind(signal);
  const remove = signal.removeEventListener.bind(signal);
  signal.addEventListener = ((...args: Parameters<typeof add>) => {
    listeners += 1;
    add(...args);
  }) as typeof add;
  signal.removeEventListener = ((...args: Parameters<typeof remove>) => {
    listeners -= 1;
    remove(...args);
  }) as typeof remove;
  const queue = new Queue(1);
  await queue.acquire();
  const waiting = queue.acquire(signal);
  queue.release();
  await waiting;
  assert.equal(listeners, 0);
});
