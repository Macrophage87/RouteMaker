/**
 * Writes the map cells (mapCells.mjs) and their manifest beside the bundle, in dist/assets/, so they deploy with it.
 *
 * - They are written after the bundle (writeBundle), so sw.js and its build id, made from the bundle's files, never
 *   list them: an install does not download them.
 * - Flat names, each with a hash of its content: the publish step copies /assets/* without subfolders, and an unchanged
 *   cell keeps its name, and a browser's copy, across releases.
 * - The manifest is `{zoom, layers: {<name>: {count, cells: {"x/y": file}}}}`: `count` is the layer's rows in the whole
 *   map, and a cell not listed has none. The app gets its address from `virtual:map-cells`; import that only from a
 *   part loaded on first use. The dev server answers the same addresses, cut from the files as they were at its start.
 */
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { CELL_LAYERS, CELL_ZOOM, splitLayer } from "./mapCells.mjs";

export const MAP_CELLS_ID = "virtual:map-cells";
const RESOLVED_ID = `\0${MAP_CELLS_ID}`;
const CELL_FILE = /^cells?-[^/]+\.json$/;

const hashed = (name, text) => `${name}-${createHash("sha256").update(text).digest("hex").slice(0, 10)}.json`;

/** A layer's source file, with its hand-kept file's rows joined on. */
export function layerDoc(srcDir, layer) {
  const read = (file) => JSON.parse(readFileSync(join(srcDir, file), "utf8"));
  const doc = read(layer.file);
  if (layer.handKept) layer.rows(doc).push(...layer.rows(read(layer.handKept)));
  return doc;
}

/** Every file to write, by name, and the manifest's own name. `srcDir` holds the layers' files. */
export function buildMapCells(srcDir, layers = CELL_LAYERS) {
  const files = new Map();
  const docs = new Map();
  const manifest = { zoom: CELL_ZOOM, layers: {} };
  for (const [i, layer] of layers.entries()) {
    if (!docs.has(layer.file)) docs.set(layer.file, layerDoc(srcDir, layer));
    const { count, cells } = splitLayer(layer, docs.get(layer.file));
    const names = {};
    for (const [key, text] of cells) {
      names[key] = hashed(`cell-${layer.name}-${key.replace("/", "-")}`, text);
      files.set(names[key], text);
    }
    manifest.layers[layer.name] = { count, cells: names };
    // A file's rows go once its last layer is cut: held together, the files pass the memory the build has.
    if (!layers.slice(i + 1).some((later) => later.file === layer.file)) docs.delete(layer.file);
  }
  const text = JSON.stringify(manifest);
  const manifestFile = hashed("cells", text);
  files.set(manifestFile, text);
  return { files, manifestFile };
}

/** What `virtual:map-cells` exports. */
export const mapCellsModule = (url) => `export const mapCellsManifestUrl = ${JSON.stringify(url)};`;

export function mapCells(srcDir, layers = CELL_LAYERS) {
  let config;
  let built;
  const cells = () => (built ??= buildMapCells(srcDir, layers));
  return {
    name: "map-cells",
    configResolved(resolved) {
      config = resolved;
    },
    resolveId: (id) => (id === MAP_CELLS_ID ? RESOLVED_ID : null),
    load: (id) => (id === RESOLVED_ID ? mapCellsModule(`${config.base}${config.build.assetsDir}/${cells().manifestFile}`) : null),
    writeBundle(options) {
      const dir = join(options.dir, config.build.assetsDir);
      mkdirSync(dir, { recursive: true });
      for (const [name, text] of cells().files) writeFileSync(join(dir, name), text);
      this.info(`${cells().files.size - 1} map cells and their manifest written`);
    },
    configureServer(server) {
      const prefix = `${config.base}${config.build.assetsDir}/`;
      server.middlewares.use((request, response, next) => {
        const path = (request.url ?? "").split("?")[0];
        const name = path.startsWith(prefix) ? path.slice(prefix.length) : "";
        if (!CELL_FILE.test(name)) return next();
        const text = cells().files.get(name);
        // A miss is a 404 as on the site, not the dev server's index.html.
        response.statusCode = text === undefined ? 404 : 200;
        response.setHeader("Content-Type", "application/json");
        response.end(text ?? "");
      });
    },
  };
}
