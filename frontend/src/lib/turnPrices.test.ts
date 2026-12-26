// Junction prices in the phone's search (lib/turnPrices.ts, lib/offlineRouter.ts). Synthetic networks only.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { joinSquares } from "./joinSquares.ts";
import { offlineRoute, offlineWayBack, type CorridorGraph, type OfflineWeights } from "./offlineRouter.ts";
import { readPack } from "./packReader.ts";
import { filesOf } from "../testSupport/squareMaps.ts";

const LEVELS = [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14];
const PRICED: OfflineWeights = { speedMps: 5, unpavedSpeedFactor: 0.8, walkMps: 1.3, levelFactor: [...LEVELS, 1, 1000, 800] };
const UNPRICED: OfflineWeights = { ...PRICED, levelFactor: LEVELS };
const K = 111_195 * Math.cos((38.9 * Math.PI) / 180);
const at = (eastM: number, northM: number): LonLat => [-77 + eastM / K, 38.9 + northM / 111_195];
const micro = (p: LonLat) => [Math.round(p[0] * 1e6), Math.round(p[1] * 1e6)];

type Edge = [from: number, to: number, oneway?: 1];
interface Made {
  nodes: LonLat[];
  edges: Edge[];
  turns?: object;
  border?: number;
}
/** A square's file: straight LTS 1 streets, each with a name of its own. */
function square({ nodes, edges, turns, border = 0 }: Made): Uint8Array {
  const length = ([a, b]: Edge) => Math.round(Math.hypot((nodes[a][0] - nodes[b][0]) * K, (nodes[a][1] - nodes[b][1]) * 111_195) * 10) / 10;
  const graph = { v: 1, nodes: nodes.flatMap(micro), edges: edges.flatMap((e, i) => [e[0], e[1], length(e), 2, e[2] ?? 0, i]), shapes: edges.map(() => 0), names: edges.map((_, i) => `S${i}`), places: [], place_kinds: [], border, ...(turns ? { turns } : {}) };
  return filesOf({ x: graph as unknown as CorridorGraph }).x;
}
const opened = async (...made: Made[]) => {
  const files = made.map(square);
  return (await joinSquares(files.map((f) => f.byteLength), (i) => readPack(new Uint8Array(files[i]).buffer)))!;
};
/** A price as a square has it: steps of 50 ft, and halves of a red junction (3: Avoid-rated, 4: orange). */
const price = (feet: number, extra = 0) => (feet / 50) * 8 + extra;
const move = (into: number, out: number) => into * 32 + out;
const near = (a: LonLat, b: LonLat) => Math.hypot((a[0] - b[0]) * K, (a[1] - b[1]) * 111_195) < 1;
const passes = (line: LonLat[] | undefined, p: LonLat) => !!line?.some((q) => near(q, p));

/**
 * A quiet street north (0 to 1 to 2) across a busy road at 1, and 300 m east a second one (3 to 4 to 5) that crosses it at a
 * signal, 4; streets join them at both ends. 1's stretch ends in the order of the edges: south, north, east.
 */
const [SOUTH, BUSY, NORTH, SIGNAL] = [at(0, 0), at(0, 300), at(0, 600), at(300, 300)];
const town = (moves: [number, number, number][]): Made => ({
  nodes: [SOUTH, BUSY, NORTH, at(300, 0), SIGNAL, at(300, 600)],
  edges: [[0, 1], [1, 2], [3, 4], [4, 5], [0, 3], [2, 5], [1, 4]],
  turns: { at: [1, moves.length], moves: moves.map(([a, b]) => move(a, b)), prices: moves.map((m) => m[2]), own: [] },
});
const CROSSING: [number, number, number][] = [[0, 1, price(4000, 2)], [1, 0, price(4000, 2)]];
const FROM = at(0, 100);
const TO = at(0, 500);

test("a side street into a hard crossing is left for the signal, and taken where the crossing has no price", async () => {
  const hard = await opened(town(CROSSING));
  const route = offlineRoute(hard, PRICED, FROM, TO)!;
  assert.ok(passes(route.line, SIGNAL), "round by the signal");
  assert.ok(route.distanceM > 900);
  for (const [g, w] of [[await opened({ ...town([]), turns: undefined }), PRICED], [hard, UNPRICED]] as const) {
    assert.ok(offlineRoute(g, w, FROM, TO)!.distanceM < 410, "straight over, as before there were prices");
  }
});

test("a hard crossing that is the only way is still taken", async () => {
  const only = await opened({ ...town(CROSSING), edges: [[0, 1], [1, 2]] });
  const route = offlineRoute(only, PRICED, FROM, TO)!;
  assert.ok(Math.abs(route.distanceM - 400) < 2);
  assert.ok(Math.abs(route.durationS - 80) < 1, "the price is not riding time");
});

test("the price is of the movement: the way back over the same junction may be free", async () => {
  const oneSide = await opened(town([[0, 1, price(4000, 2)]]));
  assert.ok(offlineRoute(oneSide, PRICED, FROM, TO)!.distanceM > 900);
  assert.ok(offlineRoute(oneSide, PRICED, TO, FROM)!.distanceM < 410);
});

test("the rider's stress setting weighs the crossing", async () => {
  const g = await opened(town([[0, 1, price(1600)]]));
  // Round by the signal is 800 m more, 160 s; 1,600 ft is 98 s of riding.
  assert.ok(offlineRoute(g, PRICED, FROM, TO)!.distanceM < 410);
  const calmer = { ...PRICED, levelFactor: [...LEVELS, 2, 1000, 800] };
  assert.ok(offlineRoute(g, calmer, FROM, TO)!.distanceM > 900);
});

test("only a flagged crossing makes a longer way worth its miles, as the site ranks whole routes", async () => {
  // Round by the signal is 800 m more; 4,000 ft is 1,219 m of riding, dearer whatever its flag.
  const ranked = { ...PRICED, levelFactor: [...LEVELS, 1, 1000, 800, 1] };
  const metres = async (feet: number, extra: number) => offlineRoute(await opened(town([[0, 1, price(feet, extra)]])), ranked, FROM, TO)!.distanceM;
  assert.ok((await metres(4000, 0)) < 410, "not flagged: straight over");
  for (const extra of [2, 3, 4]) assert.ok((await metres(4000, extra)) > 900, `flagged ${extra}: round by the signal`);
  // An orange one's feet are all it saves: 2,000 ft is 610 m.
  assert.ok((await metres(2000, 4)) < 410);
  // A red one's own price stands, however few its feet.
  assert.ok((await metres(2000, 2)) > 900);
});

test("a calm way far longer than the direct one is held to its miles, as the site's direct guard holds it", async () => {
  // A busy street of 1 km (LTS 3), or 5 km of quiet ones round it; a third way, 1.4 km, half busy, that only a busier setting finds.
  const nodes: LonLat[] = [at(0, 0), at(1000, 0), at(0, 2000), at(1000, 2000), at(0, 200), at(1000, 200)];
  const edges: Edge[] = [[0, 1], [0, 4], [4, 2], [2, 3], [3, 5], [5, 1], [4, 5]];
  const levels = [6, 2, 2, 2, 2, 2, 5];
  const g = await opened({ nodes, edges, turns: { at: [4, 1], moves: [move(0, 1)], prices: [price(200)], own: [] } });
  const busy = { ...g, edges: Int32Array.from(g.edges, (v, i) => (i % 6 === 3 ? levels[(i - 3) / 6] : v)) } as CorridorGraph;
  const calm = [1, 1, 1, 1, 1, 5, 9, 9, 14, 14, 28];
  const mild = [1, 1, 1, 1, 1, 1.2, 2.4, 4, 6, 6, 12];
  const direct = [1, 1, 1, 1, 1, 1, 1, 1.2, 1.4, 1.4, 2.9];
  const metres = (...busier: number[][]) => offlineRoute(busy, { ...PRICED, levelFactor: [...calm, 1, 1000, 800, 1, ...busier.flat()] }, at(-1, 1), at(1001, 1))!.distanceM;
  assert.ok(metres() > 4900, "with no busier settings sent, the calm way as it was");
  assert.ok(Math.abs(metres(mild, direct) - 1400) < 20, `${metres(mild, direct)}`);
});

test("no U-turn just past a junction stands in for the hard movement", async () => {
  // Left out of the cheap ways: straight over costs, and so does the side street, but not out along the road and back.
  const g = await opened({
    nodes: [SOUTH, BUSY, NORTH, at(20, 300)],
    edges: [[0, 1], [1, 2], [1, 3]],
    turns: { at: [1, 1], moves: [move(0, 1)], prices: [price(4000, 2)], own: [] },
  });
  const route = offlineRoute(g, PRICED, FROM, TO)!;
  assert.ok(Math.abs(route.distanceM - 400) < 2, `${route.distanceM}`);
});

test("a loop past the junction and back the way the cheapest came is found", async () => {
  // From 0 the way on, to 4, is free only when 1 is entered from 2; 2 is reached through 1 or, longer, by the loop 0-3-2.
  const g = await opened({
    nodes: [at(0, 0), at(0, 300), at(0, 400), at(-300, 200), at(300, 300)],
    edges: [[0, 1], [1, 2], [0, 3], [3, 2], [1, 4]],
    turns: { at: [1, 1], moves: [move(0, 2)], prices: [price(4000, 2)], own: [] },
  });
  const route = offlineRoute(g, PRICED, at(0, 100), at(250, 300))!;
  assert.ok(passes(route.line, at(-300, 200)) && passes(route.line, at(0, 400)), JSON.stringify(route.distanceM));
});

test("a way back on a map with prices goes round the hard crossing too", async () => {
  const planned: LonLat[] = [at(-200, 600), NORTH, at(300, 600), at(900, 600)];
  const g = await opened(town(CROSSING));
  assert.ok(passes(offlineWayBack(g, PRICED, FROM, planned, 0)?.line, SIGNAL));
  assert.ok(!passes(offlineWayBack(g, UNPRICED, FROM, planned, 0)?.line, SIGNAL));
});

test("a junction on a square's edge is priced once, whichever squares are open and in either order", async () => {
  // The junction's ends over both squares: 0 south, 1 north, 2 east. The north stretch is the second square's.
  const turns = (own: number[][]) => ({ at: [0, 2], moves: [move(0, 1), move(1, 0)], prices: [price(4000, 2), price(4000, 2)], own });
  const one: Made = { nodes: [BUSY, SOUTH, at(300, 0), SIGNAL], edges: [[1, 0], [1, 2], [2, 3], [0, 3]], turns: turns([[0, 2]]), border: 1 };
  const two: Made = { nodes: [BUSY, SIGNAL, NORTH, at(300, 600)], edges: [[0, 2], [1, 3], [2, 3]], turns: turns([[1]]), border: 2 };
  one.nodes = [BUSY, SIGNAL, SOUTH, at(300, 0)];
  one.edges = [[2, 0], [2, 3], [3, 1], [0, 1]];
  one.border = 2;
  for (const g of [await opened(one, two), await opened(two, one)]) {
    assert.equal(g.turns!.out.length, 2);
    assert.ok(offlineRoute(g, PRICED, FROM, TO)!.distanceM > 900);
  }
  // Alone, the square's own movements only: here none, as its north stretch is in the other.
  assert.equal((await opened(one)).turns, undefined);
});

test("prices this app cannot read leave the roads as they are", async () => {
  for (const turns of [null, {}, { at: [0], moves: 3 }, { at: [99, 1], moves: [1], prices: [4], own: [] }]) {
    const g = await opened({ ...town([]), turns: turns as object });
    assert.ok(offlineRoute(g, PRICED, FROM, TO)!.distanceM < 410);
  }
});

test("the search with prices finds the cheapest of every way, on random towns", async () => {
  let seed = 11;
  const random = () => (seed = (Math.imul(seed, 1103515245) + 12345) >>> 0) / 4294967296;
  let differ = 0;
  for (let round = 0; round < 60; round++) {
    const nodes: LonLat[] = [];
    for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) nodes.push(at(c * 200 + random() * 60, r * 200 + random() * 60));
    const edges: Edge[] = [];
    for (let n = 0; n < 12; n++) {
      if (n % 4 < 3 && random() < 0.9) edges.push(random() < 0.15 ? [n, n + 1, 1] : [n, n + 1]);
      if (n < 8 && random() < 0.9) edges.push(random() < 0.15 ? [n + 4, n, 1] : [n, n + 4]);
    }
    const endsAt = nodes.map((_, n) => edges.flatMap(([a, b], e) => [...(a === n ? [e * 2 + 1] : []), ...(b === n ? [e * 2] : [])]));
    const turns = { at: [] as number[], moves: [] as number[], prices: [] as number[], own: [] };
    const priced = new Map<string, number>();
    let last = 0;
    endsAt.forEach((ends, n) => {
      const here = ends.flatMap((_, i) => ends.map((__, j) => [i, j] as const)).filter(([i, j]) => i !== j && random() < 0.4);
      if (!here.length || random() < 0.3) return;
      turns.at.push(n - last, here.length);
      last = n;
      for (const [i, j] of here) {
        const feet = 50 * Math.ceil(random() * 80);
        turns.moves.push(move(i, j));
        turns.prices.push(price(feet));
        priced.set(`${ends[i]},${ends[j] ^ 1}`, feet / 3.28084 / 5);
      }
    });
    const g = await opened({ nodes, edges, turns });
    // Every way with no U-turn, a stretch ridden at most once each way, from the first edge to the last.
    const [from, to] = [0, edges.length - 1];
    const secondsOf = (e: number) => g.edges[e * 6 + 2] / 10 / 5;
    const endOf = (d: number) => edges[d >> 1][d & 1 ? 0 : 1];
    let least = Infinity;
    const walk = (d: number, cost: number, ridden: Set<number>) => {
      if (cost >= least) return;
      edges.forEach(([a, b, oneway], e) => {
        for (const next of oneway ? [e * 2] : [e * 2, e * 2 + 1]) {
          if ((next & 1 ? b : a) !== endOf(d) || next === (d ^ 1) || ridden.has(next)) continue;
          const turn = priced.get(`${d},${next}`) ?? 0;
          if (e === to) least = Math.min(least, cost + turn + secondsOf(e) / 2);
          walk(next, cost + turn + secondsOf(e), new Set([...ridden, next]));
        }
      });
    };
    const middle = (e: number): LonLat => [(nodes[edges[e][0]][0] + nodes[edges[e][1]][0]) / 2, (nodes[edges[e][0]][1] + nodes[edges[e][1]][1]) / 2];
    for (const d of edges[from][2] ? [from * 2] : [from * 2, from * 2 + 1]) walk(d, secondsOf(from) / 2, new Set([d]));
    const route = offlineRoute(g, PRICED, middle(from), middle(to));
    const costOf = (line: LonLat[]) => {
      // The route's cost read from its line: its junctions in order, the edges between them.
      const at_ = line.map((p) => nodes.findIndex((n) => near(n, p))).filter((n) => n >= 0);
      let d = edges[from][1] === at_[0] ? from * 2 : from * 2 + 1;
      let cost = secondsOf(from) / 2;
      for (let i = 0; i < at_.length; i++) {
        const next = i + 1 < at_.length ? edges.findIndex(([a, b]) => (a === at_[i] && b === at_[i + 1]) || (b === at_[i] && a === at_[i + 1])) : to;
        const out = next * 2 + (edges[next][0] === at_[i] ? 0 : 1);
        cost += (priced.get(`${d},${out}`) ?? 0) + (i + 1 < at_.length ? secondsOf(next) : secondsOf(to) / 2);
        d = out;
      }
      return cost;
    };
    assert.equal(!!route, least < Infinity, `round ${round}`);
    if (!route) continue;
    const plain = offlineRoute(g, UNPRICED, middle(from), middle(to))!;
    if (Math.abs(plain.distanceM - route.distanceM) > 1) differ++;
    assert.ok(Math.abs(costOf(route.line) - least) < 0.2, `round ${round}: ${costOf(route.line)} for ${least}`);
  }
  assert.ok(differ > 10, `the prices changed ${differ} routes`);
});

test("the search is exact where few junctions have a price: against every edge ridden each way, on random towns", async () => {
  // The way back along the cheapest way in may matter only junctions later, at one priced from the other side.
  let seed = 5;
  const random = () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  let checked = 0;
  for (let round = 0; round < 250; round++) {
    const [cols, rows] = [4 + Math.floor(random() * 3), 3 + Math.floor(random() * 3)];
    const nodes = Array.from({ length: cols * rows }, (_, n) => at((n % cols) * 200 + random() * 60, Math.floor(n / cols) * 200 + random() * 60));
    const edges: Edge[] = [];
    nodes.forEach((_, n) => {
      for (const [there, to] of [[n % cols < cols - 1, n + 1], [n + cols < nodes.length, n + cols]] as const) {
        if (there && random() < 0.8) edges.push(random() < 0.15 ? [n, to, 1] : [n, to]);
      }
    });
    if (edges.length < 3) continue;
    const endOf = (d: number) => edges[d >> 1][d & 1 ? 0 : 1];
    const directed = edges.flatMap((e, i) => (e[2] ? [i * 2] : [i * 2, i * 2 + 1]));
    const turns = { at: [] as number[], moves: [] as number[], prices: [] as number[], own: [] };
    const priced = new Map<string, number>();
    let last = 0;
    nodes.forEach((_, n) => {
      if (random() < 0.7) return;
      const ends = edges.flatMap(([a, b], e) => [...(a === n ? [e * 2 + 1] : []), ...(b === n ? [e * 2] : [])]);
      const here = ends.flatMap((_, i) => ends.map((__, j) => [i, j] as const)).filter(([i, j]) => i !== j && random() < 0.7);
      if (!here.length) return;
      turns.at.push(n - last, here.length);
      last = n;
      for (const [i, j] of here) {
        const feet = 100 * Math.ceil(random() * 100);
        turns.moves.push(move(i, j));
        turns.prices.push(price(feet));
        priced.set(`${ends[i]},${ends[j] ^ 1}`, feet / 3.28084 / 5);
      }
    });
    const g = await opened({ nodes, edges, turns });
    const secondsOf = (e: number) => g.edges[e * 6 + 2] / 10 / 5;
    const from = 0;
    // The least cost to have ridden each edge each way, worked over until none falls.
    const least = new Map<number, number>(directed.filter((d) => d >> 1 === from).map((d) => [d, secondsOf(from) / 2]));
    for (let fell = true; fell; ) {
      fell = false;
      for (const [d, cost] of least) for (const next of directed) {
        if (endOf(next ^ 1) !== endOf(d) || next === (d ^ 1)) continue;
        const there = cost + (priced.get(`${d},${next}`) ?? 0) + secondsOf(next >> 1);
        if (there < (least.get(next) ?? Infinity) - 1e-9) {
          least.set(next, there);
          fell = true;
        }
      }
    }
    const middle = (e: number): LonLat => [(nodes[edges[e][0]][0] + nodes[edges[e][1]][0]) / 2, (nodes[edges[e][0]][1] + nodes[edges[e][1]][1]) / 2];
    for (let to = 1; to < edges.length; to++) {
      const want = Math.min(...directed.filter((d) => d >> 1 === to).map((d) => (least.get(d) ?? Infinity) - secondsOf(to) / 2));
      const route = offlineRoute(g, PRICED, middle(from), middle(to));
      assert.equal(!!route, want < Infinity, `round ${round} to ${to}`);
      if (!route) continue;
      checked++;
      const met = route.line.map((p) => nodes.findIndex((n) => near(n, p))).filter((n) => n >= 0);
      let d = edges[from][1] === met[0] ? from * 2 : from * 2 + 1;
      let cost = secondsOf(from) / 2;
      met.forEach((n, i) => {
        const onward = i + 1 < met.length;
        const next = onward ? directed.find((x) => endOf(x ^ 1) === n && endOf(x) === met[i + 1])! : to * 2 + (edges[to][0] === n ? 0 : 1);
        cost += (priced.get(`${d},${next}`) ?? 0) + secondsOf(next >> 1) / (onward ? 1 : 2);
        d = next;
      });
      assert.ok(Math.abs(cost - want) < 0.2, `round ${round} to ${to}: ${cost} for ${want}`);
    }
  }
  assert.ok(checked > 3000, `${checked} trips with a way`);
});

test("LTS 3.5 a longer way adds counts against the LTS 4 it saves, as the site ranks whole routes", async () => {
  // 400 m of LTS 4 straight on, or 600 m more round it by a street of LTS 2, or of 3.5.
  const nodes = [at(0, 0), at(100, 0), at(500, 0), at(600, 0), at(100, 300), at(500, 300)];
  const edges: Edge[] = [[0, 1], [1, 2], [2, 3], [1, 4], [4, 5], [5, 2]];
  const g = await opened({ nodes, edges, turns: { at: [1, 1], moves: [move(0, 1)], prices: [price(3000)], own: [] } });
  const metres = (round: number) => {
    const levels = [2, 8, 2, 2, round, 2];
    const leveled = { ...g, edges: Int32Array.from(g.edges, (v, i) => (i % 6 === 3 ? levels[(i - 3) / 6] : v)) } as CorridorGraph;
    // LTS 4 is worth 800 m of LTS 3, and 400 m of LTS 3.5 takes 400 off it and 200 more is waived: 400 left buys no 600.
    const factors = [1, 1, 1, 1, 1, 1, 1, 1, 1.1, 1.1, 14, 1, 1000, 800, 1];
    return offlineRoute(leveled, { ...PRICED, levelFactor: factors }, at(50, 1), at(550, 1))!.distanceM;
  };
  assert.ok(Math.abs(metres(4) - 1100) < 5, `${metres(4)}`);
  assert.ok(Math.abs(metres(7) - 500) < 5, `${metres(7)}`);
});

test("with both ends on one street, a way round over a red junction does not beat riding along it", async () => {
  // Along the busy street 900 m; round by the quiet one 1,300 m, cheaper only while its red junction is not counted.
  const g = await opened({
    nodes: [at(0, 0), at(1000, 0), at(0, 100), at(1000, 100)],
    edges: [[0, 1], [0, 2], [2, 3], [3, 1]],
    turns: { at: [2, 1], moves: [move(0, 1)], prices: [price(4000, 2)], own: [] },
  });
  const busy = { ...g, edges: Int32Array.from(g.edges, (v, i) => (i === 3 ? 8 : v)) } as CorridorGraph;
  const ranked = (levels: number[]) => ({ ...PRICED, levelFactor: levels });
  assert.ok(offlineRoute(busy, ranked(LEVELS), at(50, 0), at(950, 0))!.distanceM > 1200, "round, with no prices");
  assert.ok(Math.abs(offlineRoute(busy, ranked([...LEVELS, 1, 1095, 818, 1]), at(50, 0), at(950, 0))!.distanceM - 900) < 2);
});
