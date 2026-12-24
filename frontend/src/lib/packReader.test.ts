// A kept map for no signal read into typed arrays (lib/packReader.ts): the same numbers, routes and ways back as
// JSON.parse's plain arrays gave, any other layout still read, and a damaged one refused.
import { test } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import type { LonLat } from "./geo.ts";
import { EDGE_FIELDS, GRAPH_DEG, offlineRoute, offlineWayBack, type CorridorGraph, type OfflineWeights } from "./offlineRouter.ts";
import { readPack } from "./packReader.ts";

const WEIGHTS: OfflineWeights = { speedMps: 5, unpavedSpeedFactor: 0.8, walkMps: 1.3, levelFactor: [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14] };

function randomly(seed: number): () => number {
  let s = seed;
  return () => (s = (Math.imul(s, 1103515245) + 12345) >>> 0) / 4294967296;
}

/** An untidy network of `side` by `side` nodes: loops, two roads between the same nodes, no length, one-way, no name. */
function network(side: number, random: () => number) {
  const whole = (n: number) => Math.floor(random() * n);
  const nodes: number[] = [];
  for (let y = 0; y < side; y++) for (let x = 0; x < side; x++) nodes.push(-77_050_000 + x * 1500 + whole(900), 38_900_000 + y * 1200 + whole(700));
  const edges: number[] = [];
  const shapes: (number[] | 0)[] = [];
  const road = (a: number, b: number) => {
    edges.push(a, b, whole(20) ? whole(4000) / 10 : 0, 2 + whole(9), whole(16), whole(12) - 1);
    const inner = Array.from({ length: whole(4) }, () => [nodes[a * 2] + whole(1500), nodes[a * 2 + 1] + whole(1200)]).flat();
    shapes.push(inner.length ? inner : 0);
  };
  for (let n = 0; n < side * side; n++) {
    if ((n + 1) % side && random() < 0.8) road(n, n + 1);
    if (n + side < side * side && random() < 0.8) road(n + side, n);
    if (random() < 0.05) road(n, n);
    if (random() < 0.05) road(n, whole(side * side));
  }
  return { v: 1, nodes, edges, shapes, names: Array.from({ length: 11 }, (_, i) => `Straße ${i}`), places: [["Café", 0, 1, 2]], place_kinds: ["food"] };
}

const zipped = (text: string) => new Uint8Array(gzipSync(text)).buffer;
const plain = (text: string) => JSON.parse(text) as CorridorGraph;

test("the server's layout: every number, name and place as JSON.parse reads it", async () => {
  // Over a block of each list, and several of the unzipped stream's pieces, so numbers fall across both.
  const from = network(130, randomly(5));
  const g = await readPack(zipped(JSON.stringify(from)));
  assert.ok(g?.points && g.shapeAt && g.edges instanceof Int32Array && g.edges.length > 65_536);
  assert.deepEqual(Array.from(g.nodes), from.nodes);
  assert.deepEqual(Array.from(g.edges, (v, i) => (i % EDGE_FIELDS === 2 ? v / 10 : v)), from.edges);
  assert.deepEqual(from.shapes.map((_, e) => Array.from(g.points!.subarray(g.shapeAt![e], g.shapeAt![e + 1]))), from.shapes.map((s) => s || []));
  const { names, places, place_kinds } = g as typeof g & { places: unknown; place_kinds: unknown };
  assert.deepEqual({ names, places, place_kinds }, { names: from.names, places: from.places, place_kinds: from.place_kinds });
});

test("lengths as Python writes them (87.0) are the same lengths", async () => {
  const g = await readPack(zipped('{"v":1,"nodes":[0,0,-1000,0],"edges":[0,1,87.0,2,0,-1,1,0,87.3,2,0,-1],"shapes":[0,[-500,3]],"names":[]}'));
  assert.deepEqual([g?.edges[2], g?.edges[8]], [870, 873]);
  assert.deepEqual(Array.from(g?.points ?? []), [-500, 3]);
});

test("routes and ways back are the same over either form", async () => {
  let routes = 0;
  let back = 0;
  for (let seed = 1; seed <= 60; seed++) {
    const random = randomly(seed);
    const text = JSON.stringify(network(9, random));
    const a = plain(text);
    const b = await readPack(zipped(text));
    assert.ok(b?.points);
    const place = (): LonLat => [(-77_050_000 + random() * 12_000) * GRAPH_DEG, (38_900_000 + random() * 9600) * GRAPH_DEG];
    for (let i = 0; i < 12; i++) {
      const [from, to, rider] = [place(), place(), place()];
      const route = offlineRoute(a, WEIGHTS, from, to);
      assert.deepEqual(offlineRoute(b, WEIGHTS, from, to), route);
      if (!route) continue;
      routes++;
      const way = offlineWayBack(a, WEIGHTS, rider, route.line, route.distanceM / 4);
      assert.deepEqual(offlineWayBack(b, WEIGHTS, rider, route.line, route.distanceM / 4), way);
      if (way) back++;
    }
  }
  assert.ok(routes > 300 && back > 100, `${routes} routes, ${back} ways back`);
});

test("any other layout is read as before: spaces, another order, no shapes, a length finer than a tenth", async () => {
  const { v, nodes, edges, shapes, names } = network(5, randomly(3));
  const fine = edges.slice();
  fine[2] = 87.25;
  for (const text of [
    JSON.stringify({ v, nodes, edges, shapes, names }, null, 1),
    JSON.stringify({ names, shapes, edges, nodes, v }),
    JSON.stringify({ v, nodes, edges, names }),
    JSON.stringify({ v, nodes, edges: fine, shapes, names }),
    JSON.stringify({ v, nodes: nodes.concat(3_000_000_000, 0), edges, shapes, names }),
  ]) {
    assert.deepEqual(await readPack(zipped(text)), plain(text));
  }
});

test("a network a search could go wrong on is refused, whichever way it is read", async () => {
  const { nodes, edges, shapes, names } = network(5, randomly(4));
  const count = nodes.length / 2;
  const at = (i: number, value: number | string) => `[${edges.map((e, k) => (k === i ? value : e)).join()}]`;
  for (const bad of [at(2, -5), at(2, "1e999"), at(0, count), at(1, -1), at(1, 4_294_967_296), at(0, 0.5), "[0,1,5]"]) {
    const list = (value: unknown) => JSON.stringify(value);
    assert.equal(await readPack(zipped(`{"v":1,"nodes":${list(nodes)},"edges":${bad},"shapes":${list(shapes)},"names":${list(names)}}`)), null, bad.slice(0, 60));
    assert.equal(await readPack(zipped(`{"v":1,"edges":${bad},"nodes":${list(nodes)},"names":${list(names)}}`)), null, `plain: ${bad.slice(0, 60)}`);
  }
  assert.equal(await readPack(zipped(JSON.stringify({ v: 2, nodes, edges, shapes, names }))), null, "a later version");
  await assert.rejects(readPack(zipped('{"v":1,"nodes":[0,0,1')), "cut short");
});
