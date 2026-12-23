// The map cells (lib/cellStore.ts) for the page: a layer's rows near the map's view, and along a line. The loader is
// fetched the first time one is asked for. `layers` is the cell layers' names with a space between, "" for none.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { useMap } from "./mapOverlay.ts";
import type { LonLat } from "../lib/geo.ts";
import type { CellsSeen } from "../lib/cellsInView.ts";

/** Runs `attempt` now, and each time the browser is back online until it answers true; the stop. */
function untilDone(attempt: () => Promise<boolean>): () => void {
  let failed = false;
  const run = () => void attempt().then((done) => (failed = !done));
  const online = () => {
    if (!failed) return;
    failed = false;
    run();
  };
  window.addEventListener("online", online);
  run();
  return () => window.removeEventListener("online", online);
}

/** The rows near the view from `minZoom` in, following the map; null while off, and until the first are in. */
export function useCellsInView(getMap: () => MapLibreMap | null, layers: string, minZoom: number): CellsSeen | null {
  const [seen, setSeen] = useState<CellsSeen | null>(null);
  useMap(
    getMap,
    (map) => {
      if (!layers) return;
      let stop: (() => void) | null = null;
      let off = false;
      const stopTrying = untilDone(async () => {
        try {
          const [view, store] = await Promise.all([import("../lib/cellsInView.ts"), import("../lib/cellStore.ts")]);
          if (!off) stop = view.cellsInView(map, store.mapCells, layers.split(" "), minZoom, setSeen);
          return true;
        } catch {
          if (!off) setSeen({ rows: [], status: "unavailable" });
          return false;
        }
      });
      return () => {
        off = true;
        stopTrying();
        stop?.();
        setSeen(null);
      };
    },
    [layers, minZoom],
  );
  return seen;
}

/** The rows in the squares along `line` (a spot is a line of one); null while off, loading, or until each could be had. */
export function useCellsAlong(layers: string, line: readonly LonLat[] | null): unknown[] | null {
  const [rows, setRows] = useState<unknown[] | null>(null);
  useEffect(() => {
    if (!layers || !line) return;
    let off = false;
    const stopTrying = untilDone(async () => {
      const got = await import("../lib/cellStore.ts").then((m) => m.mapCells.nearest(layers.split(" "), line, () => true)).catch(() => null);
      if (!off && got?.complete) setRows(got.rows);
      return got?.complete === true;
    });
    return () => {
      off = true;
      stopTrying();
      setRows(null);
    };
  }, [layers, line]);
  return rows;
}
