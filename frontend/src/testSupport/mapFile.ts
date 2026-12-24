// A small base map file (PMTiles version 3) for tests: every tile over a box from zoom 0 to 15, each holding `tag` and
// some noise, so two files of the same box keep the same tiles at other byte ranges, as two builds of region.pmtiles do.
import { randomBytes } from "node:crypto";
import { gzipSync } from "node:zlib";
import { zxyToTileId } from "pmtiles";
import { lonLatToTile, type LonLat } from "../lib/geo.ts";

interface Entry {
  id: number;
  run: number;
  length: number;
  offset: number;
}

const varint = (n: number): number[] => (n < 128 ? [n] : [(n % 128) | 128, ...varint(Math.floor(n / 128))]);

/** A PMTiles directory: the count, then the ids (as steps), the run lengths, the lengths and the offsets plus one. */
function directory(entries: Entry[]): Buffer {
  const ids = entries.flatMap((e, i) => varint(e.id - (entries[i - 1]?.id ?? 0)));
  const rest = (["run", "length", "offset"] as const).flatMap((field) => entries.flatMap((e) => varint(e[field] + (field === "offset" ? 1 : 0))));
  return Buffer.from([...varint(entries.length), ...ids, ...rest]);
}

export function mapFile(tag: string, northWest: LonLat, southEast: LonLat): Buffer {
  const tiles: Entry[] = [];
  for (let z = 0; z <= 15; z += 1) {
    const from = lonLatToTile(northWest, z);
    const to = lonLatToTile(southEast, z);
    for (let x = from.x; x <= to.x; x += 1) for (let y = from.y; y <= to.y; y += 1) tiles.push({ id: zxyToTileId(z, x, y), run: 1, length: 0, offset: 0 });
  }
  tiles.sort((a, b) => a.id - b.id);
  let at = 0;
  const data = tiles.map((tile) => {
    const bytes = gzipSync(Buffer.concat([Buffer.from(`${tag}:`), randomBytes(50 + Math.floor(Math.random() * 100))]));
    Object.assign(tile, { length: bytes.length, offset: at });
    at += bytes.length;
    return bytes;
  });
  const leaves: Buffer[] = [];
  const root: Entry[] = [];
  let leafAt = 0;
  for (let i = 0; i < tiles.length; i += 50) {
    const leaf = directory(tiles.slice(i, i + 50));
    root.push({ id: tiles[i].id, run: 0, length: leaf.length, offset: leafAt });
    leafAt += leaf.length;
    leaves.push(leaf);
  }
  const top = directory(root);
  const header = Buffer.alloc(127);
  header.write("PMTiles");
  header[7] = 3;
  const metadata = Buffer.from("{}");
  const leavesFrom = 16_384;
  const sections = [127, top.length, 127 + top.length, metadata.length, leavesFrom, leafAt, leavesFrom + leafAt, at, tiles.length, tiles.length, tiles.length];
  sections.forEach((value, i) => header.writeBigUInt64LE(BigInt(value), 8 + i * 8));
  // Clustered, directories not compressed, tiles gzipped, vector tiles, zoom 0 to 15.
  header.set([1, 1, 2, 1, 0, 15], 96);
  const start = Buffer.concat([header, top, metadata]);
  return Buffer.concat([start, Buffer.alloc(leavesFrom - start.length), ...leaves, ...data]);
}
