/**
 * DC's plow status layers' ids and colours (lib/plowLines.ts), apart from it so the map's flavour change
 * (lib/mapFlavour.ts) can repaint them without loading the rest, which comes with the lazy winter part.
 */
export const PLOW_AREA_LAYER = "plow-status-areas";
export const PLOW_AREA_EDGE_LAYER = "plow-status-area-edges";
export const PLOW_LINE_LAYER = "plow-status-lines";
export const PLOW_SNOWY_LAYER = "plow-status-snowy";

/** The light map's colours: purple (7:1 on white) and a dark gray. */
export const PLOW_LOOK = { plowed: "#6d28d9", snowy: "#374151" } as const;
/** The dark map's: a pale purple and a light gray, 3:1 on every dark surface (darkMap.test.ts). */
export const PLOW_DARK = { plowed: "#c4b5fd", snowy: "#c3c8d0" } as const;

type Look = { plowed: string; snowy: string };
const paint = (look: Look) => ({
  [PLOW_AREA_LAYER]: { "fill-color": look.plowed },
  [PLOW_AREA_EDGE_LAYER]: { "line-color": look.plowed },
  [PLOW_LINE_LAYER]: { "line-color": look.plowed },
  [PLOW_SNOWY_LAYER]: { "line-color": look.snowy },
});

/** The dark map's colours of the layers, by id (lib/mapFlavour.ts overlayDarkPaint). */
export function plowDarkPaint(): Record<string, Record<string, unknown>> {
  return paint(PLOW_DARK);
}

/** The light map's colours of the same layers, to put back. */
export function plowLightPaint(): Array<{ id: string; paint: Record<string, unknown> }> {
  return Object.entries(paint(PLOW_LOOK)).map(([id, p]) => ({ id, paint: p }));
}
