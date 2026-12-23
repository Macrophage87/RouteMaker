/**
 * Feeds the map's closed sites (lib/restrictedSites.ts), loaded on demand by MapView: the first load has no room for it.
 * Only the map cells near the view are downloaded (lib/cellStore.ts), and the map's source holds only what can be drawn
 * near it: areas and named points (the gates and open ways are the API's), none below RESTRICTED_MIN_ZOOM−1, gated areas
 * (most of the file) from GATED_MIN_ZOOM−1, within one view of the screen; fed again when the view nears the edge. What
 * the map draws is unchanged (memory audit 2026-12-23, finding 1: the whole file cost about 88 MB in every session).
 */
import { mapCells, RETRY_MS, type Box, type CellStore } from "./cellStore.ts";
import { GATED_MIN_ZOOM, RESTRICTED_MIN_ZOOM, RESTRICTED_SOURCE_ID } from "./restrictedSites.ts";

interface SiteFeature {
  type: "Feature";
  properties?: { kind?: string; name?: string } | null;
  geometry?: { type: string; coordinates: unknown } | null;
}

function growBox(box: number[], coords: unknown): void {
  if (!Array.isArray(coords)) return;
  if (typeof coords[0] === "number") {
    const [x, y] = coords as number[];
    box[0] = Math.min(box[0], x);
    box[1] = Math.min(box[1], y);
    box[2] = Math.max(box[2], x);
    box[3] = Math.max(box[3], y);
    return;
  }
  for (const c of coords) growBox(box, c);
}

const isDrawn = (f: SiteFeature) =>
  f.geometry?.type === "Polygon" || f.geometry?.type === "MultiPolygon" || (f.geometry?.type === "Point" && typeof f.properties?.name === "string");

/** The sites the layers can draw in `box`: a square holds far more than a street-level view. */
function sitesIn(rows: readonly unknown[], [w, s, e, n]: Box): { type: "FeatureCollection"; features: SiteFeature[] } {
  const features = (rows as SiteFeature[]).filter((f) => {
    if (!isDrawn(f)) return false;
    const b = [Infinity, Infinity, -Infinity, -Infinity];
    growBox(b, f.geometry?.coordinates);
    return b[0] <= e && b[2] >= w && b[1] <= n && b[3] >= s;
  });
  return { type: "FeatureCollection", features };
}

/** `box` grown by `by` of its own width and height on each side. */
const grown = ([w, s, e, n]: Box, by: number): Box => [w - (e - w) * by, s - (n - s) * by, e + (e - w) * by, n + (n - s) * by];
const holds = (outer: Box, inner: Box) => inner[0] >= outer[0] && inner[1] >= outer[1] && inner[2] <= outer[2] && inner[3] <= outer[3];
/** The cell layers a zoom feeds: none, all but the gated, all. */
const TIERS = [[], ["closed"], ["closed", "closed-gated"]];
const tierAt = (zoom: number) => (zoom < RESTRICTED_MIN_ZOOM - 1 ? 0 : zoom < GATED_MIN_ZOOM - 1 ? 1 : 2);

/** The parts of a MapLibre map the feed uses. */
export interface RestrictedFeedMap {
  getSource(id: string): unknown;
  getZoom(): number;
  getBounds(): { getWest(): number; getSouth(): number; getEast(): number; getNorth(): number };
}

/**
 * Keep the source fed with the sites near the view: call `update` on every move (cheap until the view nears the fed
 * box's edge or crosses a zoom tier), and `dispose` before the map is removed. What is drawn stays until the new sites
 * are in. A square that could not load leaves the others drawn, and is tried again at a move RETRY_MS later, or when
 * the browser is back online (`events`: the window).
 */
export function restrictedSitesFeed(
  map: RestrictedFeedMap,
  store: Pick<CellStore, "rows"> = mapCells,
  events: Pick<EventTarget, "addEventListener" | "removeEventListener"> | undefined = globalThis.window,
): { update(): void; dispose(): void } {
  interface Ask {
    turn: number;
    box: Box;
    tier: number;
    retryAt: number;
  }
  let asked: Ask | null = null;
  let drawn = 0;
  let disposed = false;
  const viewNow = (): Box => {
    const b = map.getBounds();
    return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
  };
  const draw = (ask: Ask, rows: unknown[]) => {
    if (disposed) return;
    // An older answer still helps on a slow connection, but only where it covers what the rider looks at now.
    if (ask !== asked && (ask.turn < drawn || ask.tier !== asked?.tier || !holds(ask.box, viewNow()))) return;
    const source = map.getSource(RESTRICTED_SOURCE_ID) as { setData?: (data: object) => void } | undefined;
    source?.setData?.(sitesIn(rows, ask.box));
    drawn = ask.turn;
  };
  /** `again`: a square that failed a moment ago is tried at once (lib/cellStore.ts). */
  const look = (again: boolean) => {
    if (disposed) return;
    const tier = tierAt(map.getZoom());
    if (tier === 0 && (asked === null || asked.tier === 0)) return;
    const view = viewNow();
    if (asked && asked.tier === tier && holds(asked.box, grown(view, 0.5)) && Date.now() < asked.retryAt) return;
    const ask: Ask = { turn: (asked?.turn ?? 0) + 1, box: grown(view, 1), tier, retryAt: Infinity };
    asked = ask;
    if (tier === 0) return draw(ask, []);
    void store.rows(TIERS[tier], ask.box, (rows) => draw(ask, rows), again).then(({ rows, complete }) => {
      if (!complete) ask.retryAt = Date.now() + RETRY_MS;
      if (complete || rows.length > 0) draw(ask, rows);
    });
  };
  const update = () => look(false);
  const online = () => {
    if (asked && asked.retryAt < Infinity) asked.retryAt = 0;
    look(true);
  };
  events?.addEventListener("online", online);
  update();
  return {
    update,
    dispose() {
      disposed = true;
      events?.removeEventListener("online", online);
    },
  };
}
