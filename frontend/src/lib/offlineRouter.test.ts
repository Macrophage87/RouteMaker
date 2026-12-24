// The way back found on the phone with no signal (lib/offlineRouter.ts). Synthetic networks only, never a ride.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import {
  CORRIDOR_GRAPH_VERSION,
  EDGE_FIELDS,
  EDGE_ONEWAY,
  GRAPH_DEG,
  movementFor,
  offlineRoute,
  offlineWayBack,
  readableGraph,
  type CorridorGraph,
  type OfflineWeights,
} from "./offlineRouter.ts";

const LAT = 38.9;
const LON = -77.0;
const M_LAT = 1 / 111_195;
const M_LON = 1 / (111_195 * Math.cos((LAT * Math.PI) / 180));
const at = (eastM: number, northM: number): LonLat => [LON + eastM * M_LON, LAT + northM * M_LAT];

/** Weights like a calm ride's: LTS 3 five times its time, LTS 4 twenty (index = level x 2). */
const CALM: OfflineWeights = { speedMps: 5, unpavedSpeedFactor: 0.8, walkMps: 1.3, levelFactor: [1, 1, 1, 1, 1.1, 1.5, 5, 8, 20, 30, 40] };

/**
 * A grid of streets 200 m apart, `cols` x `rows` nodes, all LTS 1 (level 2) unless `level` says otherwise for an
 * edge "from-to". Names: east-west streets "Row N", north-south "Col N".
 */
function grid(cols: number, rows: number, level: (from: number, to: number) => number = () => 2, flags: (from: number, to: number) => number = () => 0): CorridorGraph {
  const nodes: number[] = [];
  const id = (c: number, r: number) => r * cols + c;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const p = at(c * 200, r * 200);
    nodes.push(Math.round(p[0] / GRAPH_DEG), Math.round(p[1] / GRAPH_DEG));
  }
  const names: string[] = [];
  const name = (n: string) => (names.includes(n) ? names.indexOf(n) : names.push(n) - 1);
  const edges: number[] = [];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    if (c + 1 < cols) edges.push(id(c, r), id(c + 1, r), 200, level(id(c, r), id(c + 1, r)), flags(id(c, r), id(c + 1, r)), name(`Row ${r}`));
    if (r + 1 < rows) edges.push(id(c, r), id(c, r + 1), 200, level(id(c, r), id(c, r + 1)), flags(id(c, r), id(c, r + 1)), name(`Col ${c}`));
  }
  return { v: CORRIDOR_GRAPH_VERSION, nodes, edges, names };
}

// The planned line runs along Row 0, east, 0 to 1,000 m.
const PLANNED: LonLat[] = [at(0, 0), at(1000, 0)];

test("a network of another version or shape is not read", () => {
  assert.equal(readableGraph(grid(2, 2)), true);
  assert.equal(readableGraph({ ...grid(2, 2), v: 99 }), false);
  assert.equal(readableGraph({ ...grid(2, 2), edges: [1, 2, 3] }), false);
  assert.equal(readableGraph(null), false);
});

test("off the route two blocks north, the way back turns and rejoins the planned line ahead", () => {
  const g = grid(6, 4);
  // On Col 1, 400 m north of the line, the rider's progress 200 m.
  const way = offlineWayBack(g, CALM, at(200, 390), PLANNED, 200);
  assert.ok(way);
  assert.ok(way.joinAtM >= 300, `joins ahead, at ${way.joinAtM}`);
  assert.ok(way.distanceM < 1200, `short, ${way.distanceM}`);
  const end = way.line[way.line.length - 1];
  assert.ok(Math.abs(end[1] - LAT) < 1e-5, "ends on the planned line");
  assert.ok(way.turns.length >= 1);
  assert.equal(way.startStreet, "Col 1");
});

test("the way back avoids a stressful street where a calm one is near", () => {
  // Col 1 and Col 2 between rows 0 and 2 are LTS 4 (level 8); Col 3 is calm.
  const busy = new Set(["1-7", "7-13", "2-8", "8-14"]);
  const g = grid(6, 4, (a, b) => (busy.has(`${a}-${b}`) ? 8 : 2));
  const way = offlineWayBack(g, CALM, at(200, 400), PLANNED, 0);
  assert.ok(way);
  assert.equal(way.worstLevel2, 2, "rides only LTS 1");
  // With a ride that does not mind traffic, the busy street is straight down.
  const any: OfflineWeights = { ...CALM, levelFactor: CALM.levelFactor.map(() => 1) };
  const direct = offlineWayBack(g, any, at(200, 400), PLANNED, 0);
  assert.ok(direct);
  assert.ok(direct.distanceM < way.distanceM);
});

test("a one-way street is not ridden against its direction", () => {
  // Col 1 from row 2 down to row 0 is one-way north only (from its lower node to its upper).
  const g = grid(4, 3, () => 2, (a, b) => (b - a === 4 && a % 4 === 1 ? EDGE_ONEWAY : 0));
  const way = offlineWayBack(g, CALM, at(200, 400), PLANNED, 0);
  assert.ok(way);
  // Rides Col 0 or Col 2 down, never south on Col 1.
  const usesCol1Down = way.line.some((p, i) => i > 0 && Math.abs(p[0] - at(200, 0)[0]) < 1e-6 && way.line[i - 1][1] - p[1] > 1e-5 && Math.abs(way.line[i - 1][0] - p[0]) < 1e-6);
  assert.equal(usesCol1Down, false);
});

test("a stretch marked closed is never ridden, and with no other way there is no way back", () => {
  const g = grid(6, 4);
  const onRow0 = (line: LonLat[], from: number, to: number) =>
    line.slice(1).some((p, i) => {
      const [a, b] = [line[i], p].map((q) => (q[0] - LON) / M_LON).sort((x, y) => x - y);
      return Math.abs(p[1] - LAT) < 1e-6 && Math.abs(line[i][1] - LAT) < 1e-6 && b > from && a < to;
    });
  // On Row 0 at 180 m, closed from 210 to 360 m: Col 1 at 200 m, just before it, stays open.
  const closed = [[at(210, 0), at(360, 0)]];
  assert.ok(onRow0(offlineWayBack(g, CALM, at(180, 0), PLANNED, 360)!.line, 211, 359), "unmarked, straight on");
  const round = offlineWayBack(g, CALM, at(180, 0), PLANNED, 360, closed);
  assert.ok(round);
  assert.ok(!onRow0(round.line, 211, 359), "round it");
  assert.equal(round.turns[0].street, "Col 1");
  assert.ok(round.joinAtM >= 460);
  // Mid-block with the closed stretch ahead: back the way the rider came. Already in it: the same.
  for (const east of [270, 320]) {
    const back = offlineWayBack(g, CALM, at(east, 0), PLANNED, 450, [[at(300, 0), at(450, 0)]]);
    assert.ok(back && !onRow0(back.line, 325, 449), String(east));
  }
  // One street and nothing beside it.
  assert.equal(offlineWayBack(grid(6, 1), CALM, at(180, 0), PLANNED, 360, closed), null);
  // A road over or under it, with no junction there, stays open.
  const over: CorridorGraph = { ...grid(6, 1), names: ["Row 0", "Bridge"] };
  over.nodes = [...Array.from(over.nodes), ...[at(180, -150), at(300, -150), at(300, 150), at(1000, 150)].flatMap((p) => p.map((d) => Math.round(d / GRAPH_DEG)))];
  over.edges = [...Array.from(over.edges), 0, 6, 235, 2, 0, 1, 6, 7, 120, 2, 0, 1, 7, 8, 300, 2, 0, 1, 8, 9, 700, 2, 0, 1, 9, 5, 150, 2, 0, 1];
  assert.ok(offlineWayBack(over, CALM, at(180, 0), PLANNED, 360, closed));
});

test("too far from any road, or past the end of the line, there is no way back", () => {
  const g = grid(3, 3);
  assert.equal(offlineWayBack(g, CALM, at(200, 2000), PLANNED, 0), null);
  assert.equal(offlineWayBack(g, CALM, at(200, 200), PLANNED, 950), null);
});

test("turns are named by their angle", () => {
  assert.equal(movementFor(10), null);
  assert.equal(movementFor(45), "bear_right");
  assert.equal(movementFor(-45), "bear_left");
  assert.equal(movementFor(90), "right");
  assert.equal(movementFor(-90), "left");
  assert.equal(movementFor(175), "uturn");
});

test("every edge in the test network has EDGE_FIELDS values", () => {
  assert.equal(grid(3, 3).edges.length % EDGE_FIELDS, 0);
});

test("a rider on a junction hears no made-up first turn, and bad input finds nothing", () => {
  const g = grid(6, 4);
  // Exactly on the node at Col 1, Row 2.
  const way = offlineWayBack(g, CALM, at(200, 400), PLANNED, 0);
  assert.ok(way);
  assert.ok(way.turns.every((turn) => turn.atM >= 10));
  // The way it sets off is named instead: off a junction onto Row 2 east, or down a column south.
  assert.ok(way.startStreet === "Row 2" ? Math.abs(way.startBearingDeg - 90) < 5 : Math.abs(way.startBearingDeg - 180) < 5, `${way.startStreet} ${way.startBearingDeg}`);
  assert.equal(offlineWayBack(g, CALM, at(200, 400), PLANNED, Number.NaN), null);
  assert.equal(offlineWayBack(g, CALM, [Number.NaN, LAT], PLANNED, 0), null);
});

test("a large network and a long route stay quick: the join is looked for only near the line ahead", () => {
  // 40,000 nodes (200 x 200 streets, 200 m apart) and a 3,000-point line along Row 0: the release review's case,
  // 10.5 s on a desktop before the line was windowed and gridded. A phone is several times slower, on the main thread.
  const g = grid(200, 200);
  const line: LonLat[] = Array.from({ length: 3000 }, (_, i) => at((i * 39_800) / 2999, 0));
  const started = performance.now();
  const way = offlineWayBack(g, CALM, at(20_000, 590), line, 19_000);
  const took = performance.now() - started;
  assert.ok(way, "a way back is found");
  assert.ok(way.joinAtM > 19_000 && way.joinAtM < 19_000 + 100 + 8000, `${way.joinAtM}`);
  assert.ok(took < 500, `${Math.round(took)} ms`);
});

// ---- Go with no signal: a new route from a place to a place (offlineRoute) ----------------------------------------

test("a route from one corner of the grid to the other: cheapest length, ends on the road by the place, turns said", () => {
  const g = grid(6, 4);
  const route = offlineRoute(g, CALM, at(0, 0), at(1000, 600));
  assert.ok(route);
  // Any staircase across the grid is 1,600 m.
  assert.ok(Math.abs(route.distanceM - 1600) < 2, `${route.distanceM}`);
  const end = route.line[route.line.length - 1];
  assert.ok(Math.abs(end[0] - at(1000, 600)[0]) < 1e-5 && Math.abs(end[1] - at(1000, 600)[1]) < 1e-5);
  assert.ok(route.turns.length >= 1);
  assert.ok(route.durationS > 300 && route.durationS < 340, `${route.durationS}`);
  assert.deepEqual(route.spans.map((s) => s.level2), [2]);
});

test("a route keeps off a stressful street where a calm one is near, and its spans say the levels ridden", () => {
  // Row 0 from Col 1 to Col 4 is LTS 4 (level 8); Row 1 is calm.
  const busy = new Set(["0-1", "1-2", "2-3", "3-4", "4-5"]);
  const g = grid(6, 4, (a, b) => (busy.has(`${a}-${b}`) ? 8 : 2));
  const calm = offlineRoute(g, CALM, at(0, 0), at(1000, 0));
  assert.ok(calm);
  assert.equal(calm.worstLevel2, 2);
  assert.ok(calm.distanceM > 1300, "around by Row 1");
  const any: OfflineWeights = { ...CALM, levelFactor: CALM.levelFactor.map(() => 1) };
  const straight = offlineRoute(g, any, at(0, 0), at(1000, 0));
  assert.ok(straight);
  assert.ok(Math.abs(straight.distanceM - 1000) < 2);
  assert.deepEqual(straight.spans.map((s) => s.level2), [8]);
  assert.equal(straight.turns.length, 0);
});

test("a route from and to points partway along streets, off the road a little", () => {
  const g = grid(6, 4);
  // 30 m north of Row 0 at 100 m east, to 20 m east of Col 4 at 300 m north.
  const route = offlineRoute(g, CALM, at(100, 30), at(820, 300));
  assert.ok(route);
  assert.deepEqual(route.line[0], at(100, 30), "starts at the place itself");
  const end = route.line[route.line.length - 1];
  assert.ok(Math.abs(end[0] - at(800, 300)[0]) < 1e-5 && Math.abs(end[1] - at(800, 300)[1]) < 1e-5, "ends on Col 4");
  // 30 off, 700 along Row 0 (or Row 1 less), 300 up Col 4: about 1,030 m.
  assert.ok(Math.abs(route.distanceM - 1030) < 5, `${route.distanceM}`);
});

test("both ends on one street: along it, with no turn", () => {
  const g = grid(6, 4);
  const route = offlineRoute(g, CALM, at(20, 0), at(170, 0));
  assert.ok(route);
  assert.ok(Math.abs(route.distanceM - 150) < 1, `${route.distanceM}`);
  assert.equal(route.turns.length, 0);
  const back = offlineRoute(g, CALM, at(170, 0), at(20, 0));
  assert.ok(back);
  assert.ok(Math.abs(back.distanceM - 150) < 1, `${back.distanceM}`);
});

test("a one-way street is ridden only its own way", () => {
  // Every edge one-way from lower to higher node: Row streets east only, Col streets north only.
  const g = grid(3, 3, () => 2, () => EDGE_ONEWAY);
  assert.ok(offlineRoute(g, CALM, at(0, 0), at(400, 400)));
  assert.equal(offlineRoute(g, CALM, at(400, 400), at(0, 0)), null, "no way back against every one-way");
  // Both ends on one one-way street, the wrong way: no route (nothing leads around).
  assert.equal(offlineRoute(g, CALM, at(170, 0), at(20, 0)), null);
});

test("a place too far from the network has no offline route", () => {
  const g = grid(3, 3);
  assert.equal(offlineRoute(g, CALM, at(0, 0), at(5000, 5000)), null);
  assert.equal(offlineRoute(g, CALM, at(-3000, 0), at(200, 200)), null);
});

test("A* finds the same cost as a full search on a larger grid with mixed levels", () => {
  // Pseudo-random levels, fixed seed: A* must still answer the cheapest (the stress weights only ever add).
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const levels = new Map<string, number>();
  const g = grid(12, 12, (a, b) => {
    const l = [2, 2, 3, 4, 6, 8][Math.floor(rnd() * 6)];
    levels.set(`${a}-${b}`, l);
    return l;
  });
  const route = offlineRoute(g, CALM, at(0, 0), at(2200, 2200));
  assert.ok(route);
  // Dijkstra by hand over the same grid for the cost of the cheapest way.
  const n = 144;
  const dist = new Array(n).fill(Infinity);
  dist[0] = 0;
  const done = new Array(n).fill(false);
  const edgeList: [number, number, number][] = [];
  for (let e = 0; e < g.edges.length; e += EDGE_FIELDS) edgeList.push([g.edges[e], g.edges[e + 1], g.edges[e + 3]]);
  for (;;) {
    let u = -1;
    for (let i = 0; i < n; i++) if (!done[i] && (u < 0 || dist[i] < dist[u])) u = i;
    if (u < 0 || !Number.isFinite(dist[u])) break;
    done[u] = true;
    for (const [a, b, l] of edgeList) {
      const c = (200 / 5) * Math.max(CALM.levelFactor[l], 1);
      if (a === u && dist[u] + c < dist[b]) dist[b] = dist[u] + c;
      if (b === u && dist[u] + c < dist[a]) dist[a] = dist[u] + c;
    }
  }
  // The route's own cost from its spans.
  const cost = route.spans.reduce((sum, s) => sum + ((s.toM - s.fromM) / 5) * Math.max(CALM.levelFactor[s.level2], 1), 0);
  assert.ok(Math.abs(cost - dist[n - 1]) < 1, `A* ${cost} vs Dijkstra ${dist[n - 1]}`);
});
