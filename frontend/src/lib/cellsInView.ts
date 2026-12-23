/**
 * A layer's rows near the map's view, asked for again as the map moves (lib/cellStore.ts): only when the view nears a
 * square it has not asked for, so a pan inside one gives nothing new. Loaded on demand by app/cells.ts.
 */
import { RETRY_MS, type Box, type CellStore } from "./cellStore.ts";
import { lonLatToTile } from "./geo.ts";

/** `empty`: the layer has no rows anywhere. `unavailable`: a square near the view could not be loaded; `rows` has the rest. */
export interface CellsSeen {
  rows: unknown[];
  status: "loading" | "ready" | "empty" | "unavailable";
}

/** The parts of a MapLibre map this uses. */
export interface ViewMap {
  getZoom(): number;
  getBounds(): { getWest(): number; getSouth(): number; getEast(): number; getNorth(): number };
  on(event: "move", listener: () => void): unknown;
  off(event: "move", listener: () => void): unknown;
}

/** The squares' zoom (lib/mapCells.mjs CELL_ZOOM). */
const SQUARE_ZOOM = 9;
/** A quarter of a square, in degrees (our default): the most that is loaded past the view's edge, for a pan. */
const AHEAD = 360 / 2 ** SQUARE_ZOOM / 4;

/**
 * Calls `onSeen` with the rows near the view from `minZoom` in, now and as the map moves, until the function it returns
 * is called. A square that could not load is tried again at a move RETRY_MS later, or when the browser is back online
 * (`events`: the window), as the closed sites' are (lib/restrictedFeed.ts).
 */
export function cellsInView(
  map: ViewMap,
  store: Pick<CellStore, "rows">,
  layers: readonly string[],
  minZoom: number,
  onSeen: (seen: CellsSeen) => void,
  events: Pick<EventTarget, "addEventListener" | "removeEventListener"> | undefined = globalThis.window,
): () => void {
  let seen: CellsSeen | null = null;
  let asked = "";
  let retryAt = Infinity;
  let turn = 0;
  const tell = (next: CellsSeen) => onSeen((seen = next));
  /** `again`: a square that failed a moment ago is tried at once (lib/cellStore.ts). */
  const look = (again: boolean) => {
    if (map.getZoom() < minZoom) {
      // Nothing is drawn this far out: what is held stays, for the way back in.
      if (!seen && !asked) tell({ rows: [], status: "ready" });
      return;
    }
    const b = map.getBounds();
    const [w, s, e, n] = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    const dx = Math.min((e - w) / 2, AHEAD);
    const dy = Math.min((n - s) / 2, AHEAD);
    const box: Box = [w - dx, s - dy, e + dx, n + dy];
    const nw = lonLatToTile([box[0], box[3]], SQUARE_ZOOM);
    const se = lonLatToTile([box[2], box[1]], SQUARE_ZOOM);
    const squares = [nw.x, nw.y, se.x, se.y].join();
    if (squares === asked && Date.now() < retryAt) return;
    asked = squares;
    retryAt = Infinity;
    const mine = ++turn;
    const early = (rows: unknown[]) => mine === turn && tell({ rows, status: seen?.status ?? "loading" });
    void store.rows(layers, box, early, again).then(({ rows, complete, count }) => {
      if (mine !== turn) return;
      if (!complete) retryAt = Date.now() + RETRY_MS;
      // With nothing loaded, what was drawn stays.
      tell({ rows: complete || rows.length > 0 ? rows : (seen?.rows ?? []), status: !complete ? "unavailable" : count === 0 ? "empty" : "ready" });
    });
  };
  const update = () => look(false);
  const online = () => {
    if (retryAt === Infinity) return;
    retryAt = 0;
    look(true);
  };
  map.on("move", update);
  events?.addEventListener("online", online);
  update();
  return () => {
    turn++;
    map.off("move", update);
    events?.removeEventListener("online", online);
  };
}
