// Squares of the map for no signal joined into one network (lib/joinSquares.ts), and which are chosen (lib/squares.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { joinSquares } from "./joinSquares.ts";
import { offlineRoute, offlineWayBack, type OfflineWeights } from "./offlineRouter.ts";
import { readPack } from "./packReader.ts";
import { MAX_OPEN_BYTES, milesTo, moreSquares, pickSquares, squareAt, squaresAlong } from "./squares.ts";
import { cutSquares, filesOf, madeNetwork, randomly } from "../testSupport/squareMaps.ts";

const WEIGHTS: OfflineWeights = { speedMps: 5, unpavedSpeedFactor: 0.8, walkMps: 1.3, levelFactor: [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14] };
const NETWORK = madeNetwork(60, 50);
const FILES = filesOf(cutSquares(NETWORK));
const buffer = (b: Uint8Array) => new Uint8Array(b).buffer;
const join = (ids: string[]) => joinSquares(ids.map((id) => FILES[id].byteLength), (i) => readPack(buffer(FILES[ids[i]])));

test("squares joined, in any order, give the routes and ways back of the whole network, with every junction once", async () => {
  const whole = (await readPack(buffer(filesOf({ whole: NETWORK }).whole)))!;
  const ids = Object.keys(FILES);
  assert.ok(ids.length >= 12, `${ids.length} squares`);
  const random = randomly(3);
  for (const order of [ids, [...ids].reverse()]) {
    const joined = (await join(order))!;
    assert.equal(joined.nodes.length, new Set(NETWORK.edges.filter((_, i) => i % 6 < 2)).size * 2);
    assert.equal(joined.edges.length, NETWORK.edges.length);
    assert.equal(joined.points!.length, whole.points!.length);
    assert.equal(joined.names.length, new Set(joined.names).size);
    const place = (): LonLat => [-77.5 + random() * 1.06, 38.75 + random() * 0.68];
    let found = 0;
    let across = 0;
    let back = 0;
    for (let i = 0; i < 40; i++) {
      const [from, to] = [place(), place()];
      const route = offlineRoute(whole, WEIGHTS, from, to);
      const same = offlineRoute(joined, WEIGHTS, from, to);
      assert.deepEqual(same?.line, route?.line);
      if (!route) continue;
      assert.deepEqual([same!.turns, same!.spans, same!.startStreet], [route.turns, route.spans, route.startStreet]);
      found++;
      if (squareAt(from) !== squareAt(to)) across++;
      const rider = route.line[Math.floor(route.line.length / 3)];
      const way = offlineWayBack(whole, WEIGHTS, rider, route.line, route.distanceM / 2);
      assert.deepEqual(offlineWayBack(joined, WEIGHTS, rider, route.line, route.distanceM / 2)?.line, way?.line);
      if (way) back++;
    }
    assert.ok(found > 10 && across > 8 && back > 2, `${found} routes, ${across} across squares, ${back} ways back`);
  }
});

test("only the junctions a square says it shares are matched: two others in one place stay apart", async () => {
  const at = (x: number) => [-77_250_000 + x, 38_900_000];
  const one = { v: 1, nodes: [...at(0), ...at(-900)], edges: [0, 1, 78, 2, 0, 0], shapes: [0], names: ["A"], places: [["Cafe", 0, ...at(5)]], place_kinds: ["food"], border: 1 };
  const two = { v: 1, nodes: [...at(0), ...at(900)], edges: [0, 1, 78, 2, 0, 0], shapes: [0], names: ["B"], places: [["Town", 0, ...at(6)]], place_kinds: ["town", "food"], border: 1 };
  const nodesOf = async (second: object) => {
    const files = [filesOf({ x: one }).x, filesOf({ x: second }).x];
    return (await joinSquares(files.map((f) => f.byteLength), (i) => readPack(buffer(files[i]))))!;
  };
  const joined = await nodesOf(two);
  assert.equal(joined.nodes.length / 2, 3);
  assert.deepEqual(joined.places.map((p) => [(p as unknown[])[0], joined.place_kinds[(p as number[])[1]]]), [["Cafe", "food"], ["Town", "town"]]);
  assert.equal((await nodesOf({ ...two, border: 0 })).nodes.length / 2, 4);
});

test("a square that cannot be read is left out; none that can: null", async () => {
  const ids = Object.keys(FILES);
  const some = await joinSquares(ids.map(() => 1), async (i) => (i % 2 ? null : readPack(buffer(FILES[ids[i]]))));
  assert.ok(some && some.edges.length > 0 && some.edges.length < NETWORK.edges.length);
  assert.equal(some.shapeAt!.length, some.edges.length / 6 + 1);
  assert.equal(await joinSquares([1, 1], async () => null), null);
});

test("the distance to a square: 0 inside or crossing it, else to its nearest edge or corner", () => {
  // Square -309_155: -77.25 to -77.0, 38.75 to 39.0.
  assert.equal(squareAt([-77.1, 38.9]), "-309_155");
  assert.equal(milesTo("-309_155", [[[-77.1, 38.9]]]), 0);
  assert.equal(milesTo("-309_155", [[[-77.5, 38.9], [-76.5, 38.9]]]), 0, "crossed with neither end inside");
  const north = milesTo("-309_155", [[[-77.1, 39.1]]]);
  assert.ok(Math.abs(north - 6.9) < 0.1, `${north}`);
  const corner = milesTo("-309_155", [[[-76.9, 39.1]]]);
  assert.ok(corner > north && corner < 9, `${corner}`);
  assert.equal(milesTo("-309_155", [[[-76, 38.9]]], 10), Infinity);
});

test("squares opened: within 10 miles; over the 35 MB cap within 5; still over, the nearest first up to it", () => {
  const MB = 1_000_000;
  const all = (bytes: number) => new Map(Array.from({ length: 9 }, (_, x) => Array.from({ length: 9 }, (_, y) => [`${-313 + x}_${151 + y}`, { bytes }] as const)).flat());
  const total = (ids: string[], bytes: number) => ids.length * bytes;
  const trip: LonLat[] = [[-77.13, 38.8], [-77.13, 38.95]];
  const small = pickSquares(all(1 * MB), [trip]);
  assert.ok(small.includes("-309_155") && small.includes("-308_155") && small.includes("-309_156"));
  assert.ok(small.every((id) => milesTo(id, [trip]) <= 10) && !small.includes("-311_155"));
  // 9 squares of 6 MB are over; those within 5 miles are fewer.
  const mid = pickSquares(all(6 * MB), [trip]);
  assert.ok(mid.length < small.length && mid.every((id) => milesTo(id, [trip]) <= 5));
  const big = pickSquares(all(12 * MB), [trip]);
  assert.ok(total(big, 12 * MB) <= MAX_OPEN_BYTES && big[0] === "-309_155", `${big}`);
  // A long ride: the squares nearest the rider, not the far end.
  const long: LonLat[] = [[-78.2, 38.8], [-76.1, 38.8]];
  const riding = pickSquares(all(12 * MB), [long], undefined, [-76.2, 38.8]);
  assert.equal(riding[0], "-305_155");
  const more = moreSquares(all(1 * MB), [trip]);
  assert.equal(more.length, 35);
});

test("a route's squares: those it passes, and the next one only where it runs within a mile of its edge", () => {
  const inside = squaresAlong([[-77.13, 38.85], [-77.13, 38.9]]);
  assert.deepEqual(inside, { passed: ["-309_155"], all: ["-309_155"] });
  // Half a mile west of the edge at -77.0.
  const beside = squaresAlong([[-77.01, 38.85], [-77.01, 38.9]]);
  assert.deepEqual([beside.passed, beside.all.sort()], [["-309_155"], ["-308_155", "-309_155"]]);
  const over = squaresAlong([[-77.1, 38.87], [-76.6, 38.87]]);
  assert.deepEqual(over.passed.sort(), ["-307_155", "-308_155", "-309_155"], "one crossed with no point in it too");
});
