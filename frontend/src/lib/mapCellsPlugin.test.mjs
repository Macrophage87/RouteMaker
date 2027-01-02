// The map cells: every whole-map data file cut into squares, joined back exactly, and written beside the bundle.
import { after, test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { build, createServer } from "vite";
import { CELL_LAYERS, cellsTouched, splitLayer } from "./mapCells.mjs";
import { buildMapCells, mapCells } from "./mapCellsPlugin.mjs";
import { GATED_KIND } from "./restrictedSites.ts";
import { appWorker } from "../sw/swPlugin.mjs";

const SRC = fileURLToPath(new URL("../", import.meta.url));
/** Every square of the real files, by name, kept as bytes: as text they fill the tests' memory. */
const { files, manifestFile } = (() => {
  const cut = buildMapCells(SRC);
  const held = new Map([...cut.files].map(([name, text]) => [name, Buffer.from(text)]));
  return { files: { get: (name) => held.get(name)?.toString(), keys: () => held.keys() }, manifestFile: cut.manifestFile };
})();
const manifest = JSON.parse(files.get(manifestFile));

const temp = mkdtempSync(join(tmpdir(), "map-cells-"));
after(() => rmSync(temp, { recursive: true, force: true }));

/** A layer's rows by place, from all its cells, each as `keep` makes it; a row in several cells must be the same in each. */
function joined(name, into = new Map(), keep = (row) => row) {
  for (const file of Object.values(manifest.layers[name].cells)) {
    const { at, rows } = JSON.parse(files.get(file));
    assert.equal(at.length, rows.length);
    at.forEach((place, i) => {
      if (into.has(place)) assert.deepEqual(keep(rows[i]), into.get(place));
      else into.set(place, keep(rows[i]));
    });
  }
  return into;
}

/** Corner of cell x, y as [lon, lat]. */
const corner = (x, y) => [(x / 512) * 360 - 180, (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 512))) * 180) / Math.PI];
const ring = (x0, y0, x1, y1) => [corner(x0, y0), corner(x1, y0), corner(x1, y1), corner(x0, y1), corner(x0, y0)];
const touched = (type, coordinates) => [...cellsTouched({ type, coordinates })].sort();

test("joining a file's cells gives back its rows, unchanged and in order", () => {
  for (const file of new Set(CELL_LAYERS.map((layer) => layer.file))) {
    const layers = CELL_LAYERS.filter((layer) => layer.file === file);
    let source = [...layers[0].rows(JSON.parse(readFileSync(join(SRC, file), "utf8")))];
    // Climbs of one gain and intervals of one length, to the meter, are by id.
    const size = { "climb-data/climbs.json": "r", "interval-data/intervals.json": "l" }[file];
    if (size) source.sort((a, b) => b[size] - a[size] || (a.id < b.id ? -1 : 1));
    // As JSON, so -0 is 0, and the file's rows and the cells' fit in the tests' memory together.
    source = source.map((row) => JSON.stringify(row));
    const rows = new Map();
    for (const layer of layers) joined(layer.name, rows, JSON.stringify);
    const sorted = [...rows].sort(([a], [b]) => (a < b ? -1 : 1));
    assert.equal(sorted.length, source.length, file);
    // Row by row: a diff of the whole list runs out of memory.
    sorted.forEach(([, row], i) => assert.equal(row, source[i], `${file}, row ${i}`));
  }
});

test("a row added to a file renames only the cells it is in", () => {
  const far = [-90.1, 30.1];
  const added = {
    closed: [{ properties: { site: "w1", kind: "military" }, geometry: { type: "Point", coordinates: far } }],
    "closed-gated": [{ properties: { site: "g1", kind: "gated" }, geometry: { type: "Point", coordinates: far } }],
    climbs: [{ id: "0", c: "1", r: 5000, line: [far, far] }],
    "climbs-5": [{ id: "0", c: "5", r: 5000, line: [far, far] }],
    "climbs-far": [{ id: "0", c: "1", r: 5000, x: far[0], y: far[1] }],
    intervals: [{ id: "0", l: 90000, line: [far, far] }],
    food: [{ id: "n1", x: far[0], y: far[1] }],
  };
  for (const layer of CELL_LAYERS) {
    const rows = layer.rows(JSON.parse(readFileSync(join(SRC, layer.file), "utf8")));
    const names = manifest.layers[layer.name].cells;
    const after = splitLayer({ ...layer, rows: () => [...added[layer.name], ...rows] }, null).cells;
    assert.deepEqual([...after].filter(([key, text]) => !names[key] || files.get(names[key]) !== text).map(([key]) => key), [[...cellsTouched({ type: "Point", coordinates: far })][0]], layer.name);
  }
});

test("a closed site keeps what it is known by when another comes before it in the file", () => {
  const site = (id, kind) => ({ properties: { site: id, kind }, geometry: { type: "Point", coordinates: [-77, 38.9] } });
  const places = (...rows) => JSON.parse([...splitLayer(CELL_LAYERS[0], { features: rows }).cells.values()][0]).at;
  const [w5, r2, w9] = [site("w5", "military"), site("r2", "military"), site("w9", "secured")];
  const [, before] = places(w5, r2, w9);
  const [, , after, last] = places(w5, site("w7", "military"), r2, w9);
  assert.notEqual(before, after);
  assert.equal(before.split("|")[1], after.split("|")[1]);
  assert.ok(after < last);
});

test("two rows with one place stop the build", () => {
  const row = { id: "n1", x: -77, y: 38.9 };
  assert.throws(() => splitLayer(CELL_LAYERS.find((l) => l.name === "food"), { points: [row, row] }), /two rows of food/);
});

test("the manifest names each layer's cells and its rows in the whole map, and every file is named once", () => {
  assert.equal(manifest.zoom, 9);
  assert.deepEqual(Object.keys(manifest.layers), CELL_LAYERS.map((layer) => layer.name));
  for (const layer of CELL_LAYERS) assert.equal(manifest.layers[layer.name].count, joined(layer.name).size, layer.name);
  const named = Object.values(manifest.layers).flatMap((layer) => Object.values(layer.cells));
  assert.deepEqual([...named, manifestFile].sort(), [...files.keys()].sort());
  for (const name of files.keys()) assert.match(name, /^cells?-[a-z0-9-]+\.json$/);
});

test("gated communities and their gates are a layer of their own", () => {
  const kinds = (name) => new Set([...joined(name).values()].map((row) => row.properties.kind));
  assert.deepEqual(kinds("closed-gated"), new Set([GATED_KIND, undefined]));
  assert.ok(!kinds("closed").has(GATED_KIND));
  const gated = new Set([...joined("closed-gated").values()].flatMap((row) => row.properties.site ?? []));
  for (const row of joined("closed").values()) assert.ok(!gated.has(row.properties.gate));
});

test("a polygon is in the cells it covers with no corner in them, and not in one wholly in its hole", () => {
  const outer = ring(140.5, 190.5, 144.5, 194.5);
  assert.equal(touched("Polygon", [outer]).length, 25);
  assert.ok(touched("Polygon", [outer]).includes("142/192"));
  const holed = touched("Polygon", [outer, ring(141.9, 191.9, 143.1, 193.1)]);
  assert.equal(holed.length, 24);
  assert.ok(!holed.includes("142/192"));
  assert.deepEqual(touched("MultiPolygon", [[outer], [ring(150.2, 190.2, 150.4, 190.4)]]).length, 26);
});

test("a line is in a cell it crosses between points, and not in one only its bounding box covers", () => {
  assert.deepEqual(touched("LineString", [corner(140.5, 190.5), corner(142.5, 190.5)]), ["140/190", "141/190", "142/190"]);
  assert.deepEqual(touched("LineString", [corner(140.5, 190.9), corner(141.2, 191.5)]), ["140/190", "140/191", "141/191"]);
  assert.deepEqual(touched("MultiLineString", [[corner(140.5, 190.5), corner(140.6, 190.6)], [corner(150.5, 190.5), corner(150.6, 190.5)]]), ["140/190", "150/190"]);
});

test("a point is in its cell, and in both when it lies on their shared edge", () => {
  assert.deepEqual(touched("Point", corner(140.5, 190.5)), ["140/190"]);
  assert.deepEqual(touched("Point", corner(140, 190.5)), ["139/190", "140/190"]);
});

test("a geometry that cannot be placed stops the build", () => {
  assert.throws(() => cellsTouched({ type: "GeometryCollection" }), /cannot place/);
  assert.throws(() => cellsTouched({ type: "Point", coordinates: [undefined, undefined] }), /no usable coordinates/);
  assert.throws(() => cellsTouched({ type: "LineString", coordinates: [] }), /no usable coordinates/);
  assert.throws(() => cellsTouched({ type: "LineString", coordinates: [corner(140.5, 190.5), [undefined, 38.9], corner(141.5, 190.5)] }), /no usable coordinates/);
});

test("cutting the same files again gives the same files", () => {
  // A file at a time: two copies of every square do not fit in the tests' memory.
  const layers = {};
  const names = [];
  for (const file of new Set(CELL_LAYERS.map((layer) => layer.file))) {
    const again = buildMapCells(SRC, CELL_LAYERS.filter((layer) => layer.file === file));
    const cut = JSON.parse(again.files.get(again.manifestFile));
    assert.equal(cut.zoom, manifest.zoom);
    Object.assign(layers, cut.layers);
    again.files.delete(again.manifestFile);
    names.push(...again.files.keys());
    for (const [name, text] of again.files) assert.ok(files.get(name) === text, name);
  }
  assert.equal(JSON.stringify({ zoom: manifest.zoom, layers }), files.get(manifestFile));
  assert.deepEqual([...names, manifestFile], [...files.keys()]);
});

test("a change to one row renames its cell and the manifest only", () => {
  const layer = { name: "t", rows: (doc) => doc, geometry: (row) => ({ type: "Point", coordinates: corner(row.x, 190.5) }), places: () => (row) => String(row.x) };
  const cut = (n) => splitLayer(layer, [{ x: 140.5, n }, { x: 141.5, n: 1 }]).cells;
  assert.notEqual(cut(1).get("140/190"), cut(2).get("140/190"));
  assert.equal(cut(1).get("141/190"), cut(2).get("141/190"));
});

/** A one-page app that loads the manifest's address on first use, with a one-row layer. */
function smallApp() {
  const root = mkdtempSync(join(temp, "app-"));
  mkdirSync(join(root, "src"));
  writeFileSync(join(root, "src/points.json"), JSON.stringify([{ x: -77, y: 38.9 }]));
  writeFileSync(join(root, "index.html"), '<!doctype html><html><head></head><body><script type="module" src="/main.js"></script></body></html>');
  writeFileSync(join(root, "main.js"), 'import("./lazy.js").then((m) => m.go());');
  writeFileSync(join(root, "lazy.js"), 'import { mapCellsManifestUrl } from "virtual:map-cells"; export const go = () => fetch(mapCellsManifestUrl);');
  const layer = { name: "points", file: "points.json", rows: (doc) => doc, geometry: (row) => ({ type: "Point", coordinates: [row.x, row.y] }), places: () => () => "0" };
  const plugins = [mapCells(join(root, "src"), [layer]), appWorker()];
  return { root, layer, options: { root, configFile: false, logLevel: "silent", cacheDir: join(root, ".cache"), plugins } };
}

test("a build writes the cells beside the bundle, out of sw.js, and its lazy part holds the manifest's address", async () => {
  const { root, layer, options } = smallApp();
  await build(options);
  const expected = buildMapCells(join(root, "src"), [layer]);
  const assets = readdirSync(join(root, "dist/assets"));
  for (const [name, text] of expected.files) assert.equal(readFileSync(join(root, "dist/assets", name), "utf8"), text);
  const worker = readFileSync(join(root, "dist/sw.js"), "utf8");
  const lazy = assets.find((name) => name.startsWith("lazy-"));
  assert.ok(worker.includes(lazy), "sw.js lists the bundle's own files");
  for (const name of expected.files.keys()) assert.ok(!worker.includes(name), name);
  const holding = assets.filter((name) => name.endsWith(".js") && readFileSync(join(root, "dist/assets", name), "utf8").includes(`/assets/${expected.manifestFile}`));
  assert.deepEqual(holding, [lazy]);
});

test("the dev server answers the manifest and its cells, and 404 for one that is not there", async () => {
  const { options } = smallApp();
  const server = await createServer({ ...options, server: { port: 0, host: "127.0.0.1" } });
  try {
    await server.listen();
    const { mapCellsManifestUrl } = await server.ssrLoadModule("virtual:map-cells");
    const site = `http://127.0.0.1:${server.httpServer.address().port}`;
    const { layers } = await (await fetch(site + mapCellsManifestUrl)).json();
    assert.equal(layers.points.count, 1);
    const [file] = Object.values(layers.points.cells);
    assert.deepEqual(await (await fetch(`${site}/assets/${file}`)).json(), { at: ["0"], rows: [{ x: -77, y: 38.9 }] });
    assert.equal((await fetch(`${site}/assets/cell-points-1-1-0000000000.json`)).status, 404);
  } finally {
    await server.close();
  }
});

test("a front-end test can import the manifest's address", async () => {
  const { mapCellsManifestUrl } = await import("virtual:map-cells");
  assert.equal(mapCellsManifestUrl, "/assets/cells-test.json");
});
