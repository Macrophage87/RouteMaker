/**
 * Opened squares of the map for no signal (lib/squares.ts) as one network the phone's router searches. Each is read by
 * itself (lib/packReader.ts), copied in and let go, so a phone holds the network and one square at most. Squares meet at
 * the junctions they share: each file lists those first and says how many (`border`), and the same junction has the
 * same coordinates in every square, so only those are matched, and their junction prices joined (lib/turnPrices.ts).
 */
import { EDGE_FIELDS, CORRIDOR_GRAPH_VERSION, type CorridorGraph } from "./offlineRouter.ts";
import { TurnJoiner } from "./turnPrices.ts";

/** A square's file, as read: a network, its places, and how many of its first nodes other squares have too. */
export type SquareGraph = Omit<CorridorGraph, "turns"> & { border?: unknown; places?: unknown; place_kinds?: unknown; turns?: unknown };

/** The joined network, with its squares' places as one whole pack holds them. */
export type JoinedGraph = CorridorGraph & { places: unknown[]; place_kinds: string[] };

/** Room left when a list is made larger by the share of the bytes read so far. */
const ROOM = 1.1;

/** Whole numbers, added a square at a time into one list sized by how much of the files is still to come. */
class Growing {
  used = 0;
  private list = new Int32Array(0);
  /** Room for `count` more, returned to write in. `share`: how much of all the files is read, this one with it. */
  add(count: number, share: number): Int32Array {
    const needs = this.used + count;
    if (needs > this.list.length) {
      const larger = new Int32Array(share >= 1 ? needs : Math.ceil((needs / share) * ROOM));
      larger.set(this.list.subarray(0, this.used));
      this.list = larger;
    }
    const at = this.used;
    this.used = needs;
    return this.list.subarray(at, needs);
  }
  /** `count` of the numbers last added were not needed. */
  drop(count: number): void {
    this.used -= count;
  }
  done(): Int32Array {
    return this.list.subarray(0, this.used);
  }
}

/** A border junction's place as one exact number: longitude in a window of 33 degrees (25 bits), latitude (28 bits). */
const placeKey = (x: number, y: number) => ((x + 180e6) % 33_554_432) * 268_435_456 + (y + 90e6);

/**
 * The squares read by `read` as one network; null where none could be read. One that cannot be is left out. `sizes`:
 * each file's size, in the order read.
 */
export async function joinSquares(sizes: readonly number[], read: (index: number) => Promise<SquareGraph | null>): Promise<JoinedGraph | null> {
  const total = sizes.reduce((sum, size) => sum + size, 0) || 1;
  const [nodes, edges, points, shapeAt] = [new Growing(), new Growing(), new Growing(), new Growing()];
  const names: string[] = [];
  const nameAt = new Map<string, number>();
  const places: unknown[] = [];
  const kinds: string[] = [];
  const border = new Map<number, number>();
  const turns = new TurnJoiner();
  let bytes = 0;
  for (let i = 0; i < sizes.length; i++) {
    bytes += sizes[i];
    const g = await read(i);
    if (!g?.points || !g.shapeAt) continue;
    const share = i === sizes.length - 1 ? 1 : Math.max(bytes / total, 0.001);
    const nodeCount = g.nodes.length / 2;
    const shared = typeof g.border === "number" ? Math.min(g.border, nodeCount) : 0;
    const nodeAt = new Int32Array(nodeCount);
    const nodesIn = nodes.add(nodeCount * 2, share);
    const before = nodes.used / 2 - nodeCount;
    let added = 0;
    for (let n = 0; n < nodeCount; n++) {
      const [x, y] = [g.nodes[n * 2], g.nodes[n * 2 + 1]];
      if (n < shared) {
        const key = placeKey(x, y);
        const known = border.get(key);
        if (known !== undefined) {
          nodeAt[n] = known;
          continue;
        }
        border.set(key, before + added);
      }
      nodeAt[n] = before + added;
      nodesIn[added * 2] = x;
      nodesIn[added * 2 + 1] = y;
      added++;
    }
    nodes.drop((nodeCount - added) * 2);
    const names_ = g.names.map((name) => {
      const known = nameAt.get(name);
      if (known !== undefined) return known;
      nameAt.set(name, names.length);
      return names.push(name) - 1;
    });
    const edgeCount = g.edges.length / EDGE_FIELDS;
    const pointsBefore = points.used;
    const edgesIn = edges.add(g.edges.length, share);
    const shapesIn = shapeAt.add(edgeCount, share);
    for (let e = 0; e < edgeCount; e++) {
      const at = e * EDGE_FIELDS;
      edgesIn[at] = nodeAt[g.edges[at]];
      edgesIn[at + 1] = nodeAt[g.edges[at + 1]];
      edgesIn[at + 2] = g.edges[at + 2];
      edgesIn[at + 3] = g.edges[at + 3];
      edgesIn[at + 4] = g.edges[at + 4];
      edgesIn[at + 5] = names_[g.edges[at + 5]] ?? -1;
      shapesIn[e] = pointsBefore + g.shapeAt[e];
    }
    turns.add(g.turns, edgesIn, EDGE_FIELDS, edges.used / EDGE_FIELDS - edgeCount, shared, nodeAt);
    points.add(g.points.length, share).set(g.points);
    const kindAt = (Array.isArray(g.place_kinds) ? (g.place_kinds as string[]) : []).map((kind) => (kinds.includes(kind) ? kinds.indexOf(kind) : kinds.push(kind) - 1));
    if (Array.isArray(g.places)) for (const place of g.places as unknown[][]) places.push(Array.isArray(place) ? [place[0], kindAt[place[1] as number] ?? -1, ...place.slice(2)] : place);
  }
  if (!edges.used) return null;
  shapeAt.add(1, 1)[0] = points.used;
  const joined = edges.done();
  const priced = turns.done(joined, EDGE_FIELDS);
  return { v: CORRIDOR_GRAPH_VERSION, nodes: nodes.done(), edges: joined, ...(priced ? { turns: priced } : {}), points: points.done(), shapeAt: shapeAt.done(), names, places, place_kinds: kinds };
}
