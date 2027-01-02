/** The map cells the build cuts (lib/mapCellsPlugin.mjs), of the layers named, served to lib/cellStore.ts in a test. */
import { act } from "react";
import { cellStore } from "../lib/cellStore.ts";
import { CELL_LAYERS } from "../lib/mapCells.mjs";
import { buildMapCells } from "../lib/mapCellsPlugin.mjs";

export function cellSite(...names: string[]) {
  const cut = buildMapCells(new URL("..", import.meta.url).pathname, CELL_LAYERS.filter((layer) => names.includes(layer.name)));
  // As bytes: as text they fill the tests' memory.
  const files = new Map<string, Uint8Array<ArrayBuffer>>();
  for (const [name, text] of cut.files) {
    files.set(name, new TextEncoder().encode(text));
    cut.files.delete(name);
  }
  /** The squares asked for, in order, without the manifest. */
  const asked: string[] = [];
  /** `down`: the files that fail, by part of their name. */
  const site = {
    asked,
    down: null as string | null,
    fetch: async (url: string | URL | Request) => {
      const name = String(url).split("/").pop()!;
      if (site.down !== null && name.includes(site.down)) throw new TypeError("Failed to fetch");
      // `cells-test.json`: the address `virtual:map-cells` has in a test.
      if (name.startsWith("cells-")) return new Response(files.get(cut.manifestFile));
      asked.push(name);
      const text = files.get(name);
      return new Response(text ?? "", { status: text === undefined ? 404 : 200 });
    },
  };
  return { site, store: () => cellStore("/assets/cells-test.json", { fetch: site.fetch }) };
}

/** A stand-in map with a view: `move` pans and zooms it, as a rider would. */
export function viewMap(at: [number, number], zoom: number, [width, height] = [412, 915]) {
  const moves = new Set<() => void>();
  const bounds = () => {
    const deg = 360 / (512 * 2 ** zoom);
    const w = (width / 2) * deg;
    const h = (height / 2) * deg * Math.cos((at[1] * Math.PI) / 180);
    return [at[0] - w, at[1] - h, at[0] + w, at[1] + h] as const;
  };
  return {
    bounds,
    listeners: moves,
    move(to: [number, number], z = zoom) {
      at = to;
      zoom = z;
      for (const m of [...moves]) m();
    },
    getZoom: () => zoom,
    getBounds: () => {
      const [w, s, e, n] = bounds();
      return { getWest: () => w, getSouth: () => s, getEast: () => e, getNorth: () => n };
    },
    on: (_: "move", f: () => void) => void moves.add(f),
    off: (_: "move", f: () => void) => void moves.delete(f),
  };
}

/** Wait, up to 4 seconds, until `check` passes: for what a rendered component shows once its squares are in. */
export async function waitFor(check: () => void): Promise<void> {
  for (let i = 0; ; i++) {
    await act(() => new Promise((resolve) => setTimeout(resolve, 20)));
    try {
      return check();
    } catch (error) {
      if (i === 200) throw error;
    }
  }
}
