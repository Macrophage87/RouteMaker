/**
 * Reads a kept map for no signal (lib/regionPack.ts) into typed arrays as it is unzipped, never holding its text (over
 * 100 MB) or a JavaScript array per road: the read is where a phone's memory was highest. The file is the server's
 * JSON as it always was (pipeline/offline_packs.py): `v`, `nodes`, `edges`, `shapes`, then the rest, with no spaces.
 * Any other layout is read by JSON.parse, as every pack was until v0.50.0.
 */
import { EDGE_FIELDS, readableGraph, type CorridorGraph } from "./offlineRouter.ts";

/** What stands before each of the three lists. */
const BEFORE = ['{"v":1,"nodes":[', ',"edges":[', ',"shapes":['];
const EDGES = 1;
const SHAPES = 2;
const MAX_INT = 0x7fffffff;
const BLOCK = 65_536;
/** The read goes on at most about this long before the page has a turn. Our default. */
const PAUSE_EVERY_MS = 12;

/** Whole numbers added one at a time, in blocks, so growing never copies what is already held. */
class Ints {
  length = 0;
  private full: Int32Array[] = [];
  private block = new Int32Array(BLOCK);
  push(value: number): void {
    const at = this.length++ % BLOCK;
    if (at === 0 && this.length > 1) {
      this.full.push(this.block);
      this.block = new Int32Array(BLOCK);
    }
    this.block[at] = value;
  }
  joined(): Int32Array {
    const out = new Int32Array(this.length);
    this.full.forEach((block, i) => out.set(block, i * BLOCK));
    const rest = this.full.length * BLOCK;
    out.set(this.block.subarray(0, this.length - rest), rest);
    return out;
  }
}

/** The pack unzipped, a piece at a time. */
function unzipped(packed: ArrayBuffer): ReadableStream<Uint8Array<ArrayBuffer>> {
  let at = 0;
  const pieces = new ReadableStream<Uint8Array<ArrayBuffer>>({
    pull(to) {
      if (at < packed.byteLength) to.enqueue(new Uint8Array(packed, at, Math.min(BLOCK, packed.byteLength - at)));
      else to.close();
      at += BLOCK;
    },
  });
  return pieces.pipeThrough(new DecompressionStream("gzip"));
}

/** Lets the page draw and answer. A message, not a timer: timers are slowed to a second or more while the app is hidden. */
const pause = () =>
  new Promise<void>((resume) => {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = () => {
      port1.close();
      resume();
    };
    port2.postMessage(null);
  });

/** The network in typed arrays; throws on any layout but the server's. */
async function readTyped(packed: ArrayBuffer): Promise<unknown> {
  const reader = unzipped(packed).getReader();
  const lists: Int32Array[] = []; // nodes, edges, points: each joined as it ends, so its blocks can go
  let list = new Ints();
  const shapeAt = new Ints();
  const tail: Uint8Array<ArrayBuffer>[] = [];
  const odd = () => new Error("another layout");
  let part = 0; // which list is being read, 3 once past them
  let matched = 0; // characters of BEFORE[part] passed
  let inShape = false;
  // The number being read: its digits so far, how many, how many of them before a point (0: no point), its sign.
  let value = 0;
  let digits = 0;
  let whole = 0;
  let sign = 1;
  let paused = performance.now();
  for (;;) {
    const { done, value: bytes } = await reader.read();
    if (done) break;
    if (performance.now() - paused > PAUSE_EVERY_MS) {
      await pause();
      paused = performance.now();
    }
    let i = 0;
    while (i < bytes.length && part < 3) {
      const c = bytes[i++];
      if (matched < BEFORE[part].length) {
        if (c !== BEFORE[part].charCodeAt(matched++)) throw odd();
        continue;
      }
      if (c >= 48 && c <= 57) {
        value = value * 10 + c - 48;
        digits++;
        continue;
      }
      const isLength = part === EDGES && list.length % EDGE_FIELDS === 2;
      if (c === 45 && !digits && sign > 0) {
        sign = -1;
        continue;
      }
      if (c === 46 && isLength && digits && !whole) {
        whole = digits;
        continue;
      }
      if (digits) {
        // A length is in metres to a tenth: kept as whole tenths.
        if (whole && digits !== whole + 1) throw odd();
        if (isLength && !whole) value *= 10;
        if (value > MAX_INT) throw odd();
        if (part === SHAPES && !inShape) {
          if (value) throw odd();
          shapeAt.push(list.length); // 0: a road with no points between its ends
        } else list.push(sign * value);
        value = digits = whole = 0;
        sign = 1;
      } else if (sign < 0) throw odd();
      if (c === 91 && part === SHAPES && !inShape) {
        inShape = true;
        shapeAt.push(list.length);
      } else if (c === 93) {
        if (inShape) inShape = false;
        else {
          lists.push(list.joined());
          list = new Ints();
          part++;
          matched = 0;
        }
      } else if (c !== 44) throw odd();
    }
    if (i < bytes.length) tail.push(bytes.slice(i));
  }
  const [nodes, edges, points] = lists;
  if (part < 3 || shapeAt.length !== edges.length / EDGE_FIELDS) throw odd();
  shapeAt.push(points.length);
  const rest = JSON.parse(`{"v":1${await new Blob(tail).text()}`) as object;
  return { ...rest, nodes, edges, points, shapeAt: shapeAt.joined() };
}

/** Whether every road joins two of the network's points and has a readable length of 0 or more: a search over any other might never end. */
function sound(g: CorridorGraph): boolean {
  const nodes = g.nodes.length / 2;
  const isNode = (n: number) => Number.isInteger(n) && n >= 0 && n < nodes;
  for (let at = 0; at < g.edges.length; at += EDGE_FIELDS) {
    if (!isNode(g.edges[at]) || !isNode(g.edges[at + 1]) || !(g.edges[at + 2] >= 0 && g.edges[at + 2] < Infinity)) return false;
  }
  return true;
}

/** The network in a kept pack's bytes, or null where they hold none this app can search. Throws where they are not a pack at all. */
export async function readPack(packed: ArrayBuffer): Promise<CorridorGraph | null> {
  const graph = await readTyped(packed).catch(async () => (await new Response(unzipped(packed)).json()) as unknown);
  return readableGraph(graph) && sound(graph) ? graph : null;
}
